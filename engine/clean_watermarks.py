"""Standalone tool to detect and remove Gemini star and AI pill watermarks from images."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

IMAGE_EXTENSIONS = {".webp", ".png", ".jpg", ".jpeg"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv"}
MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS
DEFAULT_MASK_PATH = Path(__file__).resolve().parent / "gemini_watermark_mask.npy"

REF_W = 1376
REF_H = 768
STAR_X0, STAR_Y0 = 1216, 608
AI_X0, AI_Y0, AI_X1, AI_Y1 = 1294, 699, 1345, 737


def pearson_corr(a: np.ndarray, b: np.ndarray) -> float:
    """Return Pearson correlation coefficient between two equal-shaped arrays."""
    a_flat = a.ravel() - a.mean()
    b_flat = b.ravel() - b.mean()
    denom = float(np.linalg.norm(a_flat) * np.linalg.norm(b_flat))
    if denom < 1e-6:
        return 0.0
    return float(np.dot(a_flat, b_flat) / denom)


def detect_gemini_star(luma_roi: np.ndarray, alpha_mask: np.ndarray) -> bool:
    """Return True if the bright 4-pointed Gemini star watermark is present in luma_roi.

    Uses both full-ROI Pearson correlation and a core-vs-background check so thick black
    cartoon outlines crossing the corner of the 64x64 ROI cannot hide the watermark.
    """
    star_bin = alpha_mask > 0.08
    if not np.any(star_bin) or np.all(star_bin):
        return False
    diff = float(luma_roi[star_bin].mean() - luma_roi[~star_bin].mean())
    corr = pearson_corr(luma_roi, alpha_mask)
    if diff > 4.0 and corr > 0.35:
        return True
    # Strong brightness lift even when dark doodle outlines lower global Pearson correlation
    if diff > 10.0 and corr > 0.10:
        return True
    # Core-vs-surrounding-median check (immune to dark lines/objects at the outer edges of the ROI)
    core_bin = alpha_mask > 0.25
    bg_bin = alpha_mask < 0.02
    if np.any(core_bin) and np.any(bg_bin):
        core_diff = float(np.median(luma_roi[core_bin]) - np.median(luma_roi[bg_bin]))
        if (core_diff > 8.0 and corr > 0.08) or (core_diff > 15.0 and corr > 0.02):
            return True
    return False


def detect_ai_pill(luma: np.ndarray, y0: int, y1: int, x0: int, x1: int) -> bool:
    """Return True if the bottom-right 'AI' pill badge is present."""
    h, w = luma.shape
    if y0 < 4 or x0 < 4 or y1 + 4 > h or x1 + 4 > w:
        return False
    border = np.concatenate([
        luma[y0 - 4 : y0, x0:x1].ravel(),
        luma[y1 : y1 + 4, x0:x1].ravel(),
        luma[y0:y1, x0 - 4 : x0].ravel(),
        luma[y0:y1, x1 : x1 + 4].ravel(),
    ])
    inner = luma[y0 + 4 : y1 - 4, x0 + 4 : x1 - 4]
    if inner.size == 0:
        return False
    border_med = float(np.median(border))
    inner_std = float(inner.std())
    p85_diff = float(np.percentile(inner, 85)) - border_med
    p10_dark = border_med - float(np.percentile(inner, 10))
    mean_diff = abs(float(inner.mean()) - border_med)
    return (
        p85_diff > 11.0
        or (inner_std > 11.0 and mean_diff > 7.0)
        or (p85_diff > 7.0 and p10_dark > 25.0 and inner_std > 18.0)
    )


def inpaint_box(arr: np.ndarray, y0: int, y1: int, x0: int, x1: int) -> None:
    """Fill [y0:y1, x0:x1] in-place using inverse-distance weighted 3px border interpolation."""
    h, w, _ = arr.shape
    top = np.median(arr[max(0, y0 - 3) : y0, x0:x1], axis=0)
    bot = np.median(arr[y1 : min(h, y1 + 3), x0:x1], axis=0)
    lft = np.median(arr[y0:y1, max(0, x0 - 3) : x0], axis=1)
    rgt = np.median(arr[y0:y1, x1 : min(w, x1 + 3)], axis=1)

    bh, bw = y1 - y0, x1 - x0
    yy = np.arange(bh, dtype=np.float32)[:, None]
    xx = np.arange(bw, dtype=np.float32)[None, :]
    wt = 1.0 / (yy + 1.0)
    wb = 1.0 / (bh - yy)
    wl = 1.0 / (xx + 1.0)
    wr = 1.0 / (bw - xx)
    wsum = wt + wb + wl + wr
    arr[y0:y1, x0:x1] = (
        wt[:, :, None] * top[None, :, :]
        + wb[:, :, None] * bot[None, :, :]
        + wl[:, :, None] * lft[:, None, :]
        + wr[:, :, None] * rgt[:, None, :]
    ) / wsum[:, :, None]


def scale_mask(alpha_ref: np.ndarray, w: int, h: int) -> tuple[int, int, int, int, np.ndarray]:
    """Scale the reference star alpha mask to match an image of size (w, h).

    Gemini places a square 4-pointed star anchored to the bottom-right corner
    (~160px from right and bottom edges on ~1344/1376px long-edge renders, both
    landscape 16:9 and portrait 9:16). Using independent sx/sy on portrait images
    would squash the mask into an oval at the wrong offset.
    """
    mh, mw = alpha_ref.shape
    if (w, h) == (REF_W, REF_H):
        return STAR_X0, STAR_Y0, mw, mh, alpha_ref
    if h > w:
        # Portrait image (e.g. 756x1344): scale uniformly by long edge, anchor to bottom-right
        s = max(w, h) / max(REF_W, REF_H)
        tw = max(1, int(round(mw * s)))
        th = max(1, int(round(mh * s)))
        br_dx = int(round((REF_W - STAR_X0) * s))
        br_dy = int(round((REF_H - STAR_Y0) * s))
        x0 = max(0, w - br_dx)
        y0 = max(0, h - br_dy)
        yy = np.linspace(0, mh - 1, th).astype(int)
        xx = np.linspace(0, mw - 1, tw).astype(int)
        return x0, y0, tw, th, alpha_ref[np.ix_(yy, xx)]
    sx, sy = w / REF_W, h / REF_H
    x0 = int(round(STAR_X0 * sx))
    y0 = int(round(STAR_Y0 * sy))
    tw = max(1, int(round(mw * sx)))
    th = max(1, int(round(mh * sy)))
    yy = np.linspace(0, mh - 1, th).astype(int)
    xx = np.linspace(0, mw - 1, tw).astype(int)
    return x0, y0, tw, th, alpha_ref[np.ix_(yy, xx)]


def process_image(
    src_path: Path,
    dst_path: Path,
    alpha_ref: np.ndarray | None,
    dry_run: bool,
) -> tuple[bool, bool]:
    """Detect and remove watermarks in src_path, writing to dst_path. Returns (had_star, had_ai)."""
    if not dry_run and dst_path != src_path and dst_path.is_file():
        try:
            if dst_path.stat().st_mtime >= src_path.stat().st_mtime and dst_path.stat().st_size > 0:
                return False, False
        except OSError:
            pass
    if src_path.suffix.lower() in VIDEO_EXTENSIONS:
        if not dry_run and dst_path != src_path:
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_path, dst_path)
        return False, False
    with Image.open(src_path) as im:
        arr = np.asarray(im.convert("RGB"), dtype=np.float32).copy()

    h, w, _ = arr.shape
    luma = arr.mean(axis=2)
    had_star = False
    had_ai = False

    if alpha_ref is not None:
        sx0, sy0, stw, sth, alpha = scale_mask(alpha_ref, w, h)
        if sy0 + sth <= h and sx0 + stw <= w:
            if detect_gemini_star(luma[sy0 : sy0 + sth, sx0 : sx0 + stw], alpha):
                had_star = True
                roi = arr[sy0 : sy0 + sth, sx0 : sx0 + stw]
                a3 = alpha[:, :, None]
                arr[sy0 : sy0 + sth, sx0 : sx0 + stw] = np.clip((roi - 255.0 * a3) / (1.0 - a3), 0.0, 255.0)
                # If surrounding border is smooth (flat/solid corner) or ghost star remains, cleanly inpaint the star box
                pad = 4
                by0, by1 = max(0, sy0 + 2), min(h, sy0 + sth - 2)
                bx0, bx1 = max(0, sx0 + 2), min(w, sx0 + stw - 2)
                if by0 >= pad and bx0 >= pad and by1 + pad <= h and bx1 + pad <= w:
                    border_px = np.concatenate([
                        luma[by0 - pad : by0, bx0:bx1].ravel(),
                        luma[by1 : by1 + pad, bx0:bx1].ravel(),
                        luma[by0:by1, bx0 - pad : bx0].ravel(),
                        luma[by0:by1, bx1 : bx1 + pad].ravel(),
                    ])
                    if float(border_px.std()) < 16.0:
                        inpaint_box(arr, by0, by1, bx0, bx1)

    sx_r, sy_r = w / REF_W, h / REF_H
    ax0 = int(round(AI_X0 * sx_r))
    ay0 = int(round(AI_Y0 * sy_r))
    ax1 = int(round(AI_X1 * sx_r))
    ay1 = int(round(AI_Y1 * sy_r))
    if detect_ai_pill(luma, ay0, ay1, ax0, ax1):
        had_ai = True
        inpaint_box(arr, ay0, ay1, ax0, ax1)

    if not dry_run:
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        if had_star or had_ai or dst_path != src_path:
            out_img = Image.fromarray(arr.astype(np.uint8), mode="RGB")
            tmp_path = dst_path.with_name(f".{dst_path.name}.tmp")
            ext = dst_path.suffix.lower()
            if ext == ".webp":
                out_img.save(tmp_path, format="WEBP", quality=95, method=4)
            elif ext in {".jpg", ".jpeg"}:
                out_img.save(tmp_path, format="JPEG", quality=95)
            else:
                out_img.save(tmp_path, format="PNG")
            for attempt in range(5):
                try:
                    os.replace(tmp_path, dst_path)
                    break
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.15 * (attempt + 1))

    return had_star, had_ai


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Remove Gemini star and AI pill watermarks from an image folder.")
    parser.add_argument("--images", type=Path, default=Path("image"), help="Source images directory (default: image).")
    parser.add_argument("--out", type=Path, default=None, help="Output directory (default: clean in-place with backup).")
    parser.add_argument("--mask", type=Path, default=DEFAULT_MASK_PATH, help="Path to gemini_watermark_mask.npy.")
    parser.add_argument("--no-backup", action="store_true", help="Skip creating <images>_backup when cleaning in-place.")
    parser.add_argument("--dry-run", action="store_true", help="Scan and report watermarks without modifying files.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    src_dir = args.images.resolve()
    if not src_dir.is_dir():
        print(f"Error: images directory not found: {src_dir}", file=sys.stderr)
        return 1

    files = sorted(p for p in src_dir.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_EXTENSIONS)
    if not files:
        print(f"Error: no images found in {src_dir}", file=sys.stderr)
        return 1

    alpha_ref = np.load(args.mask).astype(np.float32) if args.mask.is_file() else None
    if alpha_ref is None:
        print(f"Warning: star mask not found at {args.mask}; only AI pill removal will run.", file=sys.stderr)

    dst_dir = args.out.resolve() if args.out is not None else src_dir
    if not args.dry_run and dst_dir == src_dir and not args.no_backup:
        backup_dir = src_dir.parent / f"{src_dir.name}_backup"
        if not backup_dir.exists():
            print(f"Backing up originals to {backup_dir}...")
            shutil.copytree(src_dir, backup_dir)

    workers = min(8, os.cpu_count() or 4)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(
            pool.map(
                lambda p: process_image(p, dst_dir / p.name, alpha_ref, args.dry_run),
                files,
            )
        )

    star_cnt = sum(1 for s, _ in results if s)
    ai_cnt = sum(1 for _, a in results if a)
    clean_cnt = sum(1 for s, a in results if s or a)
    mode = "Dry-run" if args.dry_run else "Cleaned"
    print(f"{mode}: {len(files)} images | Gemini star={star_cnt} | AI badge={ai_cnt} | Modified={clean_cnt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
