"""Local CPU Broadcast-Quality English TTS via Kokoro-82M ONNX (kokoro-onnx)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import wave
from pathlib import Path
from typing import Any, Callable

import httpx
import numpy as np

from backend.config import DATA_DIR

DEFAULT_KOKORO_VOICE = "am_michael"

KOKORO_MODEL_BASE_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
KOKORO_MODEL_FILENAME = "kokoro-v1.0.int8.onnx"
KOKORO_VOICES_FILENAME = "voices-v1.0.bin"

KOKORO_VOICES: list[dict[str, str]] = [
    {"id": "am_michael", "label": "Michael (US Male · Broadcast Documentary · Free CPU)"},
    {"id": "am_adam", "label": "Adam (US Male · Deep Authoritative · Free CPU)"},
    {"id": "am_fenrir", "label": "Fenrir (US Male · Dramatic Storytelling · Free CPU)"},
    {"id": "am_echo", "label": "Echo (US Male · Crisp Explainer · Free CPU)"},
    {"id": "bm_george", "label": "George (UK Male · Classic History · Free CPU)"},
    {"id": "af_heart", "label": "Heart (US Female · Expressive Warm · Free CPU)"},
    {"id": "af_bella", "label": "Bella (US Female · Clear Storytelling · Free CPU)"},
    {"id": "bf_emma", "label": "Emma (UK Female · Polished Documentary · Free CPU)"},
]

_VALID_KOKORO_IDS = {v["id"] for v in KOKORO_VOICES}
_KOKORO_LOCK = threading.Lock()
_KOKORO_INSTANCE: Any = None


def get_kokoro_models_dir() -> Path:
    d = DATA_DIR / "kokoro_models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _download_file(
    url: str,
    dest: Path,
    *,
    label: str,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> Path:
    if dest.is_file() and dest.stat().st_size > 1_000_000:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    if on_progress:
        on_progress(1, 100, f"Downloading Kokoro-82M {label} (one-time setup)...")
    with httpx.stream("GET", url, follow_redirects=True, timeout=180.0) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("content-length") or 0)
        done = 0
        last_pct = -1
        with tmp.open("wb") as fh:
            for chunk in resp.iter_bytes(chunk_size=262144):
                if not chunk:
                    continue
                fh.write(chunk)
                done += len(chunk)
                if total > 0 and on_progress:
                    pct = min(99, int(done * 100 / total))
                    if pct >= last_pct + 5:
                        last_pct = pct
                        mb_done = done / (1024 * 1024)
                        mb_tot = total / (1024 * 1024)
                        on_progress(
                            max(1, pct // 5),
                            100,
                            f"Downloading Kokoro-82M {label}: {mb_done:.1f}/{mb_tot:.1f} MB ({pct}%)",
                        )
    os.replace(tmp, dest)
    return dest


def ensure_kokoro_models(
    on_progress: Callable[[int, int, str], None] | None = None,
) -> tuple[Path, Path]:
    """Ensure local Kokoro-82M int8 ONNX model and voices binary exist on disk."""
    models_dir = get_kokoro_models_dir()
    model_path = _download_file(
        f"{KOKORO_MODEL_BASE_URL}/{KOKORO_MODEL_FILENAME}",
        models_dir / KOKORO_MODEL_FILENAME,
        label="int8 model (~88MB)",
        on_progress=on_progress,
    )
    voices_path = _download_file(
        f"{KOKORO_MODEL_BASE_URL}/{KOKORO_VOICES_FILENAME}",
        models_dir / KOKORO_VOICES_FILENAME,
        label="voices (~27MB)",
        on_progress=on_progress,
    )
    return model_path, voices_path


def _get_kokoro_engine(
    on_progress: Callable[[int, int, str], None] | None = None,
) -> Any:
    global _KOKORO_INSTANCE
    with _KOKORO_LOCK:
        if _KOKORO_INSTANCE is not None:
            return _KOKORO_INSTANCE
        try:
            from kokoro_onnx import Kokoro
        except ImportError as exc:
            raise RuntimeError(
                "kokoro-onnx chưa được cài đặt trong môi trường Python. "
                "Chạy: pip install kokoro-onnx soundfile"
            ) from exc
        model_path, voices_path = ensure_kokoro_models(on_progress=on_progress)
        _KOKORO_INSTANCE = Kokoro(str(model_path), str(voices_path))
        return _KOKORO_INSTANCE


def _clean_script_line(text: str) -> str:
    s = re.sub(r"^\s*\[[^\]]+\]\s*:?\s*", "", text or "")
    s = re.sub(r"\*+([^*]+)\*+", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _split_kokoro_chunks(script_text: str, max_chars: int = 340) -> list[tuple[str, float]]:
    """Split script into natural sentence chunks paired with trailing pause duration (sec)."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", script_text.strip()) if p.strip()]
    chunks: list[tuple[str, float]] = []
    for p_idx, para in enumerate(paragraphs):
        lines = [_clean_script_line(ln) for ln in para.splitlines()]
        para_clean = " ".join(ln for ln in lines if ln)
        if not para_clean:
            continue
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", para_clean) if s.strip()]
        buf = ""
        for sent in sentences:
            if not buf:
                buf = sent
            elif len(buf) + 1 + len(sent) <= max_chars:
                buf = f"{buf} {sent}"
            else:
                chunks.append((buf, 0.16))
                buf = sent
        if buf:
            trail_pause = 0.28 if p_idx < len(paragraphs) - 1 else 0.08
            chunks.append((buf, trail_pause))
    return chunks


def synthesize_kokoro_tts(
    script_text: str,
    output_mp3: Path,
    *,
    voice: str = DEFAULT_KOKORO_VOICE,
    speed: float = 1.03,
    narration_style: str = "witty",
    on_progress: Callable[[int, int, str], None] | None = None,
) -> Path:
    """Synthesize broadcast-quality English narration locally on CPU using Kokoro-82M ONNX.

    Also writes `<output_mp3>.edge_timings.json` so Stage 4 Align runs in 0.05s Zero-Whisper.
    """
    voice_id = (voice or DEFAULT_KOKORO_VOICE).strip()
    if voice_id not in _VALID_KOKORO_IDS:
        voice_id = DEFAULT_KOKORO_VOICE
    lang_tag = "en-gb" if voice_id.startswith(("bm_", "bf_")) else "en-us"
    eff_speed = 0.98 if narration_style == "documentary" else float(speed)

    chunks = _split_kokoro_chunks(script_text)
    if not chunks:
        raise ValueError("Script text is empty after cleaning.")

    kokoro = _get_kokoro_engine(on_progress=on_progress)
    total = len(chunks)
    audio_parts: list[np.ndarray] = []
    word_timings: list[dict[str, Any]] = []
    sample_rate = 24000
    cursor_sec = 0.0

    for idx, (chunk_text, pause_sec) in enumerate(chunks, start=1):
        if on_progress:
            on_progress(idx - 1, total, f"Kokoro-82M CPU ({voice_id}): chunk {idx}/{total}...")
        samples, sr = kokoro.create(
            chunk_text,
            voice=voice_id,
            speed=eff_speed,
            lang=lang_tag,
            trim=True,
        )
        sample_rate = int(sr)
        arr = np.asarray(samples, dtype=np.float32)
        if arr.ndim > 1:
            arr = arr.mean(axis=1)
        chunk_dur = len(arr) / float(sample_rate)

        # Distribute word timings proportionally by character weight inside this exact chunk
        words = [w for w in re.findall(r"\S+", chunk_text) if w]
        if words and chunk_dur > 0:
            weights = [max(1, len(re.sub(r"[^\w]", "", w))) for w in words]
            total_w = float(sum(weights))
            w_cursor = cursor_sec
            for w, wt in zip(words, weights):
                w_dur = chunk_dur * (wt / total_w)
                word_timings.append(
                    {
                        "word": w,
                        "start": round(w_cursor, 3),
                        "end": round(w_cursor + w_dur, 3),
                    }
                )
                w_cursor += w_dur

        audio_parts.append(arr)
        cursor_sec += chunk_dur
        if pause_sec > 0:
            pad = np.zeros(int(round(pause_sec * sample_rate)), dtype=np.float32)
            audio_parts.append(pad)
            cursor_sec += len(pad) / float(sample_rate)

    full_audio = np.concatenate(audio_parts) if audio_parts else np.zeros(1, dtype=np.float32)
    peak = float(np.max(np.abs(full_audio))) if len(full_audio) else 0.0
    if peak > 1e-4:
        full_audio = np.clip(full_audio * (0.92 / peak), -1.0, 1.0)
    pcm16 = (full_audio * 32767.0).astype("<i2")

    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        tmp_wav = Path(tf.name)
    try:
        with wave.open(str(tmp_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm16.tobytes())

        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(tmp_wav),
            "-af",
            "highpass=f=65,equalizer=f=3200:t=q:w=1.2:g=1.8",
            "-ar",
            "44100",
            "-ac",
            "1",
            "-c:a",
            "libmp3lame",
            "-q:a",
            "2",
            str(output_mp3),
        ]
        subprocess.run(cmd, capture_output=True, text=True, check=True)
    finally:
        tmp_wav.unlink(missing_ok=True)

    # Write exact Zero-Whisper timing sidecar compatible with Stage 4 Align
    try:
        stat = output_mp3.stat()
        sidecar = output_mp3.with_suffix(".edge_timings.json")
        sidecar.write_text(
            json.dumps(
                {
                    "engine": "kokoro_tts",
                    "voice": voice_id,
                    "audio_size": stat.st_size,
                    "audio_mtime": stat.st_mtime,
                    "words": word_timings,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except Exception:
        pass

    if on_progress:
        on_progress(total, total, f"Kokoro-82M CPU complete ({voice_id}, {cursor_sec:.1f}s)")
    return output_mp3
