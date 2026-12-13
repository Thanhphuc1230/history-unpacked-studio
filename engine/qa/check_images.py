#!/usr/bin/env python3
"""Pre-build Image QA script for History-Unpacked doodle video projects."""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path
from PIL import Image

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv"}
MEDIA_EXTS = IMAGE_EXTS | VIDEO_EXTS
SLIDE_RE = re.compile(r"^(\d+)[_-]\[(\d{2})(\d{2})\]")
PROMPT_TS_RE = re.compile(r"^\[(\d{2}):(\d{2})\]", re.MULTILINE)


def _ahash_16x16(path: Path) -> str:
    """Compute a 256-bit (16x16) grayscale average perceptual hash."""
    with Image.open(path) as im:
        gray = im.convert("L").resize((16, 16), Image.Resampling.BILINEAR)
        pixels = list(gray.getdata())
    avg = sum(pixels) / len(pixels)
    return "".join("1" if p >= avg else "0" for p in pixels)


def _hamming(h1: str, h2: str) -> int:
    return sum(c1 != c2 for c1, c2 in zip(h1, h2))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Validate src/image before building video.")
    p.add_argument("--images", required=True, help="Path to src/image (or image_clean) directory.")
    p.add_argument("--prompts", default=None, help="Optional path to image_prompts_*.txt.")
    p.add_argument("--min-width", type=int, default=1280, help="Minimum expected width (default: 1280).")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    img_dir = Path(args.images)
    if not img_dir.is_dir():
        print(f"FAIL: Directory not found: {img_dir}")
        return 1

    files = sorted([f for f in img_dir.iterdir() if f.is_file() and f.suffix.lower() in MEDIA_EXTS])
    if not files:
        print(f"FAIL: No image files found in {img_dir}")
        return 1

    errors: list[str] = []
    warnings: list[str] = []
    parsed: list[tuple[int, int, Path]] = []

    for f in files:
        m = SLIDE_RE.match(f.name)
        if not m:
            errors.append(f"Invalid filename format (expected NNN_[MMSS]-...): {f.name}")
            continue
        seq = int(m.group(1))
        mm, ss = int(m.group(2)), int(m.group(3))
        if ss >= 60:
            errors.append(f"Invalid seconds >= 60 in timestamp: {f.name}")
        ts_sec = mm * 60 + ss
        parsed.append((seq, ts_sec, f))

        # Check image integrity & 16:9 aspect ratio
        if f.stat().st_size == 0:
            errors.append(f"Zero-byte file: {f.name}")
            continue
        if f.suffix.lower() in VIDEO_EXTS:
            continue
        try:
            with Image.open(f) as im:
                im.verify()
            with Image.open(f) as im:
                w, h = im.size
        except Exception as exc:
            errors.append(f"Corrupted/unreadable image {f.name}: {exc}")
            continue

        if w < args.min_width:
            warnings.append(f"Low resolution ({w}x{h} < {args.min_width}px wide): {f.name}")
        ratio = w / h if h else 0
        target = 16 / 9
        if abs(ratio - target) / target > 0.025:
            errors.append(f"Non-16:9 aspect ratio ({w}x{h}, ratio={ratio:.2f}): {f.name}")

    # Check sequence continuity, timestamp ordering, and MD5/perceptual duplicates
    parsed.sort(key=lambda x: (x[0], x[2].name))
    seen_seqs: dict[int, str] = {}
    seen_md5: dict[str, str] = {}
    seen_ahash: list[tuple[str, str]] = []
    prev_seq = 0
    prev_ts = -1
    for seq, ts_sec, f in parsed:
        if seq in seen_seqs:
            errors.append(f"Duplicate sequence #{seq:03d}: {seen_seqs[seq]} and {f.name}")
        seen_seqs[seq] = f.name
        if prev_seq and seq != prev_seq + 1:
            warnings.append(f"Sequence gap (STT missing): jumped from #{prev_seq:03d} to #{seq:03d} ({f.name})")
        if ts_sec < prev_ts:
            errors.append(
                f"Timestamp out of order at #{seq:03d} ({f.name}): "
                f"{ts_sec // 60:02d}:{ts_sec % 60:02d} < previous {prev_ts // 60:02d}:{prev_ts % 60:02d}"
            )
        elif ts_sec == prev_ts:
            warnings.append(f"Duplicate timestamp {ts_sec // 60:02d}:{ts_sec % 60:02d} at #{seq:03d} ({f.name})")

        md5_hex = hashlib.md5(f.read_bytes()).hexdigest()
        if md5_hex in seen_md5:
            warnings.append(f"Duplicate MD5 (identical image bytes): {seen_md5[md5_hex]} == {f.name}")
        else:
            seen_md5[md5_hex] = f.name
            if f.suffix.lower() in IMAGE_EXTS:
                try:
                    ah = _ahash_16x16(f)
                    for prev_name, prev_ah in seen_ahash:
                        if _hamming(ah, prev_ah) <= 6:
                            warnings.append(f"Near-duplicate perceptual hash (possible Flow slot shift): {prev_name} ~= {f.name}")
                            break
                    seen_ahash.append((f.name, ah))
                except Exception:
                    pass

        prev_seq = seq
        prev_ts = ts_sec

    # Optional prompts comparison
    if args.prompts:
        p_path = Path(args.prompts)
        if not p_path.is_file():
            warnings.append(f"Prompts file not found: {p_path}")
        else:
            text = p_path.read_text(encoding="utf-8", errors="replace")
            prompt_ts = [int(mm) * 60 + int(ss) for mm, ss in PROMPT_TS_RE.findall(text)]
            img_ts = [ts for _, ts, _ in parsed]
            if len(prompt_ts) != len(img_ts):
                warnings.append(
                    f"Count mismatch: prompts file has {len(prompt_ts)} timestamps, "
                    f"but {img_dir.name} has {len(img_ts)} parsed slides."
                )
            missing_ts = set(prompt_ts) - set(img_ts)
            if missing_ts:
                sample = sorted(missing_ts)[:10]
                fmt = ", ".join(f"{t // 60:02d}:{t % 60:02d}" for t in sample)
                warnings.append(f"Timestamps in prompts missing from images ({len(missing_ts)} total): {fmt}")

    print(f"=== IMAGE QA REPORT: {img_dir} ===")
    print(f"Total image files : {len(files)}")
    print(f"Valid parsed slides: {len(parsed)}")
    print(f"Errors (blockers) : {len(errors)}")
    print(f"Warnings          : {len(warnings)}")

    if errors:
        print("\n[ERRORS - MUST FIX]")
        for e in errors[:30]:
            print(f"  - {e}")
        if len(errors) > 30:
            print(f"  ... and {len(errors) - 30} more errors.")

    if warnings:
        print("\n[WARNINGS - REVIEW]")
        for w_msg in warnings[:30]:
            print(f"  - {w_msg}")
        if len(warnings) > 30:
            print(f"  ... and {len(warnings) - 30} more warnings.")

    status = "FAIL" if errors else "PASS"
    print(f"\nSTATUS: {status}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
