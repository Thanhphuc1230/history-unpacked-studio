"""Bridge for h2dev_flow Chrome Extension (Google Flow + Nano Banana 2.1)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
VALID_PREFIX_RE = re.compile(r"^(\d+)_\[(\d{2})(\d{2})\]")
PROMPT_LINE_RE = re.compile(r"^\[(\d{2}):(\d{2})\]\s*(.+)$")


def parse_prompt_file(prompts_path: Path) -> list[tuple[str, str, str]]:
    """Return list of (MM, SS, full_prompt_line) from image_prompts_*.txt."""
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


def export_h2dev_flow_queue(prompts_path: Path, out_queue_path: Path) -> int:
    """Write a clean 1-line-per-prompt file ready to load into h2dev_flow extension.

    Keeping `[MM:SS]` at the start of each line means h2dev_flow's built-in numbering
    automatically names downloaded files `001_[0000]_Hand-drawn_...png`, matching build_video.py!
    """
    entries = parse_prompt_file(prompts_path)
    lines = [e[2] for e in entries]
    out_queue_path.parent.mkdir(parents=True, exist_ok=True)
    out_queue_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return len(lines)


def scan_flow_folder(folder: Path) -> list[Path]:
    """Return all image files currently present in a Downloads/<folder> directory."""
    if not folder.exists() or not folder.is_dir():
        return []
    files = [p for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    # Ignore Chrome partial downloads
    return [p for p in files if not p.name.endswith(".crdownload")]


def import_flow_images(
    source_dir: Path,
    dest_image_dir: Path,
    prompts_path: Path | None = None,
) -> dict[str, int]:
    """Copy images from h2dev_flow download folder into project/<slug>/src/image/.

    If a downloaded image is named `001_Hand-drawn...png` without `[MMSS]`, automatically
    restores `[MMSS]` from `prompts_path` by matching its 1-based index!
    """
    dest_image_dir.mkdir(parents=True, exist_ok=True)
    prompt_entries = parse_prompt_file(prompts_path) if prompts_path and prompts_path.exists() else []
    src_files = scan_flow_folder(source_dir)

    copied = 0
    renamed = 0
    for src in src_files:
        target_name = src.name
        if not VALID_PREFIX_RE.match(target_name):
            # Try to recover index `001_...` and inject `[MMSS]` from prompts_path
            idx_m = re.match(r"^(\d+)[_\-\s](.+)$", src.name)
            if idx_m and prompt_entries:
                idx = int(idx_m.group(1))
                if 1 <= idx <= len(prompt_entries):
                    mm, ss, _ = prompt_entries[idx - 1]
                    target_name = f"{idx:03d}_[{mm}{ss}]_{idx_m.group(2)}"
                    renamed += 1
        dest_file = dest_image_dir / target_name
        shutil.copy2(src, dest_file)
        copied += 1

    return {"found": len(src_files), "copied": copied, "renamed": renamed}
