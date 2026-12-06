"""Stage 4: Local faster-whisper transcription + Script Force-Alignment + English SRT."""

from __future__ import annotations

import difflib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Callable

import numpy as np


def _decode_audio_16k_float32(audio_path: Path) -> np.ndarray:
    """Decode any audio file to 16kHz mono float32 PCM via FFmpeg (avoids PyAV 19 incompat)."""
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(audio_path),
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    return np.frombuffer(proc.stdout, dtype=np.float32)


def _norm_word(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower(), flags=re.UNICODE)


def _fmt_mmss(sec: float) -> str:
    total = max(0, int(round(sec)))
    return f"[{total // 60:02d}:{total % 60:02d}]"


def _fmt_srt_time(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000)))
    h = ms_total // 3_600_000
    m = (ms_total % 3_600_000) // 60_000
    s = (ms_total % 60_000) // 1000
    ms = ms_total % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _split_script_sentences(script_text: str) -> list[str]:
    """Split narration into clean visual-beat sentences (aiming for ~4-8s per beat)."""
    raw_sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", script_text.strip()))
        if s.strip()
    ]
    # Merge ultra-short fragments (< 4 words) with next sentence so slides aren't 1-second flashes
    merged: list[str] = []
    i = 0
    while i < len(raw_sentences):
        cur = raw_sentences[i]
        if len(cur.split()) < 4 and i + 1 < len(raw_sentences):
            merged.append(f"{cur} {raw_sentences[i + 1]}")
            i += 2
        else:
            merged.append(cur)
            i += 1
    return merged


def _align_sentences_to_words(
    sentences: list[str],
    whisper_words: list[tuple[str, float, float]],
    total_duration: float,
) -> list[tuple[float, float, str]]:
    """Force-align ground-truth script sentences onto Whisper word timestamps."""
    if not sentences:
        return []
    if not whisper_words:
        step = total_duration / max(len(sentences), 1)
        return [(i * step, (i + 1) * step, s) for i, s in enumerate(sentences)]

    # Flatten script words with sentence index
    script_norm: list[str] = []
    sent_word_ranges: list[tuple[int, int]] = []
    for sent in sentences:
        start_idx = len(script_norm)
        words = [_norm_word(w) for w in sent.split() if _norm_word(w)]
        script_norm.extend(words)
        sent_word_ranges.append((start_idx, len(script_norm)))

    whisper_norm = [_norm_word(w[0]) for w in whisper_words]

    # Map script word index -> whisper word index using SequenceMatcher
    matcher = difflib.SequenceMatcher(None, script_norm, whisper_norm, autojunk=False)
    s2w: dict[int, int] = {}
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            s2w[block.a + offset] = block.b + offset

    # Interpolate missing indices linearly
    n_script = len(script_norm)
    word_times: list[tuple[float, float]] = [(0.0, 0.0)] * n_script
    known_indices = sorted(s2w.keys())

    for idx in range(n_script):
        if idx in s2w:
            wi = s2w[idx]
            word_times[idx] = (whisper_words[wi][1], whisper_words[wi][2])
        else:
            # Find nearest known before/after
            prev_k = next((k for k in reversed(known_indices) if k < idx), None)
            next_k = next((k for k in known_indices if k > idx), None)
            if prev_k is not None and next_k is not None:
                t0 = whisper_words[s2w[prev_k]][2]
                t1 = whisper_words[s2w[next_k]][1]
                frac = (idx - prev_k) / (next_k - prev_k)
                t = t0 + (t1 - t0) * frac
                word_times[idx] = (t, t + 0.15)
            elif prev_k is not None:
                t0 = whisper_words[s2w[prev_k]][2]
                word_times[idx] = (t0, min(total_duration, t0 + 0.25))
            elif next_k is not None:
                t1 = whisper_words[s2w[next_k]][1]
                word_times[idx] = (max(0.0, t1 - 0.25), t1)
            else:
                t = total_duration * (idx / max(n_script, 1))
                word_times[idx] = (t, min(total_duration, t + 0.25))

    aligned: list[tuple[float, float, str]] = []
    last_start = -1.0
    for s_idx, (w_start, w_end) in enumerate(sent_word_ranges):
        if w_start < w_end:
            st = word_times[w_start][0]
            en = word_times[w_end - 1][1]
        else:
            st = max(0.0, last_start + 1.0)
            en = st + 3.0
        if s_idx == 0:
            st = 0.0
        # Guarantee strictly increasing whole-second [MM:SS] timestamps for build_video.py
        if st <= last_start + 0.95:
            st = last_start + 1.0
        en = max(en, st + 0.8)
        last_start = st
        aligned.append((st, min(en, total_duration), sentences[s_idx]))

    return aligned


_WHISPER_CACHE: dict[tuple[str, str], Any] = {}


def _get_whisper_model(model_size: str, device: str, log: Callable[[str], None] | None = None) -> Any:
    from faster_whisper import WhisperModel

    key = (model_size, device)
    if key in _WHISPER_CACHE:
        if log:
            log(f"[Stage 4] Using cached local faster-whisper ({model_size})...")
        return _WHISPER_CACHE[key]

    if log:
        log(f"[Stage 4] Loading local faster-whisper ({model_size}, device={device})...")
    compute_type = "float16" if device == "cuda" else "int8"
    cpu_threads = max(1, os.cpu_count() or 4)
    try:
        model = WhisperModel(model_size, device=device, compute_type=compute_type, cpu_threads=cpu_threads)
    except Exception:
        if log:
            log("[Stage 4] Auto device fallback -> CPU (int8)...")
        model = WhisperModel(model_size, device="cpu", compute_type="int8", cpu_threads=cpu_threads)
    _WHISPER_CACHE[key] = model
    return model


def _load_cached_transcript(
    transcript_path: Path,
    audio_path: Path,
    language: str = "en",
) -> list[tuple[str, float, float]] | None:
    """Return cached word tuples if output.mp4.transcript.json matches current audio file & language."""
    if not transcript_path.is_file():
        return None
    try:
        stat = audio_path.stat()
        cached = json.loads(transcript_path.read_text(encoding="utf-8"))
        if (
            cached.get("audio_size") == stat.st_size
            and cached.get("audio_mtime") == stat.st_mtime
            and cached.get("language") == language
            and isinstance(cached.get("words"), list)
            and len(cached["words"]) > 0
        ):
            return [
                (str(w["word"]), float(w["start"]), float(w["end"]))
                for w in cached["words"]
                if w.get("word")
            ]
    except (json.JSONDecodeError, OSError, KeyError, TypeError, ValueError):
        return None
    return None


def _save_shared_transcript_cache(
    transcript_path: Path,
    audio_path: Path,
    model_size: str,
    language: str,
    whisper_words: list[tuple[str, float, float]],
) -> None:
    """Save transcript JSON in the exact format build_video.py reads so Stage 7 skips Whisper (0s)."""
    try:
        stat = audio_path.stat()
        payload = {
            "audio_size": stat.st_size,
            "audio_mtime": stat.st_mtime,
            "language": language,
            "model": model_size,
            "words": [
                {"start": st, "end": en, "word": tok}
                for tok, st, en in whisper_words
            ],
        }
        transcript_path.parent.mkdir(parents=True, exist_ok=True)
        transcript_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def run_local_whisper_alignment(
    audio_path: Path,
    script_path: Path,
    out_timestamped_path: Path,
    out_srt_path: Path,
    *,
    model_size: str = "tiny.en",
    language: str = "en",
    device: str = "auto",
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run local faster-whisper (batched) with word timestamps and force-align to ground-truth script."""
    effective_model = model_size
    if language != "en" and effective_model.endswith(".en"):
        effective_model = effective_model[:-3]  # e.g. tiny.en -> tiny (multilingual for VI)

    shared_cache_path = out_srt_path.parent / "output.mp4.transcript.json"
    whisper_words = _load_cached_transcript(shared_cache_path, audio_path, language=language)
    total_duration = 0.0

    if whisper_words is not None:
        total_duration = whisper_words[-1][2] if whisper_words else 0.0
        if log:
            log(f"[Stage 4] Using cached transcript ({language.upper()}, {len(whisper_words)} words, 0s) -> {shared_cache_path.name}")
    else:
        model = _get_whisper_model(effective_model, device, log=log)
        if log:
            log(
                f"[Stage 4] Transcribing {audio_path.name} ({language.upper()}) locally "
                f"with BatchedInferencePipeline ({effective_model})..."
            )

        audio_array = _decode_audio_16k_float32(audio_path)
        try:
            from faster_whisper import BatchedInferencePipeline

            batched = BatchedInferencePipeline(model=model)
            segments, info = batched.transcribe(
                audio_array,
                batch_size=8,
                language=language,
                beam_size=1,
                best_of=1,
                word_timestamps=True,
                vad_filter=True,
                condition_on_previous_text=False,
            )
        except Exception:
            segments, info = model.transcribe(
                audio_array,
                language=language,
                beam_size=1,
                best_of=1,
                word_timestamps=True,
                vad_filter=True,
                condition_on_previous_text=False,
            )

        whisper_words = []
        for seg in segments:
            for w in getattr(seg, "words", None) or []:
                token = (w.word or "").strip()
                if token:
                    whisper_words.append((token, float(w.start), float(w.end)))

        total_duration = float(getattr(info, "duration", 0.0) or (whisper_words[-1][2] if whisper_words else 0.0))
        _save_shared_transcript_cache(shared_cache_path, audio_path, effective_model, language, whisper_words)
        if log:
            log(f"[Stage 4] Transcribed {len(whisper_words)} words ({total_duration:.1f}s) & cached for Stage 7.")

    script_text = script_path.read_text(encoding="utf-8")
    sentences = _split_script_sentences(script_text)
    aligned = _align_sentences_to_words(sentences, whisper_words, total_duration)

    # Write [MM:SS] timestamped script
    ts_lines = [f"{_fmt_mmss(st)} {sent}" for st, _, sent in aligned]
    out_timestamped_path.parent.mkdir(parents=True, exist_ok=True)
    out_timestamped_path.write_text("\n".join(ts_lines) + "\n", encoding="utf-8")

    # Write clean English SRT (matching ground-truth script spelling!)
    srt_blocks: list[str] = []
    for idx, (st, en, sent) in enumerate(aligned, start=1):
        next_st = aligned[idx][0] if idx < len(aligned) else total_duration
        end_t = min(en, next_st - 0.04) if next_st > st + 0.3 else en
        srt_blocks.append(f"{idx}\n{_fmt_srt_time(st)} --> {_fmt_srt_time(end_t)}\n{sent}\n")
    out_srt_path.parent.mkdir(parents=True, exist_ok=True)
    out_srt_path.write_text("\n".join(srt_blocks), encoding="utf-8")

    if log:
        log(f"[Stage 4] Saved {len(aligned)} timestamped beats -> {out_timestamped_path.name}")
        log(f"[Stage 4] Saved clean English subtitles -> {out_srt_path.name}")

    return {
        "line_count": len(aligned),
        "word_count": len(whisper_words),
        "duration_sec": round(total_duration, 2),
        "timestamped_path": str(out_timestamped_path),
        "srt_path": str(out_srt_path),
    }
