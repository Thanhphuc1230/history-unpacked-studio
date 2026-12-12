"""Import multi-episode Series (e.g. HP-y-tuong-series) into Studio Render Video AI."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from backend.config import load_settings, save_settings
from backend.pipeline.orchestrator import orchestrator


def _apply_pronunciation_replacements(text: str, doc_thay: str) -> str:
    out = text
    for pair in (doc_thay or "").split(";"):
        if "=" not in pair:
            continue
        src, dst = pair.split("=", 1)
        src_s = src.strip()
        dst_s = dst.strip()
        if src_s and dst_s:
            out = re.sub(rf"\b{re.escape(src_s)}\b", dst_s, out)
    return out


CHINESE_DRAMA_NAME_MAP: list[tuple[str, str]] = [
    ("Minh Anh", "Tô Niệm"),
    ("Thiên Minh", "Lục Cẩn Thần"),
    ("Gia Hân", "Lâm Nhược Vy"),
    ("Hạo Nam", "Lục Tử Hiên"),
    ("Bà Lan", "Lục Lão Phu Nhân"),
    ("Khánh Linh", "Hạ Tinh"),
    ("Minh Quân", "Trần Mặc"),
]


def apply_chinese_character_names(text: str) -> str:
    out = text
    for old, new in CHINESE_DRAMA_NAME_MAP:
        out = out.replace(old, new)
    return out


_FIXED_3D_LOCKS: dict[str, str] = {
    "tô niệm": (
        "Tô Niệm (23yo slender East Asian woman, photorealistic MetaHuman 3D face with fine skin pores and subsurface scattering, "
        "natural wet-sheen dark almond eyes, individually rendered silky dark brown hair ALWAYS tied in a neat high ponytail with soft side bangs, "
        "a small gold star-shaped hairpin clipped on her left bangs, wearing a crisp off-white #FAF8F5 collared silk blouse "
        "with a subtle coral-orange #E86A58 ribbon tie and tailored navy blue #1E3A5F high-waisted skirt)"
    ),
    "lục cẩn thần": (
        "Lục Cẩn Thần (29yo tall broad-shouldered East Asian CEO, photorealistic MetaHuman 3D face with chiseled jawline and natural skin pores, "
        "sharp realistic eyebrows, wet-sheen dark eyes, parted short black hair with individual strands, wearing a tailored charcoal-black #18181B three-piece wool suit, "
        "crisp light-gray #9CA3AF dress shirt, deep blue #1D4ED8 silk tie, silver cufflinks, and a square black-leather wristwatch on his left wrist)"
    ),
    "lâm nhược vy": (
        "Lâm Nhược Vy (27yo tall East Asian woman, photorealistic MetaHuman 3D face with natural skin texture and sharp glamorous features, "
        "long wavy dark hair past shoulders, wine-red #991B1B lipstick, teardrop pearl earrings, wearing a sleek wine-red #991B1B tailored blazer over black #111827 sheath dress)"
    ),
    "lục tử hiên": (
        "Lục Tử Hiên (28yo slim East Asian man, photorealistic MetaHuman 3D face with natural skin pores, soft parted bangs, thin gold-rimmed glasses, "
        "wearing a smoky-gray #4B5563 tailored suit, crisp white #FFFFFF shirt, and moss-green #065F46 tie)"
    ),
    "lục lão phu nhân": (
        "Lục Lão Phu Nhân (72yo dignified petite East Asian matriarch, photorealistic MetaHuman 3D face with natural age lines and skin pores, "
        "silver-streaked hair in a neat high bun, pearl necklace and golden apricot-blossom brooch, wearing a deep plum #581C87 silk coat over cream #FEF3C7 collar)"
    ),
    "hạ tinh": (
        "Hạ Tinh (24yo lively East Asian woman, photorealistic MetaHuman 3D face with natural skin pores, short neat bob haircut, "
        "single wireless earbud in one ear, wearing a mint-green #34D399 blazer over dark charcoal #1F2937 top)"
    ),
    "trần mặc": (
        "Trần Mặc (30yo neat East Asian male assistant, photorealistic MetaHuman 3D face with natural skin pores, short tidy black hair, "
        "wearing a slate-gray #374151 suit, white #F9FAFB shirt, gray-striped tie, holding a sleek tablet under his arm)"
    ),
}


def _build_characters_lock(series_json: dict[str, Any]) -> str:
    lines: list[str] = []
    for ch in series_json.get("nhan_vat") or []:
        name = apply_chinese_character_names(str(ch.get("ten") or "").strip())
        if not name:
            continue
        preset = _FIXED_3D_LOCKS.get(name.lower())
        if preset:
            lines.append(f"  * {name}: {preset}")
            continue
        shape = str(ch.get("hinh_khoi") or "").strip()
        colors = ", ".join(str(c) for c in (ch.get("mau") or []))
        sig = str(ch.get("dau_hieu") or "").strip()
        lines.append(f"  * {name}: {shape}; colors [{colors}]; signature trait: {sig}")
    return "\n".join(lines)


def _parse_episode_script(kb_path: Path, doc_thay: str = "") -> dict[str, Any]:
    raw_lines = kb_path.read_text(encoding="utf-8").splitlines()
    ep_title = kb_path.parent.name
    ep_summary = ""
    scenes: list[dict[str, str]] = []
    cur_visual = ""
    cur_text = ""

    for idx, raw in enumerate(raw_lines):
        line = raw.strip()
        if not line:
            continue
        if idx == 0 and line.startswith("#"):
            # e.g. "# TẬP 1 · CÀ PHÊ ĐỔ LÊN ÁO TỔNG TÀI · DẠNG HÌNH: ..."
            cleaned = line.lstrip("#").strip()
            parts = [p.strip() for p in cleaned.split("·") if p.strip() and not p.strip().upper().startswith("DẠNG HÌNH")]
            ep_title = " · ".join(parts[:2]) if parts else cleaned
            continue
        if line.startswith("# Ý của tập:"):
            ep_summary = line.split(":", 1)[1].strip()
            continue
        if line.startswith("# HÌNH:"):
            cur_visual = line.split(":", 1)[1].strip()
            continue
        if line.startswith("# CHỮ:"):
            cur_text = line.split(":", 1)[1].strip()
            continue
        if line.startswith("#"):
            continue
        spoken = apply_chinese_character_names(_apply_pronunciation_replacements(line, doc_thay))
        scenes.append(
            {
                "spoken": spoken,
                "visual": apply_chinese_character_names(cur_visual),
                "text": apply_chinese_character_names(cur_text),
            }
        )
        cur_visual = ""
        cur_text = ""

    spoken_script = "\n\n".join(s["spoken"] for s in scenes if s["spoken"])
    return {
        "episode_title": ep_title,
        "summary": ep_summary,
        "spoken_script": spoken_script,
        "scenes": scenes,
    }


def import_series_episodes(
    *,
    series_dir: Path,
    parent_category: str = "Phim 3D",
    visual_style: str = "3d_animation",
    tts_engine: str = "edge_tts_pro",
    voice_name: str = "vi-VN-HoaiMyNeural",
    episodes: list[str] | None = None,
) -> dict[str, Any]:
    """Import all (or selected) tap_NN folders from a series directory into Studio projects."""
    sdir = Path(series_dir)
    if not sdir.is_dir():
        raise FileNotFoundError(f"Series directory not found: {sdir}")
    sjson_path = sdir / "series.json"
    if not sjson_path.is_file():
        raise FileNotFoundError(f"series.json not found in: {sdir}")

    sjson = json.loads(sjson_path.read_text(encoding="utf-8"))
    series_name = str(sjson.get("ten_series") or sdir.name).strip()
    lang = str(sjson.get("ngon_ngu") or "vi").strip().lower()
    doc_thay = str(sjson.get("doc_thay") or "")
    char_lock = _build_characters_lock(sjson)
    art_style = str(sjson.get("chat_ve_goi_y") or "")

    full_category = f"{parent_category.strip()} / {series_name}" if parent_category.strip() else series_name

    # Register both parent and child categories in studio_settings.json
    settings = load_settings()
    cats = [str(c).strip() for c in (settings.get("project_categories") or []) if str(c).strip()]
    for c_item in ([parent_category.strip(), full_category] if parent_category.strip() else [full_category]):
        if c_item and not any(x.lower() == c_item.lower() for x in cats):
            cats.append(c_item)
    save_settings({"project_categories": cats})

    # Avoid duplicating already-imported episodes in the same category
    existing_projects = orchestrator.list_projects()
    existing_titles = {
        (p.get("title") or "").strip().lower(): p["slug"]
        for p in existing_projects
        if (p.get("category") or "").strip().lower() == full_category.lower()
    }

    tap_dirs = sorted(
        [d for d in sdir.iterdir() if d.is_dir() and re.match(r"^tap_\d+$", d.name)],
        key=lambda d: int(d.name.split("_")[1]),
    )
    if episodes:
        wanted = {e.strip().lower() for e in episodes}
        tap_dirs = [d for d in tap_dirs if d.name.lower() in wanted]

    imported: list[dict[str, str]] = []
    skipped: list[str] = []

    series_master_prompt = (
        f"# {series_name} ({visual_style})\n"
        f"Style: {art_style}\n"
        f"KHÓA NHẤT QUÁN NHÂN VẬT (VERBATIM LOCK STRING):\n{char_lock}\n"
    )

    for td in tap_dirs:
        kb = td / "kich_ban.txt"
        if not kb.is_file():
            continue
        parsed = _parse_episode_script(kb, doc_thay=doc_thay)
        full_title = f"{series_name} — {parsed['episode_title']}"
        if full_title.lower() in existing_titles:
            skipped.append(existing_titles[full_title.lower()])
            continue

        slug_hint = f"{sdir.name.lstrip('0123456789-')}-{td.name}"
        st = orchestrator.create_project(
            title=full_title,
            slug=slug_hint,
            master_prompt_id=f"series_{sdir.name}",
            master_prompt_text=series_master_prompt,
            channel_profile="vi_short_edutainment" if lang == "vi" else "en_history_survival",
            visual_style=visual_style,
            category=full_category,
            language=lang,
            tts_engine=tts_engine,
            voice_name=voice_name,
            custom_script=parsed["spoken_script"],
            pause_after_script=False,
            generate_tiktok=True,
        )
        pdir = orchestrator.project_dir(st.slug)
        (pdir / "src" / "series_scenes.json").write_text(
            json.dumps(
                {
                    "series_name": series_name,
                    "episode": td.name,
                    "summary": parsed["summary"],
                    "characters_lock": char_lock,
                    "scenes": parsed["scenes"],
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        imported.append({"episode": td.name, "slug": st.slug, "title": full_title})

    return {
        "series_name": series_name,
        "category": full_category,
        "visual_style": visual_style,
        "imported_count": len(imported),
        "skipped_count": len(skipped),
        "imported": imported,
        "skipped": skipped,
    }
