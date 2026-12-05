"""Multi-Provider AI Router: Gemini (with Thinking), OpenRouter/OpenAI-Compatible, Anthropic Claude, and CLI Agent."""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import time
from typing import Any

import httpx

from backend.providers.gemini_client import GeminiClient, GeminiClientError

GEMINI_FALLBACK_MODELS = ("gemini-3.8-flash", "gemini-2.5-flash", "gemini-3-flash-preview")


def _parse_json_relaxed(raw: str) -> Any:
    """Extract and parse JSON even if a model wraps it in markdown fences or prose."""
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Fallback: locate first [...] or {...} block
        for pat in (r"(\[[\s\S]*\])", r"(\{[\s\S]*\})"):
            m = re.search(pat, cleaned)
            if m:
                try:
                    return json.loads(m.group(1))
                except json.JSONDecodeError:
                    continue
        raise GeminiClientError(f"AI returned invalid JSON:\n{cleaned[:400]}")


class AITextClient:
    """Unified high-quality text & JSON client across 4 pluggable AI providers."""

    def __init__(self, settings: dict[str, Any]) -> None:
        self.settings = settings
        self.provider = str(settings.get("ai_provider") or "gemini").strip()

    @property
    def label(self) -> str:
        if self.provider == "openai_compat":
            return f"OpenAI-Compat ({self.settings.get('openai_model', '')})"
        if self.provider == "anthropic":
            return f"Anthropic ({self.settings.get('anthropic_model', '')})"
        if self.provider == "cli_agent":
            return f"CLI Agent ({self.settings.get('cli_agent_command', '')})"
        model = self.settings.get("text_model", "gemini-3.8-flash")
        think = " + Thinking" if self.settings.get("gemini_thinking", True) else ""
        return f"Gemini ({model}{think})"

    def generate_text(
        self,
        prompt: str,
        *,
        temperature: float = 0.7,
        high_quality: bool = True,
    ) -> str:
        if self.provider == "openai_compat":
            return self._call_openai_compat(prompt, temperature=temperature, json_mode=False)
        if self.provider == "anthropic":
            return self._call_anthropic(prompt, temperature=temperature)
        if self.provider == "cli_agent":
            return self._call_cli_agent(prompt)
        return self._call_gemini(prompt, temperature=temperature, high_quality=high_quality, json_mode=False)

    def generate_json(
        self,
        prompt: str,
        *,
        temperature: float = 0.45,
        high_quality: bool = False,
    ) -> Any:
        if self.provider == "openai_compat":
            raw = self._call_openai_compat(prompt, temperature=temperature, json_mode=True)
            return _parse_json_relaxed(raw)
        if self.provider == "anthropic":
            raw = self._call_anthropic(prompt + "\n\nRespond with ONLY valid JSON.", temperature=temperature)
            return _parse_json_relaxed(raw)
        if self.provider == "cli_agent":
            raw = self._call_cli_agent(prompt + "\n\nRespond with ONLY valid JSON.")
            return _parse_json_relaxed(raw)
        raw = self._call_gemini(prompt, temperature=temperature, high_quality=high_quality, json_mode=True)
        return _parse_json_relaxed(raw)

    def _call_gemini(
        self,
        prompt: str,
        *,
        temperature: float,
        high_quality: bool,
        json_mode: bool,
    ) -> str:
        from google.genai import types

        client = GeminiClient(self.settings.get("gemini_api_key", ""))
        model = (
            self.settings.get("text_model", "gemini-3.8-flash")
            if high_quality
            else self.settings.get("fast_model", "gemini-3.8-flash")
        )
        cfg_kwargs: dict[str, Any] = {"temperature": temperature}
        if json_mode:
            cfg_kwargs["response_mime_type"] = "application/json"
        try:
            if high_quality and self.settings.get("gemini_thinking", True):
                cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=2048)
            else:
                # Explicitly disable thinking for fast tasks (Topics, Image Prompts, Short, SEO) -> 10x faster!
                cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
        except Exception:
            pass

        models_to_try = [model] + [m for m in GEMINI_FALLBACK_MODELS if m != model]
        last_err: Exception | None = None
        res = None

        for m in models_to_try:
            for attempt in range(2):
                cfg_try = dict(cfg_kwargs)
                if m == "gemini-2.5-flash" and not high_quality:
                    try:
                        cfg_try["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
                    except Exception:
                        cfg_try.pop("thinking_config", None)
                try:
                    res = client.client.models.generate_content(
                        model=m,
                        contents=prompt,
                        config=types.GenerateContentConfig(**cfg_try),
                    )
                    break
                except Exception as exc:
                    last_err = exc
                    err_s = str(exc).lower()
                    if "thinking" in err_s and "thinking_config" in cfg_try:
                        cfg_kwargs.pop("thinking_config", None)
                        continue
                    if "429" in err_s or "resource_exhausted" in err_s or "404" in err_s or "not_found" in err_s:
                        # Fail over immediately to next healthy model instead of burning time
                        break
                    if any(k in err_s for k in ("503", "504", "500", "unavailable", "deadline_exceeded", "internal", "timeout", "timed out")):
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    raise
            if res is not None:
                break

        if res is None:
            raise GeminiClientError(f"All Gemini models failed after retries: {last_err}")

        text = (res.text or "").strip()
        if not text:
            raise GeminiClientError(f"Gemini ({model}) returned an empty response.")
        return text

    def _call_openai_compat(self, prompt: str, *, temperature: float, json_mode: bool) -> str:
        base_url = str(self.settings.get("openai_base_url") or "https://openrouter.ai/api/v1").rstrip("/")
        api_key = str(self.settings.get("openai_api_key") or "").strip()
        model = str(self.settings.get("openai_model") or "anthropic/claude-sonnet-4").strip()
        if not api_key and "localhost" not in base_url and "127.0.0.1" not in base_url:
            raise GeminiClientError("Chưa nhập API Key cho OpenRouter / OpenAI-Compatible trong Cài đặt.")

        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        if "openrouter.ai" in base_url:
            headers["HTTP-Referer"] = "https://github.com/Thanhphuc1230/history-unpacked-studio"
            headers["X-Title"] = "History Unpacked Studio"

        payload: dict[str, Any] = {
            "model": model,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }
        if json_mode and "claude" not in model.lower():
            payload["response_format"] = {"type": "json_object"}

        with httpx.Client(timeout=180.0) as http:
            r = http.post(f"{base_url}/chat/completions", headers=headers, json=payload)
            if r.status_code >= 400:
                raise GeminiClientError(f"OpenAI-Compat API error ({r.status_code}): {r.text[:400]}")
            data = r.json()
            text = data["choices"][0]["message"]["content"]
            return str(text).strip()

    def _call_anthropic(self, prompt: str, *, temperature: float) -> str:
        api_key = str(self.settings.get("anthropic_api_key") or "").strip()
        model = str(self.settings.get("anthropic_model") or "claude-sonnet-4-5").strip()
        if not api_key:
            raise GeminiClientError("Chưa nhập Anthropic Claude API Key trong Cài đặt.")

        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": model,
            "max_tokens": 8192,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }
        with httpx.Client(timeout=180.0) as http:
            r = http.post("https://api.anthropic.com/v1/messages", headers=headers, json=payload)
            if r.status_code >= 400:
                raise GeminiClientError(f"Anthropic API error ({r.status_code}): {r.text[:400]}")
            data = r.json()
            parts = [b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"]
            return "\n".join(parts).strip()

    def _call_cli_agent(self, prompt: str) -> str:
        cmd_str = str(self.settings.get("cli_agent_command") or "").strip()
        if not cmd_str:
            raise GeminiClientError("Chưa cấu hình lệnh CLI Agent (vd: agy -p hoặc claude -p) trong Cài đặt.")
        parts = shlex.split(cmd_str, posix=False)
        proc = subprocess.run(
            parts,
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        if proc.returncode != 0:
            raise GeminiClientError(f"CLI Agent failed ({proc.returncode}): {(proc.stderr or proc.stdout)[:400]}")
        out = (proc.stdout or "").strip()
        if not out:
            raise GeminiClientError("CLI Agent returned empty output.")
        return out
