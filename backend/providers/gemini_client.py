"""Google AI Studio (google-genai) client for Text, Structured JSON, and Expressive TTS."""

from __future__ import annotations

import base64
import json
import re
import subprocess
import tempfile
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable


class GeminiClientError(RuntimeError):
    """Raised when Gemini API calls fail or API key is missing."""


class GeminiKeyPool:
    """Thread-safe round-robin & cooldown pool for automatic multi-key Gemini API failover."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cooldown_until: dict[str, float] = {}
        self._rr_index = 0

    def ordered_keys(self, keys: list[str]) -> list[str]:
        """Return healthy keys first (round-robin shifted), then cooled-down keys as fallback."""
        unique = [k.strip() for k in keys if k and k.strip()]
        if len(unique) <= 1:
            return unique
        now = time.monotonic()
        with self._lock:
            healthy = [k for k in unique if self._cooldown_until.get(k, 0.0) <= now]
            cooling = sorted(
                [k for k in unique if self._cooldown_until.get(k, 0.0) > now],
                key=lambda k: self._cooldown_until.get(k, 0.0),
            )
            if healthy:
                shift = self._rr_index % len(healthy)
                self._rr_index += 1
                healthy = healthy[shift:] + healthy[:shift]
            return healthy + cooling

    def mark_rate_limited(self, key: str, cooldown_sec: float = 65.0) -> None:
        with self._lock:
            self._cooldown_until[key] = time.monotonic() + cooldown_sec

    def reset(self) -> None:
        with self._lock:
            self._cooldown_until.clear()
            self._rr_index = 0


gemini_key_pool = GeminiKeyPool()


def is_rate_limit_error(err_text: str) -> bool:
    s = err_text.lower()
    return any(
        tok in s
        for tok in ("429", "resource_exhausted", "quota", "rate limit", "too many requests", "exhausted")
    )


class GeminiClient:
    """Thin, reliable wrapper over the official google-genai SDK with multi-key auto-failover."""

    def __init__(self, api_key: str | list[str]) -> None:
        raw_list = api_key if isinstance(api_key, list) else [api_key]
        cleaned: list[str] = []
        for k in raw_list:
            s = str(k or "").strip()
            if s and s not in cleaned:
                cleaned.append(s)
        if not cleaned:
            raise GeminiClientError(
                "Gemini API Key chưa được cấu hình. Vào Settings và dán API Key từ Google AI Studio."
            )
        from google import genai  # lazy import so app boots even before key is set

        self._genai = genai
        self.api_keys = cleaned
        self.api_key = cleaned[0]
        self._clients: dict[str, Any] = {}
        self.client = self.get_client(self.api_key)

    def get_client(self, key: str) -> Any:
        if key not in self._clients:
            self._clients[key] = self._genai.Client(
                api_key=key,
                http_options={"timeout": 90_000},
            )
        return self._clients[key]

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
        models_to_try = [model]
        for fb in ("gemini-3.8-flash", "gemini-2.5-flash"):
            if fb not in models_to_try:
                models_to_try.append(fb)

        response = None
        last_exc: Exception | None = None
        for m in models_to_try:
            for attempt in range(2):
                try:
                    response = self.client.models.generate_content(
                        model=m,
                        contents=prompt,
                        config=cfg,
                    )
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    err_s = str(exc).lower()
                    if "404" in err_s or "not found" in err_s:
                        break
                    if any(k in err_s for k in ("504", "503", "500", "deadline_exceeded", "unavailable", "timed out", "timeout")):
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    raise
            if response is not None:
                break
        if response is None:
            raise last_exc or GeminiClientError(f"Gemini ({model}) failed.")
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
        models_to_try = [model]
        for fb in ("gemini-3.8-flash", "gemini-2.5-flash"):
            if fb not in models_to_try:
                models_to_try.append(fb)

        response = None
        last_exc: Exception | None = None
        for m in models_to_try:
            for attempt in range(2):
                try:
                    response = self.client.models.generate_content(
                        model=m,
                        contents=prompt,
                        config=cfg,
                    )
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    err_s = str(exc).lower()
                    if "404" in err_s or "not found" in err_s:
                        break
                    if any(k in err_s for k in ("504", "503", "500", "deadline_exceeded", "unavailable", "timed out", "timeout")):
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    raise
            if response is not None:
                break
        if response is None:
            raise last_exc or GeminiClientError(f"Gemini ({model}) failed.")
        raw = (response.text or "").strip()
        # Strip accidental markdown fences if present
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise GeminiClientError(f"Invalid JSON from Gemini: {exc}\nRaw: {raw[:400]}") from exc

    def _synthesize_chunk_wav(
        self,
        chunk_text: str,
        *,
        model: str,
        voice_name: str,
        style_prompt: str,
        tts_client: Any = None,
    ) -> bytes:
        """Generate a WAV clip via Gemini 3.8 Interactions REST API with strict 40s httpx timeout."""
        import httpx

        content_item: dict[str, Any] = {
            "type": "text",
            "text": chunk_text,
        }
        if style_prompt and style_prompt.strip():
            content_item["annotations"] = [
                {
                    "type": "speech_metadata",
                    "style": style_prompt.strip(),
                }
            ]

        models_to_try = [model]
        for fallback_m in ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"):
            if fallback_m not in models_to_try:
                models_to_try.append(fallback_m)

        url = "https://generativelanguage.googleapis.com/v1beta/interactions"

        last_err: Exception | None = None
        for m in models_to_try:
            payload = {
                "model": m,
                "input": [{"type": "user_input", "content": [content_item]}],
                "response_format": {"type": "audio"},
                "generation_config": {
                    "speech_config": [{"voice": voice_name}],
                },
            }
            keys_order = gemini_key_pool.ordered_keys(self.api_keys)
            for key in keys_order:
                headers = {
                    "x-goog-api-key": key,
                    "Content-Type": "application/json",
                }
                for attempt in range(2):
                    try:
                        with httpx.Client(timeout=httpx.Timeout(40.0, connect=10.0)) as http:
                            resp = http.post(url, headers=headers, json=payload)
                        if resp.status_code == 404:
                            last_err = GeminiClientError(f"404 model {m}")
                            break
                        if resp.status_code == 429:
                            gemini_key_pool.mark_rate_limited(key, cooldown_sec=65.0)
                            last_err = GeminiClientError(f"HTTP 429: {resp.text[:200]}")
                            if len(keys_order) > 1:
                                break  # Instantly switch to next key!
                            time.sleep(2.0 * (attempt + 1))
                            continue
                        if resp.status_code in (500, 502, 503, 504):
                            last_err = GeminiClientError(f"HTTP {resp.status_code}: {resp.text[:200]}")
                            time.sleep(2.0 * (attempt + 1))
                            continue
                        if resp.status_code >= 400:
                            raise GeminiClientError(f"Gemini TTS HTTP {resp.status_code}: {resp.text[:300]}")
                        data = resp.json()
                        # Extract audio base64 from steps[].content[].data
                        for step in reversed(data.get("steps") or []):
                            if step.get("type") == "model_output":
                                for part in reversed(step.get("content") or []):
                                    if part.get("type") == "audio" and part.get("data"):
                                        return base64.b64decode(part["data"])
                        raise GeminiClientError(f"Gemini TTS ({m}) returned no audio block.")
                    except httpx.TimeoutException as exc:
                        last_err = GeminiClientError(f"timeout after 40s on {m}: {exc}")
                        continue
                    except GeminiClientError:
                        raise
                    except Exception as exc:
                        last_err = exc
                        time.sleep(2.0)
                if last_err and "404 model" in str(last_err):
                    break
        raise GeminiClientError(f"Gemini TTS failed (timeout/quota): {last_err}")

    def synthesize_long_script_mp3(
        self,
        script_text: str,
        output_mp3: Path,
        *,
        model: str = "gemini-3.8-flash-tts",
        voice_name: str = "Charon",
        style_prompt: str = "",
        on_progress: Callable[[int, int, str], None] | None = None,
    ) -> Path:
        """Chunk a full script into paragraphs, synthesize with 2 workers + strict 40s timeout, and stitch to MP3."""
        chunks = split_script_for_tts(script_text, max_chars=1500)
        if not chunks:
            raise GeminiClientError("Script text is empty.")

        output_mp3.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix="hu_gem_tts_") as tmp:
            tmp_dir = Path(tmp)
            wav_map: dict[int, Path] = {}
            done_count = 0

            def _render_one(idx: int, text: str) -> tuple[int, Path]:
                wav_bytes = self._synthesize_chunk_wav(
                    text,
                    model=model,
                    voice_name=voice_name,
                    style_prompt=style_prompt,
                )
                raw_wav = tmp_dir / f"raw_{idx:03d}.wav"
                raw_wav.write_bytes(wav_bytes)
                norm_wav = tmp_dir / f"chunk_{idx:03d}.wav"
                subprocess.run(
                    ["ffmpeg", "-y", "-i", str(raw_wav), "-ar", "48000", "-ac", "1", str(norm_wav)],
                    check=True,
                    capture_output=True,
                )
                return idx, norm_wav

            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = {
                    pool.submit(_render_one, idx, chunk): idx
                    for idx, chunk in enumerate(chunks, start=1)
                }
                for fut in as_completed(futures):
                    idx, norm_wav = fut.result()
                    wav_map[idx] = norm_wav
                    done_count += 1
                    if on_progress:
                        on_progress(
                            done_count,
                            len(chunks),
                            f"Synthesized Gemini TTS chunk {done_count}/{len(chunks)}...",
                        )

            wav_files = [wav_map[i] for i in range(1, len(chunks) + 1)]

            silence_wav = tmp_dir / "silence.wav"
            with wave.open(str(silence_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(48000)
                wf.writeframes(b"\x00\x00" * int(48000 * 0.32))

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
