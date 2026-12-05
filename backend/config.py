"""100% self-contained configuration & standard Windows AppData persistence."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any


def get_app_root() -> Path:
    """Return studio-app root (next to .exe when frozen, or studio-app/ in dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bundle_root() -> Path:
    """Return read-only bundled assets root (_MEIPASS when frozen, or studio-app/ in dev)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS).resolve()
    return Path(__file__).resolve().parent.parent


def get_user_data_dir() -> Path:
    """Return persistent Windows AppData folder that survives .exe rebuilds and updates."""
    env_dir = os.environ.get("HU_DATA_DIR")
    if env_dir:
        return Path(env_dir)
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "HistoryUnpackedStudio"
    return Path.home() / ".history_unpacked_studio"


APP_ROOT = get_app_root()
BUNDLE_ROOT = get_bundle_root()

ENGINE_DIR = BUNDLE_ROOT / "engine"
QA_DIR = ENGINE_DIR / "qa"
DEFAULT_MASTER_PROMPT_PATH = BUNDLE_ROOT / "data" / "default_master_prompt.md"

DATA_DIR = get_user_data_dir()
SETTINGS_PATH = DATA_DIR / "studio_settings.json"
PROFILES_DIR = DATA_DIR / "prompt_profiles"
DEFAULT_PROJECTS_DIR = Path.home() / "Documents" / "HistoryUnpackedStudio" / "projects"
DEFAULT_DOWNLOADS_DIR = Path.home() / "Downloads"


DEFAULT_SETTINGS: dict[str, Any] = {
    # AI Provider Routing
    "ai_provider": "gemini",  # "gemini" | "openai_compat" | "anthropic" | "cli_agent"
    "gemini_api_key": "",
    "text_model": "gemini-3.8-flash",
    "fast_model": "gemini-2.5-flash",
    "gemini_thinking": True,
    "openai_base_url": "https://openrouter.ai/api/v1",
    "openai_api_key": "",
    "openai_model": "anthropic/claude-sonnet-4",
    "anthropic_api_key": "",
    "anthropic_model": "claude-sonnet-4-5",
    "cli_agent_command": "agy -p",
    # Expressive Voice Studio
    "tts_engine": "gemini_tts",  # "gemini_tts" | "edge_tts_pro"
    "gemini_tts_model": "gemini-3.8-flash-tts",
    "gemini_tts_voice": "Charon",
    "gemini_tts_style": (
        "Narrate in a calm, warm, intelligent documentary voice in English. "
        "Keep a crisp, engaging pace—never monotone or sleepy. "
        "Add subtle vocal intrigue on questions, slight tension before counterintuitive twists, "
        "and brief natural pauses between dramatic shifts."
    ),
    "edge_tts_voice": "en-US-AndrewNeural",
    # Local Whisper & Flow Bridge
    "whisper_model": "tiny.en",
    "whisper_device": "auto",
    "projects_dir": str(DEFAULT_PROJECTS_DIR),
    "flow_downloads_dir": str(DEFAULT_DOWNLOADS_DIR),
    "auto_watch_flow": True,
    "min_slide_sec": 3.5,
    "target_slide_sec": 5.5,
    "short_duration_sec": 45,
    # UI & Language
    "theme": "light",
    "language": "vi",
    "show_guide_on_startup": True,
}


def ensure_data_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    DEFAULT_PROJECTS_DIR.mkdir(parents=True, exist_ok=True)


def _migrate_legacy_settings_if_needed() -> None:
    """One-time migration from legacy app-local data/studio_settings.json into %APPDATA%."""
    if SETTINGS_PATH.exists():
        return
    legacy = APP_ROOT / "data" / "studio_settings.json"
    if legacy.exists():
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(legacy, SETTINGS_PATH)


def load_settings() -> dict[str, Any]:
    ensure_data_dirs()
    _migrate_legacy_settings_if_needed()
    settings = dict(DEFAULT_SETTINGS)
    if SETTINGS_PATH.exists():
        try:
            saved = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                settings.update(saved)
        except Exception:
            pass
    if not settings.get("gemini_api_key"):
        settings["gemini_api_key"] = os.environ.get("GEMINI_API_KEY", "")
    if not settings.get("projects_dir") or "\\dist\\HistoryUnpackedStudio\\projects" in str(
        settings.get("projects_dir", "")
    ):
        settings["projects_dir"] = str(DEFAULT_PROJECTS_DIR)

    # Auto-migrate deprecated Gemini 2.5 models in existing user settings
    migrated = False
    if settings.get("text_model") in ("gemini-2.5-pro", "gemini-2.5-pro-preview"):
        settings["text_model"] = "gemini-3.8-flash"
        migrated = True
    if settings.get("fast_model") in ("gemini-2.5-pro", "gemini-3.8-flash"):
        settings["fast_model"] = "gemini-2.5-flash"
        migrated = True
    if settings.get("gemini_tts_model") in (
        "gemini-2.5-flash-preview-tts",
        "gemini-2.5-pro-preview-tts",
        "gemini-3.1-flash-tts-preview",
    ):
        settings["gemini_tts_model"] = "gemini-3.8-flash-tts"
        migrated = True
    if migrated and SETTINGS_PATH.exists():
        try:
            SETTINGS_PATH.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    return settings


def get_projects_dir() -> Path:
    p = Path(load_settings().get("projects_dir") or DEFAULT_PROJECTS_DIR)
    p.mkdir(parents=True, exist_ok=True)
    return p


def save_settings(updates: dict[str, Any]) -> dict[str, Any]:
    ensure_data_dirs()
    current = load_settings()
    for k, v in updates.items():
        if k in DEFAULT_SETTINGS:
            current[k] = v
    SETTINGS_PATH.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8")
    return current


def list_prompt_profiles() -> list[dict[str, str]]:
    """Return built-in default master prompt plus any saved custom profiles."""
    ensure_data_dirs()
    profiles: list[dict[str, str]] = []
    if DEFAULT_MASTER_PROMPT_PATH.exists():
        profiles.append(
            {
                "id": "ancient_humans_default",
                "name": "Ancient Humans — Master Prompt (Default)",
                "path": str(DEFAULT_MASTER_PROMPT_PATH),
                "content": DEFAULT_MASTER_PROMPT_PATH.read_text(encoding="utf-8"),
            }
        )
    for fp in sorted(PROFILES_DIR.glob("*.json")):
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            if "id" in data and "name" in data and "content" in data:
                profiles.append(data)
        except Exception:
            continue
    return profiles


def save_prompt_profile(profile_id: str, name: str, content: str) -> dict[str, str]:
    ensure_data_dirs()
    safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in profile_id.lower()).strip("_") or "custom"
    payload = {"id": safe_id, "name": name.strip() or safe_id, "content": content}
    out_path = PROFILES_DIR / f"{safe_id}.json"
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload
