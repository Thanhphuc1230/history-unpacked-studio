"""Google AI Studio (google-genai) client for Text, Structured JSON, and Expressive TTS."""

from __future__ import annotations

import base64
import json
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Callable


class GeminiClientError(RuntimeError):
    """Raised when Gemini API calls fail or API key is missing."""


class GeminiClient:
    """Thin, reliable wrapper over the official google-genai SDK."""

    def __init__(self, api_key: str) -> None:
        if not api_key or not api_key.strip():
            raise GeminiClientError(
                "Gemini API Key chưa được cấu hình. Vào Settings và dán API Key từ Google AI Studio."
            )
        from google import genai  # lazy import so app boots even before key is set

        self._genai = genai
        self.client = genai.Client(api_key=api_key.strip())

    def generate_text(
        self,
        prompt: str,
        *,
        model: str = "gemini-3.8-flash",
        system_instruction: str | None = None,
        temperature: float = 0.7,
    ) -> str:
        from google.genai import types

        cfg = types.GenerateContentConfig(
            temperature=temperature,
            system_instruction=system_instruction,
        )
        try:
            response = self.client.models.generate_content(
                model=model,
                contents=prompt,
                config=cfg,
            )
        except Exception as exc:
            if "404" in str(exc) and model != "gemini-3.8-flash":
                response = self.client.models.generate_content(
                    model="gemini-3.8-flash",
                    contents=prompt,
                    config=cfg,
                )
            else:
                raise
        text = (response.text or "").strip()
        if not text:
            raise GeminiClientError(f"Gemini ({model}) returned an empty response.")
        return text

    def generate_json(
        self,
        prompt: str,
        *,
        model: str = "gemini-3.8-flash",
        system_instruction: str | None = None,
        temperature: float = 0.4,
    ) -> Any:
        from google.genai import types

        cfg = types.GenerateContentConfig(
            temperature=temperature,
            system_instruction=system_instruction,
            response_mime_type="application/json",
        )
        try:
            response = self.client.models.generate_content(
                model=model,
                contents=prompt,
                config=cfg,
            )
        except Exception as exc:
            if "404" in str(exc) and model != "gemini-3.8-flash":
                response = self.client.models.generate_content(
                    model="gemini-3.8-flash",
                    contents=prompt,
                    config=cfg,
                )
            else:
                raise
        raw = (response.text or "").strip()
        # Strip accidental markdown fences if present
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise GeminiClientError(f"Invalid JSON from Gemini: {exc}\nRaw: {raw[:400]}") from exc

    def _synthesize_chunk_pcm(
        self,
        chunk_text: str,
        *,
        model: str,
        voice_name: str,
        style_prompt: str,
    ) -> tuple[bytes, int]:
        """Generate raw 16-bit mono PCM audio for a single narration chunk via Gemini TTS."""
        from google.genai import types

        prompt = (
            f"Style direction: {style_prompt}\n"
            f"Read the following English narration naturally and expressively. "
            f"Do not add any extra words, introductions, or commentary:\n\n"
            f"{chunk_text}"
        )
        cfg = types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
                )
            ),
        )
        try:
            response = self.client.models.generate_content(
                model=model,
                contents=prompt,
                config=cfg,
            )
        except Exception as exc:
            if "404" in str(exc) and model != "gemini-3.8-flash-lite-tts":
                response = self.client.models.generate_content(
                    model="gemini-3.8-flash-lite-tts",
                    contents=prompt,
                    config=cfg,
                )
            else:
                raise
        candidates = getattr(response, "candidates", None) or []
        for cand in candidates:
            content = getattr(cand, "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    data = inline.data
                    if isinstance(data, str):
                        data = base64.b64decode(data)
                    mime = str(getattr(inline, "mime_type", "") or "")
                    rate_match = re.search(r"rate=(\d+)", mime)
                    sample_rate = int(rate_match.group(1)) if rate_match else 24000
                    return bytes(data), sample_rate
        raise GeminiClientError("Gemini TTS did not return audio data.")

    def synthesize_long_script_mp3(
        self,
        script_text: str,
        output_mp3: Path,
        *,
        model: str = "gemini-2.5-flash-preview-tts",
        voice_name: str = "Charon",
        style_prompt: str = "",
        on_progress: Callable[[int, int, str], None] | None = None,
    ) -> Path:
        """Chunk a full script into natural paragraphs, synthesize via Gemini TTS, and stitch to MP3."""
        chunks = split_script_for_tts(script_text, max_chars=900)
        if not chunks:
            raise GeminiClientError("Script text is empty.")

        output_mp3.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix="hu_gem_tts_") as tmp:
            tmp_dir = Path(tmp)
            wav_files: list[Path] = []
            sample_rate = 24000

            for idx, chunk in enumerate(chunks, start=1):
                if on_progress:
                    on_progress(idx, len(chunks), f"Synthesizing Gemini TTS chunk {idx}/{len(chunks)}...")
                pcm_bytes, sr = self._synthesize_chunk_pcm(
                    chunk,
                    model=model,
                    voice_name=voice_name,
                    style_prompt=style_prompt,
                )
                sample_rate = sr
                wav_path = tmp_dir / f"chunk_{idx:03d}.wav"
                with wave.open(str(wav_path), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(sample_rate)
                    wf.writeframes(pcm_bytes)
                wav_files.append(wav_path)

            # Build ffmpeg concat list with subtle 320ms silence between paragraphs
            silence_wav = tmp_dir / "silence.wav"
            silence_frames = b"\x00\x00" * int(sample_rate * 0.32)
            with wave.open(str(silence_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                wf.writeframes(silence_frames)

            concat_file = tmp_dir / "concat.txt"
            lines: list[str] = []
            for i, wf_path in enumerate(wav_files):
                lines.append(f"file '{wf_path.as_posix()}'")
                if i < len(wav_files) - 1:
                    lines.append(f"file '{silence_wav.as_posix()}'")
            concat_file.write_text("\n".join(lines), encoding="utf-8")

            cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
                "-af",
                "highpass=f=75,acompressor=threshold=-20dB:ratio=2.5:attack=15:release=180,loudnorm=I=-16:TP=-1.5:LRA=11",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                str(output_mp3),
            ]
            subprocess.run(cmd, check=True, capture_output=True)

        return output_mp3


def split_script_for_tts(text: str, max_chars: int = 900) -> list[str]:
    """Split script into clean paragraph/sentence chunks under max_chars."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", text.strip()) if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        if len(para) <= max_chars:
            if current and len(current) + len(para) + 2 <= max_chars:
                current = f"{current}\n\n{para}"
            else:
                if current:
                    chunks.append(current)
                current = para
        else:
            if current:
                chunks.append(current)
                current = ""
            sentences = re.split(r"(?<=[.!?])\s+", para)
            buf = ""
            for sent in sentences:
                sent = sent.strip()
                if not sent:
                    continue
                if buf and len(buf) + len(sent) + 1 <= max_chars:
                    buf = f"{buf} {sent}"
                else:
                    if buf:
                        chunks.append(buf)
                    buf = sent
            if buf:
                chunks.append(buf)

    if current:
        chunks.append(current)
    return chunks
