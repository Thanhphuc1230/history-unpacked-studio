"""Multi-Provider AI Router with diskcache, Provider Prefix Caching, and 503/429 fallback."""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import time
from typing import Any

import httpx

from backend.config import get_gemini_api_keys
from backend.providers.ai_cache import ai_cache
from backend.providers.gemini_client import (
    GeminiClient,
    GeminiClientError,
    gemini_key_pool,
    is_rate_limit_error,
)
from backend.providers.token_optimizer import estimate_tokens

GEMINI_FALLBACK_MODELS = ("gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite")


def _parse_json_relaxed(raw: str) -> Any:
    """Extract and parse JSON even if a model wraps it in markdown fences or prose."""
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        for pat in (r"(\[[\s\S]*\])", r"(\{[\s\S]*\})"):
            m = re.search(pat, cleaned)
            if m:
                try:
                    return json.loads(m.group(1))
                except json.JSONDecodeError:
                    continue
        raise GeminiClientError(f"AI returned invalid JSON:\n{cleaned[:400]}")


class AITextClient:
    """Unified high-speed text & JSON client with diskcache + Static-First Prefix Caching."""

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

    def _active_model_name(self, high_quality: bool) -> str:
        if self.provider == "openai_compat":
            return str(self.settings.get("openai_model") or "anthropic/claude-sonnet-4")
        if self.provider == "anthropic":
            return str(self.settings.get("anthropic_model") or "claude-sonnet-4-5")
        if self.provider == "cli_agent":
            return str(self.settings.get("cli_agent_command") or "cli")
        return str(
            self.settings.get("text_model", "gemini-3.8-flash")
            if high_quality
            else self.settings.get("fast_model", "gemini-3.8-flash")
        )

    def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str = "",
        temperature: float = 0.7,
        high_quality: bool = True,
        use_cache: bool = True,
    ) -> str:
        model_id = self._active_model_name(high_quality)
        est_in = estimate_tokens(system_instruction) + estimate_tokens(prompt)
        cache_key = ai_cache.make_key(self.provider, model_id, system_instruction, prompt, False)

        if use_cache:
            cached = ai_cache.get(cache_key, est_tokens=est_in)
            if cached is not None:
                return cached

        if self.provider == "openai_compat":
            result = self._call_openai_compat(prompt, system_instruction=system_instruction, temperature=temperature, json_mode=False)
        elif self.provider == "anthropic":
            result = self._call_anthropic(prompt, system_instruction=system_instruction, temperature=temperature)
        elif self.provider == "cli_agent":
            combined = f"{system_instruction}\n\n{prompt}" if system_instruction else prompt
            result = self._call_cli_agent(combined)
        else:
            result = self._call_gemini(
                prompt,
                system_instruction=system_instruction,
                temperature=temperature,
                high_quality=high_quality,
                json_mode=False,
            )

        if use_cache and result:
            ai_cache.set(cache_key, result)
        return result

    def generate_json(
        self,
        prompt: str,
        *,
        system_instruction: str = "",
        temperature: float = 0.45,
        high_quality: bool = False,
        use_cache: bool = True,
    ) -> Any:
        model_id = self._active_model_name(high_quality)
        est_in = estimate_tokens(system_instruction) + estimate_tokens(prompt)
        cache_key = ai_cache.make_key(self.provider, model_id, system_instruction, prompt, True)

        if use_cache:
            cached = ai_cache.get(cache_key, est_tokens=est_in)
            if cached is not None:
                return _parse_json_relaxed(cached)

        if self.provider == "openai_compat":
            raw = self._call_openai_compat(prompt, system_instruction=system_instruction, temperature=temperature, json_mode=True)
        elif self.provider == "anthropic":
            raw = self._call_anthropic(
                prompt + "\n\nRespond with ONLY valid JSON.",
                system_instruction=system_instruction,
                temperature=temperature,
            )
        elif self.provider == "cli_agent":
            combined = f"{system_instruction}\n\n{prompt}" if system_instruction else prompt
            raw = self._call_cli_agent(combined + "\n\nRespond with ONLY valid JSON.")
        else:
            raw = self._call_gemini(
                prompt,
                system_instruction=system_instruction,
                temperature=temperature,
                high_quality=high_quality,
                json_mode=True,
            )

        parsed = _parse_json_relaxed(raw)
        if use_cache and raw:
            ai_cache.set(cache_key, raw)
        return parsed

    def _call_gemini(
        self,
        prompt: str,
        *,
        system_instruction: str,
        temperature: float,
        high_quality: bool,
        json_mode: bool,
    ) -> str:
        from google.genai import types

        client = GeminiClient(get_gemini_api_keys(self.settings))
        model = self._active_model_name(high_quality)
        cfg_kwargs: dict[str, Any] = {"temperature": temperature}
        if system_instruction:
            # Static-first system_instruction unlocks Gemini Implicit Prefix Caching!
            cfg_kwargs["system_instruction"] = system_instruction
        if json_mode:
            cfg_kwargs["response_mime_type"] = "application/json"
        if high_quality and self.settings.get("gemini_thinking", True):
            try:
                cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=3072)
            except Exception:
                pass

        models_to_try = [model] + [m for m in GEMINI_FALLBACK_MODELS if m != model]
        last_err: Exception | None = None
        res = None

        for m in models_to_try:
            keys_order = gemini_key_pool.ordered_keys(client.api_keys)
            for key in keys_order:
                sdk_client = client.get_client(key)
                max_attempts = 2 if len(keys_order) > 1 else 3
                for attempt in range(max_attempts):
                    cfg_try = dict(cfg_kwargs)
                    if m == "gemini-2.5-flash":
                        cfg_try.pop("thinking_config", None)
                    try:
                        res = sdk_client.models.generate_content(
                            model=m,
                            contents=prompt,
                            config=types.GenerateContentConfig(**cfg_try),
                        )
                        break
                    except Exception as exc:
                        last_err = exc
                        err_s = str(exc)
                        if "thinking" in err_s.lower() and "thinking_config" in cfg_try:
                            cfg_kwargs.pop("thinking_config", None)
                            continue
                        err_low = err_s.lower()
                        if "api_key_invalid" in err_low or "api key not valid" in err_low:
                            gemini_key_pool.mark_rate_limited(key, cooldown_sec=3600.0)
                            if len(keys_order) > 1:
                                break
                        if is_rate_limit_error(err_s):
                            gemini_key_pool.mark_rate_limited(key, cooldown_sec=65.0)
                            if len(keys_order) > 1:
                                # Instantly switch to next healthy API key with zero delay!
                                break
                            time.sleep(2.5 * (attempt + 1))
                            continue
                        if any(k in err_s for k in ("503", "504", "500", "UNAVAILABLE", "DEADLINE_EXCEEDED", "timed out", "timeout")):
                            if ("504" in err_s or "DEADLINE_EXCEEDED" in err_s) and "thinking_config" in cfg_try:
                                cfg_kwargs.pop("thinking_config", None)
                            time.sleep(2.0 * (attempt + 1))
                            continue
                        if "404" in err_s or "NOT_FOUND" in err_s:
                            break
                        raise
                if res is not None:
                    break
                if last_err and ("404" in str(last_err) or "NOT_FOUND" in str(last_err)):
                    break
            if res is not None:
                break

        if res is None:
            raise GeminiClientError(f"All Gemini models failed after retries: {last_err}")

        text = (res.text or "").strip()
        if not text:
            raise GeminiClientError(f"Gemini ({model}) returned an empty response.")
        return text

    def _call_openai_compat(
        self,
        prompt: str,
        *,
        system_instruction: str,
        temperature: float,
        json_mode: bool,
    ) -> str:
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

        messages: list[dict[str, Any]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": model,
            "temperature": temperature,
            "messages": messages,
        }
        if json_mode and "claude" not in model.lower():
            payload["response_format"] = {"type": "json_object"}

        with httpx.Client(timeout=180.0) as http:
            r = http.post(f"{base_url}/chat/completions", headers=headers, json=payload)
            if r.status_code >= 400:
                raise GeminiClientError(f"OpenAI-Compat API error ({r.status_code}): {r.text[:400]}")
            data = r.json()
            return str(data["choices"][0]["message"]["content"]).strip()

    def _call_anthropic(self, prompt: str, *, system_instruction: str, temperature: float) -> str:
        api_key = str(self.settings.get("anthropic_api_key") or "").strip()
        model = str(self.settings.get("anthropic_model") or "claude-sonnet-4-5").strip()
        if not api_key:
            raise GeminiClientError("Chưa nhập Anthropic Claude API Key trong Cài đặt.")

        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": 8192,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system_instruction:
            # Ephemeral prompt caching on Anthropic cuts repeated system prompt cost by 90%
            payload["system"] = [
                {
                    "type": "text",
                    "text": system_instruction,
                    "cache_control": {"type": "ephemeral"},
                }
            ]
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
