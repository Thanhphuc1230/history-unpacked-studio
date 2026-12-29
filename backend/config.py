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


def get_default_projects_dir() -> Path:
    """Keep all video projects on the same drive as studio-app (outside dist/ so rebuilds never wipe them)."""
    app_root = get_app_root()
    # If running from studio-app/dist/HistoryUnpackedStudio/HistoryUnpackedStudio.exe -> studio-app/projects
    if app_root.parent.name.lower() == "dist" and app_root.parent.parent.exists():
        return app_root.parent.parent / "projects"
    return app_root / "projects"


APP_ROOT = get_app_root()
BUNDLE_ROOT = get_bundle_root()

ENGINE_DIR = BUNDLE_ROOT / "engine"
QA_DIR = ENGINE_DIR / "qa"
DEFAULT_MASTER_PROMPT_PATH = BUNDLE_ROOT / "data" / "default_master_prompt.md"
EVERYDAY_EDUCATION_VI_PROMPT_PATH = BUNDLE_ROOT / "data" / "everyday_education_vi_master_prompt.md"
CHINESE_DRAMA_3D_PROMPT_PATH = BUNDLE_ROOT / "data" / "chinese_drama_3d_master_prompt.md"
CAPITAL_CHRONICLES_PROMPT_PATH = BUNDLE_ROOT / "data" / "capital_chronicles_master_prompt.md"
CRONICAS_OCULTAS_ES_PROMPT_PATH = BUNDLE_ROOT / "data" / "cronicas_ocultas_es_master_prompt.md"
INGENIERIA_OCULTA_ES_PROMPT_PATH = BUNDLE_ROOT / "data" / "ingenieria_oculta_es_master_prompt.md"
DEFAULT_COMPLETED_TOPICS_PATH = BUNDLE_ROOT / "data" / "completed_topics.json"

DATA_DIR = get_user_data_dir()
SETTINGS_PATH = DATA_DIR / "studio_settings.json"
PROFILES_DIR = DATA_DIR / "prompt_profiles"
COMPLETED_TOPICS_PATH = DATA_DIR / "completed_topics.json"
DEFAULT_PROJECTS_DIR = get_default_projects_dir()
DEFAULT_DOWNLOADS_DIR = Path.home() / "Downloads"


DEFAULT_SETTINGS: dict[str, Any] = {
    # AI Provider Routing
    "ai_provider": "gemini",  # "gemini" | "openai_compat" | "anthropic" | "cli_agent"
    "gemini_api_key": "",
    "gemini_api_keys": [],  # Multi-key pool for Free-Tier auto-rotation & 429 failover
    "text_model": "gemini-3.8-flash",
    "fast_model": "gemini-2.5-flash",
    "gemini_thinking": True,
    "openai_base_url": "https://openrouter.ai/api/v1",
    "openai_api_key": "",
    "openai_model": "anthropic/claude-sonnet-4",
    "anthropic_api_key": "",
    "anthropic_model": "claude-sonnet-4-5",
    "cli_agent_command": "agy -p",
    # Role-Based Multi-AI Keys (Groq QA Critic + OpenRouter :free for Clarity, SEO & Fallback)
    "groq_api_key": "",
    "groq_model": "openai/gpt-oss-120b",
    "groq_base_url": "https://api.groq.com/openai/v1",
    "openrouter_api_key": "",
    "openrouter_model": "openrouter/free",
    "openrouter_base_url": "https://openrouter.ai/api/v1",
    # Subtle Motion (Ken Burns) in Stage 7 (off by default for 5-10x faster 4-core rendering)
    "subtle_motion": True,
    "zoom_factor": 1.05,
    "video_transitions": True,
    "video_sfx": True,
    "video_meme_sfx": True,
    "video_dynamic_fx": True,
    "video_host_pack": "daily_why",  # "" to disable; only active for VI 2D doodle videos
    "auto_bgm": True,
    "bgm_db": -26.0,
    # Stage 6 image generation mode: "manual_flow" (default, highest quality) | "cloudflare" (fast, auto 8 threads)
    "image_gen_mode": "manual_flow",
    # Cloudflare Workers AI (Free FLUX image pool with auto-switch on limit)
    "cloudflare_account_id": "",
    "cloudflare_api_token": "",
    "cloudflare_accounts": [],  # [{"name": str, "account_id": str, "api_token": str, "enabled": true}]
    # Google Drive / Local Archive Backup
    "backup_dir": "",
    # YouTube Data API v3 Auto-Upload & Multi-Channel Accounts
    "youtube_client_id": "",
    "youtube_client_secret": "",
    "youtube_channels": [],  # list of {"id": str, "name": str, "client_id": str, "client_secret": str}
    # Preferred external browser for OAuth & Studio links ("coccoc" | "default" | "chrome" | "edge")
    "preferred_browser": "coccoc",
    "custom_browser_path": "",
    "project_categories": [],
    # Google Flow Multi-Profile Auto-Rotation
    "flow_url": "https://labs.google/fx/tools/flow",
    "flow_accounts": [],  # [{"browser": "chrome", "profile_dir": "Profile 3", "name": "...", "email": "...", "enabled": true}]
    # Expressive Voice Studio
    "tts_engine": "gemini_tts",  # "gemini_tts" | "vieneu_tts" | "edge_tts_pro" | "kokoro_tts"
    "kokoro_tts_voice": "am_michael",
    "gemini_tts_model": "gemini-3.8-flash-tts",
    "gemini_tts_voice": "Charon",
    "gemini_tts_style": (
        "Narrate in a calm, warm, intelligent documentary voice in English. "
        "Keep a crisp, engaging pace—never monotone or sleepy. "
        "Add subtle vocal intrigue on questions, slight tension before counterintuitive twists, "
        "and brief natural pauses between dramatic shifts."
    ),
    "vieneu_api_key": "",
    "vieneu_tts_voice": "son-ky",
    "vieneu_tts_emotion": "storytelling",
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
    "short_mode": "short_30s",  # "short_30s" (30-55s hook) | "full_3m" (90-175s complete idea)
    # UI & Language
    "theme": "system",  # "light" | "dark" | "system"
    "language": "vi",
    "show_guide_on_startup": True,
    # Google Sheets Sync
    "google_sheets_spreadsheet_id": "",
    "google_sheets_key_path": "",
    "google_sheets_auto_sync": True,
    # Hot Notes / Channel Playbook scratchpad
    "hot_notes": "",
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
    # Keep gemini_api_keys list and primary gemini_api_key in sync
    raw_keys = settings.get("gemini_api_keys")
    cleaned_keys: list[str] = []
    if isinstance(raw_keys, list):
        for k in raw_keys:
            s = str(k or "").strip()
            if s and s not in cleaned_keys:
                cleaned_keys.append(s)
    primary = str(settings.get("gemini_api_key") or "").strip()
    if primary and primary not in cleaned_keys:
        cleaned_keys.insert(0, primary)
    settings["gemini_api_keys"] = cleaned_keys
    if cleaned_keys and not primary:
        settings["gemini_api_key"] = cleaned_keys[0]
    pdir_str = str(settings.get("projects_dir", ""))
    migrated = False
    if (
        not pdir_str
        or "\\dist\\HistoryUnpackedStudio\\projects" in pdir_str
        or "\\Documents\\HistoryUnpackedStudio\\projects" in pdir_str
    ):
        settings["projects_dir"] = str(DEFAULT_PROJECTS_DIR)
        migrated = True

    # Auto-migrate deprecated Gemini 2.5 models in existing user settings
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


def get_gemini_api_keys(settings: dict[str, Any] | None = None) -> list[str]:
    """Return deduplicated list of configured Gemini API keys (multi-key pool + primary + env)."""
    cfg = settings if settings is not None else load_settings()
    keys: list[str] = []
    raw_list = cfg.get("gemini_api_keys")
    if isinstance(raw_list, list):
        for k in raw_list:
            s = str(k or "").strip()
            if s and s not in keys:
                keys.append(s)
    primary = str(cfg.get("gemini_api_key") or "").strip()
    if primary and primary not in keys:
        keys.insert(0, primary)
    env_k = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_k and env_k not in keys:
        keys.append(env_k)
    return keys


def save_settings(updates: dict[str, Any]) -> dict[str, Any]:
    ensure_data_dirs()
    current = load_settings()
    for k, v in updates.items():
        if k in DEFAULT_SETTINGS:
            current[k] = v
    # Normalize gemini_api_keys <-> gemini_api_key
    if "gemini_api_keys" in updates and isinstance(updates["gemini_api_keys"], list):
        cleaned: list[str] = []
        for item in updates["gemini_api_keys"]:
            s = str(item or "").strip()
            if s and s not in cleaned:
                cleaned.append(s)
        current["gemini_api_keys"] = cleaned
        current["gemini_api_key"] = cleaned[0] if cleaned else ""
    elif "gemini_api_key" in updates:
        primary = str(updates["gemini_api_key"] or "").strip()
        existing = [str(x).strip() for x in (current.get("gemini_api_keys") or []) if str(x).strip()]
        if primary:
            existing = [primary] + [x for x in existing if x != primary]
        current["gemini_api_key"] = primary
        current["gemini_api_keys"] = existing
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
    if EVERYDAY_EDUCATION_VI_PROMPT_PATH.exists():
        profiles.append(
            {
                "id": "everyday_education_vi_default",
                "name": "Giáo dục Hằng ngày (Tiếng Việt) — Master Prompt (Default)",
                "path": str(EVERYDAY_EDUCATION_VI_PROMPT_PATH),
                "content": EVERYDAY_EDUCATION_VI_PROMPT_PATH.read_text(encoding="utf-8"),
            }
        )
    if CHINESE_DRAMA_3D_PROMPT_PATH.exists():
        profiles.append(
            {
                "id": "chinese_drama_3d_default",
                "name": "Phim Ngắn 3D Trung Quốc (Series Đa Nhân Vật) — Master Prompt",
                "path": str(CHINESE_DRAMA_3D_PROMPT_PATH),
                "content": CHINESE_DRAMA_3D_PROMPT_PATH.read_text(encoding="utf-8"),
            }
        )
    if CAPITAL_CHRONICLES_PROMPT_PATH.exists():
        profiles.append(
            {
                "id": "capital_chronicles_default",
                "name": "Capital Chronicles — US Finance & Business History",
                "path": str(CAPITAL_CHRONICLES_PROMPT_PATH),
                "content": CAPITAL_CHRONICLES_PROMPT_PATH.read_text(encoding="utf-8"),
            }
        )
    if CRONICAS_OCULTAS_ES_PROMPT_PATH.exists():
        profiles.append(
            {
                "id": "cronicas_ocultas_es_default",
                "name": "Crónicas Ocultas (ES) — Historia Oculta & Geografía Misteriosa",
                "path": str(CRONICAS_OCULTAS_ES_PROMPT_PATH),
                "content": CRONICAS_OCULTAS_ES_PROMPT_PATH.read_text(encoding="utf-8"),
            }
        )
    if INGENIERIA_OCULTA_ES_PROMPT_PATH.exists():
        profiles.append(
            {
                "id": "ingenieria_oculta_es_default",
                "name": "Ingeniería Oculta (ES) — Ingeniería, Mecánica e Historia (Yukkuri-Style)",
                "path": str(INGENIERIA_OCULTA_ES_PROMPT_PATH),
                "content": INGENIERIA_OCULTA_ES_PROMPT_PATH.read_text(encoding="utf-8"),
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


CHANNEL_PROFILES: dict[str, dict[str, Any]] = {
    "vi_short_edutainment": {
        "id": "vi_short_edutainment",
        "name": "Daily Why (@DailyWhy-vn): Khoa học & Tâm lý đời thường",
        "subtitle": "Mascot tóc đỏ · Nghịch lý · So sánh A vs B (1.800–2.200 từ · >= 8:00)",
        "language": "vi",
        "master_prompt_id": "everyday_education_vi_default",
        "min_words": 1800,
        "max_words": 2200,
        "hard_floor": 1650,
        "hard_ceiling": 2350,
        "duration_label": "~9:00–11:00 phút",
        "on_screen_text_rule": "Tiếng Việt IN HOA cực ngắn (1–3 từ, ít dấu phức tạp để tránh lỗi font trên model tạo ảnh).",
        "description": "Kênh Daily Why (@DailyWhy-vn): khoa học đời thường, não bộ, tâm lý hành vi kiểu @VeKhoaHoc; giữ mascot cố định, Shorts phễu 40–60s hoặc độc lập 90–150s.",
    },
    "en_history_survival": {
        "id": "en_history_survival",
        "name": "History Unpacked (@HistoryUnpackedLab): Ancient Survival (EN-US)",
        "subtitle": "Extreme ancient survival I/You POV (1,600–1,800 words · >= 8:00)",
        "language": "en",
        "master_prompt_id": "ancient_humans_default",
        "min_words": 1600,
        "max_words": 1800,
        "hard_floor": 1500,
        "hard_ceiling": 1950,
        "duration_label": "~9:30–11:00 min",
        "on_screen_text_rule": "100% English ultra-short bold uppercase labels (1–3 words).",
        "description": "Strictly locked to immersive I/You survival & extreme ancient history (Ice Age, poisons, prehistoric life) with recurring narrator character.",
    },
    "3d_chinese_drama": {
        "id": "3d_chinese_drama",
        "name": "Phim Ngắn 3D Trung Quốc (Series Đa Nhân Vật)",
        "subtitle": "Thoại tát mặt · Khóa cứng 3D MetaHuman · Giọng riêng từng nhân vật (~60–90s/tập)",
        "language": "vi",
        "visual_style": "3d_animation",
        "master_prompt_id": "chinese_drama_3d_default",
        "min_words": 180,
        "max_words": 280,
        "hard_floor": 140,
        "hard_ceiling": 360,
        "duration_label": "~60–90 giây",
        "on_screen_text_rule": "Tiếng Việt IN HOA cực ngắn (2–5 từ) cho cú lật hoặc tên nhân vật.",
        "description": "Series phim ngắn 3D Trung Quốc có khóa cứng ngoại hình nhân vật MetaHuman, phân vai giọng nói riêng từng nhân vật.",
    },
    "capital_chronicles": {
        "id": "capital_chronicles",
        "name": "Chronicles of Empires (@ChroniclesOfEmpiresUS)",
        "subtitle": "No recurring host · Business & Empire Case Study (1,600–1,800 words · >= 8:00)",
        "language": "en",
        "master_prompt_id": "capital_chronicles_default",
        "min_words": 1600,
        "max_words": 1800,
        "hard_floor": 1500,
        "hard_ceiling": 1950,
        "duration_label": "~9:30–11:00 min",
        "on_screen_text_rule": "100% English ultra-short bold uppercase finance labels (1–3 words, dollar numbers).",
        "description": "Chronicles of Empires (@ChroniclesOfEmpiresUS): US corporate collapses, billion-dollar mistakes & empire documentaries (25-54 high-RPM audience, no host).",
    },
    "cronicas_ocultas": {
        "id": "cronicas_ocultas",
        "name": "Crónicas Ocultas (@CronicasOcultasES): Historia & Geografía (ES)",
        "subtitle": "Sin mascota · Historia oculta & Geografía misteriosa (1.550–1.800 palabras · >= 8:00 · Short 3 min)",
        "language": "es",
        "master_prompt_id": "cronicas_ocultas_es_default",
        "min_words": 1550,
        "max_words": 1800,
        "hard_floor": 1450,
        "hard_ceiling": 1950,
        "duration_label": "~9:00–11:00 min",
        "on_screen_text_rule": "100% Spanish ultra-short bold uppercase labels (1–3 words or key numbers/years).",
        "description": "Crónicas Ocultas (@CronicasOcultasES): Deep-niche hidden history & mysterious geography for Spain/LATAM with documentary voice (es-ES-AlvaroNeural) and 3-min hot Shorts.",
    },
    "ingenieria_oculta_es": {
        "id": "ingenieria_oculta_es",
        "name": "Ingeniería Oculta (@IngenieriaOcultaES): Ingeniería, Mecánica e Historia (ES)",
        "subtitle": "Inspirado en Yukkuri Japón · Mecánica antigua y tecnología (1.480–1.720 palabras · >= 8:00 · Short 3 min)",
        "language": "es",
        "master_prompt_id": "ingenieria_oculta_es_default",
        "min_words": 1480,
        "max_words": 1720,
        "hard_floor": 1380,
        "hard_ceiling": 1880,
        "duration_label": "~8:30–10:15 min",
        "on_screen_text_rule": "100% Spanish ultra-short bold uppercase engineering labels (1–3 words or physical numbers/years).",
        "description": "Ingeniería Oculta (@IngenieriaOcultaES): Engineering mysteries, ancient mechanics & modern tech history adapted from Japan's top Yukkuri science channels, narrated in calm documentary Spanish (es-ES-AlvaroNeural) with 3-min hot Shorts.",
    },
    "de_chroniken": {
        "id": "de_chroniken",
        "name": "Chroniken des Versagens (@ChronikenDesVersagens): Wirtschaft & Technik (DE)",
        "subtitle": "Kein Maskottchen · Technik- & Finanz-Dokumentation (1.600–1.800 Wörter · >= 8:00)",
        "language": "de",
        "master_prompt_id": "capital_chronicles_default",
        "min_words": 1600,
        "max_words": 1800,
        "hard_floor": 1500,
        "hard_ceiling": 1950,
        "duration_label": "~9:30–11:00 min",
        "on_screen_text_rule": "100% German ultra-short bold uppercase labels (1–3 words, numbers/years).",
        "description": "Chroniken des Versagens (DE): Engineering failures, megaprojects & financial collapses with authoritative German documentary voice (de-DE-ConradNeural).",
    },
    "pt_mente_oculta": {
        "id": "pt_mente_oculta",
        "name": "Mente Oculta BR (@menteocultabr): Psicologia & Cérebro (PT-BR)",
        "subtitle": "Psicologia comportamental & mistérios da mente (1.600–1.800 palavras · >= 8:00)",
        "language": "pt",
        "master_prompt_id": "default_master_prompt",
        "min_words": 1600,
        "max_words": 1800,
        "hard_floor": 1500,
        "hard_ceiling": 1950,
        "duration_label": "~9:30–11:00 min",
        "on_screen_text_rule": "100% Portuguese (BR) ultra-short bold uppercase labels (1–3 words).",
        "description": "Mente Oculta BR (PT-BR): Behavioral psychology, brain mysteries & dark psychology defense with calm Brazilian voice (pt-BR-AntonioNeural).",
    },
    "ja_yukkuri_tech": {
        "id": "ja_yukkuri_tech",
        "name": "機械と歴史の謎ゆっくり解説 (@kikai_rekishi_nazo): 技術・歴史 (JA)",
        "subtitle": "古代技術・機械・歴史の謎 (4.500–5.500 文字 · >= 8:00)",
        "language": "ja",
        "master_prompt_id": "capital_chronicles_default",
        "min_words": 1400,
        "max_words": 1800,
        "hard_floor": 1200,
        "hard_ceiling": 2000,
        "duration_label": "~9:30–11:00 min",
        "on_screen_text_rule": "100% Japanese crisp bold short labels (2–6 characters or key numbers).",
        "description": "機械と歴史の謎 (JA): Ancient engineering, lost technology & modern mechanics narrated in crisp Japanese voice (ja-JP-KeitaNeural).",
    },
}


def get_channel_profiles() -> list[dict[str, Any]]:
    """Return built-in standard channel profiles with word-count & language rules."""
    return list(CHANNEL_PROFILES.values())


def get_channel_profile(profile_id: str | None, language: str = "en") -> dict[str, Any]:
    """Resolve channel profile by ID, falling back gracefully by language."""
    pid = (profile_id or "").strip()
    if pid in CHANNEL_PROFILES:
        return CHANNEL_PROFILES[pid]
    lang = (language or "").lower()
    if lang.startswith("vi"):
        return CHANNEL_PROFILES["vi_short_edutainment"]
    if lang.startswith("es"):
        return CHANNEL_PROFILES["cronicas_ocultas"]
    if lang.startswith("de"):
        return CHANNEL_PROFILES["de_chroniken"]
    if lang.startswith("pt"):
        return CHANNEL_PROFILES["pt_mente_oculta"]
    if lang.startswith("ja"):
        return CHANNEL_PROFILES["ja_yukkuri_tech"]
    return CHANNEL_PROFILES["en_history_survival"]


def save_prompt_profile(profile_id: str, name: str, content: str) -> dict[str, str]:
    ensure_data_dirs()
    safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in profile_id.lower()).strip("_") or "custom"
    payload = {"id": safe_id, "name": name.strip() or safe_id, "content": content}
    out_path = PROFILES_DIR / f"{safe_id}.json"
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def load_completed_topics() -> list[dict[str, str]]:
    """Return deduplicated list of already-produced topics (seeded + AppData + projects dir)."""
    ensure_data_dirs()
    by_slug: dict[str, dict[str, str]] = {}

    for src in (DEFAULT_COMPLETED_TOPICS_PATH, COMPLETED_TOPICS_PATH):
        if src.exists():
            try:
                items = json.loads(src.read_text(encoding="utf-8"))
                if isinstance(items, list):
                    for item in items:
                        if isinstance(item, dict) and item.get("slug"):
                            by_slug[str(item["slug"])] = {
                                "slug": str(item["slug"]),
                                "title": str(item.get("title") or item["slug"].replace("_", " ").title()),
                                "status": str(item.get("status") or "completed"),
                                "notes": str(item.get("notes") or ""),
                            }
            except Exception:
                pass

    # Also include any project folder currently in projects_dir
    proj_dir = get_projects_dir()
    for entry in sorted(proj_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        if entry.name not in by_slug:
            title = entry.name.replace("_", " ").title()
            st_file = entry / "pipeline_state.json"
            if st_file.exists():
                try:
                    st_data = json.loads(st_file.read_text(encoding="utf-8"))
                    if st_data.get("title"):
                        title = str(st_data["title"])
                except Exception:
                    pass
            by_slug[entry.name] = {
                "slug": entry.name,
                "title": title,
                "status": "in_progress",
                "notes": "Auto-detected from projects directory",
            }

    return list(by_slug.values())


def record_completed_topic(slug: str, title: str, status: str = "completed", notes: str = "") -> list[dict[str, str]]:
    """Persist a produced/in-progress topic into completed_topics.json so future ideas never duplicate it."""
    ensure_data_dirs()
    existing = {item["slug"]: item for item in load_completed_topics()}
    existing[slug] = {
        "slug": slug,
        "title": title.strip() or slug.replace("_", " ").title(),
        "status": status,
        "notes": notes,
    }
    ordered = list(existing.values())
    COMPLETED_TOPICS_PATH.write_text(json.dumps(ordered, indent=2, ensure_ascii=False), encoding="utf-8")
    return ordered

