"""Expressive Dynamic Edge-TTS engine — avoids flat/monotone narration."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import tempfile
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import edge_tts


VOICE_STYLE_PRESETS: dict[str, tuple[int, int]] = {
    # preset_name -> (rate_delta_pct, pitch_delta_hz)
    "deep": (-4, -4),
    "brisk": (7, 2),
    "warm": (-3, -3),
    "bright": (6, 3),
    "witty": (4, 2),
    "calm": (-6, -4),
    "fast": (10, 2),
}


_VI_DEADPAN_MARKERS = (
    "à đâu",
    "ờ nhờ",
    "tức là",
    "nói thẳng ra",
    "nói chung là",
    "nói nôm na",
    "khoan đã",
    "ảo thật",
    "đơn giản là",
    "vậy thôi",
    "nghe thì",
    "nhưng mà",
    "nhưng không",
    "thực ra",
    "hóa ra",
    "chưa hết",
    "nghe quen",
)


def _split_vi_expressive_beats(para: str) -> list[tuple[str, bool]]:
    """Split Vietnamese paragraph into sentences AND comedic '...' beat halves.

    Returns list of (text, is_post_ellipsis_punchline).
    """
    raw_sents = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", para) if s.strip()]
    beats: list[tuple[str, bool]] = []
    for sent in raw_sents:
        # Split mid-sentence ellipsis ('...' or '…') into setup + comedic punchline beat
        parts = [p.strip() for p in re.split(r"(?:\.\.\.|…)\s*", sent) if p.strip()]
        if len(parts) > 1:
            for p_idx, part in enumerate(parts):
                beats.append((part, p_idx > 0))
        else:
            beats.append((sent, False))
    return beats


def _classify_vi_prosody(sentence: str, idx: int, *, is_punchline: bool = False) -> tuple[str, str, float]:
    """Return expressive (rate, pitch, pause_after_sec) for lively, witty Vietnamese narration.

    Tuned for vi-VN-NamMinhNeural / vi-VN-HoaiMyNeural: brisk conversational cadence (~185 WPM)
    with audible pitch contrast, comedic pauses before/after punchlines, and micro-variation.
    """
    s = sentence.strip()
    low = s.lower().lstrip("\"'“‘-— ")
    word_count = len(s.split())

    # Opening hook beats: bright, lively, attention-grabbing
    if idx < 4:
        if s.endswith("?"):
            return ("+11%", "+7Hz", 0.34)
        if s.endswith("!"):
            return ("+14%", "+6Hz", 0.30)
        return ("+12%", "+4Hz" if idx % 2 == 0 else "+1Hz", 0.22)

    # Post-ellipsis punchline / bait-and-switch reversal: distinct tonal flip!
    if is_punchline:
        if s.endswith("!"):
            return ("+14%", "+7Hz", 0.34)
        if s.endswith("?"):
            return ("+10%", "+7Hz", 0.36)
        # Dry / deadpan sarcastic reveal
        return ("+5%", "-5Hz", 0.34)

    # Questions: clear inquisitive / teasing upward pitch lift + rhetorical pause (lets paradox sink in like @VeKhoaHoc)
    if s.endswith("?"):
        return ("+10%", "+6Hz", 0.40)

    # Exclamations / energetic callouts
    if s.endswith("!"):
        return ("+15%", "+6Hz", 0.30)

    # Quoted mini-dialogue ("Ủa, sao...", "Không sao đâu!"): slight acted pitch lift
    if re.search(r'["“][^"”]{4,}["”]', s):
        return ("+11%", "+5Hz", 0.26)

    # Deadpan / sarcastic conversational asides ("À đâu...", "Tức là sủi đấy", "Khoan đã")
    if any(low.startswith(m) for m in _VI_DEADPAN_MARKERS):
        return ("+6%", "-4Hz", 0.28)

    # Dramatic Vietnamese shock/contrast keywords: slightly slower + heavier emphasis
    if re.search(r"\b(sai bét|không hề|cú lừa|bí mật|hàng tỷ|sập nguồn|sự thật phũ phàng|toang)\b", low):
        return ("+5%", "-3Hz", 0.32)

    # Short punchy reveal / contrast line (<= 7 words)
    if word_count <= 7:
        return ("+4%", "-4Hz", 0.30)

    # Sentences with Latin/scientific creature names or English loanwords: slow down for clear articulation
    if _has_scientific_proper_noun(s) or _has_vi_english_loanword(s):
        return ("+3%", "+1Hz", 0.25)

    # Longer brisk explanation / rapid escalation (>= 18 words)
    if word_count >= 18:
        return ("+13%", "+2Hz", 0.18)

    # Default brisk conversational cadence with subtle alternating inflection (changes every 4 sentences)
    if (idx // 4) % 2 == 0:
        return ("+13%", "+3Hz", 0.19)
    return ("+11%", "+0Hz", 0.18)


def resolve_edge_voice_preset(voice: str) -> tuple[str, int, int]:
    """Split optional '@preset' suffix (e.g. 'vi-VN-NamMinhNeural@deep') into (real_voice, rate_delta, pitch_delta)."""
    if "@" in voice:
        base, preset = voice.split("@", 1)
        rate_d, pitch_d = VOICE_STYLE_PRESETS.get(preset.strip().lower(), (0, 0))
        return base.strip(), rate_d, pitch_d
    return voice.strip(), 0, 0


def _apply_prosody_offset(rate: str, pitch: str, rate_delta: int, pitch_delta: int) -> tuple[str, str]:
    r_val = int(rate.replace("%", "").strip()) + rate_delta
    p_val = int(pitch.replace("Hz", "").strip()) + pitch_delta
    r_val = max(-35, min(35, r_val))
    p_val = max(-15, min(15, p_val))
    return (f"{r_val:+d}%", f"{p_val:+d}Hz")


_EN_DEADPAN_MARKERS = (
    "wait a second",
    "turns out",
    "plot twist",
    "not quite",
    "except",
    "spoiler",
    "basically",
    "honestly",
    "yeah",
    "oh wait",
    "funny enough",
    "nope",
    "wrong",
    "in other words",
    "sound familiar",
    "classic",
    "surprise",
    "actually",
    "meanwhile",
    "apparently",
)


_SCIENTIFIC_TERM_RE = re.compile(
    r"\b[A-Z][a-z]{4,}(?:opterus|saurus|therium|pleura|caris|osteus|neura|gnathus|ceras|pithecus|raptor|ichthys|morph|odon)\b"
    r"|\b[A-Z][a-z]{9,}\b"
)


def _has_scientific_proper_noun(sentence: str) -> bool:
    """Return True when a sentence contains a Latin/scientific creature name or long proper noun."""
    return bool(_SCIENTIFIC_TERM_RE.search(sentence))


_VI_ENGLISH_LOANWORD_RE = re.compile(
    r"\b[a-zA-Z]{2,}-[a-zA-Z]{2,}\b"
    r"|\b[a-zA-Z]*(?:w|f|j|z)[a-zA-Z]*\b"
    r"|\b[a-zA-Z]{4,}(?:ing|tion|ment|ine|ism|out|ess|tab|app|stress|focus|brain|scroll|switch)\b",
    re.IGNORECASE,
)


def _has_vi_english_loanword(sentence: str) -> bool:
    """Return True when a Vietnamese sentence embeds English terms like 'task-switching' or 'dopamine'."""
    return bool(_VI_ENGLISH_LOANWORD_RE.search(sentence))


def _classify_en_prosody(sentence: str, idx: int, *, is_punchline: bool = False) -> tuple[str, str, float]:
    """Return expressive (rate, pitch, pause_after_sec) for lively, dry-wit English narration.

    Tuned for en-US-AndrewNeural / en-US-BrianNeural: brisk conversational cadence (~180 WPM)
    with audible pitch contrast, comedic pauses before/after punchlines, and micro-variation.
    """
    s = sentence.strip()
    low = s.lower().lstrip("\"'“‘-— ")
    word_count = len(s.split())

    # Opening cold-open hook beats: bright, engaging, crisp
    if idx < 4:
        if s.endswith("?"):
            return ("+9%", "+6Hz", 0.34)
        if s.endswith("!"):
            return ("+12%", "+5Hz", 0.30)
        return ("+10%", "+4Hz" if idx % 2 == 0 else "+1Hz", 0.22)

    # Post-ellipsis punchline / bait-and-switch reversal: distinct deadpan or energetic flip!
    if is_punchline:
        if s.endswith("!"):
            return ("+12%", "+6Hz", 0.34)
        if s.endswith("?"):
            return ("+9%", "+6Hz", 0.36)
        return ("+4%", "-5Hz", 0.34)

    # Questions: clear teasing upward pitch lift + rhetorical pause
    if s.endswith("?"):
        return ("+9%", "+6Hz", 0.36)

    # Exclamations / punchy callouts
    if s.endswith("!"):
        return ("+13%", "+5Hz", 0.30)

    # Deadpan / sarcastic conversational asides ("Wait a second...", "Plot twist...", "Spoiler...")
    if any(low.startswith(m) for m in _EN_DEADPAN_MARKERS):
        return ("+5%", "-4Hz", 0.28)

    # Short punchy reveal / contrast line (<= 7 words)
    if word_count <= 7:
        return ("+4%", "-4Hz", 0.30)

    # Sentences with Latin/scientific creature names or long proper nouns: slow down slightly for clear articulation
    if _has_scientific_proper_noun(s):
        return ("+2%", "+1Hz", 0.26)

    # Longer brisk explanation / rapid escalation (>= 18 words)
    if word_count >= 18:
        return ("+13%", "+2Hz", 0.17)

    # Default brisk conversational cadence with subtle alternating inflection
    if (idx // 2) % 2 == 0:
        return ("+11%", "+2Hz", 0.19)
    return ("+9%", "+0Hz", 0.18)


def _classify_en_documentary_prosody(sentence: str, idx: int, *, is_punchline: bool = False) -> tuple[str, str, float]:
    """Return authoritative, investigative documentary prosody for US Finance / Case Study channels."""
    s = sentence.strip()
    low = s.lower().lstrip("\"'“‘-— ")
    word_count = len(s.split())

    # Cold-open hook: crisp, confident, slightly elevated stakes
    if idx < 4:
        if s.endswith("?"):
            return ("+4%", "+3Hz", 0.38)
        if s.endswith("!"):
            return ("+6%", "+2Hz", 0.34)
        return ("+5%", "+0Hz" if idx % 2 == 0 else "-2Hz", 0.28)

    # Post-ellipsis dramatic reveal: deliberate pause & authoritative low drop
    if is_punchline:
        if s.endswith("?"):
            return ("+3%", "+3Hz", 0.40)
        return ("+1%", "-4Hz", 0.38)

    # Rhetorical investigative questions
    if s.endswith("?"):
        return ("+4%", "+4Hz", 0.38)

    # Dollar figures, billions/millions, or key historical years: deliberate gravity
    if re.search(r"(\$\d|\bbillion\b|\bmillion\b|\bbankrupt|\bcollapse|\b19\d{2}\b|\b20\d{2}\b)", low):
        return ("+2%", "-3Hz", 0.30)

    if s.endswith("!"):
        return ("+7%", "+2Hz", 0.32)

    if word_count <= 7:
        return ("+1%", "-3Hz", 0.34)

    if (idx // 2) % 2 == 0:
        return ("+6%", "-1Hz", 0.22)
    return ("+4%", "-2Hz", 0.21)


def _classify_es_documentary_prosody(sentence: str, idx: int, *, is_punchline: bool = False) -> tuple[str, str, float]:
    """Return authoritative, intriguing Spanish documentary prosody for Crónicas Ocultas (es-ES-AlvaroNeural)."""
    s = sentence.strip()
    low = s.lower().lstrip("\"'“‘¿¡-— ")
    word_count = len(s.split())

    # Opening hook beats: intriguing, crisp, steady documentary gravity
    if idx < 4:
        if s.endswith("?") or s.startswith("¿"):
            return ("+4%", "+3Hz", 0.36)
        if s.endswith("!") or s.startswith("¡"):
            return ("+6%", "+2Hz", 0.32)
        return ("+5%", "+0Hz" if idx % 2 == 0 else "-2Hz", 0.26)

    # Post-ellipsis dramatic reveal: deliberate pause & authoritative low drop
    if is_punchline:
        if s.endswith("?") or s.startswith("¿"):
            return ("+3%", "+3Hz", 0.38)
        return ("+1%", "-4Hz", 0.36)

    # Rhetorical investigative questions
    if s.endswith("?") or s.startswith("¿"):
        return ("+4%", "+4Hz", 0.36)

    # Key historical dates, kilometers, numbers, mystery keywords: deliberate gravity
    if re.search(r"(\b\d{3,4}\b|\bkil[oó]metros?\b|\bmillones?\b|\bprohibid[oa]\b|\bsecreto\b|\bocult[oa]\b|\barchivo)", low):
        return ("+2%", "-3Hz", 0.28)

    if s.endswith("!") or s.startswith("¡"):
        return ("+7%", "+2Hz", 0.30)

    if word_count <= 7:
        return ("+1%", "-3Hz", 0.32)

    if (idx // 2) % 2 == 0:
        return ("+6%", "-1Hz", 0.21)
    return ("+4%", "-2Hz", 0.20)


def _classify_sentence_prosody(sentence: str, idx: int) -> tuple[str, str, float]:
    """Return expressive (rate, pitch, pause_after_sec) for English narration."""
    return _classify_en_prosody(sentence, idx, is_punchline=False)


async def _render_sentence(text: str, voice: str, rate: str, pitch: str, out_mp3: Path) -> None:
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
    await communicate.save(str(out_mp3))


def _extract_speaker_prefix(para: str, speaker_voices: dict[str, str] | None) -> tuple[str | None, str]:
    """Extract optional '[Speaker]: text' or 'Speaker: text' when speaker_voices is active."""
    if not speaker_voices:
        return None, para
    m = re.match(r"^\s*\[([^\[\]\n:]{1,40})\]\s*:\s*(.+)$", para, flags=re.DOTALL)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    m2 = re.match(r"^\s*([A-Za-zÀ-ỹ\s]{2,35})\s*:\s*(.+)$", para, flags=re.DOTALL)
    if m2:
        from backend.services.character_voices import lookup_speaker_voice
        cand = m2.group(1).strip()
        if lookup_speaker_voice(cand, speaker_voices):
            return cand, m2.group(2).strip()
    return None, para


def synthesize_dynamic_edge_tts(
    script_text: str,
    output_mp3: Path,
    *,
    voice: str = "en-US-AndrewNeural",
    narration_style: str = "witty",
    speaker_voices: dict[str, str] | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> Path:
    """Synthesize script sentence-by-sentence with dynamic rate/pitch/pauses + broadcast EQ."""
    default_real_voice, default_rate_delta, default_pitch_delta = resolve_edge_voice_preset(voice)
    is_vi = default_real_voice.lower().startswith("vi-")
    is_es = default_real_voice.lower().startswith("es-")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", script_text.strip()) if p.strip()]
    items: list[tuple[str, str, str, str, float]] = []

    from backend.services.character_voices import lookup_speaker_voice

    sent_idx = 0
    for p_i, raw_para in enumerate(paragraphs):
        speaker_name, para = _extract_speaker_prefix(raw_para, speaker_voices)
        assigned_voice = (
            lookup_speaker_voice(speaker_name, speaker_voices)
            if (speaker_name and speaker_voices)
            else None
        )
        if assigned_voice:
            item_real_voice, rate_delta, pitch_delta = resolve_edge_voice_preset(assigned_voice)
        else:
            item_real_voice, rate_delta, pitch_delta = default_real_voice, default_rate_delta, default_pitch_delta

        beats = _split_vi_expressive_beats(para)
        buf_text = ""
        buf_voice = item_real_voice
        buf_rate = ""
        buf_pitch = ""
        buf_pause = 0.22
        max_merge = 420 if is_vi else 460
        for b_i, (beat_text, is_punch) in enumerate(beats):
            # Strip trailing '...' and stray quotes; skip punctuation-only fragments
            clean_beat = re.sub(r"(?:\.\.\.|…)+$", "", beat_text).strip(" \"'“”‘’—-")
            if not clean_beat or not re.search(r"[\w\u00C0-\u1EF9]", clean_beat):
                continue
            if is_vi:
                rate, pitch, pause = _classify_vi_prosody(clean_beat, sent_idx, is_punchline=is_punch)
            elif is_es:
                rate, pitch, pause = _classify_es_documentary_prosody(clean_beat, sent_idx, is_punchline=is_punch)
            elif (narration_style or "").strip().lower() == "documentary":
                rate, pitch, pause = _classify_en_documentary_prosody(clean_beat, sent_idx, is_punchline=is_punch)
            else:
                rate, pitch, pause = _classify_en_prosody(clean_beat, sent_idx, is_punchline=is_punch)
            next_is_punch = b_i + 1 < len(beats) and beats[b_i + 1][1]
            if next_is_punch:
                pause = max(pause, 0.30)
            if rate_delta or pitch_delta:
                rate, pitch = _apply_prosody_offset(rate, pitch, rate_delta, pitch_delta)
            is_para_end = b_i == len(beats) - 1 and p_i < len(paragraphs) - 1
            if is_para_end:
                pause = max(pause, 0.38)

            # Micro-batch adjacent neutral beats with identical (voice, rate, pitch)
            # while NEVER merging across questions, exclamations, punchlines, speaker changes, or opening hook!
            can_merge = (
                bool(buf_text)
                and item_real_voice == buf_voice
                and rate == buf_rate
                and pitch == buf_pitch
                and len(buf_text) + 1 + len(clean_beat) <= max_merge
                and not is_punch
                and not next_is_punch
                and not buf_text.endswith(("?", "!"))
                and not clean_beat.endswith(("?", "!"))
                and sent_idx >= 4
            )
            if can_merge:
                buf_text = f"{buf_text} {clean_beat}"
                buf_pause = pause
            else:
                if buf_text:
                    items.append((buf_text, buf_voice, buf_rate, buf_pitch, buf_pause))
                buf_text, buf_voice, buf_rate, buf_pitch, buf_pause = clean_beat, item_real_voice, rate, pitch, pause
            sent_idx += 1
        if buf_text:
            items.append((buf_text, buf_voice, buf_rate, buf_pitch, buf_pause))

    if not items:
        raise ValueError("Script text is empty.")

    # Long-script anti-throttle compaction: Microsoft Edge-TTS throttles IPs that open
    # 100+ rapid WebSocket connections. Keep the first 4 hook beats individually expressive,
    # and compact subsequent same-voice beats into ~420-char chunks (~25-30 WS calls total).
    if len(items) > 40:
        compacted: list[tuple[str, str, str, str, float]] = list(items[:4])
        for txt, v, r, p, ps in items[4:]:
            if (
                len(compacted) > 4
                and compacted[-1][1] == v
                and len(compacted[-1][0]) + 1 + len(txt) <= 440
            ):
                prev_txt, prev_v, prev_r, prev_p, _prev_ps = compacted[-1]
                compacted[-1] = (f"{prev_txt} {txt}", prev_v, prev_r, prev_p, ps)
            else:
                compacted.append((txt, v, r, p, ps))
        items = compacted

    output_mp3.parent.mkdir(parents=True, exist_ok=True)

    async def _run_all(tmp_dir: Path) -> list[tuple[Path, float]]:
        sem = asyncio.Semaphore(2)
        results: list[tuple[Path, float] | None] = [None] * len(items)
        done_count = 0

        async def _worker(i: int, text: str, item_voice: str, rate: str, pitch: str, pause: float) -> None:
            nonlocal done_count
            async with sem:
                out_file = tmp_dir / f"s_{i:04d}.mp3"
                last_err: Exception | None = None
                for attempt in range(8):
                    try:
                        if attempt == 0 and i > 0:
                            await asyncio.sleep(0.35)
                        use_rate = "+0%" if attempt >= 5 else rate
                        use_pitch = "+0Hz" if attempt >= 5 else pitch
                        await _render_sentence(text, item_voice, use_rate, use_pitch, out_file)
                        last_err = None
                        break
                    except Exception as exc:
                        last_err = exc
                        # Back off progressively to recover cleanly from Microsoft WS 1006 throttling
                        await asyncio.sleep(min(12.0, 1.5 * (attempt + 1) + (i % 3) * 0.35))
                if last_err:
                    raise last_err
                results[i] = (out_file, pause)
                done_count += 1
                if on_progress and (done_count % 2 == 0 or done_count == len(items)):
                    # Reserve 88-100% for FFmpeg stitch & broadcast EQ
                    scaled_done = int(done_count * 88 / max(len(items), 1))
                    on_progress(scaled_done, 100, f"Edge-TTS Pro: {done_count}/{len(items)} chunks")

        await asyncio.gather(
            *[_worker(i, t, v, r, p, ps) for i, (t, v, r, p, ps) in enumerate(items)]
        )
        return [r for r in results if r is not None]

    with tempfile.TemporaryDirectory(prefix="hu_edge_pro_") as tmp:
        tmp_dir = Path(tmp)
        rendered = asyncio.run(_run_all(tmp_dir))
        if on_progress:
            on_progress(92, 100, "Mastering & stitching broadcast MP3...")

        # Parallelize MP3 -> uniform 48kHz mono WAV + trim excess digital lead/trail padding
        # so Edge-TTS chunks never stack into >1.2s dead-air silence gaps.
        start_sil = "0.025"
        end_sil = "0.045"

        def _to_wav(item: tuple[int, Path]) -> tuple[int, Path]:
            idx, mp3_path = item
            wav_path = tmp_dir / f"w_{idx:04d}.wav"
            trim_af = (
                f"silenceremove=start_periods=1:start_silence={start_sil}:start_threshold=-45dB,"
                "areverse,"
                f"silenceremove=start_periods=1:start_silence={end_sil}:start_threshold=-45dB,"
                "areverse"
            )
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(mp3_path), "-af", trim_af, "-ar", "48000", "-ac", "1", str(wav_path)],
                check=True,
                capture_output=True,
            )
            return idx, wav_path

        wav_map: dict[int, Path] = {}
        with ThreadPoolExecutor(max_workers=8) as pool:
            for idx, wp in pool.map(_to_wav, [(i, p) for i, (p, _) in enumerate(rendered)]):
                wav_map[idx] = wp

        # Generate small silence clips cached by duration
        silence_cache: dict[int, Path] = {}
        concat_lines: list[str] = []

        for idx, (_, pause_sec) in enumerate(rendered):
            concat_lines.append(f"file '{wav_map[idx].as_posix()}'")

            if idx < len(rendered) - 1 and pause_sec > 0.05:
                ms = int(round(pause_sec * 1000))
                if ms not in silence_cache:
                    sil = tmp_dir / f"sil_{ms}.wav"
                    subprocess.run(
                        [
                            "ffmpeg",
                            "-y",
                            "-f",
                            "lavfi",
                            "-i",
                            f"anullsrc=r=48000:cl=mono",
                            "-t",
                            f"{pause_sec:.3f}",
                            str(sil),
                        ],
                        check=True,
                        capture_output=True,
                    )
                    silence_cache[ms] = sil
                concat_lines.append(f"file '{silence_cache[ms].as_posix()}'")

        concat_txt = tmp_dir / "concat.txt"
        concat_txt.write_text("\n".join(concat_lines), encoding="utf-8")

        eq_filter = (
            "highpass=f=85,equalizer=f=220:t=q:w=1.2:g=1.2,equalizer=f=3200:t=q:w=1.2:g=1.8,"
            "acompressor=threshold=-20dB:ratio=2.8:attack=12:release=150,loudnorm=I=-16:TP=-1.5:LRA=11"
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_txt),
                "-af",
                eq_filter,
                "-c:a",
                "libmp3lame",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                str(output_mp3),
            ],
            check=True,
            capture_output=True,
        )

        # Write exact chunk-anchored word timing sidecar so Stage 4 skips Whisper (0s, zero drift!)
        try:
            word_timings: list[dict[str, float | str]] = []
            cursor = 0.0
            for idx, (_, pause_sec) in enumerate(rendered):
                chunk_text = items[idx][0]
                with wave.open(str(wav_map[idx]), "rb") as wf:
                    dur_sec = wf.getnframes() / float(wf.getframerate() or 48000)
                tokens = [tok for tok in chunk_text.split() if tok.strip()]
                if tokens and dur_sec > 0.0:
                    weights = [
                        max(2.0, float(len(tok))) + (2.5 if tok.endswith((".", "!", "?")) else 1.2 if tok.endswith((",", ";", ":")) else 0.0)
                        for tok in tokens
                    ]
                    total_w = sum(weights) or 1.0
                    t_cur = cursor
                    for tok, w_val in zip(tokens, weights):
                        tok_dur = dur_sec * (w_val / total_w)
                        word_timings.append({
                            "word": tok,
                            "start": round(t_cur, 3),
                            "end": round(t_cur + tok_dur, 3),
                        })
                        t_cur += tok_dur
                cursor += dur_sec
                if idx < len(rendered) - 1 and pause_sec > 0.05:
                    cursor += pause_sec

            if word_timings and output_mp3.is_file():
                stat = output_mp3.stat()
                sidecar = output_mp3.with_suffix(".edge_timings.json")
                sidecar.write_text(
                    json.dumps(
                        {
                            "audio_size": stat.st_size,
                            "audio_mtime": stat.st_mtime,
                            "source": "edge_tts_pro",
                            "duration_sec": round(cursor, 3),
                            "words": word_timings,
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
        except Exception:
            pass

    return output_mp3
