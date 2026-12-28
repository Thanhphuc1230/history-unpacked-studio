"""YouTube Video Multimodal Analyzer & Creative Remix Service.

Watches & listens to a public YouTube URL via Gemini's native YouTube URL
understanding, extracts its narrative structure, visual art direction, and
speaker/voice profile (single or multi-voice), then generates a creatively
varied (non-verbatim) script, matching voice cast, and prompt DNA ready for
the Studio Render Video AI pipeline.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import parse_qs, urlparse

from backend.config import get_gemini_api_keys, load_settings
from backend.providers.gemini_client import (
    GeminiClient,
    GeminiClientError,
    gemini_key_pool,
    is_rate_limit_error,
)

REMIX_GEMINI_MODELS = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite")

_VOICE_POOLS: dict[tuple[str, str], list[str]] = {
    ("vi", "male"): [
        "vi-VN-NamMinhNeural",
        "vi-VN-NamMinhNeural@deep",
        "vi-VN-NamMinhNeural@brisk",
        "en-US-AndrewMultilingualNeural",
        "en-US-BrianMultilingualNeural",
    ],
    ("vi", "female"): [
        "vi-VN-HoaiMyNeural",
        "vi-VN-HoaiMyNeural@warm",
        "vi-VN-HoaiMyNeural@bright",
        "en-US-AvaMultilingualNeural",
        "en-US-EmmaMultilingualNeural",
    ],
    ("en", "male"): [
        "en-US-AndrewMultilingualNeural",
        "en-US-BrianMultilingualNeural",
        "en-GB-RyanNeural",
        "en-US-AndrewMultilingualNeural@deep",
        "en-US-AndrewMultilingualNeural@brisk",
    ],
    ("en", "female"): [
        "en-US-AvaMultilingualNeural",
        "en-US-EmmaMultilingualNeural",
        "en-GB-SoniaNeural",
        "en-US-AvaMultilingualNeural@warm",
        "en-US-EmmaMultilingualNeural@bright",
    ],
}


def normalize_youtube_url(raw_url: str) -> str:
    """Normalize watch, youtu.be, or shorts URLs into a canonical watch URL."""
    url = (raw_url or "").strip()
    if not url:
        raise ValueError("Vui lòng nhập link YouTube.")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if "youtu.be" in host:
        vid = parsed.path.strip("/").split("/")[0]
        if vid:
            return f"https://www.youtube.com/watch?v={vid}"
    if "youtube.com" in host:
        if parsed.path.startswith("/shorts/"):
            vid = parsed.path.split("/shorts/", 1)[1].split("/")[0]
            if vid:
                return f"https://www.youtube.com/watch?v={vid}"
        qs = parse_qs(parsed.query)
        if qs.get("v"):
            return f"https://www.youtube.com/watch?v={qs['v'][0]}"

    raise ValueError("Link YouTube không hợp lệ. Hãy dùng dạng youtube.com/watch?v=..., youtu.be/..., hoặc /shorts/...")


def _parse_json_payload(raw: str) -> dict[str, Any]:
    cleaned = (raw or "").strip()
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        m = re.search(r"(\{[\s\S]*\})", cleaned)
        if m:
            data = json.loads(m.group(1))
            if isinstance(data, dict):
                return data
    raise GeminiClientError(f"Gemini trả về JSON không hợp lệ:\n{cleaned[:400]}")


def _pick_distinct_voice(
    lang: str,
    gender: str,
    style: str,
    used_voices: set[str],
) -> str:
    """Assign a distinct Edge-TTS voice + preset matching language, gender, and tone."""
    norm_lang = "vi" if lang == "vi" else "en"
    norm_gender = "female" if str(gender).lower().startswith("f") else "male"
    pool = _VOICE_POOLS[(norm_lang, norm_gender)]

    style_low = str(style or "").lower()
    preferred: list[str] = []
    if "deep" in style_low or "doc" in style_low:
        preferred = [v for v in pool if "@deep" in v or "Brian" in v or "Ryan" in v]
    elif "brisk" in style_low or "fast" in style_low or "bright" in style_low:
        preferred = [v for v in pool if "@brisk" in v or "@bright" in v]
    elif "warm" in style_low or "calm" in style_low:
        preferred = [v for v in pool if "@warm" in v or "Ava" in v]

    for cand in preferred + pool:
        if cand not in used_voices:
            used_voices.add(cand)
            return cand
    return pool[len(used_voices) % len(pool)]


def _build_remix_prompt(
    variation_note: str,
    target_language: str,
    target_duration_min: int | None,
) -> str:
    lang_rule = (
        "Keep the exact same spoken language as the source video ('vi' or 'en')."
        if target_language == "auto"
        else f"Write the remixed script and title in {'Vietnamese' if target_language == 'vi' else 'English'} (target_language='{target_language}')."
    )
    dur_rule = (
        f"Aim for roughly {target_duration_min} minutes of spoken narration."
        if target_duration_min and target_duration_min > 0
        else "Match the pacing and approximate runtime feel of the source video (typically 3–8 minutes unless the source is a Short under 60s)."
    )
    var_rule = (
        f"User creative variation request: {variation_note.strip()}"
        if variation_note and variation_note.strip()
        else "Create a fresh, original creative variation: keep the same winning hook structure, storytelling rhythm, and visual style, but change examples, phrasing, metaphors, or angle so it feels like a fresh companion/inspired episode rather than a 1:1 copy."
    )

    return f"""Watch AND listen carefully to this YouTube video from start to finish.
Your job is to reverse-engineer its winning formula and produce a complete, production-ready REMIX blueprint for our automated video studio.

REQUIREMENTS:
1. {lang_rule}
2. {dur_rule}
3. {var_rule}
4. SPEAKER & VOICE DETECTION:
   - Listen to how many distinct voices/speakers appear in the video.
   - If it is a single narrator/host, set voice_mode="single", speakers=[] (or 1 narrator), and write clean spoken paragraphs WITHOUT [Speaker]: prefixes.
   - If the video uses multiple voices (e.g., Host + Guest, Narrator + Characters, Dialogue/Debate), set voice_mode="multi", list 2–4 speakers with their gender ("male"|"female") and tone ("deep"|"brisk"|"warm"|"bright"|"neutral"), and format EVERY spoken line in remixed_script with `[SpeakerName]: ...` tags (matching those exact speaker names).
   - Use natural spoken prosody cues (`?`, `!`, `...`) for expressive TTS delivery.
5. VISUAL STYLE & PROMPT DNA:
   - Observe the video's visual art style (2D stickman/doodle cartoon, whiteboard explainer, or 3D realistic animation).
   - Set visual_style to "3d_animation" ONLY if the video is 3D/realistic CGI; otherwise set "2d_doodle".
   - Write a rich `visual_dna` paragraph (in English, 80–140 words) describing the recurring character/host look, background palette, composition style, text-card/diagram overlays, and visual humor/cinematography cues so our Stage 5 image prompt generator can recreate that look beautifully.

Return ONLY valid JSON with this exact schema:
{{
  "source_summary": "2-3 sentence summary of the original video's hook, structure, and visual style",
  "detected_language": "vi" or "en",
  "target_language": "vi" or "en",
  "recommended_title": "High-CTR remixed title with curiosity gap and 1-2 ALL-CAPS power words",
  "visual_style": "2d_doodle" or "3d_animation",
  "channel_profile": "vi_short_edutainment" or "en_history_survival" or "3d_chinese_drama",
  "voice_mode": "single" or "multi",
  "voice_tone": "witty_fast" or "documentary_deep" or "dramatic_story" or "warm_conversational",
  "narrator_gender": "male" or "female",
  "speakers": [
    {{"name": "Speaker Name", "role": "Host / Narrator / Character", "gender": "male or female", "style": "deep|brisk|warm|bright|neutral"}}
  ],
  "visual_dna": "Detailed English art-direction prompt blueprint for image generation...",
  "scene_notes": ["Beat 1 visual idea...", "Beat 2 visual idea...", "Beat 3 visual idea..."],
  "remixed_script": "Full spoken script ready for TTS..."
}}"""


def analyze_and_remix_youtube_video(
    youtube_url: str,
    *,
    variation_note: str = "",
    target_language: str = "auto",
    target_duration_min: int | None = None,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyze a YouTube video via Gemini multimodal API and return a remix package."""
    canonical_url = normalize_youtube_url(youtube_url)
    cfg = settings or load_settings()
    keys = get_gemini_api_keys(cfg)
    if not keys:
        raise GeminiClientError(
            "Chưa có Gemini API Key. Vào Cài đặt & API Keys để dán Gemini API Key trước khi dùng tính năng Remix YouTube."
        )

    from google.genai import types

    prompt = _build_remix_prompt(variation_note, target_language, target_duration_min)
    contents = types.Content(
        parts=[
            types.Part(file_data=types.FileData(file_uri=canonical_url)),
            types.Part(text=prompt),
        ]
    )
    gen_cfg = types.GenerateContentConfig(
        temperature=0.7,
        response_mime_type="application/json",
    )

    ordered_keys = gemini_key_pool.ordered_keys(keys)
    raw_text = ""
    last_exc: Exception | None = None

    for key in ordered_keys:
        client = GeminiClient(key).get_client(key)
        # 1) Try Interactions API first (recommended for gemini-4-hydrogen + YouTube URLs)
        try:
            interaction = client.interactions.create(
                model="gemini-4-hydrogen",
                input=[
                    {"type": "video", "uri": canonical_url},
                    {"type": "text", "text": prompt},
                ],
            )
            raw_text = (getattr(interaction, "output_text", None) or "").strip()
            if not raw_text and getattr(interaction, "outputs", None):
                parts_txt = [getattr(o, "text", "") for o in interaction.outputs if getattr(o, "text", None)]
                raw_text = "\n".join(parts_txt).strip()
            if raw_text:
                last_exc = None
                break
        except Exception as exc:
            last_exc = exc
            err_s = str(exc).lower()
            if is_rate_limit_error(err_s) or "api_key_invalid" in err_s or "api key not valid" in err_s:
                gemini_key_pool.mark_rate_limited(key, cooldown_sec=3600.0 if "api" in err_s else 65.0)
                continue

        # 2) Fallback to generate_content on Gemini 3.x models
        for model in REMIX_GEMINI_MODELS:
            try:
                resp = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=gen_cfg,
                )
                raw_text = (getattr(resp, "text", None) or "").strip()
                if raw_text:
                    last_exc = None
                    break
            except Exception as exc:
                last_exc = exc
                err_s = str(exc).lower()
                if is_rate_limit_error(err_s) or "api_key_invalid" in err_s or "api key not valid" in err_s:
                    gemini_key_pool.mark_rate_limited(key, cooldown_sec=3600.0 if "api" in err_s else 65.0)
                    break
                if "404" in err_s or "not found" in err_s:
                    continue
                if any(k in err_s for k in ("504", "503", "500", "deadline_exceeded", "timeout")):
                    continue
                raise GeminiClientError(f"Lỗi phân tích video YouTube ({model}): {exc}") from exc
        if raw_text:
            break

    if not raw_text:
        raise GeminiClientError(f"Không thể phân tích video YouTube: {last_exc}")

    data = _parse_json_payload(raw_text)

    eff_lang = str(data.get("target_language") or data.get("detected_language") or "vi").lower()
    if target_language in ("vi", "en"):
        eff_lang = target_language
    elif eff_lang not in ("vi", "en"):
        eff_lang = "en"

    visual_style = "3d_animation" if data.get("visual_style") == "3d_animation" else "2d_doodle"
    voice_mode = "multi" if str(data.get("voice_mode") or "").lower() == "multi" else "single"
    voice_tone = str(data.get("voice_tone") or "witty_fast")
    narrator_gender = str(data.get("narrator_gender") or "male")

    used_voices: set[str] = set()
    narrator_voice = _pick_distinct_voice(eff_lang, narrator_gender, voice_tone, used_voices)

    raw_speakers = data.get("speakers") if isinstance(data.get("speakers"), list) else []
    speaker_voices: dict[str, str] = {}
    speaker_details: list[dict[str, str]] = []

    if voice_mode == "multi" and raw_speakers:
        for idx, sp in enumerate(raw_speakers[:6]):
            if not isinstance(sp, dict):
                continue
            sp_name = str(sp.get("name") or f"Speaker {idx + 1}").strip()
            sp_gender = str(sp.get("gender") or ("female" if idx % 2 else "male"))
            sp_style = str(sp.get("style") or "neutral")
            sp_role = str(sp.get("role") or "")
            assigned = _pick_distinct_voice(eff_lang, sp_gender, sp_style, used_voices)
            speaker_voices[sp_name] = assigned
            speaker_details.append({
                "name": sp_name,
                "role": sp_role,
                "gender": sp_gender,
                "style": sp_style,
                "voice_id": assigned,
            })
        if speaker_voices:
            speaker_voices["__narrator__"] = narrator_voice

    if len(speaker_details) < 2:
        voice_mode = "single"
        speaker_voices = {}

    # Choose best TTS engine: multi-speaker always uses edge_tts_pro; single VI can use vieneu if key exists
    has_vieneu = bool((cfg.get("vieneu_api_key") or "").strip())
    tts_engine = "edge_tts_pro"
    if voice_mode == "single" and eff_lang == "vi" and has_vieneu and voice_tone in ("dramatic_story", "documentary_deep"):
        tts_engine = "vieneu_tts"

    profile = str(data.get("channel_profile") or "").strip()
    if profile not in ("vi_short_edutainment", "en_history_survival", "3d_chinese_drama"):
        if visual_style == "3d_animation" and eff_lang == "vi":
            profile = "3d_chinese_drama"
        else:
            profile = "vi_short_edutainment" if eff_lang == "vi" else "en_history_survival"

    return {
        "youtube_url": canonical_url,
        "source_summary": str(data.get("source_summary") or "").strip(),
        "detected_language": str(data.get("detected_language") or eff_lang),
        "target_language": eff_lang,
        "recommended_title": str(data.get("recommended_title") or "Untitled Remix").strip(),
        "visual_style": visual_style,
        "channel_profile": profile,
        "voice_mode": voice_mode,
        "voice_tone": voice_tone,
        "tts_engine": tts_engine,
        "narrator_voice": narrator_voice,
        "speaker_voices": speaker_voices,
        "speakers": speaker_details,
        "visual_dna": str(data.get("visual_dna") or "").strip(),
        "scene_notes": [str(x) for x in (data.get("scene_notes") or []) if str(x).strip()][:6],
        "remixed_script": str(data.get("remixed_script") or "").strip(),
    }
