"""Bridge for image_flow Chrome Extension (Google Flow + Nano Banana 2.1)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv"}
MEDIA_EXTS = IMAGE_EXTS | VIDEO_EXTS
VALID_PREFIX_RE = re.compile(r"^(\d+)[_-]\[(\d{2})(\d{2})\]")
PROMPT_LINE_RE = re.compile(r"^\[(\d{2}):(\d{2})\]\s*(.+)$")
THUMB_TAG_RE = re.compile(r"\[THUMB(\d{2})\]", re.IGNORECASE)
THUMB_LINE_RE = re.compile(r"^\[THUMB(\d{2})\]\s*(.+)$", re.IGNORECASE)
STHUMB_TAG_RE = re.compile(r"\[STHUMB(\d{2})\]", re.IGNORECASE)
STHUMB_LINE_RE = re.compile(r"^\[STHUMB(\d{2})\]\s*(.+)$", re.IGNORECASE)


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


def export_image_flow_queue(prompts_path: Path, out_queue_path: Path) -> int:
    """Write a clean 1-line-per-prompt file ready to load into image_flow extension.

    Includes all `[MM:SS]` scene prompts followed by `[THUMB01]` / `[THUMB02]` thumbnail prompts.
    """
    entries = parse_prompt_file(prompts_path)
    thumbs = parse_thumbnail_prompts(prompts_path)
    lines = [e[2] for e in entries] + [t[1] for t in thumbs]
    out_queue_path.parent.mkdir(parents=True, exist_ok=True)
    out_queue_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return len(lines)


def scan_flow_folder(folder: Path) -> list[Path]:
    """Return all image and video clip files currently present in a Downloads/<folder> directory."""
    if not folder.exists() or not folder.is_dir():
        return []
    files = [p for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower() in MEDIA_EXTS]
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
    short_thumb_dir = dest_image_dir.parent / "short_thumbnails"
    prompt_entries = parse_prompt_file(prompts_path) if prompts_path and prompts_path.exists() else []
    thumb_entries = parse_thumbnail_prompts(prompts_path) if prompts_path and prompts_path.exists() else []
    src_files = scan_flow_folder(source_dir)

    copied = 0
    renamed = 0
    thumbnails_copied = 0
    short_thumbs_copied = 0
    thumb_written_mtime: dict[Path, float] = {}
    for src in src_files:
        # 0. Check explicit [STHUMB01]..[STHUMB04] vertical Short thumbnail tag
        stm = STHUMB_TAG_RE.search(src.name)
        if stm:
            short_thumb_dir.mkdir(parents=True, exist_ok=True)
            out_sthumb = short_thumb_dir / f"short_thumb_{stm.group(1)}{src.suffix.lower()}"
            src_mtime = src.stat().st_mtime
            if out_sthumb in thumb_written_mtime and src_mtime < thumb_written_mtime[out_sthumb]:
                continue
            shutil.copy2(src, out_sthumb)
            thumb_written_mtime[out_sthumb] = src_mtime
            short_thumbs_copied += 1
            continue

        # 1. Check explicit [THUMB01] / [THUMB02] tag in filename
        tm = THUMB_TAG_RE.search(src.name)
        if tm:
            thumb_dir.mkdir(parents=True, exist_ok=True)
            out_thumb = thumb_dir / f"thumbnail_{tm.group(1)}{src.suffix.lower()}"
            src_mtime = src.stat().st_mtime
            if out_thumb in thumb_written_mtime and src_mtime < thumb_written_mtime[out_thumb]:
                continue
            shutil.copy2(src, out_thumb)
            thumb_written_mtime[out_thumb] = src_mtime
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
        "short_thumbnails": short_thumbs_copied,
    }


def _format_number_ranges(nums: list[int]) -> str:
    """Format sorted 1-based integers as compact ranges, e.g. '001-005, 063-096'."""
    if not nums:
        return ""
    ranges: list[list[int]] = []
    for n in sorted(set(nums)):
        if not ranges or n > ranges[-1][1] + 1:
            ranges.append([n, n])
        else:
            ranges[-1][1] = n
    return ", ".join(f"{a:03d}" if a == b else f"{a:03d}-{b:03d}" for a, b in ranges)


def analyze_missing_images(
    prompts_path: Path | None,
    image_dir: Path,
    downloads_dir: Path | None = None,
    thumb_dir: Path | None = None,
) -> dict[str, object]:
    """Compare expected [MM:SS] + [THUMBxx] prompts against synced & downloaded images."""
    scenes = parse_prompt_file(prompts_path) if prompts_path and prompts_path.exists() else []
    thumbs = parse_thumbnail_prompts(prompts_path) if prompts_path and prompts_path.exists() else []
    total_expected = len(scenes) + len(thumbs)

    present_serials: set[int] = set()
    for folder in (image_dir, downloads_dir):
        if not folder or not folder.is_dir():
            continue
        for f in scan_flow_folder(folder):
            tm = THUMB_TAG_RE.search(f.name)
            if tm and thumbs:
                t_num = tm.group(1)
                for t_idx, (tn, _) in enumerate(thumbs):
                    if tn == t_num:
                        present_serials.add(len(scenes) + t_idx + 1)
                        break
                continue
            m = re.match(r"^(\d+)[_\-\s]", f.name)
            if m:
                present_serials.add(int(m.group(1)))

    # Also count already-separated thumbnails in src/thumbnails/
    t_dir = thumb_dir or (image_dir.parent / "thumbnails")
    if t_dir.is_dir() and thumbs:
        for f in scan_flow_folder(t_dir):
            m = re.search(r"(\d{2})", f.stem)
            if m:
                t_num = m.group(1)
                for t_idx, (tn, _) in enumerate(thumbs):
                    if tn == t_num:
                        present_serials.add(len(scenes) + t_idx + 1)
                        break

    missing_nums = [i for i in range(1, total_expected + 1) if i not in present_serials]
    # List gallery preview images (prefer image_clean if exists, else image_dir)
    clean_dir = image_dir.parent / "image_clean"
    preview_root = clean_dir if (clean_dir.is_dir() and scan_flow_folder(clean_dir)) else image_dir
    preview_images = [p.name for p in scan_flow_folder(preview_root)]

    return {
        "total_expected": total_expected,
        "scene_expected": len(scenes),
        "thumb_expected": len(thumbs),
        "present_count": total_expected - len(missing_nums),
        "missing_count": len(missing_nums),
        "missing_numbers": missing_nums,
        "missing_ranges": _format_number_ranges(missing_nums),
        "preview_images": preview_images,
    }


def export_missing_prompts(
    prompts_path: Path,
    image_dir: Path,
    downloads_dir: Path | None,
    out_path: Path,
    thumb_dir: Path | None = None,
) -> dict[str, object]:
    """Write ONLY the missing prompt lines into out_path for 1-click image_flow recovery."""
    scenes = parse_prompt_file(prompts_path)
    thumbs = parse_thumbnail_prompts(prompts_path)
    all_lines = [e[2] for e in scenes] + [t[1] for t in thumbs]
    status = analyze_missing_images(prompts_path, image_dir, downloads_dir, thumb_dir=thumb_dir)
    missing_nums: list[int] = status["missing_numbers"]  # type: ignore[assignment]
    missing_lines = [all_lines[n - 1] for n in missing_nums if 1 <= n <= len(all_lines)]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(missing_lines) + ("\n" if missing_lines else ""), encoding="utf-8")
    return {
        "missing_count": len(missing_lines),
        "missing_ranges": status["missing_ranges"],
        "out_path": str(out_path),
    }


def merge_supplement_folder(
    supplement_dir: Path,
    dest_image_dir: Path,
    prompts_path: Path,
    *,
    dest_thumb_dir: Path | None = None,
    downloads_dir: Path | None = None,
) -> dict[str, object]:
    """Merge images from supplement_dir onto exact prompt slots without slot-shifting or duplicating.

    Matching order (prevents duplicate-offset shifts when re-merging the same Downloads folder):
    1. Explicit `[THUMBxx]` / `[STHUMBxx]` filename tag -> exact thumbnail slot (never into `src/image/`).
    2. Exact `[MMSS]` timestamp in filename -> exact matching scene slot (never shifts onto wrong slot or into thumbnails).
    3. Positional fallback onto remaining missing scene slots ONLY for untagged files without `[MMSS]`/`[THUMBxx]`.
    """
    if not supplement_dir.is_dir():
        raise FileNotFoundError(f"Supplement folder not found: {supplement_dir}")
    scenes = parse_prompt_file(prompts_path)
    thumbs = parse_thumbnail_prompts(prompts_path)
    status = analyze_missing_images(prompts_path, dest_image_dir, downloads_dir, thumb_dir=dest_thumb_dir)
    missing_nums: list[int] = list(status["missing_numbers"])  # type: ignore[assignment]
    missing_set: set[int] = set(missing_nums)
    supp_files = scan_flow_folder(supplement_dir)

    dest_image_dir.mkdir(parents=True, exist_ok=True)
    thumb_dir = dest_thumb_dir or (dest_image_dir.parent / "thumbnails")
    short_thumb_dir = dest_image_dir.parent / "short_thumbnails"

    # Build timestamp -> ordered list of 1-based scene slots (handles rare identical [MMSS] gracefully)
    ts_to_slots: dict[str, list[int]] = {}
    for idx_s, (mm, ss, _) in enumerate(scenes, start=1):
        ts_to_slots.setdefault(f"{mm}{ss}", []).append(idx_s)

    # Anti-collision guard: track MD5s already in src/image/ and src/thumbnails/
    import hashlib
    existing_scene_md5s: set[str] = set()
    existing_scene_slots: set[int] = set()
    for ef in dest_image_dir.iterdir():
        if ef.is_file():
            m_ex = re.match(r"^(\d+)[_\-\s]", ef.name)
            if m_ex:
                existing_scene_slots.add(int(m_ex.group(1)))
            try:
                existing_scene_md5s.add(hashlib.md5(ef.read_bytes()).hexdigest())
            except Exception:
                pass

    merged_scenes = 0
    merged_thumbs = 0
    skipped_dup_scenes = 0
    untagged_files: list[Path] = []
    ts_re = re.compile(r"\[(\d{4})\]")

    for sf in supp_files:
        ext = sf.suffix.lower()
        # 1a. Explicit [STHUMBxx]
        stm = STHUMB_TAG_RE.search(sf.name)
        if stm:
            short_thumb_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(sf, short_thumb_dir / f"short_thumb_{stm.group(1)}{ext}")
            merged_thumbs += 1
            continue

        # 1b. Explicit [THUMBxx]
        tm = THUMB_TAG_RE.search(sf.name)
        if tm:
            t_num = tm.group(1)
            thumb_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(sf, thumb_dir / f"thumbnail_{t_num}{ext}")
            for t_idx, (tn, _) in enumerate(thumbs):
                if tn == t_num:
                    missing_set.discard(len(scenes) + t_idx + 1)
                    break
            merged_thumbs += 1
            continue

        # Compute MD5 once for dedup guard
        try:
            h = hashlib.md5(sf.read_bytes()).hexdigest()
        except Exception:
            h = ""
        if h and h in existing_scene_md5s:
            skipped_dup_scenes += 1
            continue

        # 2. Exact [MMSS] timestamp match -> pin strictly to its true scene slot!
        ts_m = ts_re.search(sf.name)
        if ts_m and ts_m.group(1) in ts_to_slots:
            cand_slots = ts_to_slots[ts_m.group(1)]
            # Prefer an unfilled slot matching this exact timestamp
            chosen_slot = next((s for s in cand_slots if s not in existing_scene_slots), None)
            if chosen_slot is None:
                skipped_dup_scenes += 1
                continue
            mm, ss, _ = scenes[chosen_slot - 1]
            target = dest_image_dir / f"{chosen_slot:03d}_[{mm}{ss}]-supplement{ext}"
            shutil.copy2(sf, target)
            if h:
                existing_scene_md5s.add(h)
            existing_scene_slots.add(chosen_slot)
            missing_set.discard(chosen_slot)
            merged_scenes += 1
            continue

        # Timestamped file whose [MMSS] isn't even in current prompts -> never corrupt thumbnails or shift other scenes
        if VALID_PREFIX_RE.match(sf.name):
            skipped_dup_scenes += 1
            continue

        untagged_files.append(sf)

    # 3. Positional fallback ONLY for genuinely untagged files (no [MMSS] and no [THUMBxx])
    remaining_slots = sorted(missing_set)
    for src_file, slot_num in zip(untagged_files, remaining_slots):
        ext = src_file.suffix.lower()
        if slot_num <= len(scenes):
            mm, ss, _ = scenes[slot_num - 1]
            target = dest_image_dir / f"{slot_num:03d}_[{mm}{ss}]-supplement{ext}"
            shutil.copy2(src_file, target)
            existing_scene_slots.add(slot_num)
            missing_set.discard(slot_num)
            merged_scenes += 1
        else:
            t_idx = slot_num - len(scenes) - 1
            if 0 <= t_idx < len(thumbs):
                thumb_num = thumbs[t_idx][0]
                thumb_dir.mkdir(parents=True, exist_ok=True)
                target = thumb_dir / f"thumbnail_{thumb_num}{ext}"
                shutil.copy2(src_file, target)
                missing_set.discard(slot_num)
                merged_thumbs += 1

    after = analyze_missing_images(prompts_path, dest_image_dir, downloads_dir, thumb_dir=dest_thumb_dir)
    return {
        "merged_scenes": merged_scenes,
        "merged_thumbs": merged_thumbs,
        "skipped_duplicate_scenes": skipped_dup_scenes,
        "remaining_missing": after["missing_count"],
        "remaining_ranges": after["missing_ranges"],
    }
