"""Stage 3: Expressive Narration Voice Studio (Gemini TTS / Dynamic Edge-TTS)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Callable

from backend.config import get_gemini_api_keys
from backend.providers.edge_tts_pro import synthesize_dynamic_edge_tts
from backend.providers.gemini_client import GeminiClient
from backend.providers.kokoro_tts import DEFAULT_KOKORO_VOICE, synthesize_kokoro_tts
from backend.providers.vieneu_tts import DEFAULT_VIENEU_VOICE, synthesize_vieneu_tts


def probe_duration_sec(audio_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return round(float(res.stdout.strip()), 2)


def generate_voiceover(
    script_path: Path,
    output_mp3: Path,
    settings: dict[str, Any],
    *,
    language: str = "en",
    channel_profile: str | None = None,
    tts_engine_override: str | None = None,
    voice_override: str | None = None,
    speaker_voices: dict[str, str] | None = None,
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Generate expressive voiceover MP3 using configured or per-project TTS engine & voice."""
    script_text = script_path.read_text(encoding="utf-8").strip()
    if not script_text:
        raise ValueError(f"Script file is empty: {script_path}")

    engine = tts_engine_override or settings.get("tts_engine", "gemini_tts")
    prof_id = (channel_profile or "").strip().lower()
    is_case_study = prof_id in ("capital_chronicles", "en_capital_chronicles")
    is_daily_why = prof_id == "vi_short_edutainment"
    is_cronicas_es = prof_id in ("cronicas_ocultas", "es_hidden_history", "ingenieria_oculta_es") or (language or "").lower().startswith("es")
    is_de = prof_id == "de_chroniken" or (language or "").lower().startswith("de")
    is_pt = prof_id == "pt_mente_oculta" or (language or "").lower().startswith("pt")
    is_ja = prof_id == "ja_yukkuri_tech" or (language or "").lower().startswith("ja")
    narration_style = "documentary" if (is_case_study or is_cronicas_es or is_de or is_pt or is_ja) else "witty"
    if is_daily_why:
        # Strict Single-Voice Brand Lock for Daily Why channel (consistency across all episodes)
        default_edge_voice = "vi-VN-NamMinhNeural"
        if engine in ("edge_tts_pro", "", None) or not tts_engine_override:
            engine = "edge_tts_pro"
            voice_override = "vi-VN-NamMinhNeural"
    elif is_cronicas_es:
        # Strict Single-Voice Brand Lock for Crónicas Ocultas (ES documentary)
        default_edge_voice = "es-ES-AlvaroNeural"
        if engine in ("edge_tts_pro", "", None) or not tts_engine_override:
            engine = "edge_tts_pro"
            voice_override = "es-ES-AlvaroNeural"
    elif is_de:
        default_edge_voice = "de-DE-ConradNeural"
        if engine in ("edge_tts_pro", "", None) or not tts_engine_override:
            engine = "edge_tts_pro"
            voice_override = "de-DE-ConradNeural"
    elif is_pt:
        default_edge_voice = "pt-BR-AntonioNeural"
        if engine in ("edge_tts_pro", "", None) or not tts_engine_override:
            engine = "edge_tts_pro"
            voice_override = "pt-BR-AntonioNeural"
    elif is_ja:
        default_edge_voice = "ja-JP-KeitaNeural"
        if engine in ("edge_tts_pro", "", None) or not tts_engine_override:
            engine = "edge_tts_pro"
            voice_override = "ja-JP-KeitaNeural"
    elif language == "vi":
        default_edge_voice = "vi-VN-NamMinhNeural"
    elif is_case_study:
        # Strict Single-Voice Brand Lock for Chronicles of Empires / Capital Chronicles
        default_edge_voice = "en-US-ChristopherNeural"
        if engine in ("edge_tts_pro", "", None) or not tts_engine_override:
            engine = "edge_tts_pro"
            voice_override = "en-US-ChristopherNeural"
    else:
        default_edge_voice = settings.get("edge_tts_voice", "en-US-AndrewNeural")

    def _prog(done: int, total: int, msg: str) -> None:
        pct = int(done * 100 / max(total, 1))
        if on_progress:
            on_progress(pct, msg)
        if log:
            log(f"[Stage 3] {msg}")

    if engine == "kokoro_tts":
        if language == "vi" or is_cronicas_es:
            prefix = "es-" if is_cronicas_es else "vi-"
            voice = voice_override if (voice_override and voice_override.startswith(prefix)) else default_edge_voice
            if log:
                log(
                    f"[Stage 3] Kokoro-82M only supports English — auto-falling back to Dynamic Edge-TTS Pro ({voice})."
                )
            engine = f"edge_tts_pro ({'es' if is_cronicas_es else 'vi'}-fallback)"
            synthesize_dynamic_edge_tts(
                script_text,
                output_mp3,
                voice=voice,
                narration_style=narration_style,
                speaker_voices=speaker_voices,
                on_progress=_prog,
            )
        else:
            voice = voice_override or settings.get("kokoro_tts_voice", DEFAULT_KOKORO_VOICE)
            if log:
                log(f"[Stage 3] Generating broadcast English voice locally on CPU with Kokoro-82M ({voice}, style={narration_style})...")
            synthesize_kokoro_tts(
                script_text,
                output_mp3,
                voice=voice,
                narration_style=narration_style,
                on_progress=_prog,
            )
    elif engine == "vieneu_tts":
        api_key = settings.get("vieneu_api_key", "")
        voice = voice_override or settings.get("vieneu_tts_voice", DEFAULT_VIENEU_VOICE)
        emotion = settings.get("vieneu_tts_emotion", "storytelling")
        if log:
            log(f"[Stage 3] Generating expressive Vietnamese voice with VieNeu v4 ({voice}, {emotion})...")
        synthesize_vieneu_tts(
            script_text,
            output_mp3,
            api_key,
            voice=voice,
            emotion=emotion,
            on_progress=_prog,
        )
    elif engine == "gemini_tts":
        api_keys = get_gemini_api_keys(settings)
        model = settings.get("gemini_tts_model", "gemini-3.8-flash-tts")
        voice = voice_override or settings.get("gemini_tts_voice", "Charon")
        style = settings.get("gemini_tts_style", "")
        if language == "vi" and "vietnamese" not in style.lower():
            style = (
                "Speak in lively, witty, natural Vietnamese with expressive comedic inflection, "
                "crisp question lifts, and subtle pauses before punchlines."
            )
        elif is_case_study and not style:
            style = (
                "Speak in sharp, authoritative American investigative documentary English "
                "(MagnatesMedia / ColdFusion pacing) with measured gravity on dollar figures and dramatic pauses."
            )
        if log:
            log(f"[Stage 3] Generating expressive voice ({language.upper()}) with Gemini TTS ({voice}, {model}, {len(api_keys)} key(s))...")
        try:
            client = GeminiClient(api_keys)
            client.synthesize_long_script_mp3(
                script_text,
                output_mp3,
                model=model,
                voice_name=voice,
                style_prompt=style,
                on_progress=_prog,
            )
        except Exception as exc:
            err_s = str(exc).lower()
            if any(k in err_s for k in ("429", "503", "resource_exhausted", "unavailable", "timeout", "timed out")):
                vieneu_key = (settings.get("vieneu_api_key") or "").strip()
                if language == "vi" and vieneu_key:
                    fb_voice = settings.get("vieneu_tts_voice", DEFAULT_VIENEU_VOICE)
                    if log:
                        log(
                            f"[Stage 3] Gemini TTS hit quota/timeout ({str(exc)[:100]}). "
                            f"Auto-falling back to VieNeu v4 ({fb_voice})..."
                        )
                    engine = "vieneu_tts (fallback)"
                    synthesize_vieneu_tts(
                        script_text,
                        output_mp3,
                        vieneu_key,
                        voice=fb_voice,
                        emotion=settings.get("vieneu_tts_emotion", "storytelling"),
                        on_progress=_prog,
                    )
                else:
                    fallback_voice = voice_override or default_edge_voice
                    if log:
                        log(
                            f"[Stage 3] Gemini TTS hit quota/timeout ({str(exc)[:100]}). "
                            f"Auto-falling back to Dynamic Edge-TTS Pro ({fallback_voice})..."
                        )
                    engine = "edge_tts_pro (fallback)"
                    synthesize_dynamic_edge_tts(
                        script_text,
                        output_mp3,
                        voice=fallback_voice,
                        narration_style=narration_style,
                        speaker_voices=speaker_voices,
                        on_progress=_prog,
                    )
            else:
                raise
    else:
        voice = voice_override or default_edge_voice
        if log:
            extra = f" + {len([k for k in (speaker_voices or {}) if not k.startswith('__')])} character voices" if speaker_voices else ""
            log(f"[Stage 3] Generating expressive voice ({language.upper()}, style={narration_style}) with Dynamic Edge-TTS Pro ({voice}{extra})...")
        synthesize_dynamic_edge_tts(
            script_text,
            output_mp3,
            voice=voice,
            narration_style=narration_style,
            speaker_voices=speaker_voices,
            on_progress=_prog,
        )

    duration = probe_duration_sec(output_mp3)
    if log:
        mins = int(duration // 60)
        secs = int(duration % 60)
        log(f"[Stage 3] Voiceover ready: {output_mp3.name} ({mins:02d}:{secs:02d}, {duration:.1f}s)")

    return {
        "engine": engine,
        "duration_sec": duration,
        "audio_path": str(output_mp3),
    }
