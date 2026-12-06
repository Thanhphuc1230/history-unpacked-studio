"""VieNeu Cloud API v4 Vietnamese Expressive TTS Provider.

Uses the OpenAI-compatible synchronous endpoint:
    POST https://api.vieneu.io/api/v1/audio/speech
Authenticated via `X-API-Key: vn_sk_...`.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

import httpx

VIENEU_SPEECH_URL = "https://api.vieneu.io/api/v1/audio/speech"
DEFAULT_VIENEU_VOICE = "son-ky"

CURATED_VIENEU_VOICES: list[dict[str, str]] = [
    # 5 Giọng Nam (Male)
    {"id": "son-ky", "name": "Sơn Kỳ", "gender": "male", "region": "north", "label": "Sơn Kỳ (Nam · Bắc · Trầm ấm, kể chuyện tự nhiên)"},
    {"id": "thien-minh", "name": "Thiện Minh", "gender": "male", "region": "north", "label": "Thiện Minh (Nam · Bắc · Kể chuyện, cảm xúc, truyền cảm)"},
    {"id": "ta-nien", "name": "Tạ Niên", "gender": "male", "region": "north", "label": "Tạ Niên (Nam · Bắc · Trầm ấm, dẫn dắt tài liệu)"},
    {"id": "dang-quan", "name": "Đăng Quân", "gender": "male", "region": "south", "label": "Đăng Quân (Nam · Nam · Truyền cảm, review & giải thích)"},
    {"id": "son-tuong", "name": "Sơn Tường", "gender": "male", "region": "south", "label": "Sơn Tường (Nam · Nam · Trầm ấm, kể chuyện dễ nghe)"},
    # 5 Giọng Nữ (Female)
    {"id": "bich-ngoc", "name": "Bích Ngọc", "gender": "female", "region": "north", "label": "Bích Ngọc (Nữ · Bắc · Kể chuyện hay, truyền cảm)"},
    {"id": "ta-thanh-an", "name": "Tạ Thanh An", "gender": "female", "region": "north", "label": "Tạ Thanh An (Nữ · Bắc · Kể chuyện tự nhiên, dễ nghe)"},
    {"id": "ai-cuc", "name": "Ái Cúc", "gender": "female", "region": "north", "label": "Ái Cúc (Nữ · Bắc · Kể chuyện, tâm sự, podcast)"},
    {"id": "tuong-vy", "name": "Tưởng Vy", "gender": "female", "region": "south", "label": "Tưởng Vy (Nữ · Nam · Ngọt ngào, truyền cảm, gần gũi)"},
    {"id": "yen-nhi-hue", "name": "Yến Nhi - Huế", "gender": "female", "region": "central", "label": "Yến Nhi (Nữ · Miền Trung · Ấm áp, tự nhiên, dễ nghe)"},
]


def chunk_vietnamese_script(text: str, max_chars: int = 2400) -> list[str]:
    """Split a long script along paragraph/sentence boundaries for reliable VieNeu synthesis."""
    cleaned = re.sub(r"\r\n?", "\n", text).strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", cleaned) if p.strip()]
    chunks: list[str] = []
    buf = ""

    for para in paragraphs:
        if len(para) > max_chars:
            # Split oversized paragraph by sentence endings
            sentences = re.split(r"(?<=[.!?…])\s+", para)
            for sent in sentences:
                sent = sent.strip()
                if not sent:
                    continue
                if buf and len(buf) + len(sent) + 1 > max_chars:
                    chunks.append(buf.strip())
                    buf = sent
                else:
                    buf = f"{buf} {sent}".strip() if buf else sent
        elif buf and len(buf) + len(para) + 2 > max_chars:
            chunks.append(buf.strip())
            buf = para
        else:
            buf = f"{buf}\n\n{para}".strip() if buf else para

    if buf.strip():
        chunks.append(buf.strip())

    # Merge any tiny trailing chunk (< 60 chars) into the previous chunk
    if len(chunks) > 1 and len(chunks[-1]) < 60:
        chunks[-2] = f"{chunks[-2]}\n\n{chunks[-1]}"
        chunks.pop()

    return chunks


def _request_vieneu_mp3(
    text: str,
    api_key: str,
    *,
    voice: str = DEFAULT_VIENEU_VOICE,
    emotion: str = "storytelling",
    speed: float = 1.0,
    timeout_sec: float = 120.0,
) -> bytes:
    if not api_key or not api_key.strip():
        raise ValueError("VieNeu API key is missing. Add your vn_sk_... key in Settings.")

    payload = {
        "model": "vieneu-v4",
        "engine": "v4",
        "voice": voice or DEFAULT_VIENEU_VOICE,
        "input": text,
        "response_format": "mp3",
        "emotion": emotion or "storytelling",
        "speed": float(speed),
        "aiRefine": False,
    }
    headers = {
        "X-API-Key": api_key.strip(),
        "Content-Type": "application/json",
    }

    last_err: Exception | None = None
    for attempt in range(3):
        try:
            with httpx.Client(timeout=timeout_sec) as client:
                resp = client.post(VIENEU_SPEECH_URL, headers=headers, json=payload)
            if resp.status_code == 200 and len(resp.content) > 256:
                return resp.content
            body = resp.text[:400]
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                retry_after = float(resp.headers.get("Retry-After", "3") or "3")
                time.sleep(min(max(retry_after, 2.0), 15.0))
                last_err = RuntimeError(f"VieNeu TTS HTTP {resp.status_code}: {body}")
                continue
            raise RuntimeError(f"VieNeu TTS HTTP {resp.status_code}: {body}")
        except httpx.TimeoutException as exc:
            last_err = RuntimeError(f"VieNeu TTS request timed out: {exc}")
            if attempt < 2:
                time.sleep(2.0)
                continue
            raise last_err from exc
    raise last_err or RuntimeError("VieNeu TTS synthesis failed after retries.")


def synthesize_vieneu_tts(
    text: str,
    output_mp3: Path,
    api_key: str,
    *,
    voice: str = DEFAULT_VIENEU_VOICE,
    emotion: str = "storytelling",
    speed: float = 1.0,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> Path:
    """Synthesize Vietnamese narration MP3 via VieNeu Cloud API v4."""
    chunks = chunk_vietnamese_script(text, max_chars=2400)
    if not chunks:
        raise ValueError("Cannot synthesize empty text with VieNeu TTS.")

    output_mp3.parent.mkdir(parents=True, exist_ok=True)

    if len(chunks) == 1:
        if on_progress:
            on_progress(0, 1, f"VieNeu v4 ({voice}): synthesizing audio...")
        audio_bytes = _request_vieneu_mp3(
            chunks[0], api_key, voice=voice, emotion=emotion, speed=speed
        )
        output_mp3.write_bytes(audio_bytes)
        if on_progress:
            on_progress(1, 1, f"VieNeu v4 ({voice}): complete.")
        return output_mp3

    with tempfile.TemporaryDirectory(prefix="vieneu_tts_") as tmpdir:
        tmp = Path(tmpdir)
        part_files: list[Path] = []
        total = len(chunks)

        for idx, chunk in enumerate(chunks, start=1):
            if on_progress:
                on_progress(idx - 1, total, f"VieNeu v4 ({voice}): chunk {idx}/{total}...")
            mp3_bytes = _request_vieneu_mp3(
                chunk, api_key, voice=voice, emotion=emotion, speed=speed
            )
            part = tmp / f"part_{idx:03d}.mp3"
            part.write_bytes(mp3_bytes)
            part_files.append(part)

        # Concatenate chunks cleanly with consistent 48kHz stereo MP3 encoding
        concat_list = tmp / "concat.txt"
        lines = [f"file '{p.as_posix()}'" for p in part_files]
        concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")

        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c:a",
            "libmp3lame",
            "-ar",
            "48000",
            "-b:a",
            "192k",
            str(output_mp3),
        ]
        subprocess.run(cmd, capture_output=True, text=True, check=True)
        if on_progress:
            on_progress(total, total, f"VieNeu v4 ({voice}): merged {total} chunks.")

    return output_mp3
