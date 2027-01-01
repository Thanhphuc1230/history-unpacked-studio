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


def _build_native_fullscreen_ass(
    srt_items: list[tuple[float, float, str]],
    clip_start: float,
    clip_end: float,
    out_ass: Path,
    *,
    is_vi: bool = False,
) -> None:
    """Build crisp bottom safe-zone ASS captions for full-screen 1080x1920 native 9:16 Shorts."""
    font = "Arial" if is_vi else "Arial Black"
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},56,&H00FFFFFF,&H0000FFFF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,1,7,2,2,85,85,430,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    clip_dur = max(1.0, clip_end - clip_start)
    events: list[str] = []
    for st, en, txt in srt_items:
        if en <= clip_start or st >= clip_end:
            continue
        rel_st = max(0.0, st - clip_start)
        rel_en = min(clip_dur, en - clip_start)
        if rel_en - rel_st < 0.08:
            continue
        for c_st, c_en, chunk in _split_short_caption_chunks(rel_st, rel_en, txt, max_words=7, max_chars=34):
            events.append(
                f"Dialogue: 0,{_sec_to_ass_ts(c_st)},{_sec_to_ass_ts(c_en)},Cap,,0,0,0,,{_escape_ass(chunk)}"
            )
    out_ass.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def _snap_range_to_srt_sentences(
    srt_items: list[tuple[float, float, str]],
    start_sec: float,
    end_sec: float,
    *,
    max_dur: float = 174.0,
) -> tuple[float, float]:
    """Snap start_sec and end_sec to exact complete-sentence SRT boundaries so Shorts never cut mid-phrase."""
    if not srt_items:
        return round(start_sec, 2), round(end_sec, 2)

    # Snap start_sec to the start of the nearest SRT cue (never mid-cue)
    snapped_start = start_sec
    if start_sec <= 1.0:
        snapped_start = 0.0
    else:
        best_st = min(srt_items, key=lambda x: abs(x[0] - start_sec))
        snapped_start = best_st[0]

    # Snap end_sec to the end of a cue ending in sentence punctuation (. ! ? …) near end_sec
    candidates = [x for x in srt_items if x[1] > snapped_start + 15.0 and x[1] - snapped_start <= max_dur]
    if not candidates:
        return round(snapped_start, 2), round(end_sec, 2)

    # Prefer cues ending cleanly in . ! ? within [-12s, +12s] of target end_sec
    near_clean = [
        x for x in candidates
        if abs(x[1] - end_sec) <= 12.0 and x[2].strip().endswith((".", "!", "?", "…"))
    ]
    if near_clean:
        best_en = min(near_clean, key=lambda x: abs(x[1] - end_sec))
    else:
        best_en = min(candidates, key=lambda x: abs(x[1] - end_sec))
    # Never pad past the start of the next cue
    try:
        idx_en = srt_items.index(best_en)
        next_start = srt_items[idx_en + 1][0] if idx_en + 1 < len(srt_items) else best_en[1] + 0.15
    except ValueError:
        next_start = best_en[1] + 0.15
    snapped_end = min(best_en[1], max(best_en[0] + 0.5, next_start - 0.04))
    return round(snapped_start, 2), round(snapped_end, 2)


def _refine_end_to_audio_silence(media_path: Path, target_end: float, search_back: float = 0.65, search_fwd: float = 0.35) -> float:
    """Snap target_end to the midpoint of the nearest real silence gap in the audio waveform (prevents bleeding next sentence)."""
    win_start = max(0.0, target_end - search_back)
    win_dur = search_back + search_fwd
    try:
        proc = subprocess.run(
            [
                "ffmpeg", "-ss", f"{win_start:.3f}", "-t", f"{win_dur:.3f}",
                "-i", str(media_path), "-vn",
                "-af", "silencedetect=n=-35dB:d=0.08",
                "-f", "null", "-",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
        )
        txt = (proc.stderr or "") + "\n" + (proc.stdout or "")
        starts = [float(m.group(1)) for m in re.finditer(r"silence_start:\s*([0-9.]+)", txt)]
        ends = [float(m.group(1)) for m in re.finditer(r"silence_end:\s*([0-9.]+)", txt)]
        gaps: list[tuple[float, float, float]] = []
        for s_rel, e_rel in zip(starts, ends):
            s_abs = win_start + s_rel
            e_abs = win_start + e_rel
            dur = e_abs - s_abs
            if dur >= 0.08:
                mid = (s_abs + e_abs) / 2.0
                gaps.append((mid, dur, abs(mid - target_end)))
        if gaps:
            # Prefer a clear sentence-break pause (>= 0.14s) before or very close to target_end
            before_or_near = [g for g in gaps if g[0] <= target_end + 0.12]
            pool = before_or_near or gaps
            strong = [g for g in pool if g[1] >= 0.14]
            chosen = min(strong or pool, key=lambda g: g[2])
            return round(chosen[0], 2)
    except Exception:
        pass
    return round(target_end, 2)


def recommend_short_count(duration_sec: float) -> tuple[int, str]:
    """Recommend optimal number of Native 9:16 Shorts based on main video duration."""
    if duration_sec >= 480.0:
        return 3, "Video dài >= 8 phút — nên tách 3 Short độc lập (mỗi Short 1 cơ chế/case) đăng giãn cách +24h, +72h, +5 ngày."
    if duration_sec >= 240.0:
        return 2, "Video 4–8 phút — nên tách 2 Short độc lập (Hook chính + Case bất ngờ nhất) đăng giãn cách +24h và +72h."
    return 1, "Video < 4 phút — tập trung 1 Short 9:16 trọn vẹn nhất trỏ về video chính."


def _detect_short_channel_dna(
    project_dir: Path,
    title: str,
    sample_text: str,
) -> dict[str, Any]:
    """Detect canonical channel Visual DNA & language for Native 9:16 Shorts (Daily Why VI / Chronicles EN / History Unpacked EN)."""
    prof = ""
    cat = ""
    lang = ""
    state_file = project_dir / "pipeline_state.json"
    if state_file.exists():
        try:
            st = json.loads(state_file.read_text(encoding="utf-8"))
            prof = str(st.get("channel_profile") or "").strip().lower()
            cat = str(st.get("category") or "").strip().lower()
            lang = str(st.get("language") or "").strip().lower()
        except Exception:
            pass

    title_cat = f"{title} {cat}".lower()
    is_capital = (
        prof in ("capital_chronicles", "en_capital_chronicles")
        or "capital chronicles" in cat
        or "chronicles of empires" in title_cat
    )
    is_vi = (not is_capital) and (
        lang.startswith("vi")
        or prof == "vi_short_edutainment"
        or "daily why" in cat
        or _is_vietnamese_text(sample_text)
    )

    if is_capital:
        return {
            "channel_key": "capital_chronicles",
            "is_vi": False,
            "lang_rule": "Write ALL titles, headlines, descriptions, and pinned_comments in 100% natural American English (EN-US). ZERO Vietnamese words.",
            "angle_rule": "Every Short MUST zoom in on ONE fatal corporate decision, billion-dollar collapse, or iconic strategic turning point with concrete real numbers viewers can immediately retell.",
            "visual_dna_block": (
                "VISUAL DNA (CHRONICLES OF EMPIRES — EDITORIAL BUSINESS 2D, STRICT):\n"
                "- Editorial business/financial 2D graphic illustration, flat solid colors, bold crisp black ink outlines, VERTICAL 9:16 FULL-SCREEN composition (1080x1920, fill the ENTIRE vertical frame top-to-bottom — NO horizontal letterbox, NO empty bars).\n"
                "- ZERO recurring host, NO mascot, NO red-haired stickman, NO glasses narrator. Use iconic storefronts, cracked/split logos, physical products, boardroom tables, stock crash tickers, clear financial charts & numbers, cash stacks, timelines, newspaper headlines, and anonymous minimalist editorial figures in flat navy suits with blank white circular heads only when people are needed.\n"
                "- Brand palette: deep royal blue (#0033A0), bright gold-yellow (#FFD200), crisp cream (#F5F1E6), alert red (#E0302B), cash green (#2E8B57), charcoal (#3A3D45).\n"
                "- Keep bottom 22% clean for burned-in Shorts captions; place bold short ENGLISH ALL-CAPS callouts / shocking numbers (1–4 words max, e.g. \"$9 BILLION\", \"48 HOURS\", \"FATAL MISTAKE\", \"BANKRUPT\") in upper third ONLY when clarifying a key number or decision. ZERO Vietnamese text.\n"
                "- End every line with: vertical 9:16 full-screen portrait, flat solid colors, bold black ink outlines, editorial business case-study explainer style, no recurring host character, no red-haired stickman, no gradients, no drop shadows, no 3D render, no Vietnamese text."
            ),
            "fallback_suffix": (
                "editorial business 2D graphic illustration, bold crisp black ink outlines, deep royal blue and gold-yellow accents, "
                "anonymous minimalist business graphic metaphor, clean lower safe zone for captions, vertical 9:16 full-screen portrait, "
                "no recurring host character, no red-haired stickman, no gradients, no drop shadows, no 3D render, no Vietnamese text."
            ),
            "default_hashtags": "#shorts #business #casestudy #finance #history #corporate",
            "default_pinned": "Full breakdown is linked in the related video below.",
            "thumb_templates": (
                "[THUMB01] Vertical 9:16 YouTube Shorts thumbnail, ultra-high CTR, crisp editorial 2D business graphic illustration with bold black ink outlines on a deep royal blue (#0033A0) background. TOP 42% OF FRAME (generous top margin, massive bold stacked English typography): huge bright gold-yellow (#FFD200) & fiery crimson-red (#E0302B) condensed ALL-CAPS letters displaying \"{headline}\". BOTTOM 58% OF FRAME: dramatic corporate collapse / shocking financial metaphor illustrating {angle}, bold stock-crash arrows, cracked corporate icons, high-contrast flat colors. Leave bottom-right corner clean and empty. NO recurring host, NO red-haired stickman, ZERO Vietnamese text, zero watermarks, zero logos.",
                "[THUMB02] Vertical 9:16 YouTube Shorts thumbnail, ultra-high CTR, bold 2D editorial infographic comic art on a high-contrast split cream (#F5F1E6) and dark navy (#101B38) background. TOP 42% OF FRAME (generous top margin, huge bold English typography): massive stacked pitch-black & crimson-red ALL-CAPS block letters displaying \"{headline}\". BOTTOM 58% OF FRAME: stark split-contrast before/after or rise-vs-collapse visual metaphor illustrating {angle}, instantly readable in 0.5 seconds without reading the title. Leave bottom-right corner clean and empty. NO recurring host, NO red-haired stickman, ZERO Vietnamese text, zero watermarks, zero logos.",
            ),
        }

    if is_vi:
        return {
            "channel_key": "daily_why_vi",
            "is_vi": True,
            "lang_rule": "Write ALL titles, headlines, descriptions, and pinned_comments in 100% natural Vietnamese.",
            "angle_rule": "Every Short MUST focus on ONE concrete, memorable mechanism, myth-buster, or mind-blowing case viewers can retell after watching (NO hollow filler, NO mid-sentence cuts).",
            "visual_dna_block": (
                "VISUAL DNA (DAILY WHY — 2D DOODLE, STRICT):\n"
                "- Hand-drawn 2D doodle cartoon animation, flat solid colors, bold black hand-drawn outlines, slightly wobbly imperfect marker lines, VERTICAL 9:16 FULL-SCREEN composition (1080x1920, fill the ENTIRE vertical frame top-to-bottom — NO horizontal letterbox, NO empty bars).\n"
                "- Keep bottom 22% clean for Shorts captions; place bold short Vietnamese ALL-CAPS label (1-4 words, accurate diacritics) in upper third ONLY when it clarifies a key mechanism.\n"
                "- Use vivid physical metaphors & close-up diagrams so viewers immediately grasp the mechanism (Gold Standard #053).\n"
                "- When the host appears, use: minimalist whiteboard stick-figure doodle with circular chalk-white (#FFFFFF) head, spiky bright red hair, oversized round black-rimmed glasses, plain white t-shirt, thin black ink stick limbs. Keep 40% of frames host-free (diagrams/objects/cutaways).\n"
                "- End every line with: vertical 9:16 full-screen portrait, flat solid colors, no gradients, no drop shadows, no 3D render, no English text."
            ),
            "fallback_suffix": (
                "minimalist whiteboard stick-figure doodle with circular chalk-white head, spiky bright red hair, round black-rimmed glasses, "
                "plain white t-shirt, clean lower safe zone for captions, vertical 9:16 full-screen portrait, no gradients, no drop shadows, no 3D render, no English text."
            ),
            "default_hashtags": "#shorts #DailyWhy #khoahoc #kienthuc",
            "default_pinned": "Bản đầy đủ mình gắn ở video liên quan bên dưới nha.",
            "thumb_templates": (
                "[THUMB01] Vertical 9:16 YouTube Shorts thumbnail, ultra-high CTR, crisp hand-drawn 2D comic doodle illustration with bold black ink outlines on a bright clean white background. TOP 42% OF FRAME (generous top margin, massive bold stacked Vietnamese typography, crisp black outline): huge pitch-black & fiery crimson-red condensed letters displaying \"{headline}\". BOTTOM 58% OF FRAME: dramatic, instantly readable visual payoff illustrating {angle}, expressive cartoon stickman with round glasses and spiky red hair reacting in shock, bold comic speed lines, vibrant flat colors. Leave bottom-right corner clean and uncluttered. Accurate Vietnamese diacritics, zero watermarks, zero logos, no extra English text.",
                "[THUMB02] Vertical 9:16 YouTube Shorts thumbnail, ultra-high CTR, clean 2D editorial comic art with thick black outlines on a bright warm yellow-cream background. TOP 42% OF FRAME (generous top margin, huge bold Vietnamese typography): massive stacked black & red block letters displaying \"{headline}\". BOTTOM 58% OF FRAME: bold split-contrast before/after or vs-showdown diagram illustrating {angle}, crisp visual metaphor that viewers understand in 0.5 seconds without reading the title, high contrast flat colors. Leave bottom-right corner clean and empty. Accurate Vietnamese diacritics, zero watermarks, zero logos, no extra English text.",
            ),
        }

    # Default EN educational/historical channel: History Unpacked
    return {
        "channel_key": "history_unpacked",
        "is_vi": False,
        "lang_rule": "Write ALL titles, headlines, descriptions, and pinned_comments in 100% natural American English (EN-US). ZERO Vietnamese words.",
        "angle_rule": "Every Short MUST focus on ONE evolutionary paradox, extreme survival mechanism, or shocking historical fact viewers can retell immediately after watching.",
        "visual_dna_block": (
            "VISUAL DNA (HISTORY UNPACKED — MINIMALIST 2D HISTORY & SCIENCE DOODLE, STRICT):\n"
            "- Minimalist 2D hand-drawn historical/science doodle & cutaway diagram animation, flat solid colors, bold black hand-drawn outlines, VERTICAL 9:16 FULL-SCREEN composition (1080x1920, fill the ENTIRE vertical frame top-to-bottom — NO horizontal letterbox, NO empty bars).\n"
            "- DO NOT use the Vietnamese Daily Why red-haired glasses mascot. Prioritize authentic historical/prehistoric humans (simple chalk-white circular heads with period clothing/tunics/armor), ancient creatures, tools, maps, anatomical or architectural cutaway diagrams, and extreme survival environments.\n"
            "- Keep bottom 22% clean for burned-in Shorts captions; place bold short ENGLISH ALL-CAPS label (1–4 words max) in upper third ONLY when clarifying a key date, number, or survival mechanism. ZERO Vietnamese text.\n"
            "- Palette: warm cream (#F5F1E6), prehistoric orange (#F58220), sky blue (#7FB5D5), earth tan (#D2B488), deep night navy (#283A6E), alert crimson (#E0302B).\n"
            "- End every line with: vertical 9:16 full-screen portrait, flat solid colors, bold black ink outlines, minimalist 2D historical explainer doodle & cutaway style, no red-haired glasses mascot, no gradients, no drop shadows, no 3D render, no Vietnamese text."
        ),
        "fallback_suffix": (
            "minimalist 2D hand-drawn historical explainer doodle & cutaway diagram, bold black outlines, flat warm editorial colors, "
            "clean lower safe zone for captions, vertical 9:16 full-screen portrait, no red-haired glasses mascot, no gradients, no drop shadows, no 3D render, no Vietnamese text."
        ),
        "default_hashtags": "#shorts #history #survival #science #ancienthistory #explained",
        "default_pinned": "Full episode is linked in the related video below.",
        "thumb_templates": (
            "[THUMB01] Vertical 9:16 YouTube Shorts thumbnail, ultra-high CTR, crisp hand-drawn 2D historical doodle illustration with bold black ink outlines on a bright warm cream (#F5F1E6) background. TOP 42% OF FRAME (generous top margin, massive bold stacked English typography): huge pitch-black & fiery crimson-red condensed ALL-CAPS letters displaying \"{headline}\". BOTTOM 58% OF FRAME: dramatic historical/survival cutaway or extreme danger scene illustrating {angle}, bold comic speed lines, vibrant flat colors. Leave bottom-right corner clean and empty. NO red-haired glasses mascot, ZERO Vietnamese text, zero watermarks, zero logos.",
            "[THUMB02] Vertical 9:16 YouTube Shorts thumbnail, ultra-high CTR, bold 2D educational science & history art on a high-contrast deep navy (#283A6E) and fiery orange (#F58220) background. TOP 42% OF FRAME (generous top margin, massive bold English typography): massive stacked bright-yellow & white ALL-CAPS block letters displaying \"{headline}\". BOTTOM 58% OF FRAME: stark split-contrast survival/before-after visual metaphor illustrating {angle}, instantly readable in 0.5 seconds. Leave bottom-right corner clean and empty. NO red-haired glasses mascot, ZERO Vietnamese text, zero watermarks, zero logos.",
        ),
    }


def export_native_short_prompts(
    project_dir: Path,
    slug: str,
    title: str,
    settings: dict[str, Any],
    *,
    short_count: int = 0,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Plan 1-3 self-contained 'Aha!' Shorts (Gold Standard #053) and export dedicated 9:16 vertical prompt packs."""
    from backend.services.llm_router import LLMRouter

    src_dir = project_dir / "src"
    out_dir = project_dir / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    srt_path = out_dir / "output.srt"
    main_video = out_dir / "output.mp4"

    srt_items = _parse_srt(srt_path) if srt_path.exists() else []
    if not srt_items:
        raise FileNotFoundError("out/output.srt not found. Run Stage 4 (Align) first.")

    total_dur = _probe_duration(main_video) if main_video.exists() else max(en for _, en, _ in srt_items)
    rec_count, rec_reason = recommend_short_count(total_dur)
    short_count = rec_count if int(short_count or 0) <= 0 else max(1, min(3, int(short_count)))
    sample_text = title + " " + " ".join(txt for _, _, txt in srt_items[:10])
    dna = _detect_short_channel_dna(project_dir, title, sample_text)
    is_vi = bool(dna["is_vi"])
    channel_key = str(dna["channel_key"])

    transcript_lines = "\n".join(
        f"[{int(st // 60):02d}:{int(st % 60):02d} - {int(en // 60):02d}:{int(en % 60):02d}] {txt}"
        for st, en, txt in srt_items[:380]
    )

    # 1. Select 1-3 distinct, non-overlapping 'Aha!' Short segments
    segments: list[dict[str, Any]] = []
    try:
        router = LLMRouter(settings)
        lang_rule = dna["lang_rule"]
        angle_rule = dna["angle_rule"]
        plan_prompt = f"""You are a viral YouTube Shorts strategist following the Gold Standard ('1 Concrete Case/Mechanism — 1 Memorable Aha! Takeaway').
Split this long video into {short_count} DISTINCT, NON-OVERLAPPING, self-contained YouTube Short segments (each 60–150 seconds, strictly < 175s).

RULES:
1. {angle_rule}
2. Segment 1 should cover the strongest opening/core paradox; Segment 2 (and 3) should cover a completely different turning point, surprising case, or practical takeaway later in the video.
3. Short titles <= 62 chars (include #shorts), max 1–2 ALL-CAPS emphasis words, 0 emojis in title/description/pinned_comment.
{lang_rule}

VIDEO TITLE: {title}
TOTAL DURATION: {total_dur:.1f}s
TRANSCRIPT:
{transcript_lines}

Return ONLY valid JSON:
{{
  "shorts": [
    {{
      "slot": 1,
      "start_sec": 0.0,
      "end_sec": 120.0,
      "angle": "Core mechanism / case summary",
      "headline": "4-6 word punchy banner",
      "short_title": "High-CTR Short title #shorts",
      "short_description": "2 short lines + 6 relevant hashtags (0 emojis)",
      "pinned_comment": "1 short natural question (<= 14 words, 0 emojis)"
    }}
  ]
}}"""
        raw, _ = router.generate_json("qa_critic", plan_prompt, temperature=0.35)
        if isinstance(raw, dict) and isinstance(raw.get("shorts"), list):
            for s in raw["shorts"][:short_count]:
                if not isinstance(s, dict):
                    continue
                st_s = max(0.0, float(s.get("start_sec", 0.0)))
                en_s = min(total_dur, float(s.get("end_sec", st_s + 100.0)))
                if en_s - st_s < 35.0:
                    en_s = min(total_dur, st_s + 95.0)
                if en_s - st_s > 174.0:
                    en_s = st_s + 170.0
                if st_s > max(0.0, total_dur - 50.0):
                    st_s = max(0.0, total_dur - 115.0)
                    en_s = total_dur
                if en_s - st_s < 45.0:
                    st_s = max(0.0, en_s - 105.0)
                st_s, en_s = _snap_range_to_srt_sentences(srt_items, st_s, en_s)
                if en_s - st_s < 40.0:
                    st_s = max(0.0, min(total_dur - 90.0, st_s - 90.0))
                    en_s = min(total_dur, st_s + 110.0)
                    st_s, en_s = _snap_range_to_srt_sentences(srt_items, st_s, en_s)
                segments.append({
                    "start_sec": round(st_s, 1),
                    "end_sec": round(en_s, 1),
                    "angle": str(s.get("angle") or "").strip(),
                    "headline": _word_safe_headline(str(s.get("headline") or title), 44),
                    "short_title": str(s.get("short_title") or f"{_word_safe_headline(title, 54)} #shorts").strip(),
                    "short_description": str(s.get("short_description") or "").strip(),
                    "pinned_comment": str(s.get("pinned_comment") or ("Bản đầy đủ mình gắn ở video liên quan bên dưới nha." if is_vi else "Full video is linked below.")).strip(),
                })
    except Exception as exc:
        if log:
            log(f"[Native 9:16 Shorts] LLM planner fallback: {exc}")

    # Deterministic fallback if LLM returned fewer than short_count
    if len(segments) < short_count:
        chunk_len = min(145.0, max(65.0, total_dur / max(1, short_count)))
        for idx in range(len(segments), short_count):
            st_s = round(min(max(0.0, total_dur - 50.0), idx * chunk_len), 1)
            en_s = round(min(total_dur, st_s + chunk_len), 1)
            segments.append({
                "start_sec": st_s,
                "end_sec": en_s,
                "angle": f"Case {idx + 1}",
                "headline": _word_safe_headline(title, 44),
                "short_title": f"{_word_safe_headline(title, 50)} (Phần {idx + 1}) #shorts" if is_vi else f"{_word_safe_headline(title, 50)} (Part {idx + 1}) #shorts",
                "short_description": (f"Xem bản đầy đủ tại video liên quan bên dưới: {title}\n\n{dna['default_hashtags']}" if is_vi else f"Watch the full episode linked below: {title}\n\n{dna['default_hashtags']}"),
                "pinned_comment": "Bản đầy đủ mình gắn ở video liên quan bên dưới nha." if is_vi else "Full video is linked right below.",
            })

    # 2. For each segment, sample ~20-32 visual beats (every ~4.5s) and write 9:16 full-screen prompts
    plan_entries: list[dict[str, Any]] = []
    router_opt = LLMRouter(settings)
    for slot_idx, seg in enumerate(segments, 1):
        st_s, en_s = seg["start_sec"], seg["end_sec"]
        seg_beats = [(st, en, txt) for st, en, txt in srt_items if en > st_s and st < en_s]
        # Group beats into ~4.5s visual slides (~20-32 slides per 2-min Short)
        grouped: list[tuple[float, str]] = []
        cur_start: float | None = None
        cur_texts: list[str] = []
        for st, en, txt in seg_beats:
            rel_st = max(0.0, st - st_s)
            if cur_start is None:
                cur_start = rel_st
                cur_texts = [txt]
            elif rel_st - cur_start >= 4.3:
                grouped.append((cur_start, " ".join(cur_texts)))
                cur_start = rel_st
                cur_texts = [txt]
            else:
                cur_texts.append(txt)
        if cur_start is not None and cur_texts:
            grouped.append((cur_start, " ".join(cur_texts)))

        beat_spec = "\n".join(
            f"[{int(t // 60):02d}:{int(t % 60):02d}] {txt[:140]}" for t, txt in grouped
        )
        prompts_out: list[str] = []
        try:
            p_prompt = f"""Generate EXACTLY {len(grouped)} vertical 9:16 FULL-SCREEN 2D illustration prompts (one per line, preserving each exact [MM:SS] timestamp).

{dna['visual_dna_block']}

BEATS ({len(grouped)}):
{beat_spec}

Return ONLY the {len(grouped)} prompt lines starting with [MM:SS]."""
            raw_txt, _ = router_opt.generate_text("script_writer", p_prompt, temperature=0.55)
            for line in str(raw_txt or "").splitlines():
                s = line.strip()
                if re.match(r"^\[\d{2}:\d{2}\]", s):
                    prompts_out.append(s)
        except Exception as exc:
            if log:
                log(f"[Native 9:16 Shorts] Slot {slot_idx} prompt fallback: {exc}")

        # Ensure exact count match with deterministic fallback
        if len(prompts_out) != len(grouped):
            prompts_out = [
                f"[{int(t // 60):02d}:{int(t % 60):02d}] Vertical 9:16 full-screen portrait illustration, flat solid colors, bold black ink outlines, vivid visual scene illustrating: {txt[:120]}, {dna['fallback_suffix']}"
                for t, txt in grouped
            ]

        # Always append 2 dedicated 9:16 vertical Thumbnail prompts ([THUMB01] & [THUMB02]) to every Short pack
        raw_hl = str(seg.get("headline") or seg.get("short_title") or title).replace("#shorts", "").strip()
        # Keep short punchy 2-5 whole words (never slice mid-word!)
        hl_words = raw_hl.split()
        thumb_headline = " ".join(hl_words[:5]).rstrip(":,-").upper()
        thumb_angle = str(seg.get("angle") or seg.get("short_title") or title).strip()[:160]
        t1, t2 = dna["thumb_templates"]
        thumb_prompts = [
            t1.format(headline=thumb_headline, angle=thumb_angle),
            t2.format(headline=thumb_headline, angle=thumb_angle),
        ]
        prompts_out.extend(thumb_prompts)

        prompts_file = src_dir / f"short_{slot_idx:02d}_prompts_{slug}.txt"
        prompts_file.write_text("\n".join(prompts_out) + "\n", encoding="utf-8")
        images_dir = src_dir / f"short_{slot_idx:02d}_images"
        images_dir.mkdir(parents=True, exist_ok=True)
        dl_folder = f"{slug}-short-{slot_idx:02d}"

        entry = {
            "slot": slot_idx,
            **seg,
            "channel_key": channel_key,
            "duration_sec": round(en_s - st_s, 1),
            "beat_count": len(prompts_out) - len(thumb_prompts),
            "thumb_prompt_count": len(thumb_prompts),
            "prompts_file": str(prompts_file),
            "prompts_filename": prompts_file.name,
            "images_dir": str(images_dir),
            "downloads_folder": dl_folder,
            "output_mp4": str(out_dir / f"short_{slot_idx:02d}.mp4"),
        }
        plan_entries.append(entry)
        if log:
            log(f"[Native 9:16 Shorts] ({channel_key}) Exported Short #{slot_idx} ({entry['duration_sec']}s, {len(prompts_out)} vertical 9:16 prompts) -> {prompts_file.name}")

    plan = {
        "slug": slug,
        "title": title,
        "channel_key": channel_key,
        "duration_sec": round(total_dur, 1),
        "recommended_count": rec_count,
        "recommended_reason": rec_reason,
        "short_count": len(plan_entries),
        "shorts": plan_entries,
    }
    plan_path = out_dir / "shorts_plan.json"
    plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    return plan


def build_native_vertical_short(
    project_dir: Path,
    slug: str,
    settings: dict[str, Any],
    *,
    slot: int = 1,
    downloads_dir: Path | None = None,
    use_hybrid_cards: bool = False,
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Build a 100% FULL-SCREEN 1080x1920 (9:16) Native Short from vertical images/clips in src/short_XX_images/."""
    import shutil
    from backend.engine_runner import run_engine_script

    src_dir = project_dir / "src"
    out_dir = project_dir / "out"
    main_video = out_dir / "output.mp4"
    srt_path = out_dir / "output.srt"
    plan_path = out_dir / "shorts_plan.json"

    if not main_video.exists():
        raise FileNotFoundError("out/output.mp4 not found. Run Stage 7 (Build) first.")

    slot = max(1, min(3, int(slot or 1)))
    seg: dict[str, Any] | None = None
    if plan_path.exists():
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        for s in plan.get("shorts", []):
            if int(s.get("slot", 0)) == slot:
                seg = s
                break
    if seg is None and slot == 1 and (out_dir / "short_metadata.json").exists():
        seg = json.loads((out_dir / "short_metadata.json").read_text(encoding="utf-8"))
    if seg is None:
        raise FileNotFoundError(f"Short slot #{slot} not found in out/shorts_plan.json. Export native 9:16 prompts first.")

    raw_dir = src_dir / f"short_{slot:02d}_images"
    clean_dir = src_dir / f"short_{slot:02d}_images_clean"
    raw_dir.mkdir(parents=True, exist_ok=True)

    # Auto-sync from Downloads/<slug>-short-0X if present and raw_dir is empty or downloads_dir passed
    dl_cand = downloads_dir or (Path.home() / "Downloads" / str(seg.get("downloads_folder") or f"{slug}-short-{slot:02d}"))
    if dl_cand and dl_cand.is_dir():
        dl_media = sorted([
            f for f in dl_cand.iterdir()
            if f.is_file() and f.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm"}
        ])
        if dl_media:
            for f in list(raw_dir.iterdir()):
                if f.is_file():
                    f.unlink()
            for f in dl_media:
                shutil.copy2(f, raw_dir / f.name)
            if log:
                log(f"[Native 9:16 Short #{slot}] Synced {len(dl_media)} vertical files from {dl_cand}")

    media_files = sorted([
        f for f in raw_dir.iterdir()
        if f.is_file() and f.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm"}
    ])
    if not media_files:
        raise FileNotFoundError(f"No 9:16 images/clips found in {raw_dir} or {dl_cand}.")

    if on_progress:
        on_progress(15, f"Cleaning watermarks on {len(media_files)} 9:16 slides...")
    if clean_dir.exists():
        shutil.rmtree(clean_dir)
    clean_dir.mkdir(parents=True, exist_ok=True)

    # Clean static images via bundled clean_watermarks.py; copy mp4s directly
    img_only = [f for f in media_files if f.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}]
    if img_only:
        clean_script = Path(__file__).resolve().parents[2] / "engine" / "clean_watermarks.py"
        run_engine_script(clean_script, ["--images", str(raw_dir), "--out", str(clean_dir)], slug=slug, log=log)
    for f in media_files:
        if f.suffix.lower() in {".mp4", ".mov", ".webm"}:
            shutil.copy2(f, clean_dir / f.name)

    all_cleaned = sorted([
        f for f in clean_dir.iterdir()
        if f.is_file() and f.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm"}
    ])
    # Separate [THUMB01]/[THUMB02] files into out/short_XX_thumb_01.png.. so they never mix into video slides
    cleaned_slides: list[Path] = []
    short_thumbs_saved: list[str] = []
    t_idx = 0
    for f in all_cleaned:
        if re.search(r"THUMB\d*", f.name, re.IGNORECASE):
            t_idx += 1
            dst_t = out_dir / f"short_{slot:02d}_thumb_{t_idx:02d}.png"
            try:
                from PIL import Image
                Image.open(f).convert("RGB").save(dst_t)
            except Exception:
                shutil.copy2(f, dst_t)
            short_thumbs_saved.append(str(dst_t))
        else:
            cleaned_slides.append(f)
    if short_thumbs_saved and log:
        log(f"[Native 9:16 Short #{slot}] Separated {len(short_thumbs_saved)} vertical thumbnail(s) -> out/short_{slot:02d}_thumb_01.png..")

    start_sec = float(seg.get("start_sec", 0.0))
    end_sec = float(seg.get("end_sec", start_sec + 90.0))
    srt_items = _parse_srt(srt_path) if srt_path.exists() else []
    if srt_items:
        start_sec, end_sec = _snap_range_to_srt_sentences(srt_items, start_sec, end_sec)
    end_sec = _refine_end_to_audio_silence(main_video, end_sec)
    clip_dur = max(10.0, end_sec - start_sec)

    hybrid_cards_created: list[dict[str, Any]] = []
    if use_hybrid_cards and srt_items:
        try:
            from backend.services.hybrid_motion import apply_hybrid_25_to_short_dir
            hybrid_cards_created = apply_hybrid_25_to_short_dir(
                clean_dir,
                srt_items,
                start_sec,
                end_sec,
                out_dir / f"short_{slot:02d}_hybrid_cards",
                target_ratio=0.22,
            )
            if hybrid_cards_created:
                cleaned_slides = sorted([
                    f for f in clean_dir.iterdir()
                    if f.is_file()
                    and f.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm"}
                    and not re.search(r"THUMB\d*", f.name, re.IGNORECASE)
                ])
                if log:
                    log(f"[Native 9:16 Short #{slot}] Injected {len(hybrid_cards_created)}/{len(cleaned_slides)} vertical 9:16 Motion Cards")
        except Exception as exc:
            if log:
                log(f"[Native 9:16 Short #{slot}] Hybrid vertical cards skipped: {exc}")

    # Parse relative [MMSS] timestamps if present; otherwise distribute evenly
    slide_starts: list[float] = []
    for idx, f in enumerate(cleaned_slides):
        m = re.search(r"\[(\d{2})(\d{2})\]", f.name)
        if m:
            t_val = int(m.group(1)) * 60 + int(m.group(2))
            if slide_starts and t_val <= slide_starts[-1]:
                t_val = slide_starts[-1] + 2.0
            slide_starts.append(float(t_val))
        else:
            slide_starts.append(idx * (clip_dur / max(1, len(cleaned_slides))))

    if slide_starts and slide_starts[-1] >= clip_dur:
        # Scale timestamps proportionally to fit clip_dur
        scale_f = (clip_dur * 0.92) / max(1.0, slide_starts[-1])
        slide_starts = [round(t * scale_f, 2) for t in slide_starts]

    durations: list[float] = []
    for i, t0 in enumerate(slide_starts):
        t1 = slide_starts[i + 1] if i + 1 < len(slide_starts) else clip_dur
        durations.append(max(1.0, round(t1 - t0, 3)))

    sample_text = str(seg.get("short_title") or "") + " " + " ".join(txt for _, _, txt in srt_items[:10])
    is_vi = _is_vietnamese_text(sample_text)

    out_mp4 = out_dir / f"short_{slot:02d}.mp4"
    enc_args = _get_best_short_encoder()

    if on_progress:
        on_progress(40, f"Rendering {len(cleaned_slides)} full-screen 9:16 clips...")

    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        seg_clips: list[Path] = []
        for idx, (sf, d_sec) in enumerate(zip(cleaned_slides, durations)):
            seg_out = td_p / f"s_{idx:03d}.mp4"
            frames = max(15, int(round(d_sec * 30)))
            if sf.suffix.lower() in {".mp4", ".mov", ".webm"}:
                cmd = [
                    "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(sf),
                    "-t", f"{d_sec:.3f}",
                    "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p",
                    "-an", *enc_args, str(seg_out),
                ]
            else:
                # Smooth 2.0x oversampled 9:16 Ken Burns (2160x3840 -> 1080x1920, zero jitter)
                z_expr = f"1+0.04*(on/{frames})" if idx % 2 == 0 else f"1.04-0.04*(on/{frames})"
                vf_img = (
                    f"scale=2160:3840:force_original_aspect_ratio=increase:flags=lanczos,"
                    f"crop=2160:3840,"
                    f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,"
                    f"setsar=1,format=yuv420p"
                )
                cmd = [
                    "ffmpeg", "-y", "-i", str(sf),
                    "-vf", vf_img, "-t", f"{d_sec:.3f}", "-an", *enc_args, str(seg_out),
                ]
            res = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL)
            if res.returncode != 0:
                # Auto-fallback libx264 if QSV fails
                cmd_fb = [a for a in cmd if a not in enc_args]
                idx_out = len(cmd_fb) - 1
                cmd_fb = cmd_fb[:idx_out] + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"] + cmd_fb[idx_out:]
                subprocess.run(cmd_fb, check=True, capture_output=True, stdin=subprocess.DEVNULL)
            seg_clips.append(seg_out)

        concat_txt = td_p / "concat.txt"
        concat_txt.write_text("\n".join(f"file '{c.as_posix()}'" for c in seg_clips) + "\n", encoding="utf-8")

        ass_path = td_p / "native_short.ass"
        _build_native_fullscreen_ass(srt_items, start_sec, end_sec, ass_path, is_vi=is_vi)
        ass_esc = ass_path.as_posix().replace(":", "\\:")

        if on_progress:
            on_progress(80, "Muxing synced audio + burned 9:16 captions...")

        fade_st = max(0.5, clip_dur - 0.12)
        af_chain = f"loudnorm=I=-14.0:TP=-1.5:LRA=11,afade=t=out:st={fade_st:.3f}:d=0.12"
        final_cmd = [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-ss", f"{start_sec:.3f}", "-t", f"{clip_dur:.3f}", "-i", str(main_video),
            "-map", "0:v", "-map", "1:a",
            "-vf", f"ass='{ass_esc}',format=yuv420p",
            *enc_args,
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-af", af_chain,
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-shortest", "-movflags", "+faststart",
            str(out_mp4),
        ]
        r_fin = subprocess.run(final_cmd, capture_output=True, stdin=subprocess.DEVNULL)
        if r_fin.returncode != 0:
            # Fallback to libx264
            fb_cmd = [
                "ffmpeg", "-y",
                "-f", "concat", "-safe", "0", "-i", str(concat_txt),
                "-ss", f"{start_sec:.3f}", "-t", f"{clip_dur:.3f}", "-i", str(main_video),
                "-map", "0:v", "-map", "1:a",
                "-vf", f"ass='{ass_esc}',format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-af", af_chain,
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                "-shortest", "-movflags", "+faststart",
                str(out_mp4),
            ]
            subprocess.run(fb_cmd, check=True, capture_output=True, stdin=subprocess.DEVNULL)

    meta_out = {
        **seg,
        "native_9_16": True,
        "slide_count": len(cleaned_slides),
        "hybrid_card_count": len(hybrid_cards_created),
        "short_video_path": str(out_mp4),
    }
    (out_dir / f"short_{slot:02d}_metadata.json").write_text(json.dumps(meta_out, indent=2, ensure_ascii=False), encoding="utf-8")
    if slot == 1:
        shutil.copy2(out_mp4, out_dir / "short_promo.mp4")
        (out_dir / "short_metadata.json").write_text(json.dumps(meta_out, indent=2, ensure_ascii=False), encoding="utf-8")

    if on_progress:
        on_progress(100, f"Native 9:16 Short #{slot} ready ({clip_dur:.0f}s)")
    if log:
        log(f"[Native 9:16 Short #{slot}] Saved {out_mp4.name} ({clip_dur:.1f}s, {len(cleaned_slides)} full-screen 9:16 slides)")
    return meta_out
