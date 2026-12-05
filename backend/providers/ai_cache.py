"""Persistent SQLite-backed LLM response cache (diskcache) + live token savings telemetry."""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Any

from diskcache import Cache

from backend.config import DATA_DIR

CACHE_DIR = DATA_DIR / "ai_cache"
DEFAULT_TTL_SEC = 14 * 24 * 3600  # 14 days


class AICacheManager:
    """Fast persistent local LLM cache with thread-safe token & hit telemetry."""

    def __init__(self, cache_dir: Path | None = None) -> None:
        self._dir = cache_dir or CACHE_DIR
        self._dir.mkdir(parents=True, exist_ok=True)
        self._cache = Cache(str(self._dir), size_limit=256 * 1024 * 1024)  # 256 MB cap
        self._lock = threading.Lock()
        self._stats: dict[str, int] = {
            "requests": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "tokens_saved_compression": 0,
            "tokens_saved_cache": 0,
        }

    @staticmethod
    def make_key(
        provider: str,
        model: str,
        system_instruction: str,
        prompt: str,
        json_mode: bool,
    ) -> str:
        raw = f"{provider}|{model}|{int(json_mode)}|{system_instruction}\n---\n{prompt}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(self, key: str, est_tokens: int = 0) -> str | None:
        val = self._cache.get(key)
        with self._lock:
            self._stats["requests"] += 1
            if isinstance(val, str):
                self._stats["cache_hits"] += 1
                self._stats["tokens_saved_cache"] += est_tokens
                return val
            self._stats["cache_misses"] += 1
        return None

    def set(self, key: str, value: str, ttl: int = DEFAULT_TTL_SEC) -> None:
        self._cache.set(key, value, expire=ttl)

    def record_compression_savings(self, tokens_saved: int) -> None:
        if tokens_saved > 0:
            with self._lock:
                self._stats["tokens_saved_compression"] += tokens_saved

    def clear(self) -> int:
        count = len(self._cache)
        self._cache.clear()
        return count

    def stats(self) -> dict[str, Any]:
        with self._lock:
            s = dict(self._stats)
        total = max(1, s["cache_hits"] + s["cache_misses"])
        s["hit_rate_pct"] = round(s["cache_hits"] * 100.0 / total, 1)
        s["cached_entries"] = len(self._cache)
        s["cache_size_kb"] = round(self._cache.volume() / 1024.0, 1)
        return s


ai_cache = AICacheManager()
