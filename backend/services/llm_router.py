"""Multi-Provider Role-Based LLM Router (Async OpenAI-Compatible + GeminiKeyPool + diskcache)."""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any, Literal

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

AIRole = Literal["writer", "qa_critic", "seo_optimizer", "fallback"]

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_OPENROUTER_MODEL = "openrouter/free"
GEMINI_ROLE_FALLBACKS = ("gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash")
OPENROUTER_FREE_MODELS = (
    "openrouter/free",
    "mistralai/mistral-small-3.1-24b-instruct:free",
    "google/gemma-4-26b-a4b-it:free",
    "google/gemma-4-31b-it:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
)
OPENROUTER_FREE_FALLBACKS = (
    "mistralai/mistral-small-3.1-24b-instruct:free",
    "google/gemma-4-26b-a4b-it:free",
    "openrouter/free",
)


class LLMRouterError(RuntimeError):
    """Raised when all providers in a role's fallback chain fail."""


def _parse_json_relaxed(raw: str) -> Any:
    """Extract and parse JSON even if a reasoning model wraps it in <think> tags or markdown fences."""
    cleaned = (raw or "").strip()
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        for pat in (r"(\{[\s\S]*\})", r"(\[[\s\S]*\])"):
            m = re.search(pat, cleaned)
            if m:
                try:
                    return json.loads(m.group(1))
                except json.JSONDecodeError:
                    continue
        raise LLMRouterError(f"AI returned invalid JSON:\n{cleaned[:400]}")


def _run_coro_sync(coro: Any) -> Any:
    """Run an async coroutine safely from sync code (even if an event loop is already running)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    import threading

    result_box: dict[str, Any] = {}
    exc_box: dict[str, BaseException] = {}

    def _runner() -> None:
        try:
            result_box["value"] = asyncio.run(coro)
        except BaseException as exc:  # noqa: BLE001
            exc_box["error"] = exc

    t = threading.Thread(target=_runner, daemon=True)
    t.start()
    t.join()
    if "error" in exc_box:
        raise exc_box["error"]
    return result_box.get("value")


class LLMRouter:
    """Role-based Multi-AI Router with OpenAI-compatible AsyncClient, GeminiKeyPool & diskcache."""

    def __init__(self, settings: dict[str, Any]) -> None:
        self.settings = settings

    def _openrouter_entries(self, or_url: str, or_key: str, primary_model: str) -> list[dict[str, str]]:
        """Build deduplicated OpenRouter :free fallback entries."""
        if not or_key:
            return []
        models: list[str] = []
        for m in [primary_model, *OPENROUTER_FREE_FALLBACKS]:
            ms = (m or "").strip()
            if ms and ms not in models:
                models.append(ms)
        return [
            {
                "kind": "openai_compat",
                "name": "openrouter",
                "base_url": or_url,
                "api_key": or_key,
                "model": mdl,
            }
            for mdl in models
        ]

    def _provider_chain(self, role: AIRole) -> list[dict[str, str]]:
        """Build ordered provider fallback chain for the requested role (direct Mistral removed -> OpenRouter :free)."""
        s = self.settings
        groq_key = str(s.get("groq_api_key") or "").strip()
        groq_model = str(s.get("groq_model") or DEFAULT_GROQ_MODEL).strip()
        groq_url = str(s.get("groq_base_url") or GROQ_BASE_URL).strip()

        or_key = str(s.get("openrouter_api_key") or "").strip()
        or_model = str(s.get("openrouter_model") or DEFAULT_OPENROUTER_MODEL).strip()
        or_url = str(s.get("openrouter_base_url") or OPENROUTER_BASE_URL).strip()
        or_entries = self._openrouter_entries(or_url, or_key, or_model)

        has_gemini = bool(get_gemini_api_keys(s))

        chain: list[dict[str, str]] = []
        if role == "writer":
            if has_gemini:
                chain.append({"kind": "gemini", "name": "gemini", "model": str(s.get("text_model") or "gemini-3.8-flash")})
            chain.extend(or_entries[:2])
        elif role == "qa_critic":
            if groq_key:
                chain.append({"kind": "openai_compat", "name": "groq", "base_url": groq_url, "api_key": groq_key, "model": groq_model})
            chain.extend(or_entries)
            if has_gemini:
                chain.append({"kind": "gemini", "name": "gemini", "model": str(s.get("fast_model") or "gemini-2.5-flash")})
        elif role == "seo_optimizer":
            chain.extend(or_entries)
            if groq_key:
                chain.append({"kind": "openai_compat", "name": "groq", "base_url": groq_url, "api_key": groq_key, "model": groq_model})
            if has_gemini:
                chain.append({"kind": "gemini", "name": "gemini", "model": str(s.get("fast_model") or "gemini-2.5-flash")})
        else:  # "fallback"
            chain.extend(or_entries)
            if groq_key:
                chain.append({"kind": "openai_compat", "name": "groq", "base_url": groq_url, "api_key": groq_key, "model": groq_model})
            if has_gemini:
                chain.append({"kind": "gemini", "name": "gemini", "model": str(s.get("fast_model") or "gemini-2.5-flash")})

        return chain

    def role_summary(self, role: AIRole) -> str:
        chain = self._provider_chain(role)
        if not chain:
            return f"{role}: unconfigured"
        primary = chain[0]
        return f"{primary['name']} ({primary['model']})"

    async def _call_openai_compat_async(
        self,
        *,
        provider_name: str,
        base_url: str,
        api_key: str,
        model: str,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.5,
        json_mode: bool = False,
        timeout_sec: float = 90.0,
    ) -> str:
        url = f"{base_url.rstrip('/')}/chat/completions"
        messages: list[dict[str, str]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        user_msg = prompt
        if json_mode and "json" not in prompt.lower():
            user_msg = f"{prompt}\n\nReturn ONLY valid JSON."
        messages.append({"role": "user", "content": user_msg})

        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        if provider_name == "openrouter":
            headers["HTTP-Referer"] = "https://github.com/Thanhphuc1230/history-unpacked-studio"
            headers["X-Title"] = "Studio Render Video AI"

        async with httpx.AsyncClient(timeout=timeout_sec) as client:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400 and json_mode and "response_format" in payload:
                # Some free/reasoning models reject response_format=json_object; retry without it
                payload.pop("response_format", None)
                resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                raise LLMRouterError(f"{provider_name} HTTP {resp.status_code}: {resp.text[:350]}")
            data = resp.json()

        choices = data.get("choices") or []
        if not choices:
            raise LLMRouterError(f"{provider_name} returned empty choices: {str(data)[:300]}")
        content = (choices[0].get("message") or {}).get("content") or ""
        if not content.strip():
            raise LLMRouterError(f"{provider_name} returned empty message content.")
        return content.strip()

    def _call_gemini_sync(
        self,
        *,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.5,
        json_mode: bool = False,
        primary_model: str = "gemini-3.8-flash",
    ) -> str:
        keys = get_gemini_api_keys(self.settings)
        if not keys:
            raise LLMRouterError("No Gemini API keys configured.")

        candidate_models: list[str] = []
        for m in [primary_model, *GEMINI_ROLE_FALLBACKS]:
            if m and m not in candidate_models:
                candidate_models.append(m)

        thinking = bool(self.settings.get("gemini_thinking", True))
        last_err: Exception | None = None

        for model_name in candidate_models:
            if not gemini_key_pool.has_available_key(keys):
                break
            tried_keys: set[str] = set()
            while len(tried_keys) < len(keys):
                api_key = gemini_key_pool.acquire_key(keys, exclude=tried_keys)
                if not api_key:
                    break
                tried_keys.add(api_key)
                client = GeminiClient(api_key)
                use_thinking = thinking
                for attempt in range(2):
                    try:
                        return client.generate_text(
                            prompt,
                            model=model_name,
                            system_instruction=system_instruction,
                            temperature=temperature,
                            thinking=use_thinking,
                            json_mode=json_mode,
                        )
                    except GeminiClientError as exc:
                        last_err = exc
                        err_str = str(exc)
                        if is_rate_limit_error(err_str):
                            gemini_key_pool.mark_rate_limited(api_key, err_str)
                            break
                        if ("504" in err_str or "DEADLINE_EXCEEDED" in err_str) and use_thinking and attempt == 0:
                            use_thinking = False
                            continue
                        if any(code in err_str for code in ("503", "504", "404", "UNAVAILABLE", "NOT_FOUND")):
                            break
                        raise
        raise LLMRouterError(f"Gemini pool failed: {last_err}")

    async def agenerate(
        self,
        role: AIRole,
        prompt: str,
        *,
        system_instruction: str = "",
        temperature: float = 0.5,
        json_mode: bool = False,
        use_cache: bool = True,
    ) -> tuple[str, str]:
        """Generate text/JSON for a given role, returning (raw_text, provider_used)."""
        chain = self._provider_chain(role)
        if not chain:
            raise LLMRouterError(
                f"No AI provider configured for role '{role}'. Please add API keys in Settings."
            )

        est_in = estimate_tokens(system_instruction) + estimate_tokens(prompt)
        primary = chain[0]
        cache_key = ai_cache.make_key(
            f"role:{role}:{primary['name']}",
            primary["model"],
            system_instruction,
            prompt,
            json_mode,
        )
        if use_cache:
            cached = ai_cache.get(cache_key, est_tokens=est_in)
            if cached is not None:
                return cached, f"{primary['name']}:{primary['model']} (cached)"

        errors: list[str] = []
        for entry in chain:
            try:
                if entry["kind"] == "openai_compat":
                    text = await self._call_openai_compat_async(
                        provider_name=entry["name"],
                        base_url=entry["base_url"],
                        api_key=entry["api_key"],
                        model=entry["model"],
                        prompt=prompt,
                        system_instruction=system_instruction,
                        temperature=temperature,
                        json_mode=json_mode,
                    )
                else:
                    text = await asyncio.to_thread(
                        self._call_gemini_sync,
                        prompt=prompt,
                        system_instruction=system_instruction,
                        temperature=temperature,
                        json_mode=json_mode,
                        primary_model=entry["model"],
                    )
                if use_cache and text:
                    ai_cache.set(cache_key, text)
                return text, f"{entry['name']}:{entry['model']}"
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{entry['name']}({entry['model']}): {str(exc)[:180]}")
                continue

        raise LLMRouterError(f"All providers failed for role '{role}': " + " | ".join(errors))

    def generate_text(
        self,
        role: AIRole,
        prompt: str,
        *,
        system_instruction: str = "",
        temperature: float = 0.5,
        use_cache: bool = True,
    ) -> tuple[str, str]:
        return _run_coro_sync(
            self.agenerate(
                role,
                prompt,
                system_instruction=system_instruction,
                temperature=temperature,
                json_mode=False,
                use_cache=use_cache,
            )
        )

    def generate_json(
        self,
        role: AIRole,
        prompt: str,
        *,
        system_instruction: str = "",
        temperature: float = 0.35,
        use_cache: bool = True,
    ) -> tuple[Any, str]:
        raw, used = _run_coro_sync(
            self.agenerate(
                role,
                prompt,
                system_instruction=system_instruction,
                temperature=temperature,
                json_mode=True,
                use_cache=use_cache,
            )
        )
        return _parse_json_relaxed(raw), used


async def test_provider_key(
    provider: str,
    api_key: str,
    *,
    model: str = "",
    base_url: str = "",
) -> dict[str, Any]:
    """Validate an API key for Gemini, Groq, or OpenRouter with a minimal ping."""
    key = (api_key or "").strip()
    prov = (provider or "").strip().lower()
    if prov == "mistral":
        return {
            "ok": False,
            "provider": "mistral",
            "message": "Direct Mistral API requires billing; please use OpenRouter (:free) instead.",
            "latency_ms": 0,
        }
    if not key:
        return {"ok": False, "provider": prov, "message": "API key is empty.", "latency_ms": 0}

    t0 = time.monotonic()
    try:
        if prov == "gemini":
            mdl = model.strip() or "gemini-2.5-flash"
            client = GeminiClient(key)
            reply = await asyncio.to_thread(
                client.generate_text,
                "Reply with exactly: OK",
                model=mdl,
                temperature=0.0,
                thinking=False,
            )
            ms = int((time.monotonic() - t0) * 1000)
            return {"ok": True, "provider": prov, "model": mdl, "message": f"OK ({reply[:30]})", "latency_ms": ms}

        defaults = {
            "groq": (GROQ_BASE_URL, DEFAULT_GROQ_MODEL),
            "openrouter": (OPENROUTER_BASE_URL, DEFAULT_OPENROUTER_MODEL),
        }
        def_url, def_model = defaults.get(prov, (OPENROUTER_BASE_URL, DEFAULT_OPENROUTER_MODEL))
        eff_url = (base_url or def_url).strip()
        eff_model = (model or def_model).strip()
        router = LLMRouter({})
        reply = await router._call_openai_compat_async(
            provider_name=prov,
            base_url=eff_url,
            api_key=key,
            model=eff_model,
            prompt="Reply with exactly: OK",
            temperature=0.0,
            json_mode=False,
            timeout_sec=25.0,
        )
        ms = int((time.monotonic() - t0) * 1000)
        return {"ok": True, "provider": prov, "model": eff_model, "message": f"OK ({reply[:30]})", "latency_ms": ms}
    except Exception as exc:  # noqa: BLE001
        ms = int((time.monotonic() - t0) * 1000)
        return {"ok": False, "provider": prov, "model": model, "message": str(exc)[:220], "latency_ms": ms}
