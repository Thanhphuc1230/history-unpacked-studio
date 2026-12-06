"""Bridge for h2dev_flow Chrome Extension (Google Flow + Nano Banana 2.1)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
VALID_PREFIX_RE = re.compile(r"^(\d+)[_-]\[(\d{2})(\d{2})\]")
PROMPT_LINE_RE = re.compile(r"^\[(\d{2}):(\d{2})\]\s*(.+)$")
THUMB_TAG_RE = re.compile(r"\[THUMB(\d{2})\]", re.IGNORECASE)
THUMB_LINE_RE = re.compile(r"^\[THUMB(\d{2})\]\s*(.+)$", re.IGNORECASE)


def parse_prompt_file(prompts_path: Path) -> list[tuple[str, str, str]]:
    """Return list of (MM, SS, full_prompt_line) for video timeline scenes from image_prompts_*.txt."""
    if not prompts_path.exists():
        return []
    entries: list[tuple[str, str, str]] = []
    for raw in prompts_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = PROMPT_LINE_RE.match(line)
        if m:
            entries.append((m.group(1), m.group(2), line))
    return entries


def parse_thumbnail_prompts(prompts_path: Path) -> list[tuple[str, str]]:
    """Return list of (NN, full_prompt_line) for [THUMB01], [THUMB02] entries."""
    if not prompts_path.exists():
        return []
    thumbs: list[tuple[str, str]] = []
    for raw in prompts_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = THUMB_LINE_RE.match(line)
        if m:
            thumbs.append((m.group(1), line))
    return thumbs


def export_h2dev_flow_queue(prompts_path: Path, out_queue_path: Path) -> int:
    """Write a clean 1-line-per-prompt file ready to load into h2dev_flow extension.

    Includes all `[MM:SS]` scene prompts followed by `[THUMB01]` / `[THUMB02]` thumbnail prompts.
    """
    entries = parse_prompt_file(prompts_path)
    thumbs = parse_thumbnail_prompts(prompts_path)
    lines = [e[2] for e in entries] + [t[1] for t in thumbs]
    out_queue_path.parent.mkdir(parents=True, exist_ok=True)
    out_queue_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return len(lines)


def scan_flow_folder(folder: Path) -> list[Path]:
    """Return all image files currently present in a Downloads/<folder> directory."""
    if not folder.exists() or not folder.is_dir():
        return []
    files = [p for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    return [p for p in files if not p.name.endswith(".crdownload")]


def import_flow_images(
    source_dir: Path,
    dest_image_dir: Path,
    prompts_path: Path | None = None,
    dest_thumb_dir: Path | None = None,
) -> dict[str, int]:
    """Copy scene images into src/image/ and separate [THUMB01]/[THUMB02] images into src/thumbnails/.

    Thumbnails are strictly kept out of src/image/ so they never enter the video timeline.
    """
    dest_image_dir.mkdir(parents=True, exist_ok=True)
    thumb_dir = dest_thumb_dir or (dest_image_dir.parent / "thumbnails")
    prompt_entries = parse_prompt_file(prompts_path) if prompts_path and prompts_path.exists() else []
    thumb_entries = parse_thumbnail_prompts(prompts_path) if prompts_path and prompts_path.exists() else []
    src_files = scan_flow_folder(source_dir)

    copied = 0
    renamed = 0
    thumbnails_copied = 0
    for src in src_files:
        # 1. Check explicit [THUMB01] / [THUMB02] tag in filename
        tm = THUMB_TAG_RE.search(src.name)
        if tm:
            thumb_dir.mkdir(parents=True, exist_ok=True)
            out_thumb = thumb_dir / f"thumbnail_{tm.group(1)}{src.suffix.lower()}"
            shutil.copy2(src, out_thumb)
            thumbnails_copied += 1
            continue

        # 2. Check if numeric index falls into the trailing [THUMBxx] range of prompts_path
        idx_m = re.match(r"^(\d+)[_\-\s](.+)$", src.name)
        if not VALID_PREFIX_RE.match(src.name) and idx_m and prompt_entries and thumb_entries:
            idx = int(idx_m.group(1))
            if len(prompt_entries) < idx <= len(prompt_entries) + len(thumb_entries):
                thumb_num = thumb_entries[idx - len(prompt_entries) - 1][0]
                thumb_dir.mkdir(parents=True, exist_ok=True)
                out_thumb = thumb_dir / f"thumbnail_{thumb_num}{src.suffix.lower()}"
                shutil.copy2(src, out_thumb)
                thumbnails_copied += 1
                continue

        # 3. Normal video timeline scene image
        target_name = src.name
        if not VALID_PREFIX_RE.match(target_name) and idx_m and prompt_entries:
            idx = int(idx_m.group(1))
            if 1 <= idx <= len(prompt_entries):
                mm, ss, _ = prompt_entries[idx - 1]
                target_name = f"{idx:03d}_[{mm}{ss}]_{idx_m.group(2)}"
                renamed += 1
        dest_file = dest_image_dir / target_name
        shutil.copy2(src, dest_file)
        copied += 1

    return {
        "found": len(src_files),
        "copied": copied,
        "renamed": renamed,
        "thumbnails": thumbnails_copied,
    }
