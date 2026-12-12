"""Persistent per-character voice casting for 3D series & multi-speaker scripts."""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path
from typing import Any

from backend.config import get_user_data_dir

DEFAULT_SERIES_CHARACTER_VOICES: dict[str, dict[str, str]] = {
    "Hợp Đồng Bữa Sáng": {
        "__narrator__": "vi-VN-HoaiMyNeural",
        "Tô Niệm": "vi-VN-HoaiMyNeural",
        "Lục Cẩn Thần": "vi-VN-NamMinhNeural@deep",
        "Lâm Nhược Vy": "vi-VN-HoaiMyNeural@bright",
        "Lục Tử Hiên": "vi-VN-NamMinhNeural@bright",
        "Lục Lão Phu Nhân": "vi-VN-HoaiMyNeural@calm",
        "Hạ Tinh": "vi-VN-HoaiMyNeural@fast",
        "Trần Mặc": "vi-VN-NamMinhNeural",
    }
}


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).replace("đ", "d").replace("Đ", "D")


def _norm_key(name: str) -> str:
    return " ".join(_strip_accents(name).lower().split())


def _voices_file_path() -> Path:
    return get_user_data_dir() / "series_character_voices.json"


def load_all_series_voices() -> dict[str, dict[str, str]]:
    path = _voices_file_path()
    data: dict[str, dict[str, str]] = {}
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data = {str(k): {str(ck): str(cv) for ck, cv in v.items()} for k, v in raw.items() if isinstance(v, dict)}
        except Exception:
            data = {}
    changed = False
    for s_name, defaults in DEFAULT_SERIES_CHARACTER_VOICES.items():
        if s_name not in data:
            data[s_name] = dict(defaults)
            changed = True
        else:
            for k, v in defaults.items():
                if k not in data[s_name]:
                    data[s_name][k] = v
                    changed = True
    if changed or not path.exists():
        save_all_series_voices(data)
    return data


def save_all_series_voices(data: dict[str, dict[str, str]]) -> Path:
    path = _voices_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


def get_character_voice_map(
    series_name: str,
    *,
    project_dir: Path | None = None,
    language: str = "vi",
) -> dict[str, str]:
    """Return persistent character -> Edge-TTS voice map for a series (auto-persisted)."""
    all_voices = load_all_series_voices()
    key = series_name.strip() or ("__default_vi__" if language == "vi" else "__default_en__")
    voice_map = dict(all_voices.get(key) or {})

    # Merge any per-episode overrides from src/series_scenes.json without overwriting user-saved globals
    if project_dir is not None:
        sc_path = project_dir / "src" / "series_scenes.json"
        if sc_path.exists():
            try:
                sc_data = json.loads(sc_path.read_text(encoding="utf-8"))
                ep_voices = sc_data.get("character_voices")
                if isinstance(ep_voices, dict):
                    for ck, cv in ep_voices.items():
                        if ck and cv:
                            voice_map[str(ck)] = str(cv)
            except Exception:
                pass

    if "__narrator__" not in voice_map:
        voice_map["__narrator__"] = "vi-VN-HoaiMyNeural" if language == "vi" else "en-US-AndrewNeural"

    if key not in all_voices or all_voices[key] != voice_map:
        all_voices[key] = voice_map
        save_all_series_voices(all_voices)

    return voice_map


def save_series_character_voices(series_name: str, voice_map: dict[str, str]) -> dict[str, str]:
    """Persist updated character voice map for a series."""
    all_voices = load_all_series_voices()
    clean_map = {str(k).strip(): str(v).strip() for k, v in voice_map.items() if str(k).strip() and str(v).strip()}
    all_voices[series_name.strip()] = clean_map
    save_all_series_voices(all_voices)
    return clean_map


def lookup_speaker_voice(speaker: str, voice_map: dict[str, str]) -> str | None:
    """Case- and accent-insensitive lookup for a character name in voice_map."""
    if not speaker or not voice_map:
        return None
    if speaker in voice_map:
        return voice_map[speaker]
    target = _norm_key(speaker)
    for k, v in voice_map.items():
        if _norm_key(k) == target:
            return v
    return None
