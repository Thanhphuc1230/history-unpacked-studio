"""Stage 8: Automatic 9:16 Vertical Promo YouTube Short Generator (35-55s)."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from backend.providers.ai_router import AITextClient

SRT_BLOCK_RE = re.compile(
    r"(\d+)\s*\n(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})\s*\n(.*?)(?=\n\n|\Z)",
    re.S,
)
_CACHED_SHORT_ENC_ARGS: list[str] | None = None


def _get_best_short_encoder() -> list[str]:
    """Probe and cache the fastest working H.264 encoder (QSV/NVENC/AMF) with crisp YouTube quality."""
    global _CACHED_SHORT_ENC_ARGS
    if _CACHED_SHORT_ENC_ARGS is not None:
        return list(_CACHED_SHORT_ENC_ARGS)
    enc_args = ["-c:v", "libx264", "-preset", "fast", "-crf", "20"]
    try:
        enc_list = subprocess.run(
            ["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, check=False
        ).stdout
        for hw, args in [
            ("h264_nvenc", ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20"]),
            ("h264_qsv", ["-c:v", "h264_qsv", "-preset", "faster", "-global_quality", "20", "-look_ahead", "0"]),
            ("h264_amf", ["-c:v", "h264_amf", "-quality", "balanced"]),
        ]:
            if hw in enc_list:
                probe_hw = subprocess.run(
                    ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=128x128:d=0.1", "-c:v", hw, "-f", "null", "-"],
                    capture_output=True,
                    check=False,
                )
                if probe_hw.returncode == 0:
                    enc_args = args
                    break
    except Exception:
        pass
    _CACHED_SHORT_ENC_ARGS = enc_args
    return list(enc_args)


def _srt_ts_to_sec(ts: str) -> float:
    h, m, rest = ts.split(":")
    s, ms = rest.split(",")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def _sec_to_ass_ts(sec: float) -> str:
    sec = max(0.0, sec)
    cs_total = int(round(sec * 100))
    h = cs_total // 360_000
    m = (cs_total % 360_000) // 6000
    s = (cs_total % 6000) // 100
    cs = cs_total % 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _parse_srt(srt_path: Path) -> list[tuple[float, float, str]]:
    if not srt_path.exists():
        return []
    text = srt_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    items: list[tuple[float, float, str]] = []
    for m in SRT_BLOCK_RE.finditer(text):
        st = _srt_ts_to_sec(m.group(2))
        en = _srt_ts_to_sec(m.group(3))
        body = " ".join(m.group(4).strip().splitlines())
        if body:
            items.append((st, en, body))
    return items


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _is_spanish_text(text: str) -> bool:
    low = (text or "").lower()
    if any(ch in low for ch in ("¿", "¡", "ñ")):
        return True
    es_hits = sum(
        1
        for w in (" que ", " los ", " las ", " del ", " por qué ", " historia ", " mundo ", " secreto ", " prohibido ")
        if w in f" {low} "
    )
    return es_hits >= 2


def _is_vietnamese_text(text: str) -> bool:
    # Check uniquely Vietnamese letters/tone marks first so Spanish á/é/í/ó/ú is never misclassified as Vietnamese
    low = (text or "").lower()
    if re.search(r"[ăâđêôơưạảãầấậẩẫằắặẳẵẹẻẽềếệểễịỉĩọỏõồốộổỗờớợởỡụủũừứựửữỳýỵỷỹ]", low):
        return True
    if _is_spanish_text(low):
        return False
    return bool(re.search(r"[àáèéìíòóùú]", low)) and any(w in f" {low} " for w in (" của ", " không ", " những ", " người ", " trong "))


def _split_short_caption_chunks(
    rel_st: float,
    rel_en: float,
    text: str,
    *,
    max_words: int = 8,
    max_chars: int = 44,
) -> list[tuple[float, float, str]]:
    """Split long SRT lines into snappy 1-2 line Shorts caption beats (~1.5-2.5s each)."""
    clean = " ".join(text.split())
    if not clean:
        return []
    words = clean.split(" ")
    if len(words) <= max_words and len(clean) <= max_chars:
        return [(rel_st, rel_en, clean)]

    # First split on natural clause punctuation (, : ; —) then pack into balanced short chunks
    clauses = [c.strip() for c in re.split(r"(?<=[,:;—?!])\s+", clean) if c.strip()]
    chunks: list[str] = []
    cur = ""
    for clause in clauses:
        c_words = clause.split(" ")
        if len(c_words) > max_words or len(clause) > max_chars:
            if cur:
                chunks.append(cur)
                cur = ""
            buf: list[str] = []
            for w in c_words:
                cand = " ".join(buf + [w])
                if buf and (len(buf) + 1 > max_words or len(cand) > max_chars):
                    chunks.append(" ".join(buf))
                    buf = [w]
                else:
                    buf.append(w)
            if buf:
                cur = " ".join(buf)
        else:
            cand = f"{cur} {clause}".strip() if cur else clause
            if cur and (len(cand.split(" ")) > max_words or len(cand) > max_chars):
                chunks.append(cur)
                cur = clause
            else:
                cur = cand
    if cur:
        chunks.append(cur)

    # Distribute duration proportionally by character length
    total_chars = max(1, sum(len(c) for c in chunks))
    total_dur = max(0.2, rel_en - rel_st)
    out: list[tuple[float, float, str]] = []
    cursor = rel_st
    for idx, ch in enumerate(chunks):
        frac = len(ch) / total_chars
        end_t = rel_en if idx == len(chunks) - 1 else min(rel_en, cursor + total_dur * frac)
        if end_t - cursor >= 0.15:
            out.append((cursor, end_t, ch))
        cursor = end_t
    return out


def _synthesize_cta_voice(cta_spoken: str, voice_name: str, out_mp3: Path) -> float:
    """Synthesize a crisp ~3s spoken CTA clip via Edge-TTS and return its duration in seconds (0 on failure)."""
    try:
        import asyncio
        import edge_tts

        async def _gen() -> None:
            comm = edge_tts.Communicate(cta_spoken, voice_name, rate="+6%")
            await comm.save(str(out_mp3))

        asyncio.run(_gen())
        if not out_mp3.exists() or out_mp3.stat().st_size < 1000:
            return 0.0
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(out_mp3),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return max(0.0, float(probe.stdout.strip()))
    except Exception:
        return 0.0


def _wrap_ass_headline(headline: str, max_line_chars: int = 26) -> str:
    """Wrap headline into at most 2 balanced lines with ASS \\N so it never clips on 1080px width."""
    words = " ".join(headline.upper().split()).split(" ")
    if not words:
        return ""
    full = " ".join(words)
    if len(full) <= max_line_chars or len(words) < 2:
        return _escape_ass(full)
    best_split = 1
    best_diff = 999
    for i in range(1, len(words)):
        left = " ".join(words[:i])
        right = " ".join(words[i:])
        diff = abs(len(left) - len(right))
        if diff < best_diff:
            best_diff = diff
            best_split = i
    return _escape_ass(" ".join(words[:best_split])) + r"\N" + _escape_ass(" ".join(words[best_split:]))


def _build_short_ass(
    srt_items: list[tuple[float, float, str]],
    clip_start: float,
    clip_end: float,
    headline: str,
    out_ass: Path,
    *,
    is_vi: bool = False,
    cta_tail_dur: float = 0.0,
) -> None:
    """Create crisp 1080x1920 ASS subtitle file with top banner, full-sentence 1-2 line captions, and post-sentence CTA."""
    clip_dur = clip_end - clip_start
    total_dur = clip_dur + cta_tail_dur
    headline_fs = 54 if len(headline.strip()) > 22 else 58
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Headline,Arial,{headline_fs},&H00141414,&H00141414,&H00FFFFFF,&H00000000,-1,0,0,0,100,100,0,0,1,4,0,8,80,80,240,1
Style: Caption,Arial,48,&H00FFFFFF,&H0030C4F4,&H00141414,&H90000000,-1,0,0,0,100,100,0,0,1,5,1,2,85,85,430,1
Style: CTA,Arial,48,&H0000D7FF,&H00FFFFFF,&H00141414,&H80000000,-1,0,0,0,100,100,0,0,1,6,1,2,80,80,430,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    # Persistent top curiosity headline (wrapped cleanly into <=2 balanced lines so it never clips)
    events.append(
        f"Dialogue: 0,0:00:00.00,{_sec_to_ass_ts(total_dur)},Headline,,0,0,0,,{_wrap_ass_headline(headline)}"
    )

    # When a dedicated CTA tail is appended, NEVER truncate captions early; otherwise leave 2.4s window at end
    if cta_tail_dur >= 1.5:
        cap_cutoff = clip_dur
        cta_start = clip_dur + 0.12
    else:
        cta_start = max(0.0, clip_dur - 2.4)
        cap_cutoff = max(0.0, cta_start - 0.65)

    # Burned-in synced short 1-2 line captions
    for st, en, txt in srt_items:
        if en <= clip_start or st >= clip_end:
            continue
        rel_st = max(0.0, st - clip_start)
        rel_en = min(cap_cutoff, en - clip_start)
        if rel_en - rel_st < 0.15:
            continue
        for c_st, c_en, c_txt in _split_short_caption_chunks(rel_st, rel_en, txt, max_words=7, max_chars=36):
            events.append(
                f"Dialogue: 1,{_sec_to_ass_ts(c_st)},{_sec_to_ass_ts(c_en)},Caption,,0,0,0,,{_escape_ass(c_txt)}"
            )

    # Ending CTA banner in dedicated clean safe zone (never overlaps spoken captions!)
    cta_text = "XEM BẢN ĐẦY ĐỦ TRÊN KÊNH NHÉ!" if is_vi else "WATCH THE FULL VIDEO ON OUR CHANNEL"
    events.append(
        f"Dialogue: 2,{_sec_to_ass_ts(cta_start)},{_sec_to_ass_ts(total_dur)},CTA,,0,0,0,,{cta_text}"
    )
    out_ass.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def _snap_end_to_sentence(
    srt_items: list[tuple[float, float, str]],
    start_sec: float,
    target_end: float,
    video_duration: float,
    *,
    max_clip_sec: float = 59.0,
) -> float:
    """Snap Short end_sec to the nearest complete sentence boundary (., !, ?) so it never cuts mid-thought."""
    if not srt_items:
        return min(video_duration, target_end)
    best_en: float | None = None
    best_dist = 999.0
    for st, en, txt in srt_items:
        if en <= start_sec + 18.0 or en > min(video_duration, start_sec + max_clip_sec):
            continue
        clean = txt.strip()
        if clean and clean[-1] in ".!?":
            dist = abs(en - target_end)
            if dist <= 7.0 and dist < best_dist:
                best_dist = dist
                best_en = en
    if best_en is not None:
        return round(min(video_duration, best_en + 0.15), 1)
    return round(min(video_duration, target_end), 1)


def _select_best_short_clip(
    title: str,
    srt_items: list[tuple[float, float, str]],
    video_duration: float,
    *,
    target_sec: int,
    short_mode: str = "short_30s",
    settings: dict[str, Any],
) -> dict[str, Any]:
    """Ask active AI provider to pick either a 30-55s hook clip or a 90-175s (~3m) complete-idea Short."""
    is_full_3m = str(short_mode or "short_30s").strip().lower() == "full_3m"
    if is_full_3m:
        min_dur = 60.0 if video_duration >= 90.0 else max(15.0, video_duration * 0.6)
        max_dur = min(176.0, video_duration)
        eff_target = max(90, min(172, int(target_sec) if int(target_sec) >= 90 else 150))
        default_end = min(float(eff_target), max_dur)
    else:
        min_dur = 20.0
        max_dur = 60.0
        eff_target = max(25, min(58, int(target_sec) if int(target_sec) <= 58 else 45))
        default_end = min(float(eff_target), max(15.0, video_duration))

    sample_text = title + " " + " ".join(txt for _, _, txt in srt_items[:10])
    is_es = _is_spanish_text(sample_text)
    is_vi = (not is_es) and any(ch in sample_text for ch in "ăâđêôơưĂÂĐÊÔƠƯ")
    default_pinned = (
        "Đoạn này mới là một phần thôi, bạn bấm vào video liên quan bên dưới xem hết cho đã nhé. Bạn từng gặp tình huống kiểu này chưa?"
        if is_vi
        else (
            "El video completo está enlazado aquí abajo. ¿Qué secreto histórico te gustaría ver después?"
            if is_es
            else "This was just one part — tap the related video below for the full breakdown. Which part surprised you most?"
        )
    )
    fallback = {
        "start_sec": 0.0,
        "end_sec": round(default_end, 1),
        "headline": _word_safe_headline(title, 44),
        "short_title": f"{_word_safe_headline(title, 56)} #shorts",
        "short_description": (
            f"Xem bản đầy đủ tại video liên quan bên dưới: {title}\n\n#shorts #kienthuc #tamlyhoc #khoahoc"
            if is_vi
            else f"Discover the full story in our main episode: {title}\n\n#shorts #explained #story"
        ),
        "pinned_comment": default_pinned,
        "reason": (
            "Complete-idea 3-minute Short segment selected automatically."
            if is_full_3m
            else "Opening hook segment selected automatically."
        ),
    }
    if not srt_items:
        return fallback

    try:
        client = AITextClient(settings)
        preview_limit = 220 if is_full_3m else 120
        transcript_preview = "\n".join(
            f"[{int(st // 60):02d}:{int(st % 60):02d} - {int(en // 60):02d}:{int(en % 60):02d}] {txt}"
            for st, en, txt in srt_items[:preview_limit]
        )
        lang_instruction = (
            "Write headline, short_title, short_description, and pinned_comment in 100% natural Vietnamese."
            if is_vi
            else (
                "Write headline, short_title, short_description, and pinned_comment in 100% natural Spanish (Español neutro/castellano, tildes perfectas). ZERO English words."
                if is_es
                else "Write in English."
            )
        )
        if is_full_3m:
            clip_spec = (
                f"Pick ONE COMPLETE, self-contained {max(60, eff_target - 35)} to {min(175, eff_target + 20)} second continuous segment "
                f"(under 3 minutes / 176s strictly) from this EXACT full video so viewers get a FULL satisfying insight from Hook -> Mechanism/Example -> Surprising Conclusion "
                f"(like @VeKhoaHoc's 1m30s-2m53s viral Shorts). Do NOT cut off mid-explanation."
            )
            end_rule = f'end second, between {int(min_dur)} and {int(max_dur)} seconds after start_sec, <= {video_duration:.1f}'
        else:
            clip_spec = (
                f"Pick the SINGLE strongest {max(25, eff_target - 8)} to {min(58, eff_target + 8)} second continuous clip "
                f"from this EXACT full video to promote it as a punchy YouTube Short (100% same niche & core topic)."
            )
            end_rule = f'end second, between 28 and 58 seconds after start_sec, <= {video_duration:.1f}'

        prompt = f"""You are a YouTube Shorts retention strategist.
{clip_spec}

MANDATORY 3-SECOND HOOK & LOOP RULES:
1. Seconds 0–3 of the chosen clip MUST drop a shocking number, paradox, or bold reversal immediately (NO greetings, NO intro logo, NO slow setup).
2. Always start and end on COMPLETE sentences so it cuts cleanly and satisfies the viewer.
3. Keep the top banner headline ultra-punchy (3–6 words, ALL-CAPS ready) so viewers read it instantly on mobile.
4. For named-concept hooks (especially Vietnamese), favor intriguing names/questions (e.g. "Nghịch lý…", "Tại sao…", "Cái nào khó hơn?").
{lang_instruction}

FULL VIDEO TITLE: {title}
VIDEO DURATION: {video_duration:.1f}s

TIMESTAMPED TRANSCRIPT:
{transcript_preview}

Return ONLY valid JSON with:
- "start_sec": number (start second)
- "end_sec": number ({end_rule})
- "headline": punchy 4-7 word top banner text for the 9:16 Short (no hashtags)
- "short_title": viral YouTube Shorts title (< 65 chars, include #shorts)
- "short_description": 2-line curiosity teaser pointing viewers to the full video + 6 relevant hashtags matching the video topic (0 emojis)
- "pinned_comment": Ultra-short, casual FIRST COMMENT to pin under the Short. STRICT: ONE short sentence only (<= 14 words, e.g. "Full video's linked right below." or "Bản đầy đủ mình gắn ở dưới nha."), 0 emojis / 0 icons (plain text only), NO AI clichés.
- "reason": 1 sentence explaining why this clip hooks viewers"""

        res = client.generate_json(prompt, temperature=0.5, high_quality=False)
        st = max(0.0, float(res.get("start_sec", 0.0)))
        en = min(video_duration, float(res.get("end_sec", st + eff_target)))
        if en - st < min_dur or en - st > max_dur:
            st, en = 0.0, default_end
        return {
            "start_sec": round(st, 1),
            "end_sec": round(en, 1),
            "headline": _word_safe_headline(str(res.get("headline") or fallback["headline"]).strip(), 48),
            "short_title": str(res.get("short_title") or fallback["short_title"]).strip(),
            "short_description": str(res.get("short_description") or fallback["short_description"]).strip(),
            "pinned_comment": str(res.get("pinned_comment") or fallback["pinned_comment"]).strip(),
            "reason": str(res.get("reason") or fallback["reason"]).strip(),
        }
    except Exception:
        return fallback


def generate_promo_short(
    project_dir: Path,
    title: str,
    settings: dict[str, Any],
    *,
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
    headline_override: str | None = None,
    start_override: float | None = None,
    end_override: float | None = None,
    short_mode: str | None = None,
) -> dict[str, Any]:
    """Render a 1080x1920 vertical promo YouTube Short from out/output.mp4 + out/output.srt."""
    out_dir = project_dir / "out"
    main_video = out_dir / "output.mp4"
    srt_path = out_dir / "output.srt"
    if not main_video.exists():
        raise FileNotFoundError(f"Main video not found: {main_video}")

    if on_progress:
        on_progress(12, "Analyzing video & selecting best hook clip...")

    # Probe duration
    dur_res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(main_video),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    video_duration = float(dur_res.stdout.strip())
    srt_items = _parse_srt(srt_path)

    eff_short_mode = str(short_mode or settings.get("short_mode") or "short_30s").strip().lower()
    if eff_short_mode not in ("short_30s", "full_3m"):
        eff_short_mode = "short_30s"
    if log:
        if eff_short_mode == "full_3m":
            log("[Stage 8] Mode=full_3m — Selecting complete self-contained 1m30s–2m55s Short (Daily Why / Vẽ Khoa Học style)...")
        else:
            log("[Stage 8] Mode=short_30s — Selecting highest-retention 30–55s hook/twist clip for YouTube Shorts...")

    clip_info = _select_best_short_clip(
        title,
        srt_items,
        video_duration,
        target_sec=int(settings.get("short_duration_sec", 45)),
        short_mode=eff_short_mode,
        settings=settings,
    )
    clip_info["short_mode"] = eff_short_mode

    if start_override is not None:
        clip_info["start_sec"] = round(max(0.0, float(start_override)), 1)
    if end_override is not None:
        clip_info["end_sec"] = round(min(video_duration, float(end_override)), 1)
    else:
        clip_info["end_sec"] = _snap_end_to_sentence(
            srt_items,
            clip_info["start_sec"],
            clip_info["end_sec"],
            video_duration,
            max_clip_sec=176.0 if eff_short_mode == "full_3m" else 59.0,
        )
    if headline_override:
        clip_info["headline"] = headline_override.strip()[:55]

    st = clip_info["start_sec"]
    en = clip_info["end_sec"]
    dur = max(10.0, en - st)
    short_video = out_dir / "short_promo.mp4"
    short_meta_path = out_dir / "short_metadata.json"
    proj_lang = ""
    proj_voice = ""
    state_file = project_dir / "pipeline_state.json"
    if state_file.exists():
        try:
            _st = json.loads(state_file.read_text(encoding="utf-8"))
            proj_lang = str(_st.get("language") or "").lower()
            proj_voice = str(_st.get("voice_name") or "")
        except Exception:
            pass
    sample_srt_text = " ".join(t for _, _, t in srt_items[:8])
    is_es = proj_lang.startswith("es") or (not proj_lang.startswith("vi") and (_is_spanish_text(title) or _is_spanish_text(sample_srt_text)))
    is_vi = (not is_es) and (proj_lang.startswith("vi") or _is_vietnamese_text(title) or _is_vietnamese_text(sample_srt_text))

    if on_progress:
        on_progress(35, f"Rendering 9:16 Short ({st:.0f}s–{en:.0f}s)...")
    if log:
        log(f"[Stage 8] Rendering 9:16 Promo Short ({st:.1f}s -> {en:.1f}s, {dur:.1f}s): '{clip_info['headline']}'")

    with tempfile.TemporaryDirectory(prefix="hu_short_") as tmp:
        tmp_path = Path(tmp)
        ass_path = tmp_path / "short_captions.ass"
        cta_mp3 = tmp_path / "cta_voice.mp3"

        # Synthesize spoken CTA tail using matching language voice so Short ends with a crisp voice CTA!
        title_l = title.lower()
        if is_es:
            cta_spoken = "¿Quieres conocer la historia completa? Mira el video enlazado abajo."
        elif is_vi:
            cta_spoken = (
                "Muốn xem trọn bộ các chiêu còn lại? Xem bản đầy đủ trên kênh mình nhé!"
                if ("chiêu" in title_l or "thao túng" in title_l)
                else "Muốn biết toàn bộ câu chuyện phía sau? Xem bản đầy đủ trên kênh nhé!"
            )
        else:
            cta_spoken = (
                "Want to see the rest of the tactics? Watch the full video on my channel!"
                if ("tactic" in title_l or "manipulation" in title_l)
                else "Want to know the full story behind this? Watch the full video on our channel!"
            )
        is_female_proj = any(
            k in proj_voice.lower()
            for k in ("aoede", "kore", "leda", "zephyr", "hoaimy", "bich-ngoc", "ta-thanh-an", "ai-cuc", "tuong-vy", "yen-nhi", "female", "aria", "jenny", "ava", "emma", "elvira")
        )
        default_vi_cta = "vi-VN-HoaiMyNeural" if is_female_proj else "vi-VN-NamMinhNeural"
        if is_es:
            voice_name = proj_voice if proj_voice.startswith("es-") else "es-ES-AlvaroNeural"
        elif is_vi:
            voice_name = str(settings.get("vi_voice_name") or default_vi_cta)
        else:
            voice_name = str(settings.get("voice_name") or "en-US-AndrewMultilingualNeural")
        cta_voice_dur = _synthesize_cta_voice(cta_spoken, voice_name, cta_mp3)
        cta_tail_dur = round(cta_voice_dur + 0.55, 2) if cta_voice_dur > 0.5 else 0.0

        _build_short_ass(
            srt_items,
            st,
            en,
            clip_info["headline"],
            ass_path,
            is_vi=is_vi,
            cta_tail_dur=cta_tail_dur,
        )
        # Escape Windows path for ffmpeg ass filter (forward slashes + escaped colon)
        ass_escaped = ass_path.as_posix().replace(":", "\\:")

        # Clean native vertical doodle comic-panel composition (ZERO cropped text, ZERO muddy blur bars!):
        # Full-width 1080x608 art centered on matching warm cream sketchbook canvas (#F5F1E6) with crisp 4px dark frame
        # + gentle 4% breathing zoom (never clips edge text!) + optional appended spoken CTA tail
        tpad_expr = f",tpad=stop_mode=clone:stop_duration={cta_tail_dur:.2f}" if cta_tail_dur > 0 else ""
        total_short_dur = max(1.0, dur + cta_tail_dur)
        enc_args = _get_best_short_encoder()

        if cta_tail_dur > 0 and cta_mp3.exists():
            vf = (
                f"[0:v]scale=3192:1800:flags=bicubic,"
                f"zoompan=z='1+0.03*(0.5-0.5*cos(PI*in/180))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1064x600:fps=30,"
                f"pad=1072:608:4:4:color=#1E1E1E,"
                f"pad=1080:1920:4:580:color=#F5F1E6{tpad_expr},"
                f"ass='{ass_escaped}'[vbase];"
                f"color=c=#F5A623:s=1080x8:r=30:d={total_short_dur:.2f},format=yuva420p[pbar];"
                f"[vbase][pbar]overlay=x='-w+w*min(1\\,t/{total_short_dur:.2f})':y=0:shortest=1[vout];"
                f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo[a0];"
                f"anullsrc=r=48000:cl=stereo:d=0.30[asil];"
                f"[1:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=1.15[a1];"
                f"[a0][asil][a1]concat=n=3:v=0:a=1[aout]"
            )
            cmd = [
                "ffmpeg",
                "-y",
                "-ss",
                f"{st:.2f}",
                "-t",
                f"{dur:.2f}",
                "-i",
                str(main_video),
                "-i",
                str(cta_mp3),
                "-filter_complex",
                vf,
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                *enc_args,
                "-pix_fmt",
                "yuv420p",
                "-colorspace",
                "bt709",
                "-color_primaries",
                "bt709",
                "-color_trc",
                "bt709",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-shortest",
                "-movflags",
                "+faststart",
                str(short_video),
            ]
        else:
            vf = (
                f"[0:v]scale=3192:1800:flags=bicubic,"
                f"zoompan=z='1+0.03*(0.5-0.5*cos(PI*in/180))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1064x600:fps=30,"
                f"pad=1072:608:4:4:color=#1E1E1E,"
                f"pad=1080:1920:4:580:color=#F5F1E6,"
                f"ass='{ass_escaped}'[vbase];"
                f"color=c=#F5A623:s=1080x8:r=30:d={total_short_dur:.2f},format=yuva420p[pbar];"
                f"[vbase][pbar]overlay=x='-w+w*min(1\\,t/{total_short_dur:.2f})':y=0:shortest=1[vout]"
            )
            cmd = [
                "ffmpeg",
                "-y",
                "-ss",
                f"{st:.2f}",
                "-t",
                f"{dur:.2f}",
                "-i",
                str(main_video),
                "-filter_complex",
                vf,
                "-map",
                "[vout]",
                "-map",
                "0:a:0",
                *enc_args,
                "-pix_fmt",
                "yuv420p",
                "-colorspace",
                "bt709",
                "-color_primaries",
                "bt709",
                "-color_trc",
                "bt709",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                str(short_video),
            ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0 and "h264_qsv" in enc_args:
            if log:
                log("[Stage 8] h264_qsv failed mid-render — auto-falling back to libx264...")
            fallback_enc = ["-c:v", "libx264", "-preset", "fast", "-crf", "20"]
            idx_v = cmd.index("-c:v")
            cmd_fb = cmd[:idx_v] + fallback_enc + cmd[idx_v + len(enc_args):]
            proc = subprocess.run(cmd_fb, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg Short render failed:\n{proc.stderr[-600:]}")

    short_meta_path.write_text(json.dumps(clip_info, indent=2, ensure_ascii=False), encoding="utf-8")
    if log:
        log(f"[Stage 8] Promo Short ready -> {short_video.name} (1080x1920, {dur:.1f}s)")

    return {
        "short_video_path": str(short_video),
        "short_metadata_path": str(short_meta_path),
        **clip_info,
    }


def _word_safe_headline(text: str, max_len: int = 44) -> str:
    clean = " ".join(text.split())
    if len(clean) <= max_len:
        return clean
    cut = clean[:max_len].rsplit(" ", 1)[0].rstrip(".,;:-·—")
    return cut if cut else clean[:max_len]


def _generate_tiktok_metadata(
    title: str,
    script_excerpt: str,
    *,
    is_vi: bool,
    is_3d: bool = False,
    settings: dict[str, Any],
) -> dict[str, str]:
    """Generate punchy TikTok title, caption + hashtags, and pinned comment."""
    fallback = {
        "tiktok_title": _word_safe_headline(title, 60),
        "tiktok_caption": (
            (
                f"{title} — Xem hết để không bỏ lỡ cú twist cuối nhé! #phim3d #ngontinh #tongtai #drama #xuhuong #tiktokvn"
                if is_3d
                else f"{title} — Xem hết để không bỏ lỡ cú twist cuối nhé! #xuhuong #kienthuc #giaitri #tiktokvn #learnontiktok"
            )
            if is_vi
            else f"{title} — Watch till the end for the twist! #fyp #history #facts #learnontiktok #survival"
        ),
        "tiktok_pinned_comment": (
            "Bạn đoán xem vì sao tổng tài lại chọn đúng cô thực tập sinh này?"
            if (is_vi and is_3d)
            else (
                "Bạn thấy chi tiết nào bất ngờ nhất trong video này? Kể bên dưới nhé."
                if is_vi
                else "Which part of this actually surprised you the most?"
            )
        ),
    }
    try:
        from backend.services.llm_router import LLMRouter
        from backend.pipeline.step_audit_meta import _strip_excess_emojis

        router = LLMRouter(settings)
        role = "writer" if (is_vi and is_3d and router._provider_chain("writer")) else "seo_optimizer"
        if not router._provider_chain(role):
            return fallback
        lang_rule = "100% natural Vietnamese with accurate accents/spelling" if is_vi else "100% natural English"
        genre_rule = (
            "GENRE: 3D MetaHuman Short Drama Series (use drama/romance hashtags like #phim3d #ngontinh #tongtai #drama #xuhuong — NEVER #learnontiktok or #cafe)."
            if is_3d
            else "GENRE: Educational Storytelling."
        )
        prompt = f"""Generate viral TikTok publishing metadata in {lang_rule} for this vertical 9:16 video.
{genre_rule}
TITLE: {title}
SCRIPT EXCERPT:
{script_excerpt[:1500]}

Return ONLY valid JSON:
{{
  "tiktok_title": "punchy scroll-stopping TikTok headline (<= 44 chars, no mid-word cut)",
  "tiktok_caption": "1-2 short engaging lines + 6-8 relevant TikTok hashtags (0 emojis)",
  "tiktok_pinned_comment": "1 short natural open-ended question to pin as first comment (0 emojis, plain text only, no AI cliches)"
}}"""
        data, _ = router.generate_json(role, prompt, temperature=0.45, use_cache=False)
        if isinstance(data, dict):
            return {
                "tiktok_title": _word_safe_headline(str(data.get("tiktok_title") or fallback["tiktok_title"]), 64),
                "tiktok_caption": _strip_excess_emojis(str(data.get("tiktok_caption") or fallback["tiktok_caption"]).strip(), max_emojis=0),
                "tiktok_pinned_comment": _strip_excess_emojis(str(data.get("tiktok_pinned_comment") or fallback["tiktok_pinned_comment"]).strip(), max_emojis=0),
            }
    except Exception:
        pass
    return fallback


def _probe_duration(video_path: Path) -> float:
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(res.stdout.strip())


def generate_tiktok_full_video(
    project_dir: Path,
    title: str,
    settings: dict[str, Any],
    *,
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Render the FULL episode (1080x1920 9:16 vertical) to out/tiktok_full.mp4 with burned ASS captions."""
    out_dir = project_dir / "out"
    src_dir = project_dir / "src"
    main_video = out_dir / "output.mp4"
    srt_path = out_dir / "output.srt"
    tiktok_video = out_dir / "tiktok_full.mp4"

    if not main_video.exists():
        raise FileNotFoundError("out/output.mp4 not found. Run Stage 7 (Build) first.")

    if on_progress:
        on_progress(10, "Preparing 9:16 TikTok Full Video...")
    dur = _probe_duration(main_video)
    srt_items = _parse_srt(srt_path) if srt_path.exists() else []
    sample_text = title + " " + " ".join(txt for _, _, txt in srt_items[:10])
    is_vi = any(ch in sample_text for ch in "ăâđêôơưĂÂĐÊÔƠƯ")

    is_3d = (src_dir / "series_scenes.json").exists()
    script_files = list(src_dir.glob("script*.txt"))
    script_excerpt = script_files[0].read_text(encoding="utf-8", errors="replace")[:1800] if script_files else ""
    tt_meta = _generate_tiktok_metadata(title, script_excerpt, is_vi=is_vi, is_3d=is_3d, settings=settings)
    (out_dir / "tiktok_metadata.json").write_text(
        json.dumps(tt_meta, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    headline = _word_safe_headline(tt_meta.get("tiktok_title") or title, 46)
    if on_progress:
        on_progress(35, f"Rendering TikTok Full 9:16 ({dur:.0f}s)...")
    if log:
        log(f"[TikTok Full] Rendering 1080x1920 full-length vertical video ({dur:.1f}s) -> {tiktok_video.name}...")

    with tempfile.TemporaryDirectory() as td:
        ass_path = Path(td) / "tiktok.ass"
        _build_short_ass(srt_items, 0.0, dur, headline, ass_path, is_vi=is_vi, cta_tail_dur=0.0)
        ass_escaped = ass_path.as_posix().replace(":", "\\:")
        enc_args = _get_best_short_encoder()
        vf = (
            f"[0:v]scale=3192:1800:flags=bicubic,"
            f"zoompan=z='1+0.025*(0.5-0.5*cos(PI*in/240))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1064x600:fps=30,"
            f"pad=1072:608:4:4:color=#1E1E1E,"
            f"pad=1080:1920:4:580:color=#F5F1E6,"
            f"ass='{ass_escaped}'[vout]"
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(main_video),
            "-filter_complex",
            vf,
            "-map",
            "[vout]",
            "-map",
            "0:a",
            *enc_args,
            "-pix_fmt",
            "yuv420p",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(tiktok_video),
        ]
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, capture_output=True)

    if on_progress:
        on_progress(100, f"TikTok Full 9:16 ready ({dur:.0f}s)")
    if log:
        log(f"[TikTok Full] Saved {tiktok_video.name} ({dur:.1f}s)")

    return {
        "tiktok_path": str(tiktok_video),
        "duration_sec": round(dur, 1),
        "headline": headline,
        "tiktok_metadata": tt_meta,
    }
