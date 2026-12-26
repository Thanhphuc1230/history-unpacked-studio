"""Build an MP4 video from timestamped images and an audio narration track."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

FILENAME_PATTERN = re.compile(r"^(\d+)[_-]\[(\d{2})(\d{2})\]")
IMAGE_EXTENSIONS = {".webp", ".png", ".jpg", ".jpeg"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv"}
MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


@dataclass(frozen=True)
class Slide:
    index: int
    start_sec: float
    path: Path


def probe_audio_duration(audio_path: Path) -> float:
    """Return the exact duration of the audio file in seconds using ffprobe."""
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
    result = subprocess.run(cmd, capture_output=True, text=True, check=True, creationflags=_NO_WINDOW)
    return float(result.stdout.strip())


def parse_slides(images_dir: Path) -> list[Slide]:
    """Scan images_dir and parse sequence index and [MMSS] start timestamp."""
    if not images_dir.is_dir():
        raise FileNotFoundError(f"Images directory not found: {images_dir}")

    slides: list[Slide] = []
    skipped: list[str] = []

    for entry in sorted(images_dir.iterdir()):
        if not entry.is_file() or entry.suffix.lower() not in MEDIA_EXTENSIONS:
            continue
        match = FILENAME_PATTERN.match(entry.name)
        if not match:
            skipped.append(entry.name)
            continue
        idx = int(match.group(1))
        minutes = int(match.group(2))
        seconds = int(match.group(3))
        if seconds >= 60:
            raise ValueError(f"Invalid timestamp seconds (>= 60) in file: {entry.name}")
        slides.append(Slide(index=idx, start_sec=float(minutes * 60 + seconds), path=entry.resolve()))

    if skipped:
        print(f"Warning: skipped {len(skipped)} file(s) without [MMSS] prefix: {skipped[:3]}", file=sys.stderr)

    if not slides:
        raise ValueError(f"No valid timestamped media found in {images_dir}")

    # When both an image and a video clip share the same start_sec, prefer the video clip.
    by_ts: dict[float, Slide] = {}
    for sl in sorted(slides, key=lambda s: (s.start_sec, 0 if s.path.suffix.lower() in VIDEO_EXTENSIONS else 1, s.index)):
        prev_sl = by_ts.get(sl.start_sec)
        if prev_sl is None:
            by_ts[sl.start_sec] = sl
        elif prev_sl.path.suffix.lower() not in VIDEO_EXTENSIONS and sl.path.suffix.lower() in VIDEO_EXTENSIONS:
            by_ts[sl.start_sec] = sl
        elif prev_sl.path.suffix.lower() in VIDEO_EXTENSIONS and sl.path.suffix.lower() not in VIDEO_EXTENSIONS:
            continue
        else:
            raise ValueError(
                f"Non-increasing timestamp: {prev_sl.path.name} ({prev_sl.start_sec}s) >= {sl.path.name} ({sl.start_sec}s)"
            )

    slides = sorted(by_ts.values(), key=lambda s: (s.start_sec, s.index))
    return slides


def build_timeline(slides: list[Slide], audio_duration: float) -> list[tuple[Path, float]]:
    """Compute (image_path, duration_sec) pairs covering the full audio duration."""
    if audio_duration <= slides[-1].start_sec:
        raise ValueError(
            f"Audio duration ({audio_duration:.3f}s) must exceed last slide start ({slides[-1].start_sec:.3f}s)"
        )

    timeline: list[tuple[Path, float]] = []
    for i, slide in enumerate(slides):
        start_sec = slide.start_sec
        if i == 0 and start_sec > 0.0:
            print(
                f"Warning: first slide '{slide.path.name}' starts at {start_sec:.3f}s (> 0s); extending from 0.0s.",
                file=sys.stderr,
            )
            start_sec = 0.0
        end_sec = slides[i + 1].start_sec if i + 1 < len(slides) else audio_duration
        duration = end_sec - start_sec
        timeline.append((slide.path, duration))
    return timeline


def escape_concat_path(path: Path) -> str:
    """Escape a file path for FFmpeg concat demuxer single-quoted syntax."""
    posix = path.as_posix()
    return posix.replace("'", r"'\''")


DEFAULT_WATERMARK_MASK = Path(__file__).resolve().parent / "gemini_watermark_mask.npy"
WATERMARK_REF_W = 1376
WATERMARK_REF_H = 768
WATERMARK_X0 = 1216
WATERMARK_Y0 = 608


def clean_watermark_timeline(
    timeline: list[tuple[Path, float]],
    mask_path: Path,
    work_dir: Path,
) -> list[tuple[Path, float]]:
    """Remove the Gemini star watermark from each slide in parallel via inverse alpha blending."""
    import numpy as np
    from PIL import Image

    alpha_ref = np.load(mask_path).astype(np.float32)
    mh, mw = alpha_ref.shape
    cleaned_dir = work_dir / "cleaned_frames"
    cleaned_dir.mkdir(parents=True, exist_ok=True)
    scaled_cache: dict[tuple[int, int], tuple[int, int, int, int, "np.ndarray"]] = {}

    def get_roi_params(w: int, h: int) -> tuple[int, int, int, int, "np.ndarray"]:
        if (w, h) in scaled_cache:
            return scaled_cache[(w, h)]
        if (w, h) == (WATERMARK_REF_W, WATERMARK_REF_H):
            res = (WATERMARK_X0, WATERMARK_Y0, mw, mh, alpha_ref)
        else:
            sx, sy = w / WATERMARK_REF_W, h / WATERMARK_REF_H
            x0 = int(round(WATERMARK_X0 * sx))
            y0 = int(round(WATERMARK_Y0 * sy))
            tw = max(1, int(round(mw * sx)))
            th = max(1, int(round(mh * sy)))
            yy = (np.linspace(0, mh - 1, th)).astype(int)
            xx = (np.linspace(0, mw - 1, tw)).astype(int)
            res = (x0, y0, tw, th, alpha_ref[np.ix_(yy, xx)])
        scaled_cache[(w, h)] = res
        return res

    def process_one(item: tuple[int, Path, float]) -> tuple[Path, float]:
        i, img_path, duration = item
        if img_path.suffix.lower() in VIDEO_EXTENSIONS:
            return img_path, duration
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            arr = np.asarray(rgb, dtype=np.float32).copy()

        h, w, _ = arr.shape
        x0, y0, tw, th, alpha = get_roi_params(w, h)
        if y0 + th <= h and x0 + tw <= w:
            roi = arr[y0 : y0 + th, x0 : x0 + tw]
            a3 = alpha[:, :, None]
            arr[y0 : y0 + th, x0 : x0 + tw] = np.clip((roi - 255.0 * a3) / (1.0 - a3), 0.0, 255.0)

        out_path = cleaned_dir / f"{i:04d}.png"
        Image.fromarray(arr.astype(np.uint8), mode="RGB").save(out_path, format="PNG", compress_level=1)
        return out_path, duration

    workers = min(8, os.cpu_count() or 4)
    tasks = [(i, p, d) for i, (p, d) in enumerate(timeline)]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(process_one, tasks))


def validate_prompts_file(prompts_path: Path, slides: list[Slide]) -> None:
    """Check that image prompt timestamps match the slide sequence and warn on mismatches."""
    if not prompts_path.is_file():
        print(f"Warning: prompts file not found: {prompts_path}", file=sys.stderr)
        return
    prompt_times: list[float] = []
    for line in prompts_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^\s*\[(\d{2}):(\d{2})\]", line)
        if m:
            prompt_times.append(float(int(m.group(1)) * 60 + int(m.group(2))))
    if not prompt_times:
        print(f"Warning: no [MM:SS] timestamps found in {prompts_path.name}", file=sys.stderr)
        return
    slide_times = [s.start_sec for s in slides]
    if len(prompt_times) != len(slide_times):
        print(
            f"Warning: prompts count ({len(prompt_times)}) != images count ({len(slide_times)})",
            file=sys.stderr,
        )
    else:
        diffs = sum(1 for a, b in zip(prompt_times, slide_times) if abs(a - b) > 0.5)
        if diffs:
            print(f"Warning: {diffs} timestamp mismatch(es) between prompts and image filenames.", file=sys.stderr)
        else:
            print(f"Prompts verified: {len(prompt_times)} timestamps match images 100%.")


def _normalize_mixed_concat_images(
    timeline: list[tuple[Path, float]], work_dir: Path
) -> list[tuple[Path, float]]:
    """Ensure all slides in static ffconcat share one image codec/format to prevent FFmpeg exit 69."""
    from collections import Counter
    from PIL import Image
    exts = Counter(p.suffix.lower() for p, _ in timeline)
    if len(exts) <= 1:
        return timeline
    target_ext = exts.most_common(1)[0][0]
    if target_ext not in {".webp", ".png", ".jpg", ".jpeg"}:
        target_ext = ".png"
    pil_fmt = "WEBP" if target_ext == ".webp" else ("JPEG" if target_ext in {".jpg", ".jpeg"} else "PNG")
    norm_dir = work_dir / "norm_images"
    norm_dir.mkdir(parents=True, exist_ok=True)
    out: list[tuple[Path, float]] = []
    converted = 0
    for idx, (p, dur) in enumerate(timeline):
        if p.suffix.lower() == target_ext:
            out.append((p, dur))
            continue
        dst = norm_dir / f"{idx:04d}_{p.stem}{target_ext}"
        with Image.open(p) as im:
            im.convert("RGB").save(dst, format=pil_fmt, quality=95)
        out.append((dst, dur))
        converted += 1
    if converted:
        print(f"Normalized {converted} mixed-format slide(s) to {target_ext} for ffconcat compatibility.")
    return out


def write_concat_file(timeline: list[tuple[Path, float]], target: Path) -> None:
    """Write an ffconcat v1.0 manifest with exact per-slide durations."""
    lines = ["ffconcat version 1.0"]
    for img_path, duration in timeline:
        escaped = escape_concat_path(img_path)
        lines.append(f"file '{escaped}'")
        lines.append(f"duration {duration:.6f}")
    # FFmpeg concat demuxer requires repeating the final file without duration.
    lines.append(f"file '{escape_concat_path(timeline[-1][0])}'")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_srt_timestamp(seconds: float) -> str:
    """Format seconds as HH:MM:SS,mmm for SRT subtitles."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def wrap_subtitle_text(text: str, max_line_chars: int = 42) -> str:
    """Wrap a subtitle cue into at most two balanced lines when it exceeds max_line_chars."""
    clean = " ".join(text.strip().split())
    if len(clean) <= max_line_chars:
        return clean
    words = clean.split(" ")
    mid = len(clean) / 2
    best_idx = 1
    best_diff = float("inf")
    running = 0
    for i, word in enumerate(words[:-1], start=1):
        running += len(word) + (1 if i > 1 else 0)
        diff = abs(running - mid)
        if diff < best_diff:
            best_diff = diff
            best_idx = i
    line1 = " ".join(words[:best_idx])
    line2 = " ".join(words[best_idx:])
    return f"{line1}\n{line2}"


PROMPT_STOPWORDS = {
    "I", "A", "An", "The", "In", "On", "At", "To", "Of", "For", "And", "But", "Or",
    "If", "It", "Is", "As", "By", "So", "Yet", "No", "Not", "You", "Your", "They",
    "Their", "There", "This", "That", "These", "Those", "When", "Where", "What",
    "Why", "How", "Even", "Most", "Many", "Some", "Each", "More", "Much", "One",
    "Two", "Three", "Today", "Now", "Then", "Here", "All", "Just", "Only", "Still",
    "Think", "Picture", "Across", "Around", "Without", "Inside", "Outside",
}


def build_whisper_prompt(script_path: Path | None) -> str | None:
    """Extract proper nouns, numbers, hyphenated, and ALL-CAPS terms from script_path."""
    if script_path is None or not script_path.is_file():
        return None
    text = script_path.read_text(encoding="utf-8", errors="ignore")
    seen: list[str] = []

    def add_token(tok: str) -> None:
        cleaned = tok.strip(".,!?;:\"'()[]")
        if not cleaned or cleaned in PROMPT_STOPWORDS or cleaned in seen:
            return
        seen.append(cleaned)

    # 1. Words with digits, hyphens, or ALL-CAPS (2+ chars).
    for tok in re.findall(r"\b(?:[A-Z0-9]{2,}|[A-Za-z0-9]+-[A-Za-z0-9-]+|[A-Za-z]*\d+[A-Za-z0-9]*)\b", text):
        add_token(tok)
        if len(seen) >= 60:
            return ", ".join(seen)

    # 2. Capitalized words NOT at the start of a sentence.
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        words = sentence.strip().split()
        for tok in words[1:]:
            if re.match(r"^[A-Z][a-zA-Z'-]+", tok):
                add_token(tok)
                if len(seen) >= 60:
                    return ", ".join(seen)

    return ", ".join(seen) if seen else None


def load_audio_16k_mono(audio_path: Path) -> "np.ndarray":
    """Decode audio_path to a 16 kHz mono float32 numpy array using ffmpeg."""
    import numpy as np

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
        "pipe:1",
    ]
    result = subprocess.run(cmd, capture_output=True, check=True, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    return np.frombuffer(result.stdout, dtype=np.float32)


def split_into_cues(
    words: list[dict[str, float | str]],
    max_line_chars: int = 42,
    max_lines: int = 2,
    max_duration: float = 5.0,
) -> list[tuple[float, float, str]]:
    """Group word-level timestamps into cues of at most 2 lines x 42 chars and 5.0s."""
    cues: list[tuple[float, float, str]] = []
    buf_words: list[str] = []
    cue_start: float | None = None
    cue_end: float = 0.0

    def fits_limits(candidate_words: list[str]) -> bool:
        wrapped = wrap_subtitle_text(" ".join(candidate_words), max_line_chars=max_line_chars)
        lines = wrapped.split("\n")
        return len(lines) <= max_lines and all(len(line) <= max_line_chars for line in lines)

    def flush() -> None:
        nonlocal buf_words, cue_start, cue_end
        if buf_words and cue_start is not None:
            wrapped = wrap_subtitle_text(" ".join(buf_words), max_line_chars=max_line_chars)
            cues.append((cue_start, cue_end, wrapped))
        buf_words = []
        cue_start = None

    for w in words:
        token = str(w["word"]).strip()
        if not token:
            continue
        w_start = float(w["start"])
        w_end = float(w["end"])
        if cue_start is None:
            cue_start = w_start

        candidate = buf_words + [token]
        projected_dur = w_end - cue_start
        if buf_words and (projected_dur > max_duration or not fits_limits(candidate)):
            flush()
            cue_start = w_start

        buf_words.append(token)
        cue_end = w_end

        if token[-1] in ".?!" or (token[-1] in ",;:" and len(" ".join(buf_words)) >= max_line_chars):
            flush()

    flush()
    return cues


def get_transcript_cache_path(output_path: Path) -> Path:
    """Return the sidecar transcript JSON path next to output_path."""
    return Path(f"{output_path}.transcript.json")


def load_or_transcribe_words(
    audio_path: Path,
    transcript_path: Path,
    model_name: str = "small.en",
    language: str = "en",
    script_path: Path | None = None,
) -> list[dict[str, float | str]]:
    """Load cached word timestamps from JSON if audio is unchanged, else run Whisper."""
    stat = audio_path.stat()
    audio_size = stat.st_size
    audio_mtime = stat.st_mtime

    if transcript_path.is_file():
        try:
            cached = json.loads(transcript_path.read_text(encoding="utf-8"))
            if (
                cached.get("audio_size") == audio_size
                and cached.get("audio_mtime") == audio_mtime
                and cached.get("language") == language
                and isinstance(cached.get("words"), list)
            ):
                print(f"Using cached transcript: {transcript_path.name}")
                return cached["words"]
        except (json.JSONDecodeError, OSError):
            pass

    from faster_whisper import WhisperModel

    effective_model = model_name
    if language != "en" and effective_model.endswith(".en"):
        effective_model = effective_model[:-3]

    audio_array = load_audio_16k_mono(audio_path)
    cpu_threads = max(1, os.cpu_count() or 4)
    model = WhisperModel(effective_model, device="cpu", compute_type="int8", cpu_threads=cpu_threads)
    prompt = build_whisper_prompt(script_path)
    try:
        from faster_whisper import BatchedInferencePipeline

        batched = BatchedInferencePipeline(model=model)
        segments, _info = batched.transcribe(
            audio_array,
            batch_size=8,
            language=language,
            beam_size=1,
            best_of=1,
            vad_filter=True,
            word_timestamps=True,
            condition_on_previous_text=False,
            initial_prompt=prompt,
        )
    except Exception:
        segments, _info = model.transcribe(
            audio_array,
            language=language,
            beam_size=1,
            best_of=1,
            vad_filter=True,
            word_timestamps=True,
            condition_on_previous_text=False,
            initial_prompt=prompt,
        )

    words: list[dict[str, float | str]] = []
    for seg in segments:
        seg_words = getattr(seg, "words", None) or []
        if seg_words:
            for w in seg_words:
                tok = w.word.strip()
                if tok:
                    words.append({"start": float(w.start), "end": float(w.end), "word": tok})
        else:
            tok = seg.text.strip()
            if tok:
                words.append({"start": float(seg.start), "end": float(seg.end), "word": tok})

    payload = {
        "audio_size": audio_size,
        "audio_mtime": audio_mtime,
        "language": language,
        "model": effective_model,
        "words": words,
    }
    transcript_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return words


def generate_srt(
    audio_path: Path,
    srt_path: Path,
    transcript_path: Path,
    model_name: str = "small.en",
    language: str = "en",
    script_path: Path | None = None,
) -> int:
    """Transcribe audio_path (or load cached transcript) and write an SRT file."""
    words = load_or_transcribe_words(
        audio_path=audio_path,
        transcript_path=transcript_path,
        model_name=model_name,
        language=language,
        script_path=script_path,
    )
    cues: list[str] = []
    for idx, (start_sec, end_sec, text) in enumerate(split_into_cues(words), start=1):
        if not text:
            continue
        start = format_srt_timestamp(start_sec)
        end = format_srt_timestamp(end_sec)
        cues.append(f"{idx}\n{start} --> {end}\n{text}\n")

    srt_path.write_text("\n".join(cues), encoding="utf-8")
    return len(cues)


def format_mmss(seconds: float) -> str:
    """Format seconds as [MM:SS.ss] for human-readable reports."""
    mins, secs = divmod(max(0.0, seconds), 60.0)
    return f"[{int(mins):02d}:{secs:05.2f}]"


def average_hash(path: Path, size: int = 16) -> str:
    """Compute a 16x16 grayscale average hash bitstring using Pillow."""
    import io
    from PIL import Image

    if path.suffix.lower() in VIDEO_EXTENSIONS:
        res = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", "0.5", "-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            creationflags=_NO_WINDOW,
        )
        if res.returncode == 0 and res.stdout:
            with Image.open(io.BytesIO(res.stdout)) as img:
                gray = img.convert("L").resize((size, size), Image.Resampling.BILINEAR)
                pixels = list(gray.get_flattened_data() if hasattr(gray, "get_flattened_data") else gray.getdata())
            mean_val = sum(pixels) / len(pixels)
            return "".join("1" if p >= mean_val else "0" for p in pixels)
        # Fallback: alternating bits keyed by filename so distinct videos never collide
        seed = sum(ord(c) for c in path.name)
        return "".join("1" if (i + seed) % 2 == 0 else "0" for i in range(size * size))

    with Image.open(path) as img:
        gray = img.convert("L").resize((size, size), Image.Resampling.BILINEAR)
        pixels = list(gray.get_flattened_data() if hasattr(gray, "get_flattened_data") else gray.getdata())
    mean_val = sum(pixels) / len(pixels)
    return "".join("1" if p >= mean_val else "0" for p in pixels)


def hamming_distance(hash_a: str, hash_b: str) -> int:
    """Return the Hamming distance between two equal-length bitstrings."""
    return sum(a != b for a, b in zip(hash_a, hash_b))


def find_short_slides(
    timeline: list[tuple[Path, float]],
    min_duration: float,
) -> list[tuple[int, Path, float, float]]:
    """Return (index, path, start_sec, duration) for slides shorter than min_duration."""
    short: list[tuple[int, Path, float, float]] = []
    cursor = 0.0
    for idx, (path, dur) in enumerate(timeline):
        if dur < min_duration:
            short.append((idx, path, cursor, dur))
        cursor += dur
    return short


def merge_short_slides(
    timeline: list[tuple[Path, float]],
    min_duration: float,
) -> list[tuple[Path, float]]:
    """Merge slides shorter than min_duration into the preceding slide."""
    if not timeline:
        return timeline
    merged: list[tuple[Path, float]] = [timeline[0]]
    for path, dur in timeline[1:]:
        if dur < min_duration:
            prev_path, prev_dur = merged[-1]
            merged[-1] = (prev_path, prev_dur + dur)
        else:
            merged.append((path, dur))
    return merged


def find_duplicate_slides(
    timeline: list[tuple[Path, float]],
    dup_threshold: int,
) -> list[tuple[int, Path, Path, float, int]]:
    """Return consecutive slide pairs whose average_hash Hamming distance <= dup_threshold."""
    if len(timeline) < 2:
        return []
    hashes = [average_hash(path) for path, _ in timeline]
    dups: list[tuple[int, Path, Path, float, int]] = []
    cursor = timeline[0][1]
    for idx in range(1, len(timeline)):
        dist = hamming_distance(hashes[idx - 1], hashes[idx])
        if dist <= dup_threshold:
            dups.append((idx, timeline[idx - 1][0], timeline[idx][0], cursor, dist))
        cursor += timeline[idx][1]
    return dups


def merge_duplicate_slides(
    timeline: list[tuple[Path, float]],
    dup_threshold: int,
) -> list[tuple[Path, float]]:
    """Drop the second slide in consecutive near-duplicate pairs, extending the first."""
    if len(timeline) < 2:
        return timeline
    hashes = [average_hash(path) for path, _ in timeline]
    merged: list[tuple[Path, float]] = [timeline[0]]
    last_kept_hash = hashes[0]
    for idx in range(1, len(timeline)):
        path, dur = timeline[idx]
        if hamming_distance(last_kept_hash, hashes[idx]) <= dup_threshold:
            prev_path, prev_dur = merged[-1]
            merged[-1] = (prev_path, prev_dur + dur)
        else:
            merged.append((path, dur))
            last_kept_hash = hashes[idx]
    return merged


def extract_speech_pauses(words: list[dict[str, float | str]]) -> list[float]:
    """Return midpoints of pauses between consecutive subtitle cues."""
    cues = split_into_cues(words)
    pauses: list[float] = []
    for ( _s1, e1, _t1), (s2, _e2, _t2) in zip(cues, cues[1:]):
        if s2 >= e1:
            pauses.append((e1 + s2) / 2.0)
    return pauses


def snap_timeline_to_speech(
    timeline: list[tuple[Path, float]],
    pauses: list[float],
    snap_window: float,
) -> tuple[list[tuple[Path, float]], list[tuple[Path, float, float]]]:
    """Snap slide start times within +-snap_window to the nearest speech pause midpoint."""
    if len(timeline) < 2 or not pauses:
        return timeline, []

    total_dur = sum(d for _, d in timeline)
    starts: list[float] = []
    cursor = 0.0
    for _, dur in timeline:
        starts.append(cursor)
        cursor += dur

    new_starts = list(starts)
    changes: list[tuple[Path, float, float]] = []
    for i in range(1, len(starts)):
        orig = starts[i]
        candidates = [p for p in pauses if abs(p - orig) <= snap_window]
        if not candidates:
            continue
        best = min(candidates, key=lambda p: abs(p - orig))
        min_allowed = new_starts[i - 1] + 0.1
        max_allowed = (starts[i + 1] - 0.1) if i + 1 < len(starts) else (total_dur - 0.1)
        if min_allowed < best < max_allowed and abs(best - orig) > 1e-3:
            new_starts[i] = best
            changes.append((timeline[i][0], orig, best))

    snapped: list[tuple[Path, float]] = []
    for i, (path, _) in enumerate(timeline):
        end_t = new_starts[i + 1] if i + 1 < len(new_starts) else total_dur
        snapped.append((path, end_t - new_starts[i]))
    return snapped, changes


def run_lint_report(
    timeline: list[tuple[Path, float]],
    min_duration: float,
    dup_threshold: int,
    pauses: list[float] | None,
    snap_window: float,
) -> None:
    """Print short-scene, near-duplicate, and speech-snap reports for the timeline."""
    short = find_short_slides(timeline, min_duration)
    print(f"\n[LINT 1] Short slides (< {min_duration:.2f}s): {len(short)}")
    for _idx, path, start_s, dur in short:
        print(f"  - {format_mmss(start_s)} {path.name}: {dur:.2f}s")

    dups = find_duplicate_slides(timeline, dup_threshold)
    print(f"\n[LINT 2] Consecutive near-duplicates (Hamming <= {dup_threshold}): {len(dups)}")
    for _idx, prev_p, curr_p, start_s, dist in dups:
        print(f"  - {format_mmss(start_s)} dist={dist}: {prev_p.name} -> {curr_p.name}")

    if pauses is not None:
        _, changes = snap_timeline_to_speech(timeline, pauses, snap_window)
        print(f"\n[LINT 3] Cut points snappable to speech pauses (+-{snap_window:.2f}s): {len(changes)}")
        for path, before, after in changes:
            print(f"  - {path.name}: {before:.2f}s -> {after:.2f}s ({after - before:+.2f}s)")
    else:
        print("\n[LINT 3] Speech pauses: skipped (no transcript JSON found; run --srt-only first).")


def build_video_filter(
    fps: int,
    resolution: str,
    hardsub_srt: Path | None = None,
    sub_size: int = 16,
) -> str:
    """Build the FFmpeg video filter chain."""
    filters: list[str] = []
    width, height = 1920, 1080
    if resolution != "source":
        width_str, height_str = resolution.lower().split("x", maxsplit=1)
        width, height = int(width_str), int(height_str)
        filters.append(
            f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos:out_color_matrix=bt709"
        )
        filters.append(f"crop={width}:{height}")
        filters.append("setsar=1")
    filters.append(f"fps={fps}")
    if hardsub_srt is not None:
        # FFmpeg subtitles filter requires escaping colons and backslashes on Windows.
        escaped_srt = hardsub_srt.resolve().as_posix().replace(":", r"\:").replace("'", r"\'")
        margin_v = max(20, int(round(height * 0.04)))
        orig_opt = f":original_size={width}x{height}" if resolution != "source" else ""
        filters.append(
            f"subtitles='{escaped_srt}'{orig_opt}:force_style='FontSize={sub_size},OutlineColour=&H80000000,BorderStyle=3,Outline=1,MarginV={margin_v}'"
        )
    filters.append("setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709")
    filters.append("format=yuv420p")
    return ",".join(filters)


def trim_timeline(timeline: list[tuple[Path, float]], limit_seconds: float) -> list[tuple[Path, float]]:
    """Trim timeline to at most limit_seconds for quick test renders."""
    trimmed: list[tuple[Path, float]] = []
    remaining = limit_seconds
    for path, dur in timeline:
        if remaining <= 0:
            break
        take = min(dur, remaining)
        if take > 0:
            trimmed.append((path, take))
        remaining -= take
    return trimmed


def parse_resolution(resolution: str, sample_image: Path | None = None) -> tuple[int, int]:
    """Parse WxH resolution string or probe sample_image when resolution == 'source'."""
    if resolution != "source":
        w_str, h_str = resolution.lower().split("x", maxsplit=1)
        return int(w_str), int(h_str)
    if sample_image is not None and sample_image.suffix.lower() not in VIDEO_EXTENSIONS:
        from PIL import Image

        with Image.open(sample_image) as img:
            return img.size
    return 1920, 1080


def detect_video_encoder(preferred: str = "auto") -> str:
    """Return 'h264_qsv' when hardware QSV is available and requested, else 'libx264'."""
    if preferred == "libx264":
        return "libx264"
    if preferred in {"auto", "h264_qsv"}:
        res = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=0.05", "-c:v", "h264_qsv", "-f", "null", "-"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            creationflags=_NO_WINDOW,
        )
        if res.returncode == 0:
            return "h264_qsv"
    return "libx264"


def build_encoder_args(encoder: str, fps: int, preset: str, crf: int, stillimage: bool) -> list[str]:
    """Build FFmpeg H.264 encoder flags for libx264 or h264_qsv."""
    common = [
        "-g",
        str(fps * 2),
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
    ]
    if encoder == "h264_qsv":
        return ["-c:v", "h264_qsv", "-preset", "faster", "-global_quality", str(crf), "-look_ahead", "0", *common]
    tune = ["-tune", "stillimage"] if stillimage else []
    return ["-c:v", "libx264", *tune, "-preset", preset, "-crf", str(crf), *common]


XFADE_EFFECTS = ("slideleft", "slideright", "wipeleft", "smoothup", "fade", "slidedown")


def _generate_doodle_stickers(work_dir: Path, target_size: int = 180) -> dict[str, Path]:
    """Generate crisp hand-drawn flat doodle overlay stickers (transparent PNG) with Pillow."""
    from PIL import Image, ImageDraw, ImageFont

    sticker_dir = work_dir / "fx_stickers"
    sticker_dir.mkdir(parents=True, exist_ok=True)
    S = 256  # Render at 256px then downsample for crisp anti-aliased ink outlines
    out: dict[str, Path] = {}

    def _load_bold_font(sz: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        for fp in (r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\segoeuib.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
            if Path(fp).is_file():
                try:
                    return ImageFont.truetype(fp, sz)
                except Exception:
                    pass
        return ImageFont.load_default()

    # 1. Question badge (?)
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((18, 18, S - 18, S - 18), fill=(255, 230, 0, 245), outline=(20, 20, 20, 255), width=14)
    font = _load_bold_font(156)
    bb = d.textbbox((0, 0), "?", font=font)
    tx, ty = (S - (bb[2] - bb[0])) // 2 - bb[0], (S - (bb[3] - bb[1])) // 2 - bb[1] - 4
    d.text((tx, ty), "?", font=font, fill=(20, 20, 20, 255))
    pq = sticker_dir / "sticker_question.png"
    im.resize((target_size, target_size), Image.Resampling.LANCZOS).save(pq)
    out["question"] = pq

    # 2. Exclamation badge (!)
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((18, 18, S - 18, S - 18), fill=(224, 48, 43, 245), outline=(20, 20, 20, 255), width=14)
    bb = d.textbbox((0, 0), "!", font=font)
    tx, ty = (S - (bb[2] - bb[0])) // 2 - bb[0], (S - (bb[3] - bb[1])) // 2 - bb[1] - 4
    d.text((tx, ty), "!", font=font, fill=(255, 255, 255, 255))
    pb = sticker_dir / "sticker_bang.png"
    im.resize((target_size, target_size), Image.Resampling.LANCZOS).save(pb)
    out["bang"] = pb

    # 3. Bold Red X Stamp
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.line((44, 44, S - 44, S - 44), fill=(20, 20, 20, 255), width=46)
    d.line((S - 44, 44, 44, S - 44), fill=(20, 20, 20, 255), width=46)
    d.line((48, 48, S - 48, S - 48), fill=(224, 48, 43, 245), width=28)
    d.line((S - 48, 48, 48, S - 48), fill=(224, 48, 43, 245), width=28)
    px = sticker_dir / "sticker_red_x.png"
    im.resize((target_size, target_size), Image.Resampling.LANCZOS).save(px)
    out["red_x"] = px

    # 4. Comic Spark / Lightning Starburst
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = S // 2, S // 2
    pts = []
    for k in range(16):
        ang = k * (math.pi / 8.0) - math.pi / 2.0
        rad = 108 if k % 2 == 0 else 50
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    d.polygon(pts, fill=(255, 230, 0, 240), outline=(20, 20, 20, 255), width=10)
    ps = sticker_dir / "sticker_spark.png"
    im.resize((target_size, target_size), Image.Resampling.LANCZOS).save(ps)
    out["spark"] = ps

    return out


def _parse_slide_fx_map(
    timeline: list[tuple[Path, float]],
    script_path: Path | None,
) -> dict[int, tuple[str, bool]]:
    """Map slide indices to (sticker_kind, camera_shake) using timestamped script cues."""
    if not timeline or script_path is None or not script_path.is_file():
        return {}
    pat = re.compile(r"^\[(\d{2}):(\d{2})\]\s*(.+)$")
    lines: list[tuple[float, str]] = []
    for raw in script_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = pat.match(raw.strip())
        if m:
            lines.append((float(int(m.group(1)) * 60 + int(m.group(2))), m.group(3).strip()))
    if not lines:
        return {}

    wrong_re = re.compile(r"(không hề|sai bét|sai rồi|cú lừa|hiểu lầm|đừng|nope|wrong|myth|false|scam|hoax)", re.I)
    boom_re = re.compile(r"(toang|plot twist|trap|boom|shock|sập nguồn|đáng sợ|thảm hoạ|nguy hiểm|lừa)", re.I)
    q_re = re.compile(r"(\?|ủa|khoan|tại sao|vì sao|làm sao|rốt cuộc|why|how)", re.I)

    fx_map: dict[int, tuple[str, bool]] = {}
    t_acc = 0.0
    last_fx_t = -10.0
    for idx, (_, dur) in enumerate(timeline):
        s_start = t_acc
        s_end = t_acc + dur
        t_acc = s_end
        if dur < 1.8 or (s_start - last_fx_t) < 6.0:
            continue
        matched_txt = " ".join(txt for ts, txt in lines if s_start - 0.6 <= ts < s_end - 0.2)
        if not matched_txt:
            continue
        if wrong_re.search(matched_txt):
            fx_map[idx] = ("red_x", True)
            last_fx_t = s_start
        elif boom_re.search(matched_txt):
            fx_map[idx] = ("spark", True)
            last_fx_t = s_start
        elif q_re.search(matched_txt):
            fx_map[idx] = ("question", False)
            last_fx_t = s_start
        elif "!" in matched_txt and idx > 0:
            fx_map[idx] = ("bang", False)
            last_fx_t = s_start
    return fx_map


_HOST_POSE_FILES = {
    "idle_blink": "idle_blink.mp4",
    "talk_explain": "talk_explain.mp4",
    "point_up": "point_up.mp4",
    "shrug": "shrug.mp4",
    "shock_hands": "shock_hands.mp4",
    "thinking_chin": "thinking_chin.mp4",
    "facepalm": "facepalm.mp4",
    "laugh_hard": "laugh_hard.mp4",
    "smug_grin": "smug_grin.mp4",
    "sweat_nervous": "sweat_nervous.mp4",
}


def _pick_host_pose(text: str, slide_idx: int, available: set[str]) -> str | None:
    """Choose the best animated host gesture (10-pose library) for a script beat."""
    if not available:
        return None
    t = text.lower()
    checks = [
        ("facepalm", r"\b(bó tay|chán|ngớ ngẩn|sai lầm ngớ|thất bại|quê|độn thổ|đập trán|ngại|dở khóc)\b"),
        ("laugh_hard", r"\b(buồn cười|hài hước|cười|troll|đùa|ảo thật|bá đạo|mắc cười)\b"),
        ("sweat_nervous", r"\b(áp lực|căng thẳng|deadline|lo lắng|kiệt sức|mệt|sợ|run|hơi căng|nguy hiểm|thiếu ngủ)\b"),
        ("smug_grin", r"\b(chuẩn rồi|mẹo|đơn giản|dễ ợt|xịn|đỉnh|thắng|ngon lành|dễ thương|tự tin)\b"),
        ("shock_hands", r"(toang|sập nguồn|thảm hoạ|giật mình|cú lừa|sai bét|đáng sợ|ghê|rợn|choáng|sốc|shock|boom|không thể tin)"),
        ("shrug", r"(ủa|sao lại|chẳng hiểu|vô lý|nghe quen|lạ đời|thật ra|tự nhiên|tưởng thế)"),
        ("point_up", r"(bí mật|số một|số hai|thứ nhất|thứ hai|chìa khoá|quan trọng|nhớ nhé|túm lại|kết luận|hoá ra|đúng rồi|sự thật)"),
        ("thinking_chin", r"(\?|khoan|tại sao|vì sao|làm sao|liệu|thử nghĩ|rốt cuộc)"),
        ("talk_explain", r"(.+)"),
    ]
    for pose, pattern in checks:
        if pose in available and re.search(pattern, t):
            return pose
    if slide_idx == 0 and "idle_blink" in available:
        return "idle_blink"
    return sorted(available)[0]


def _parse_slide_host_map(
    timeline: list[tuple[Path, float]],
    script_path: Path | None,
    host_pack_dir: Path | None,
    prompts_path: Path | None = None,
) -> dict[int, tuple[Path, str]]:
    """Map selected key slides (~22-28% cadence) to (host_clip_path, corner 'left'|'right').

    When prompts_path is provided, avoids overlaying the mini-host on slides that already
    depict the red-haired narrator so two copies of the same character don't appear together.
    """
    if not timeline or host_pack_dir is None or not host_pack_dir.is_dir():
        return {}
    pose_paths: dict[str, Path] = {}
    for pose, fname in _HOST_POSE_FILES.items():
        cand = host_pack_dir / fname
        if cand.is_file():
            pose_paths[pose] = cand
    if not pose_paths:
        return {}

    lines: list[tuple[float, str]] = []
    if script_path is not None and script_path.is_file():
        pat = re.compile(r"^\[(\d{2}):(\d{2})\]\s*(.+)$")
        for raw in script_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = pat.match(raw.strip())
            if m:
                lines.append((float(int(m.group(1)) * 60 + int(m.group(2))), m.group(3).strip()))

    # Detect which slides already contain the red-haired narrator in their image prompt
    prompt_has_host: list[bool] = []
    if prompts_path is not None and prompts_path.is_file():
        host_marker_re = re.compile(r"(spiky bright red hair|red-haired|oversized round black-rimmed glasses)", re.I)
        for raw in prompts_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = raw.strip()
            if re.match(r"^\[\d{2}:\d{2}\]", s):
                prompt_has_host.append(bool(host_marker_re.search(s)))
    # Only enforce host-free filtering when at least 15% of slides are actually host-free
    host_free_ratio = (
        sum(1 for h in prompt_has_host if not h) / len(prompt_has_host)
        if prompt_has_host
        else 0.0
    )
    enforce_host_free = host_free_ratio >= 0.15

    host_map: dict[int, tuple[Path, str]] = {}
    available = set(pose_paths.keys())
    strong_poses = {
        "shock_hands", "shrug", "point_up", "thinking_chin",
        "facepalm", "laugh_hard", "smug_grin", "sweat_nervous",
    }
    t_acc = 0.0
    last_shown_t = -99.0
    last_pose: str | None = None
    shown_count = 0
    for idx, (slide_path, dur) in enumerate(timeline):
        s_start = t_acc
        s_end = t_acc + dur
        t_acc = s_end
        # Keep AI video clips unobstructed; require >= 1.8s slide so gesture reads cleanly
        if slide_path.suffix.lower() in VIDEO_EXTENSIONS or dur < 1.8:
            continue
        if enforce_host_free and idx < len(prompt_has_host) and prompt_has_host[idx]:
            continue
        matched_txt = " ".join(txt for ts, txt in lines if s_start - 0.6 <= ts < s_end - 0.2)
        pose = _pick_host_pose(matched_txt, idx, available)
        if not pose:
            continue

        is_hook_or_outro = (idx == 0) or (idx == len(timeline) - 1)
        gap = s_start - last_shown_t
        show = False
        if is_hook_or_outro:
            show = True
        elif pose in strong_poses and gap >= 12.0:
            show = True
        elif gap >= 22.0:
            show = True
        if not show:
            continue

        # Avoid repeating identical gesture back-to-back when other poses exist
        if pose == last_pose and len(available) > 1:
            alt_order = [
                "talk_explain", "point_up", "smug_grin", "thinking_chin",
                "shrug", "laugh_hard", "sweat_nervous", "facepalm", "idle_blink", "shock_hands",
            ]
            for alt in alt_order:
                if alt in available and alt != last_pose:
                    pose = alt
                    break

        corner = "left" if (shown_count % 2 == 0) else "right"
        host_map[idx] = (pose_paths[pose], corner)
        last_shown_t = s_start
        last_pose = pose
        shown_count += 1
    return host_map


def _parse_meme_cue_times(script_path: Path | None) -> list[tuple[float, str]]:
    """Detect comedic punchline timestamps from timestamped_script_*.txt."""
    if script_path is None or not script_path.is_file():
        return []
    cues: list[tuple[float, str]] = []
    pat = re.compile(r"^\[(\d{2}):(\d{2})\]\s*(.+)$")
    strong_re = re.compile(
        r"(\?!|!\?|toang|plot twist|spoiler|bất ngờ|giật mình|ối|ủa|khoan|shock|oops|wtf|nope|trap|boom)",
        re.IGNORECASE,
    )
    for line in script_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = pat.match(line.strip())
        if not m:
            continue
        sec = int(m.group(1)) * 60 + int(m.group(2))
        txt = m.group(3).strip()
        if strong_re.search(txt):
            cues.append((float(sec), "boom" if re.search(r"toang|plot twist|trap|boom|shock|lừa", txt, re.I) else "boing"))
        elif txt.endswith("!") and sec >= 3:
            cues.append((float(sec), "ding"))
    return cues


def generate_sfx_track(
    transition_times: list[float],
    total_duration: float,
    out_wav: Path,
    sfx_db: float = -22.0,
    script_path: Path | None = None,
    meme_sfx: bool = False,
) -> Path | None:
    """Synthesize subtle pop/whoosh transition SFX and optional punchline meme SFX into a 48kHz WAV."""
    meme_cues = _parse_meme_cue_times(script_path) if meme_sfx else []
    if (not transition_times and not meme_cues) or total_duration <= 0.5:
        return None
    import numpy as np

    sr = 48000
    n_total = int(round(total_duration * sr))
    track = np.zeros(n_total, dtype=np.float32)

    # Soft bubble pop (~75ms)
    n_pop = int(0.075 * sr)
    tp = np.arange(n_pop, dtype=np.float32) / sr
    freq = 240.0 + 320.0 * (tp / 0.075)
    pop_wave = np.sin(2.0 * np.pi * np.cumsum(freq) / sr) * np.exp(-tp * 42.0) * np.hanning(n_pop)

    # Soft airy whoosh (~180ms)
    n_whoosh = int(0.18 * sr)
    rng = np.random.default_rng(42)
    noise = rng.normal(0.0, 0.35, n_whoosh).astype(np.float32)
    kernel = np.ones(24, dtype=np.float32) / 24.0
    whoosh_wave = np.convolve(noise, kernel, mode="same") * np.hanning(n_whoosh)

    gain = float(10.0 ** (sfx_db / 20.0))
    last_t = -10.0
    for idx, t in enumerate(transition_times):
        if t < 0.3 or t > total_duration - 0.5 or (t - last_t) < 2.2:
            continue
        last_t = t
        sfx = pop_wave if (idx % 2 == 0) else whoosh_wave
        start = max(0, int(round((t - 0.03) * sr)))
        end = min(n_total, start + len(sfx))
        if end > start:
            track[start:end] += sfx[: end - start] * gain

    if meme_cues:
        # Comedic boing (~240ms)
        nb = int(0.24 * sr)
        tb = np.arange(nb, dtype=np.float32) / sr
        f_boing = 290.0 + 220.0 * np.sin(2 * np.pi * 16.0 * tb) * np.exp(-tb * 7.0)
        boing_wave = np.sin(2.0 * np.pi * np.cumsum(f_boing) / sr) * np.exp(-tb * 8.0) * np.hanning(nb)
        # Soft bass thump ("vine boom" style, ~320ms)
        nm = int(0.32 * sr)
        tm = np.arange(nm, dtype=np.float32) / sr
        f_boom = 135.0 * np.exp(-tm * 7.5) + 46.0
        boom_wave = np.sin(2.0 * np.pi * np.cumsum(f_boom) / sr) * np.exp(-tm * 7.0) * np.hanning(nm)
        # Bright idea ding (~280ms)
        nd = int(0.28 * sr)
        td = np.arange(nd, dtype=np.float32) / sr
        ding_wave = (0.7 * np.sin(2 * np.pi * 1046.5 * td) + 0.3 * np.sin(2 * np.pi * 1567.98 * td)) * np.exp(-td * 11.0) * np.hanning(nd)

        meme_gain = float(10.0 ** ((sfx_db + 3.0) / 20.0))
        last_meme_t = -20.0
        for t, kind in meme_cues:
            if t < 1.0 or t > total_duration - 0.8 or (t - last_meme_t) < 6.5:
                continue
            last_meme_t = t
            wave_arr = boom_wave if kind == "boom" else (boing_wave if kind == "boing" else ding_wave)
            start = max(0, int(round(t * sr)))
            end = min(n_total, start + len(wave_arr))
            if end > start:
                track[start:end] += wave_arr[: end - start] * meme_gain

    pcm16 = (np.clip(track, -0.95, 0.95) * 32767.0).astype("<i2")
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    return out_wav


def _apply_xfade_chunks(
    seg_paths: list[Path],
    seg_durs: list[float],
    work_dir: Path,
    fps: int,
    preset: str,
    crf: int,
    encoder: str,
    transition_sec: float,
    chunk_size: int = 8,
) -> list[Path]:
    """Combine segments in chunks with FFmpeg xfade transitions while keeping exact timing."""
    if transition_sec <= 0 or len(seg_paths) <= 1:
        return seg_paths

    chunk_dir = work_dir / "xfade_chunks"
    chunk_dir.mkdir(parents=True, exist_ok=True)
    enc_args = build_encoder_args(encoder, fps, preset, crf, stillimage=False)

    chunks: list[tuple[int, list[Path], list[float]]] = []
    for start in range(0, len(seg_paths), chunk_size):
        end = min(len(seg_paths), start + chunk_size)
        chunks.append((len(chunks), seg_paths[start:end], seg_durs[start:end]))

    def _run_chunk(item: tuple[int, list[Path], list[float]]) -> Path:
        cidx, cpaths, cdurs = item
        if len(cpaths) == 1:
            return cpaths[0]
        out_p = chunk_dir / f"chunk_{cidx:04d}.mp4"
        cmd: list[str] = ["ffmpeg", "-y", "-v", "error"]
        for cp in cpaths:
            cmd.extend(["-i", str(cp)])
        fc_parts: list[str] = []
        cur_label = "[0:v]"
        acc_dur = cdurs[0]
        for j in range(1, len(cpaths)):
            effect = XFADE_EFFECTS[(cidx * chunk_size + j - 1) % len(XFADE_EFFECTS)]
            offset = max(0.0, acc_dur - transition_sec)
            out_label = f"[vx{j}]" if j < len(cpaths) - 1 else "[vout]"
            fc_parts.append(
                f"{cur_label}[{j}:v]xfade=transition={effect}:duration={transition_sec:.3f}:offset={offset:.6f}{out_label}"
            )
            cur_label = out_label
            acc_dur = offset + cdurs[j]
        cmd.extend([
            "-filter_complex", ";".join(fc_parts),
            "-map", "[vout]",
            "-pix_fmt", "yuv420p",
            *enc_args, "-an", str(out_p),
        ])
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
        return out_p

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(_run_chunk, chunks))


def render_zoom_segments(
    timeline: list[tuple[Path, float]],
    work_dir: Path,
    fps: int,
    width: int,
    height: int,
    zoom_factor: float = 1.05,
    preset: str = "veryfast",
    crf: int = 20,
    encoder: str = "libx264",
    zoom_mode: bool = True,
    transition_sec: float = 0.0,
    dynamic_fx: bool = False,
    script_path: Path | None = None,
    host_pack_dir: Path | None = None,
    prompts_path: Path | None = None,
) -> Path:
    """Render each slide (still image or AI video clip) as a uniform MP4 segment in parallel."""
    seg_dir = work_dir / "zoom_segments"
    seg_dir.mkdir(parents=True, exist_ok=True)
    enc_args = build_encoder_args(encoder, fps, preset, crf, stillimage=False)
    fx_map: dict[int, tuple[str, bool]] = {}
    stickers: dict[str, Path] = {}
    if dynamic_fx:
        fx_map = _parse_slide_fx_map(timeline, script_path)
        if fx_map:
            stickers = _generate_doodle_stickers(work_dir, target_size=max(96, int(round(height * 0.16))))
    host_map: dict[int, tuple[Path, str]] = {}
    if host_pack_dir is not None and host_pack_dir.is_dir():
        host_map = _parse_slide_host_map(timeline, script_path, host_pack_dir, prompts_path=prompts_path)

    # Use a 3.0x oversampled canvas (5760x3240 for 1080p) so FFmpeg zoompan's integer x/y truncation
    # steps by <= 0.33px instead of ~1.0px, eliminating staircase jitter ("run run") on thin doodle lines!
    oversample = max(3.0, zoom_factor * 2.8)
    zw = int(round(width * oversample / 2.0)) * 2
    zh = int(round(height * oversample / 2.0)) * 2

    def _probe_clip_dur(clip_path: Path) -> float:
        try:
            res = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(clip_path)],
                capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW,
            )
            return float(res.stdout.strip())
        except Exception:
            return 0.0

    def render_one(item: tuple[int, Path, float]) -> Path:
        i, img_path, dur = item
        frames = max(1, int(round(dur * fps)))
        seg_dur = frames / fps
        seg_path = seg_dir / f"seg_{i:04d}.mp4"

        if img_path.suffix.lower() in VIDEO_EXTENSIONS:
            clip_dur = _probe_clip_dur(img_path)
            pad_filter = f",tpad=stop_mode=clone:stop_duration={max(0.2, seg_dur - clip_dur + 0.25):.3f}" if (0.0 < clip_dur < seg_dur) else ""
            vf = (
                f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=bicubic:out_color_matrix=bt709,"
                f"crop={width}:{height},fps={fps}{pad_filter},"
                f"setsar=1,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709,format=yuv420p"
            )
            cmd = [
                "ffmpeg", "-y", "-v", "error",
                "-i", str(img_path),
                "-vf", vf,
                "-t", f"{seg_dur:.6f}",
                *enc_args, "-an", str(seg_path),
            ]
            subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
            return seg_path

        if not zoom_mode or zoom_factor <= 1.0:
            vf = (
                f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=bicubic:out_color_matrix=bt709,"
                f"crop={width}:{height},"
                f"setsar=1,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709,format=yuv420p"
            )
            cmd = [
                "ffmpeg", "-y", "-v", "error",
                "-loop", "1", "-i", str(img_path),
                "-vf", vf,
                "-r", str(fps), "-t", f"{seg_dur:.6f}",
                *enc_args, "-an", str(seg_path),
            ]
            subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
            return seg_path

        denom = max(1, frames - 1)
        ease = f"(0.5-0.5*cos(PI*on/{denom}))"
        zf = max(1.03, zoom_factor)
        mode = i % 6
        if mode == 0:
            # Smooth cosine zoom-in
            z_expr = f"1.0+({zf - 1.0:.6f})*{ease}"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = "ih/2-(ih/zoom/2)"
        elif mode == 1:
            # Smooth cosine zoom-out
            z_expr = f"{zf:.6f}-({zf - 1.0:.6f})*{ease}"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = "ih/2-(ih/zoom/2)"
        elif mode == 2:
            # Smooth pan left-to-right
            z_expr = f"{zf:.6f}"
            x_expr = f"(iw-iw/zoom)*{ease}"
            y_expr = "ih/2-(ih/zoom/2)"
        elif mode == 3:
            # Smooth pan right-to-left
            z_expr = f"{zf:.6f}"
            x_expr = f"(iw-iw/zoom)*(1-{ease})"
            y_expr = "ih/2-(ih/zoom/2)"
        elif mode == 4:
            # Gentle diagonal drift (top-left -> bottom-right)
            z_expr = f"{zf:.6f}"
            x_expr = f"(iw-iw/zoom)*{ease}"
            y_expr = f"(ih-ih/zoom)*{ease}"
        else:
            # Crisp comic pop-in settle (first 0.35s) + gentle zoom-in
            pop_f = max(4, min(denom, int(round(0.35 * fps))))
            z_expr = f"if(lt(on,{pop_f}),{zf + 0.02:.6f}-({zf - 1.0 + 0.02:.6f})*on/{pop_f},1.0+({zf - 1.0:.6f})*(on-{pop_f})/max(1,{denom - pop_f}))"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = "ih/2-(ih/zoom/2)"

        fx_info = fx_map.get(i)
        sticker_kind, do_shake = fx_info if fx_info else ("", False)
        sticker_path = stickers.get(sticker_kind) if sticker_kind else None

        # Optional damped punchline camera shake (first ~0.24s) layered smoothly on 3.0x oversampled canvas
        if do_shake:
            shake_f = max(4, min(denom, int(round(0.24 * fps))))
            amp_x = round(max(4.0, width * 0.0045) * oversample, 1)
            amp_y = round(max(3.0, height * 0.0035) * oversample, 1)
            sh_x = f"if(lt(on,{shake_f}),{amp_x}*sin(on*2.3)*(1-on/{shake_f}),0)"
            sh_y = f"if(lt(on,{shake_f}),{amp_y}*cos(on*2.7)*(1-on/{shake_f}),0)"
            x_expr = f"clip(({x_expr})+({sh_x}),0,iw-iw/zoom)"
            y_expr = f"clip(({y_expr})+({sh_y}),0,ih-ih/zoom)"

        host_info = host_map.get(i)
        host_clip_path, host_corner = host_info if host_info else (None, "left")

        if (sticker_path and sticker_path.is_file()) or (host_clip_path and host_clip_path.is_file()):
            inputs: list[str] = ["-i", str(img_path)]
            fc_parts: list[str] = [
                f"[0:v]scale={zw}:{zh}:force_original_aspect_ratio=increase:flags=bicubic:out_color_matrix=bt709,"
                f"crop={zw}:{zh},"
                f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={width}x{height}:fps={fps}[bg0]"
            ]
            cur_v = "bg0"
            in_idx = 1

            if host_clip_path and host_clip_path.is_file():
                # Jump slightly into the action pose for expressive clips (skip initial resting smile)
                ss_offset = 0.0 if host_clip_path.stem == "idle_blink" else 1.2
                inputs.extend(["-ss", f"{ss_offset:.2f}", "-stream_loop", "-1", "-i", str(host_clip_path)])
                host_h = max(120, int(round(height * 0.36)))
                pad_hx = max(16, int(round(width * 0.02)))
                hx_expr = f"{pad_hx}" if host_corner == "left" else f"W-w-{pad_hx}"
                # Crop 864x720 centered at x=208 removes the Veo corner star while keeping full hand gestures.
                # colorkey in RGB space keeps chalk-white head/shirt & black outlines 100% solid opaque!
                fade_out_st = max(0.3, seg_dur - 0.20)
                flip_f = ",hflip" if host_corner == "right" else ""
                fc_parts.append(
                    f"[{in_idx}:v]format=rgb24,crop=864:720:208:0,"
                    f"colorkey=0x10D224:0.30:0.02,despill=type=green:mix=0.6{flip_f},"
                    f"scale=-2:{host_h}:flags=lanczos,fps={fps},format=rgba,"
                    f"fade=t=out:st={fade_out_st:.2f}:d=0.18:alpha=1[host]"
                )
                # Slight smooth pop-up entry in first 0.20s
                fc_parts.append(
                    f"[{cur_v}][host]overlay=x='{hx_expr}':y='H-h+if(lt(t,0.20),40*(1-t/0.20),0)':"
                    f"shortest=1:format=auto[bg1]"
                )
                cur_v = "bg1"
                in_idx += 1

            if sticker_path and sticker_path.is_file():
                inputs.extend(["-loop", "1", "-i", str(sticker_path)])
                end_t = min(max(0.8, seg_dur - 0.15), 1.35)
                pad_x = max(24, int(round(width * 0.035)))
                pad_y = max(24, int(round(height * 0.05)))
                fc_parts.append(f"[{in_idx}:v]format=rgba[st]")
                fc_parts.append(
                    f"[{cur_v}][st]overlay=x='W-w-{pad_x}':y='{pad_y}+if(lt(t,0.28),18*abs(sin((t-0.12)*18))*(1-(t-0.12)/0.16),0)':"
                    f"enable='between(t,0.12,{end_t:.2f})':format=auto[bg2]"
                )
                cur_v = "bg2"

            fc_parts.append(
                f"[{cur_v}]setsar=1,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709,format=yuv420p[vout]"
            )
            cmd = [
                "ffmpeg", "-y", "-v", "error",
                *inputs,
                "-filter_complex", ";".join(fc_parts),
                "-map", "[vout]",
                "-t", f"{seg_dur:.6f}",
                *enc_args, "-an", str(seg_path),
            ]
        else:
            vf = (
                f"scale={zw}:{zh}:force_original_aspect_ratio=increase:flags=bicubic:out_color_matrix=bt709,"
                f"crop={zw}:{zh},"
                f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={width}x{height}:fps={fps},"
                f"setsar=1,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709,format=yuv420p"
            )
            cmd = [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(img_path),
                "-vf",
                vf,
                "-t",
                f"{seg_dur:.6f}",
                *enc_args,
                "-an",
                str(seg_path),
            ]
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
        return seg_path

    workers = min(4, os.cpu_count() or 2)
    chunk_size = 8
    tasks: list[tuple[int, Path, float]] = []
    seg_durs: list[float] = []
    for i, (p, d) in enumerate(timeline):
        # Extend duration by transition_sec for segments that crossfade into the next clip in the same chunk
        is_chunk_tail = (i % chunk_size == chunk_size - 1) or (i == len(timeline) - 1)
        eff_dur = d + (transition_sec if (transition_sec > 0 and not is_chunk_tail and d > transition_sec + 0.1) else 0.0)
        eff_frames = max(1, int(round(eff_dur * fps)))
        seg_durs.append(eff_frames / fps)
        tasks.append((i, p, eff_dur))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        seg_paths = list(pool.map(render_one, tasks))

    if transition_sec > 0 and len(seg_paths) > 1:
        seg_paths = _apply_xfade_chunks(
            seg_paths=seg_paths,
            seg_durs=seg_durs,
            work_dir=work_dir,
            fps=fps,
            preset=preset,
            crf=crf,
            encoder=encoder,
            transition_sec=transition_sec,
            chunk_size=chunk_size,
        )

    concat_path = work_dir / "zoom_concat.txt"
    lines = ["ffconcat version 1.0"]
    for sp in seg_paths:
        lines.append(f"file '{escape_concat_path(sp)}'")
    concat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return concat_path


def render_video(
    concat_file: Path,
    audio_path: Path,
    output_path: Path,
    fps: int,
    resolution: str,
    preset: str,
    crf: int,
    total_duration: float,
    loudness: float = -14.0,
    hardsub_srt: Path | None = None,
    sub_size: int = 16,
    music_path: Path | None = None,
    music_db: float = -24.0,
    sfx_path: Path | None = None,
    zoom_mode: bool = False,
    limit_seconds: float | None = None,
    encoder: str = "libx264",
) -> None:
    """Invoke FFmpeg to render the final MP4 video with optional music/SFX mixing and loudness norm."""
    cmd: list[str] = [
        "ffmpeg",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_file),
        "-i",
        str(audio_path),
    ]
    extra_audio_inputs = 0
    sfx_idx = None
    music_idx = None
    if sfx_path is not None:
        sfx_idx = 2 + extra_audio_inputs
        extra_audio_inputs += 1
        cmd.extend(["-i", str(sfx_path)])
    if music_path is not None:
        music_idx = 2 + extra_audio_inputs
        extra_audio_inputs += 1
        cmd.extend(["-stream_loop", "-1", "-i", str(music_path)])

    if zoom_mode and hardsub_srt is None:
        cmd.extend(["-map", "0:v", "-c:v", "copy"])
    else:
        if zoom_mode and hardsub_srt is not None:
            width, height = parse_resolution(resolution)
            escaped_srt = hardsub_srt.resolve().as_posix().replace(":", r"\:").replace("'", r"\'")
            margin_v = max(20, int(round(height * 0.04)))
            vf = (
                f"subtitles='{escaped_srt}':original_size={width}x{height}:"
                f"force_style='FontSize={sub_size},OutlineColour=&H80000000,BorderStyle=3,Outline=1,MarginV={margin_v}',"
                f"setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709,format=yuv420p"
            )
            stillimage = False
        else:
            vf = build_video_filter(fps=fps, resolution=resolution, hardsub_srt=hardsub_srt, sub_size=sub_size)
            stillimage = True
        enc_args = build_encoder_args(encoder, fps, preset, crf, stillimage=stillimage)
        cmd.extend(["-map", "0:v", "-vf", vf, *enc_args])

    if sfx_idx is not None or music_idx is not None:
        fc_parts: list[str] = []
        mix_labels = ["[1:a]"]
        if sfx_idx is not None:
            mix_labels.append(f"[{sfx_idx}:a]")
        if music_idx is not None:
            fade_out_start = max(0.0, total_duration - 3.0)
            fc_parts.append(
                f"[{music_idx}:a]volume={music_db}dB,afade=t=in:st=0:d=2,afade=t=out:st={fade_out_start:.3f}:d=3[bg]"
            )
            mix_labels.append("[bg]")
        fc_parts.append(
            f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=2:normalize=0[mixed]"
        )
        fc = ";".join(fc_parts)
        if loudness != 0:
            fc += f";[mixed]loudnorm=I={loudness}:TP=-1.5:LRA=11[aout]"
            cmd.extend(["-filter_complex", fc, "-map", "[aout]", "-ar", "48000"])
        else:
            cmd.extend(["-filter_complex", fc, "-map", "[mixed]"])
    else:
        cmd.extend(["-map", "1:a"])
        if loudness != 0:
            cmd.extend(["-af", f"loudnorm=I={loudness}:TP=-1.5:LRA=11", "-ar", "48000"])

    if limit_seconds is not None:
        cmd.extend(["-t", f"{limit_seconds:.3f}"])

    cmd.extend([
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "-shortest",
        str(output_path),
    ])
    subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Assemble timestamped images (NNN_[MMSS]-...) and audio into an MP4 video."
    )
    parser.add_argument("--images", type=Path, default=Path("image"), help="Directory of timestamped images.")
    parser.add_argument("--audio", type=Path, default=Path("voice.mp3"), help="Narration audio file.")
    parser.add_argument("--output", type=Path, default=Path("output.mp4"), help="Output MP4 file path.")
    parser.add_argument("--fps", type=int, default=30, help="Output video frame rate (default: 30).")
    parser.add_argument(
        "--resolution",
        default="1920x1080",
        help="Output WxH resolution or 'source' to keep original size (default: 1920x1080).",
    )
    parser.add_argument("--preset", default="veryfast", help="x264 encoding preset (default: veryfast).")
    parser.add_argument("--crf", type=int, default=18, help="x264 CRF quality 0-51, lower is sharper (default: 18).")
    parser.add_argument(
        "--loudness",
        type=float,
        default=-14.0,
        help="Target integrated loudness in LUFS (default: -14, set 0 to disable).",
    )
    parser.add_argument("--overwrite", action="store_true", help="Overwrite output file without prompting.")
    parser.add_argument("--srt", action="store_true", help="Generate .srt subtitle file alongside output.")
    parser.add_argument("--srt-only", action="store_true", help="Only generate the .srt subtitle file, skip video render.")
    parser.add_argument("--script", type=Path, default=None, help="Optional .txt script to guide proper-noun spelling.")
    parser.add_argument("--prompts", type=Path, default=None, help="Optional .txt image prompts file to verify timestamps.")
    parser.add_argument(
        "--encoder",
        choices=["auto", "libx264", "h264_qsv"],
        default="auto",
        help="Video encoder: auto (prefers Intel QSV GPU if available), libx264, or h264_qsv (default: auto).",
    )
    parser.add_argument("--language", default="en", help="Audio language code for Whisper (default: en).")
    parser.add_argument("--whisper-model", default="small.en", help="faster-whisper model name (default: small.en).")
    parser.add_argument("--sub-size", type=int, default=16, help="Hardsub font size for libass (default: 16).")
    parser.add_argument("--hardsub", action="store_true", help="Burn generated .srt subtitles into video (for Shorts/Reels).")
    parser.add_argument("--keep-watermark", action="store_true", help="(Deprecated) Watermark removal is now handled by clean_watermarks.py.")
    parser.add_argument("--clean-watermark", action="store_true", help="Run watermark removal during render (slower; prefer clean_watermarks.py).")
    parser.add_argument("--min-duration", type=float, default=2.0, help="Warn on slides shorter than N seconds (default: 2.0).")
    parser.add_argument("--merge-short", action="store_true", help="Merge slides shorter than --min-duration into previous slide.")
    parser.add_argument("--dup-threshold", type=int, default=6, help="Hamming distance threshold for near-duplicate slides (default: 6).")
    parser.add_argument("--merge-duplicates", action="store_true", help="Merge consecutive near-duplicate slides.")
    parser.add_argument("--snap-to-speech", action="store_true", help="Snap cut points to nearby speech pauses.")
    parser.add_argument("--snap-window", type=float, default=1.0, help="Max +-seconds window to snap cuts to pauses (default: 1.0).")
    parser.add_argument("--lint", action="store_true", help="Run short/duplicate/snap reports and exit without rendering.")
    parser.add_argument("--zoom", type=float, default=None, help="Slow zoompan factor (e.g. 1.06), alternates in/out.")
    parser.add_argument("--transitions", action="store_true", help="Apply rotating FFmpeg xfade transitions between slides.")
    parser.add_argument("--transition-sec", type=float, default=0.25, help="Transition duration in seconds (default: 0.25).")
    parser.add_argument("--sfx", action="store_true", help="Mix subtle pop/whoosh sound effects at slide transitions.")
    parser.add_argument("--meme-sfx", action="store_true", help="Mix punchline meme SFX (boing/boom/ding) from --script cues.")
    parser.add_argument("--dynamic-fx", action="store_true", help="Add animated doodle stickers (?, !, X, spark) and punchline shake from --script cues.")
    parser.add_argument("--host-pack", type=Path, default=None, help="Directory of green-screen animated host pose .mp4 clips to chromakey overlay.")
    parser.add_argument("--sfx-db", type=float, default=-22.0, help="Transition SFX volume in dB (default: -22).")
    parser.add_argument("--music", type=Path, default=None, help="Optional background music/ambience audio file.")
    parser.add_argument("--music-db", type=float, default=-24.0, help="Background music volume in dB (default: -24).")
    parser.add_argument("--limit-seconds", type=float, default=None, help="Render only the first N seconds (for testing).")
    parser.add_argument("--dry-run", action="store_true", help="Print timeline summary without rendering.")
    return parser.parse_args(argv)


def check_required_tools() -> bool:
    """Verify that ffmpeg and ffprobe are available on PATH."""
    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        print(
            f"Error: missing required tool(s) on PATH: {', '.join(missing)}. Please install FFmpeg.",
            file=sys.stderr,
        )
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    if not check_required_tools():
        return 1

    args = parse_args(argv)
    audio_path = args.audio.resolve()
    if not audio_path.is_file():
        print(f"Error: audio file not found: {audio_path}", file=sys.stderr)
        return 1

    output_path = args.output.resolve()
    srt_path = output_path.with_suffix(".srt")
    transcript_path = get_transcript_cache_path(output_path)

    if args.srt_only:
        cue_count = generate_srt(
            audio_path=audio_path,
            srt_path=srt_path,
            transcript_path=transcript_path,
            model_name=args.whisper_model,
            language=args.language,
            script_path=args.script,
        )
        print(f"SRT generated: {srt_path} ({cue_count} cues)")
        return 0

    slides = parse_slides(args.images)
    if args.prompts is not None:
        validate_prompts_file(args.prompts.resolve(), slides)
    audio_duration = probe_audio_duration(audio_path)
    timeline = build_timeline(slides, audio_duration)

    total_video_duration = sum(d for _, d in timeline)
    print(f"Slides: {len(timeline)} | Audio: {audio_duration:.3f}s | Timeline: {total_video_duration:.3f}s")
    print(f"First: {slides[0].path.name} ({timeline[0][1]:.3f}s)")
    print(f"Last : {slides[-1].path.name} ({timeline[-1][1]:.3f}s)")

    pauses: list[float] | None = None
    if (args.lint and transcript_path.is_file()) or args.snap_to_speech:
        words = load_or_transcribe_words(
            audio_path=audio_path,
            transcript_path=transcript_path,
            model_name=args.whisper_model,
            language=args.language,
            script_path=args.script,
        )
        pauses = extract_speech_pauses(words)

    if args.lint:
        run_lint_report(
            timeline=timeline,
            min_duration=args.min_duration,
            dup_threshold=args.dup_threshold,
            pauses=pauses,
            snap_window=args.snap_window,
        )
        return 0

    if args.merge_duplicates:
        before_cnt = len(timeline)
        timeline = merge_duplicate_slides(timeline, args.dup_threshold)
        print(f"Merged near-duplicates: {before_cnt} -> {len(timeline)} slides")

    if args.merge_short:
        before_cnt = len(timeline)
        timeline = merge_short_slides(timeline, args.min_duration)
        print(f"Merged short slides (< {args.min_duration:.2f}s): {before_cnt} -> {len(timeline)} slides")

    if args.snap_to_speech and pauses is not None:
        timeline, snap_changes = snap_timeline_to_speech(timeline, pauses, args.snap_window)
        print(f"Snapped {len(snap_changes)} cut point(s) to speech pauses:")
        for path, before, after in snap_changes:
            print(f"  - {path.name}: {before:.2f}s -> {after:.2f}s ({after - before:+.2f}s)")

    if args.limit_seconds is not None:
        timeline = trim_timeline(timeline, args.limit_seconds)
        print(f"Limited timeline to {args.limit_seconds:.2f}s ({len(timeline)} slides)")

    if args.dry_run:
        return 0

    music_path: Path | None = None
    if args.music is not None:
        music_path = args.music.resolve()
        if not music_path.is_file():
            print(f"Error: music file not found: {music_path}", file=sys.stderr)
            return 1

    if output_path.exists() and not args.overwrite:
        reply = input(f"Output file '{output_path}' already exists. Overwrite? [y/N]: ").strip().lower()
        if reply not in {"y", "yes"}:
            print("Aborted.")
            return 1

    hardsub_path: Path | None = None
    if args.srt or args.hardsub:
        cue_count = generate_srt(
            audio_path=audio_path,
            srt_path=srt_path,
            transcript_path=transcript_path,
            model_name=args.whisper_model,
            language=args.language,
            script_path=args.script,
        )
        print(f"SRT generated: {srt_path} ({cue_count} cues)")
        if args.hardsub:
            hardsub_path = srt_path

    render_total_duration = sum(d for _, d in timeline)
    with tempfile.TemporaryDirectory() as tmpdir:
        work_dir = Path(tmpdir)
        render_timeline = timeline
        if args.clean_watermark and not args.keep_watermark and DEFAULT_WATERMARK_MASK.is_file():
            print("Removing Gemini watermark from frames...")
            render_timeline = clean_watermark_timeline(timeline, DEFAULT_WATERMARK_MASK, work_dir)

        encoder = detect_video_encoder(args.encoder)
        print(f"Using video encoder: {encoder}")

        has_video_clips = any(p.suffix.lower() in VIDEO_EXTENSIONS for p, _ in render_timeline)
        zoom_mode = args.zoom is not None and args.zoom > 1.0
        transition_sec = max(0.0, float(args.transition_sec)) if args.transitions else 0.0
        sfx_path: Path | None = None
        if (args.sfx or args.meme_sfx) and len(render_timeline) > 0:
            t_acc = 0.0
            t_points: list[float] = []
            if args.sfx:
                for _, d in render_timeline[:-1]:
                    t_acc += d
                    t_points.append(t_acc)
            sfx_path = generate_sfx_track(
                t_points,
                render_total_duration,
                work_dir / "sfx_track.wav",
                sfx_db=args.sfx_db,
                script_path=args.script,
                meme_sfx=bool(args.meme_sfx),
            )

        host_pack_dir = args.host_pack.resolve() if args.host_pack else None
        if zoom_mode or has_video_clips or transition_sec > 0 or args.dynamic_fx or (host_pack_dir and host_pack_dir.is_dir()):
            if zoom_mode:
                print(f"Warning: --zoom {args.zoom} enabled; per-slide zoompan rendering is significantly slower.")
            if transition_sec > 0:
                print(f"Transitions enabled: xfade ({transition_sec:.2f}s) across {len(render_timeline)} slides.")
            if args.dynamic_fx:
                print("Dynamic FX enabled: animated doodle stickers & punchline camera shake.")
            if host_pack_dir and host_pack_dir.is_dir():
                print(f"Animated Host Pack enabled: {host_pack_dir}")
            if has_video_clips:
                vid_cnt = sum(1 for p, _ in render_timeline if p.suffix.lower() in VIDEO_EXTENSIONS)
                print(f"Hybrid video mode: {vid_cnt}/{len(render_timeline)} scenes are AI video clips.")
            w, h = parse_resolution(args.resolution, sample_image=render_timeline[0][0])
            concat_path = render_zoom_segments(
                timeline=render_timeline,
                work_dir=work_dir,
                fps=args.fps,
                width=w,
                height=h,
                zoom_factor=args.zoom or 1.0,
                preset=args.preset,
                crf=args.crf,
                encoder=encoder,
                zoom_mode=zoom_mode,
                transition_sec=transition_sec,
                dynamic_fx=bool(args.dynamic_fx),
                script_path=args.script,
                host_pack_dir=host_pack_dir,
                prompts_path=args.prompts,
            )
            zoom_mode = True
        else:
            concat_path = work_dir / "concat.txt"
            norm_timeline = _normalize_mixed_concat_images(render_timeline, work_dir)
            write_concat_file(norm_timeline, concat_path)

        render_video(
            concat_file=concat_path,
            audio_path=audio_path,
            output_path=output_path,
            fps=args.fps,
            resolution=args.resolution,
            preset=args.preset,
            crf=args.crf,
            total_duration=render_total_duration,
            loudness=args.loudness,
            hardsub_srt=hardsub_path,
            sub_size=args.sub_size,
            music_path=music_path,
            music_db=args.music_db,
            sfx_path=sfx_path,
            zoom_mode=zoom_mode,
            limit_seconds=args.limit_seconds,
            encoder=encoder,
        )

    print(f"Done: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
