"""Persistent 3D Series Character Casting & Reference Image Lock service.

Ensures every 3D episode locks character faces, hairstyles, outfits, reference portraits,
and Edge-TTS voices BEFORE generating scene images/videos (zero impact on 2D YouTube).
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from backend.config import get_user_data_dir
from backend.services.character_voices import (
    get_character_voice_map,
    lookup_speaker_voice,
    save_series_character_voices,
)
from backend.services.series_importer import _FIXED_3D_LOCKS

REF_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")

_ROLE_HINTS: dict[str, tuple[str, tuple[str, ...]]] = {
    "tô niệm": ("Nữ chính (Thực tập sinh)", ("tô niệm", "mình", "thực tập sinh", "kẹp tóc")),
    "lục cẩn thần": ("Nam chính (Tổng tài)", ("lục cẩn thần", "tổng tài", "tổng giám đốc", "chữ ký")),
    "trần mặc": ("Trợ lý tổng tài", ("trần mặc", "trợ lý")),
    "lâm nhược vy": ("Nữ phụ (Đối thủ)", ("lâm nhược vy", "nhược vy")),
    "lục tử hiên": ("Nam phụ", ("lục tử hiên", "tử hiên")),
    "lục lão phu nhân": ("Bà nội tổng tài", ("lục lão phu nhân", "lão phu nhân", "bà nội")),
    "hạ tinh": ("Bạn thân nữ chính", ("hạ tinh",)),
}


def _slugify(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    ascii_s = "".join(c for c in nfkd if not unicodedata.combining(c)).replace("đ", "d").replace("Đ", "D")
    s = re.sub(r"[^a-z0-9]+", "-", ascii_s.lower()).strip("-")
    return s or "default-3d-series"


def _cast_root() -> Path:
    d = get_user_data_dir() / "character_cast"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cast_file(series_name: str) -> Path:
    return _cast_root() / f"{_slugify(series_name)}.json"


def _cast_images_dir(series_name: str) -> Path:
    d = _cast_root() / _slugify(series_name)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _default_portrait_prompt(name: str, lock_3d: str) -> str:
    return (
        f"Hyper-realistic Unreal Engine 5 MetaHuman 3D CGI character reference portrait, "
        f"100% Han Chinese East Asian cast (authentic Chinese facial features, fair porcelain skin, dark almond eyes), "
        f"{lock_3d}, clean studio lighting, sharp front-facing head-and-shoulders and upper body showing exact face, hairstyle, "
        f"hair accessories, and outfit details, clean light neutral gray studio background, 16:9 widescreen, 8K Unreal Engine 5 MetaHuman."
    )


def get_character_ref_image_path(series_name: str, char_id: str) -> Path | None:
    safe_id = _slugify(char_id)
    img_dir = _cast_images_dir(series_name)
    for ext in REF_IMAGE_EXTS:
        p = img_dir / f"{safe_id}{ext}"
        if p.is_file() and p.stat().st_size > 0:
            return p
    return None


def save_character_ref_image(series_name: str, char_id: str, data: bytes, filename: str = "ref.png") -> Path:
    safe_id = _slugify(char_id)
    ext = Path(filename).suffix.lower()
    if ext not in REF_IMAGE_EXTS:
        ext = ".png"
    img_dir = _cast_images_dir(series_name)
    for old_ext in REF_IMAGE_EXTS:
        old = img_dir / f"{safe_id}{old_ext}"
        if old.exists():
            old.unlink(missing_ok=True)
    dst = img_dir / f"{safe_id}{ext}"
    dst.write_bytes(data)
    return dst


def _detect_series_name(project_dir: Path, category: str = "") -> str:
    sc_path = project_dir / "src" / "series_scenes.json"
    if sc_path.is_file():
        try:
            s_name = str(json.loads(sc_path.read_text(encoding="utf-8")).get("series_name") or "").strip()
            if s_name:
                return s_name
        except Exception:
            pass
    if category and "/" in category:
        return category.split("/")[-1].strip()
    return category.strip() or "Hợp Đồng Bữa Sáng"


def extract_episode_characters(
    project_dir: Path,
    slug: str,
    *,
    category: str = "",
    language: str = "vi",
) -> dict[str, Any]:
    """Return all characters for this 3D episode (detected from script + series lock + saved cast)."""
    src = project_dir / "src"
    series_name = _detect_series_name(project_dir, category)
    series_slug = _slugify(series_name)

    # Combine script + series_scenes visual cues to detect which characters appear in THIS episode
    ep_text_parts: list[str] = []
    for sf in sorted(src.glob("script*.txt")):
        ep_text_parts.append(sf.read_text(encoding="utf-8", errors="replace"))
    sc_data: dict[str, Any] = {}
    sc_path = src / "series_scenes.json"
    if sc_path.is_file():
        try:
            sc_data = json.loads(sc_path.read_text(encoding="utf-8"))
            for sc in sc_data.get("scenes") or []:
                ep_text_parts.append(str(sc.get("spoken") or ""))
                ep_text_parts.append(str(sc.get("visual") or ""))
        except Exception:
            sc_data = {}
    ep_text_low = "\n".join(ep_text_parts).lower()

    # Load saved series cast (persisted across all episodes of the series)
    cast_path = _cast_file(series_name)
    saved_cast: dict[str, Any] = {}
    if cast_path.is_file():
        try:
            saved_cast = json.loads(cast_path.read_text(encoding="utf-8"))
        except Exception:
            saved_cast = {}
    saved_by_id: dict[str, dict[str, Any]] = {
        str(c.get("id")): c for c in (saved_cast.get("characters") or []) if isinstance(c, dict) and c.get("id")
    }

    voice_map = get_character_voice_map(series_name, project_dir=project_dir, language=language)

    # Gather candidate characters from saved cast + _FIXED_3D_LOCKS + [Speaker]: tags in script
    ordered_names: list[tuple[str, str]] = []  # (display_name, default_lock)
    seen_ids: set[str] = set()

    for c in saved_cast.get("characters") or []:
        if isinstance(c, dict) and c.get("name"):
            cid = _slugify(str(c["name"]))
            if cid not in seen_ids:
                seen_ids.add(cid)
                ordered_names.append((str(c["name"]), str(c.get("lock_3d") or "")))

    for low_name, lock_str in _FIXED_3D_LOCKS.items():
        disp = lock_str.split(" (", 1)[0].strip()
        cid = _slugify(disp)
        if cid not in seen_ids:
            seen_ids.add(cid)
            ordered_names.append((disp, lock_str))

    # Also detect any [Speaker]: tags from script
    for m in re.finditer(r"^\s*\[([^\[\]\n:]{2,32})\]\s*:", "\n".join(ep_text_parts), flags=re.MULTILINE):
        spk = m.group(1).strip()
        cid = _slugify(spk)
        if cid not in seen_ids:
            seen_ids.add(cid)
            ordered_names.append((spk, f"{spk} (young Chinese East Asian character, photorealistic MetaHuman 3D face, fair porcelain skin, dark almond eyes)"))

    characters: list[dict[str, Any]] = []
    for disp_name, default_lock in ordered_names:
        cid = _slugify(disp_name)
        saved = saved_by_id.get(cid) or {}
        role_default, hints = _ROLE_HINTS.get(disp_name.lower(), ("Nhân vật phụ", (disp_name.lower(),)))
        appears = any(h in ep_text_low for h in hints)

        lock_3d = str(saved.get("lock_3d") or default_lock).strip()
        portrait_prompt = str(saved.get("portrait_prompt") or _default_portrait_prompt(disp_name, lock_3d)).strip()
        voice = str(saved.get("voice") or lookup_speaker_voice(disp_name, voice_map) or ("vi-VN-HoaiMyNeural" if language == "vi" else "en-US-AndrewNeural"))
        ref_path = get_character_ref_image_path(series_name, cid)

        characters.append(
            {
                "id": cid,
                "name": disp_name,
                "role": str(saved.get("role") or role_default),
                "lock_3d": lock_3d,
                "portrait_prompt": portrait_prompt,
                "voice": voice,
                "has_ref_image": ref_path is not None,
                "ref_image_url": f"/api/projects/{slug}/characters/{cid}/ref-image?t={int(ref_path.stat().st_mtime)}" if ref_path else "",
                "appears_in_episode": appears,
            }
        )

    # Sort so characters appearing in THIS episode come first
    characters.sort(key=lambda c: (0 if c["appears_in_episode"] else 1, c["name"]))
    episode_count = sum(1 for c in characters if c["appears_in_episode"])

    return {
        "series_name": series_name,
        "series_slug": series_slug,
        "cast_locked": bool(saved_cast.get("cast_locked", False)),
        "episode_character_count": episode_count,
        "characters": characters,
    }


def save_episode_characters(
    project_dir: Path,
    slug: str,
    characters: list[dict[str, Any]],
    *,
    cast_locked: bool | None = None,
    category: str = "",
    language: str = "vi",
) -> dict[str, Any]:
    """Persist locked character descriptions, portrait prompts & voices across the entire 3D series."""
    series_name = _detect_series_name(project_dir, category)
    cast_path = _cast_file(series_name)
    existing: dict[str, Any] = {}
    if cast_path.is_file():
        try:
            existing = json.loads(cast_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    clean_chars: list[dict[str, Any]] = []
    voice_updates: dict[str, str] = {}
    lock_lines: list[str] = []

    for c in characters:
        name = str(c.get("name") or "").strip()
        if not name:
            continue
        cid = _slugify(str(c.get("id") or name))
        lock_3d = str(c.get("lock_3d") or "").strip()
        portrait_prompt = str(c.get("portrait_prompt") or _default_portrait_prompt(name, lock_3d)).strip()
        voice = str(c.get("voice") or "").strip()
        role = str(c.get("role") or "Nhân vật").strip()
        clean_chars.append(
            {
                "id": cid,
                "name": name,
                "role": role,
                "lock_3d": lock_3d,
                "portrait_prompt": portrait_prompt,
                "voice": voice,
            }
        )
        if voice:
            voice_updates[name] = voice
        if lock_3d:
            lock_lines.append(f"  * {name}: {lock_3d}")

    locked_flag = bool(cast_locked) if cast_locked is not None else bool(existing.get("cast_locked", False))
    payload = {
        "series_name": series_name,
        "cast_locked": locked_flag,
        "characters": clean_chars,
    }
    tmp = cast_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(cast_path)

    # Sync voices into persistent series_character_voices.json
    if voice_updates:
        cur_vmap = get_character_voice_map(series_name, project_dir=project_dir, language=language)
        cur_vmap.update(voice_updates)
        save_series_character_voices(series_name, cur_vmap)

    # Sync locked verbatim character descriptions into current episode's src/series_scenes.json
    sc_path = project_dir / "src" / "series_scenes.json"
    if sc_path.is_file() and lock_lines:
        try:
            sc_data = json.loads(sc_path.read_text(encoding="utf-8"))
            sc_data["characters_lock"] = "\n".join(lock_lines)
            sc_path.write_text(json.dumps(sc_data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    return extract_episode_characters(project_dir, slug, category=category, language=language)
