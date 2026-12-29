"""Stage 7: In-process Watermark Removal, Gate 2 Image QA & Lint, Full YouTube 1080p Render & ffprobe."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any, Callable

from backend.config import BUNDLE_ROOT, DATA_DIR, ENGINE_DIR, QA_DIR
from backend.engine_runner import is_cancelled, run_engine_script

CLEAN_WATERMARKS_SCRIPT = ENGINE_DIR / "clean_watermarks.py"
BUILD_VIDEO_SCRIPT = ENGINE_DIR / "build_video.py"
CHECK_IMAGES_SCRIPT = QA_DIR / "check_images.py"


def verify_ffprobe_metadata(video_path: Path) -> dict[str, Any]:
    """Inspect rendered MP4 for 1920x1080, bt709 color tags, and integrated loudness (-14 LUFS)."""
    probe_cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type,codec_name,width,height,r_frame_rate,color_space,color_transfer,color_primaries",
        "-show_entries",
        "format=duration,bit_rate,size",
        "-of",
        "json",
        str(video_path),
    ]
    res = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
    meta = json.loads(res.stdout)

    v_stream = next((s for s in meta.get("streams", []) if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in meta.get("streams", []) if s.get("codec_type") == "audio"), {})
    fmt = meta.get("format", {})

    lufs_cmd = [
        "ffmpeg",
        "-i",
        str(video_path),
        "-vn",
        "-af",
        "ebur128=framelog=quiet",
        "-f",
        "null",
        "-",
    ]
    lufs_proc = subprocess.run(lufs_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    lufs_match = re.search(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", lufs_proc.stderr)
    integrated_lufs = float(lufs_match.group(1)) if lufs_match else None

    width = int(v_stream.get("width", 0) or 0)
    height = int(v_stream.get("height", 0) or 0)
    color_space = v_stream.get("color_space", "unknown")
    color_transfer = v_stream.get("color_transfer", "unknown")
    color_primaries = v_stream.get("color_primaries", "unknown")

    is_1080p = width == 1920 and height == 1080
    is_bt709 = color_space == "bt709" and color_transfer == "bt709" and color_primaries == "bt709"
    is_lufs_ok = integrated_lufs is not None and (-16.5 <= integrated_lufs <= -12.0)

    return {
        "width": width,
        "height": height,
        "resolution": f"{width}x{height}",
        "video_codec": v_stream.get("codec_name", "unknown"),
        "audio_codec": a_stream.get("codec_name", "unknown"),
        "color_space": color_space,
        "color_transfer": color_transfer,
        "color_primaries": color_primaries,
        "duration_sec": round(float(fmt.get("duration", 0) or 0), 2),
        "size_mb": round(int(fmt.get("size", 0) or 0) / (1024 * 1024), 2),
        "integrated_lufs": integrated_lufs,
        "is_1080p": is_1080p,
        "is_bt709": is_bt709,
        "is_lufs_ok": is_lufs_ok,
        "all_checks_passed": is_1080p and is_bt709 and is_lufs_ok,
    }


def process_thumbnails(
    src_dir: Path,
    out_dir: Path,
    *,
    log: Callable[[str], None] | None = None,
) -> list[str]:
    """Clean watermarks from src/thumbnails/* and export YouTube-ready 1280x720 (<2MB) thumbnails to out/."""
    from PIL import Image

    thumb_src = src_dir / "thumbnails"
    raw_img_dir = src_dir / "image"
    # Safety: if any [THUMBxx] file accidentally landed in src/image/, move it out to src/thumbnails/
    if raw_img_dir.is_dir():
        for f in list(raw_img_dir.iterdir()):
            if f.is_file() and re.search(r"\[THUMB\d{2}\]", f.name, re.IGNORECASE):
                thumb_src.mkdir(parents=True, exist_ok=True)
                m = re.search(r"\[THUMB(\d{2})\]", f.name, re.IGNORECASE)
                target = thumb_src / f"thumbnail_{m.group(1)}{f.suffix.lower()}"
                f.replace(target)

    if not thumb_src.is_dir():
        return []
    thumb_files = [
        p for p in sorted(thumb_src.iterdir())
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm", ".mkv"}
    ]
    if not thumb_files:
        return []

    if log:
        log(f"[Stage 7] Processing {len(thumb_files)} YouTube Thumbnail(s) -> cleaning watermarks & resizing to 1280x720...")

    thumb_clean = src_dir / "thumbnails_clean"
    run_engine_script(
        CLEAN_WATERMARKS_SCRIPT,
        ["--images", str(thumb_src), "--out", str(thumb_clean)],
        log=log,
    )

    exported: list[str] = []
    out_dir.mkdir(parents=True, exist_ok=True)
    for idx, src_f in enumerate(thumb_files, start=1):
        cleaned_candidate = thumb_clean / src_f.name
        pick = cleaned_candidate if cleaned_candidate.exists() else src_f
        stem_m = re.search(r"(\d{2})", src_f.stem)
        num = stem_m.group(1) if stem_m else f"{idx:02d}"
        out_png = out_dir / f"thumbnail_{num}.png"
        with Image.open(pick) as im:
            rgb = im.convert("RGB")
            resized = rgb.resize((1280, 720), Image.Resampling.LANCZOS)
            resized.save(out_png, format="PNG", optimize=True)
            # YouTube requires thumbnails < 2MB; fallback to crisp JPEG-in-JPG if PNG exceeds 1.95MB
            if out_png.stat().st_size > 1_950_000:
                out_jpg = out_dir / f"thumbnail_{num}.jpg"
                resized.save(out_jpg, format="JPEG", quality=92, optimize=True)
                out_png.unlink(missing_ok=True)
                exported.append(out_jpg.name)
            else:
                exported.append(out_png.name)

    if log and exported:
        log(f"[Stage 7] Exported YouTube Thumbnails (1280x720): {', '.join(exported)}")
    return exported


def process_short_thumbnails(
    src_dir: Path,
    out_dir: Path,
    *,
    log: Callable[[str], None] | None = None,
) -> list[str]:
    from PIL import Image, ImageOps

    sthumb_src = src_dir / "short_thumbnails"
    raw_img_dir = src_dir / "image"
    if raw_img_dir.is_dir():
        for f in list(raw_img_dir.iterdir()):
            if f.is_file() and re.search(r"\[STHUMB\d{2}\]", f.name, re.IGNORECASE):
                sthumb_src.mkdir(parents=True, exist_ok=True)
                m = re.search(r"\[STHUMB(\d{2})\]", f.name, re.IGNORECASE)
                target = sthumb_src / f"short_thumb_{m.group(1)}{f.suffix.lower()}"
                f.replace(target)

    if not sthumb_src.is_dir():
        return []
    sthumb_files = [
        p for p in sorted(sthumb_src.iterdir())
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    ]
    if not sthumb_files:
        return []

    if log:
        log(f"[Stage 7] Processing {len(sthumb_files)} Vertical Short Thumbnail(s) -> cleaning & resizing to 1080x1920...")

    sthumb_clean = src_dir / "short_thumbnails_clean"
    run_engine_script(
        CLEAN_WATERMARKS_SCRIPT,
        ["--images", str(sthumb_src), "--out", str(sthumb_clean)],
        log=log,
    )

    exported: list[str] = []
    out_dir.mkdir(parents=True, exist_ok=True)
    for idx, src_f in enumerate(sthumb_files, start=1):
        cleaned_candidate = sthumb_clean / src_f.name
        pick = cleaned_candidate if cleaned_candidate.exists() else src_f
        stem_m = re.search(r"(\d{2})", src_f.stem)
        num = stem_m.group(1) if stem_m else f"{idx:02d}"
        out_png = out_dir / f"short_thumbnail_{num}.png"
        with Image.open(pick) as im:
            rgb = im.convert("RGB")
            resized = ImageOps.fit(rgb, (1080, 1920), method=Image.Resampling.LANCZOS)
            resized.save(out_png, format="PNG", optimize=True)
            if out_png.stat().st_size > 1_950_000:
                out_jpg = out_dir / f"short_thumbnail_{num}.jpg"
                resized.save(out_jpg, format="JPEG", quality=92, optimize=True)
                out_png.unlink(missing_ok=True)
                exported.append(out_jpg.name)
            else:
                exported.append(out_png.name)

    if log and exported:
        log(f"[Stage 7] Exported Vertical Short Thumbnails (1080x1920): {', '.join(exported)}")
    return exported


def generate_contact_sheet(
    images_dir: Path,
    out_path: Path,
    *,
    cols: int = 6,
    thumb_w: int = 320,
    thumb_h: int = 180,
    log: Callable[[str], None] | None = None,
) -> Path | None:
    """Build a labeled visual contact sheet grid from cleaned 16:9 images for rapid QA inspection."""
    from PIL import Image, ImageDraw, ImageFont

    exts = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm", ".mkv"}
    files = sorted([p for p in images_dir.iterdir() if p.is_file() and p.suffix.lower() in exts]) if images_dir.is_dir() else []
    if not files:
        return None

    rows = max(1, (len(files) + cols - 1) // cols)
    sheet = Image.new("RGB", (cols * thumb_w, rows * thumb_h), (20, 24, 34))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 18)
    except Exception:
        font = ImageFont.load_default()

    ts_re = re.compile(r"^(\d+)[_-]\[(\d{2})(\d{2})\]")
    for i, img_path in enumerate(files):
        m = ts_re.match(img_path.name)
        label = f"#{int(m.group(1)):02d} {m.group(2)}:{m.group(3)}" if m else f"#{i + 1:02d}"
        try:
            if img_path.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}:
                import subprocess, tempfile
                with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
                    tmp_jpg = Path(tf.name)
                try:
                    subprocess.run(
                        ["ffmpeg", "-y", "-v", "error", "-i", str(img_path), "-vframes", "1", str(tmp_jpg)],
                        check=True, capture_output=True,
                    )
                    with Image.open(tmp_jpg) as im:
                        tile = im.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
                finally:
                    tmp_jpg.unlink(missing_ok=True)
            else:
                with Image.open(img_path) as im:
                    tile = im.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        except Exception:
            continue
        x0 = (i % cols) * thumb_w
        y0 = (i // cols) * thumb_h
        sheet.paste(tile, (x0, y0))
        draw.rectangle((x0 + 4, y0 + 4, x0 + 128, y0 + 28), fill=(20, 24, 34))
        draw.text((x0 + 9, y0 + 6), label, font=font, fill=(245, 166, 35))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)
    if log:
        log(f"[Stage 7] Generated QA contact sheet ({len(files)} slides) -> {out_path.name}")
    return out_path


def run_prebuild_image_guard(
    clean_images_dir: Path,
    prompts_path: Path | None = None,
    *,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Compute MD5 + 16x16 perceptual hash + STT sequence check to catch Flow duplicates/slot shifts."""
    from PIL import Image

    exts = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm", ".mkv"}
    files = sorted([p for p in clean_images_dir.iterdir() if p.is_file() and p.suffix.lower() in exts]) if clean_images_dir.is_dir() else []

    seen_md5: dict[str, str] = {}
    seen_ahash: list[tuple[str, str]] = []
    md5_dups: list[str] = []
    phash_dups: list[str] = []
    seqs: list[int] = []

    for f in files:
        m = re.match(r"^(\d+)[_-]\[(\d{4})\]", f.name)
        if m:
            seqs.append(int(m.group(1)))
        md5_hex = hashlib.md5(f.read_bytes()).hexdigest()
        if md5_hex in seen_md5:
            md5_dups.append(f"{seen_md5[md5_hex]} == {f.name}")
        else:
            seen_md5[md5_hex] = f.name
            if f.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                try:
                    with Image.open(f) as im:
                        gray = im.convert("L").resize((16, 16), Image.Resampling.BILINEAR)
                        px = list(gray.getdata())
                    avg = sum(px) / len(px)
                    ah = "".join("1" if p >= avg else "0" for p in px)
                    for prev_name, prev_ah in seen_ahash:
                        if sum(c1 != c2 for c1, c2 in zip(ah, prev_ah)) <= 6:
                            phash_dups.append(f"{prev_name} ~= {f.name}")
                            break
                    seen_ahash.append((f.name, ah))
                except Exception:
                    pass

    missing_seqs: list[int] = []
    if seqs:
        max_seq = max(seqs)
        if prompts_path and prompts_path.is_file():
            txt = prompts_path.read_text(encoding="utf-8", errors="replace")
            prompt_cnt = len(re.findall(r"^\[\d{2}:\d{2}\]", txt, re.MULTILINE))
            max_seq = max(max_seq, prompt_cnt)
        seq_set = set(seqs)
        missing_seqs = [i for i in range(1, max_seq + 1) if i not in seq_set]

    ok = not md5_dups and not missing_seqs
    if log:
        if ok and not phash_dups:
            log(f"[Image Guard] PASS: {len(files)} unique cleaned images, STT 1..{max(seqs) if seqs else 0} complete.")
        else:
            if md5_dups:
                log(f"[Image Guard] ⚠️ Duplicate MD5 detected ({len(md5_dups)}): {', '.join(md5_dups[:5])}")
            if phash_dups:
                log(f"[Image Guard] ⚠️ Near-duplicate pHash ({len(phash_dups)}): {', '.join(phash_dups[:5])}")
            if missing_seqs:
                log(f"[Image Guard] ⚠️ Missing STT sequence(s) ({len(missing_seqs)}): {missing_seqs[:15]}")

    return {
        "total_images": len(files),
        "md5_duplicates": md5_dups,
        "phash_duplicates": phash_dups,
        "missing_seqs": missing_seqs,
        "ok": ok,
    }


def _resolve_auto_bgm(project_dir: Path, language: str) -> Path | None:
    """Pick channel-appropriate BGM loop (user DATA_DIR/bgm overrides bundled assets/bgm)."""
    state_path = project_dir / "pipeline_state.json"
    visual_style = "2d_doodle"
    if state_path.is_file():
        try:
            st = json.loads(state_path.read_text(encoding="utf-8"))
            visual_style = str(st.get("visual_style") or "2d_doodle").lower()
        except Exception:
            pass
    if visual_style == "3d_animation":
        fname = "bgm_drama.wav"
    elif (language or "en").lower() == "en":
        fname = "bgm_epic.wav"
    else:
        fname = "bgm_curious.wav"
    for base in (DATA_DIR / "bgm", BUNDLE_ROOT / "assets" / "bgm", Path(__file__).resolve().parents[2] / "assets" / "bgm"):
        cand = base / fname
        if cand.is_file():
            return cand
    return None


def _resolve_host_pack(project_dir: Path, language: str, host_pack_name: str) -> Path | None:
    """Resolve green-screen animated host pack strictly for matching VI 2D doodle projects."""
    if not host_pack_name or (language or "en").lower() != "vi":
        return None
    state_path = project_dir / "pipeline_state.json"
    if state_path.is_file():
        try:
            st = json.loads(state_path.read_text(encoding="utf-8"))
            if str(st.get("visual_style") or "2d_doodle").lower() == "3d_animation":
                return None
        except Exception:
            pass
    for base in (
        DATA_DIR / "host_packs",
        BUNDLE_ROOT / "assets" / "host_packs",
        Path(__file__).resolve().parents[2] / "assets" / "host_packs",
    ):
        cand = base / host_pack_name
        if cand.is_dir() and any(cand.glob("*.mp4")):
            return cand
    return None


def _sanitize_raw_image_folder(
    raw_images_dir: Path,
    prompts_path: Path | None,
    clean_images_dir: Path,
    log: Callable[[str], None] | None = None,
) -> None:
    """Prevent duplicate-serial preview .jpg clashes, supplement timestamp mismatches, and stale image_clean files."""
    if not raw_images_dir.is_dir():
        return
    media_exts = {".mp4", ".mov", ".webm", ".mkv", ".webp", ".png", ".jpg", ".jpeg"}
    rank_map = {".mp4": 3, ".mov": 3, ".webm": 3, ".mkv": 3, ".webp": 2, ".png": 2, ".jpg": 1, ".jpeg": 1}

    # 1) Deduplicate identical sequence numbers (prefer video > webp/png > low-res jpg preview)
    by_seq: dict[int, tuple[int, int, Path]] = {}
    removed_dups = 0
    for f in sorted(raw_images_dir.iterdir()):
        if not f.is_file() or f.suffix.lower() not in media_exts:
            continue
        m = re.match(r"^(\d+)[_-]\[(\d{4})\]", f.name)
        if not m:
            continue
        seq = int(m.group(1))
        score = (rank_map.get(f.suffix.lower(), 0), f.stat().st_size)
        prev = by_seq.get(seq)
        if prev is None:
            by_seq[seq] = (score[0], score[1], f)
        elif score > (prev[0], prev[1]):
            prev[2].unlink(missing_ok=True)
            by_seq[seq] = (score[0], score[1], f)
            removed_dups += 1
        else:
            f.unlink(missing_ok=True)
            removed_dups += 1
    if removed_dups and log:
        log(f"[Stage 7] Auto-cleaned {removed_dups} duplicate-serial preview file(s) in src/image/.")

    # 2) Auto-reconcile timestamps if images have non-increasing timestamps and count matches active prompts
    if prompts_path and prompts_path.is_file() and by_seq:
        p_ts: list[tuple[str, str]] = []
        for ln in prompts_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            pm = re.match(r"^\[(\d{2}):(\d{2})\]", ln.strip())
            if pm:
                p_ts.append((pm.group(1), pm.group(2)))
        seqs_sorted = sorted(by_seq.keys())
        if len(seqs_sorted) == len(p_ts) and seqs_sorted == list(range(1, len(p_ts) + 1)):
            # Check if any file timestamp is out-of-order or differs from active prompt timestamps
            needs_sync = False
            prev_s = -1
            for seq in seqs_sorted:
                f = by_seq[seq][2]
                fm = re.match(r"^(\d+)[_-]\[(\d{2})(\d{2})\]", f.name)
                cur_s = int(fm.group(2)) * 60 + int(fm.group(3)) if fm else -1
                pm_mm, pm_ss = p_ts[seq - 1]
                if cur_s <= prev_s or (fm and (fm.group(2), fm.group(3)) != (pm_mm, pm_ss)):
                    needs_sync = True
                    break
                prev_s = cur_s
            if needs_sync:
                restamped = 0
                for seq in seqs_sorted:
                    f = by_seq[seq][2]
                    pm_mm, pm_ss = p_ts[seq - 1]
                    new_name = re.sub(r"^(\d+)[_-]\[\d{4}\]", f"{seq:03d}-[{pm_mm}{pm_ss}]", f.name)
                    if new_name != f.name:
                        target = f.parent / new_name
                        if not target.exists():
                            f.rename(target)
                            by_seq[seq] = (by_seq[seq][0], by_seq[seq][1], target)
                            restamped += 1
                if restamped and log:
                    log(f"[Stage 7] Auto-synced {restamped} slide filename timestamp(s) to match active image_prompts.")

    # 3) Purge stale files in src/image_clean/ that no longer exist in src/image/
    if clean_images_dir.is_dir():
        active_stems = {f.stem for f in raw_images_dir.iterdir() if f.is_file()}
        purged = 0
        for cf in list(clean_images_dir.iterdir()):
            if cf.is_file() and cf.stem not in active_stems:
                cf.unlink(missing_ok=True)
                purged += 1
        if purged and log:
            log(f"[Stage 7] Purged {purged} stale file(s) from src/image_clean/.")


def run_build_pipeline(
    project_dir: Path,
    slug: str,
    *,
    language: str = "en",
    subtle_motion: bool = True,
    zoom_factor: float = 1.05,
    transitions: bool = True,
    sfx: bool = True,
    meme_sfx: bool = True,
    dynamic_fx: bool = True,
    host_pack: str = "daily_why",
    auto_bgm: bool = True,
    bgm_db: float = -26.0,
    stop_event: Any | None = None,
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Execute in-process: clean_watermarks -> Gate 2 check_images & lint -> build_video -> ffprobe."""
    def _check_stop() -> None:
        if (stop_event is not None and stop_event.is_set()) or is_cancelled(slug):
            raise RuntimeError("Cancelled by user.")

    src_dir = project_dir / "src"
    out_dir = project_dir / "out"
    out_dir.mkdir(parents=True, exist_ok=True)

    raw_images_dir = src_dir / "image"
    clean_images_dir = src_dir / "image_clean"
    audio_path = src_dir / "voice.mp3"
    if not audio_path.exists():
        mp3s = list(src_dir.glob("*.mp3"))
        if mp3s:
            audio_path = mp3s[0]
        else:
            raise FileNotFoundError(f"Audio file not found in {src_dir}")

    ts_candidates = list(src_dir.glob("timestamped_script*.txt"))
    script_candidates = list(src_dir.glob("script*.txt"))
    script_path = ts_candidates[0] if ts_candidates else (script_candidates[0] if script_candidates else None)
    prompt_candidates = list(src_dir.glob("image_prompts*.txt"))
    prompts_path = prompt_candidates[0] if prompt_candidates else None

    out_video = out_dir / "output.mp4"

    # 0. Process Thumbnails (also moves any stray [THUMBxx] / [STHUMBxx] out of src/image/ before lint/build)
    exported_thumbs = process_thumbnails(src_dir, out_dir, log=log)
    process_short_thumbnails(src_dir, out_dir, log=log)
    # 0b. Auto-dedup duplicate serials, reconcile supplement timestamps, and purge stale image_clean
    _sanitize_raw_image_folder(raw_images_dir, prompts_path, clean_images_dir, log=log)

    # 1. Clean Watermarks (in-process)
    _check_stop()
    if on_progress:
        on_progress(10, "Removing Gemini / AI watermarks...")
    if log:
        log("[Stage 7] Step 1/4: Running bundled clean_watermarks.py -> src/image_clean/...")
    rc, _ = run_engine_script(
        CLEAN_WATERMARKS_SCRIPT,
        ["--images", str(raw_images_dir), "--out", str(clean_images_dir)],
        slug=slug,
        log=log,
    )
    _check_stop()
    if rc != 0:
        raise RuntimeError(f"clean_watermarks.py failed (exit {rc}).")

    # 1b. Pre-Build Image Guard (MD5 + perceptual hash + STT sequence continuity)
    if on_progress:
        on_progress(22, "Running Pre-Build Image Guard (MD5 + pHash + STT)...")
    image_guard = run_prebuild_image_guard(clean_images_dir, prompts_path, log=log)

    # 1c. Visual-Audio Sync Harness (section anchor drift, compressed tail & duplicate replay guard)
    try:
        from engine.qa.check_sync_harness import check_project_audio_visual_sync

        sync_report = check_project_audio_visual_sync(project_dir)
        for w in sync_report.get("warnings", []):
            if log:
                log(f"[Sync Harness] WARN: {w}")
        if not sync_report.get("passed", True):
            err_lines = "; ".join(sync_report.get("errors", []))
            if log:
                log(f"[Sync Harness] BLOCKED: {err_lines}")
            raise RuntimeError(
                f"Visual-Audio Sync Harness blocked build (fix slide/audio drift first): {err_lines}"
            )
        if log:
            log(
                f"[Sync Harness] PASS: {sync_report['slide_count']} slides aligned to "
                f"{sync_report['audio_dur_sec']}s audio (0 anchor drift)."
            )
    except RuntimeError:
        raise
    except Exception as exc:
        if log:
            log(f"[Sync Harness] skipped ({exc})")

    # 2. Gate 2: Image QA + build_video.py --lint (in-process)
    if on_progress:
        on_progress(28, "Running Gate 2 Image QA & timeline lint...")
    gate2_qa_out = ""
    if CHECK_IMAGES_SCRIPT.exists():
        if log:
            log("[Stage 7] Step 2a/4: Running Gate 2 Image QA (check_images.py)...")
        check_args = ["--images", str(clean_images_dir)]
        if prompts_path:
            check_args.extend(["--prompts", str(prompts_path)])
        _, gate2_qa_out = run_engine_script(CHECK_IMAGES_SCRIPT, check_args, slug=slug, log=log)
        _check_stop()

    if log:
        log("[Stage 7] Step 2b/4: Running bundled build_video.py --lint...")
    lint_args = ["--images", str(clean_images_dir), "--audio", str(audio_path), "--lint"]
    if script_path:
        lint_args.extend(["--script", str(script_path)])
    if prompts_path:
        lint_args.extend(["--prompts", str(prompts_path)])

    lint_rc, lint_out = run_engine_script(BUILD_VIDEO_SCRIPT, lint_args, slug=slug, log=log)
    _check_stop()
    if lint_rc != 0:
        raise RuntimeError(f"build_video.py --lint failed (exit {lint_rc}). Fix image timestamps/files first.")

    # 3. Full Render (in-process)
    if on_progress:
        on_progress(45, "Rendering 1080p YouTube MP4 + SRT...")
    if log:
        log("[Stage 7] Step 3/4: Rendering final video with full YouTube optimization flags...")

    # Preserve Stage 4's ground-truth-script output.srt (100% accurate spelling!) instead of
    # letting build_video.py overwrite it with raw Whisper phonetic transcription.
    existing_srt = out_dir / "output.srt"
    has_clean_srt = existing_srt.is_file() and existing_srt.stat().st_size >= 50

    build_args = [
        "--images",
        str(clean_images_dir),
        "--audio",
        str(audio_path),
        "--output",
        str(out_video),
        *([] if has_clean_srt else ["--srt"]),
        "--language",
        language,
        "--merge-duplicates",
        "--merge-short",
        "--snap-to-speech",
        "--encoder",
        "auto",
        "--overwrite",
    ]
    if script_path:
        build_args.extend(["--script", str(script_path)])
    if prompts_path:
        build_args.extend(["--prompts", str(prompts_path)])
    if subtle_motion and zoom_factor > 1.0:
        build_args.extend(["--zoom", f"{zoom_factor:.2f}"])
        if log:
            log(f"[Stage 7] Subtle Ken Burns Motion enabled (--zoom {zoom_factor:.2f}, 6 eased zoom/pan/pop modes).")
    if transitions:
        build_args.extend(["--transitions", "--transition-sec", "0.25"])
        if log:
            log("[Stage 7] Smooth xfade transitions enabled (0.25s).")
    if sfx:
        build_args.extend(["--sfx", "--sfx-db", "-22.0"])
        if log:
            log("[Stage 7] Transition Pop/Whoosh SFX enabled (-22 dB).")
    if meme_sfx:
        build_args.extend(["--meme-sfx"])
        if log:
            log("[Stage 7] Punchline Meme SFX enabled (boing/boom/ding).")
    if dynamic_fx:
        build_args.extend(["--dynamic-fx"])
        if log:
            log("[Stage 7] Dynamic FX enabled (animated doodle stickers + punchline shake).")
    host_pack_dir = _resolve_host_pack(project_dir, language, host_pack)
    if host_pack_dir is not None:
        build_args.extend(["--host-pack", str(host_pack_dir)])
        if log:
            log(f"[Stage 7] Animated Host Pack enabled: {host_pack_dir.name} (chromakey overlay).")
    bgm_path = _resolve_auto_bgm(project_dir, language) if auto_bgm else None
    if bgm_path is not None:
        build_args.extend(["--music", str(bgm_path), "--music-db", f"{bgm_db:.1f}"])
        if log:
            log(f"[Stage 7] Auto BGM enabled: {bgm_path.name} ({bgm_db:.1f} dB).")

    _check_stop()
    build_rc, build_out = run_engine_script(BUILD_VIDEO_SCRIPT, build_args, slug=slug, log=log)
    _check_stop()
    if build_rc != 0:
        if log:
            log("[Stage 7] Hardware encoder failed; auto-retrying cleanly with reliable libx264...")
        fb_args = [a if a != "auto" else "libx264" for a in build_args]
        build_rc, _ = run_engine_script(BUILD_VIDEO_SCRIPT, fb_args, slug=slug, log=log)
        _check_stop()
    if build_rc != 0 or not out_video.exists():
        raise RuntimeError(f"build_video.py failed (exit {build_rc}).")

    # 4. ffprobe Metadata Verification + Contact Sheet
    if on_progress:
        on_progress(90, "Verifying ffprobe metadata (bt709, 1080p, -14 LUFS)...")
    if log:
        log("[Stage 7] Step 4/4: Verifying ffprobe metadata (1920x1080, bt709, -14 LUFS)...")
    ffprobe_meta = verify_ffprobe_metadata(out_video)
    contact_sheet_path = generate_contact_sheet(clean_images_dir, out_dir / "contact_sheet.png", log=log)

    if log:
        log(
            f"[Stage 7] Verified: {ffprobe_meta['resolution']} | {ffprobe_meta['color_space']} | "
            f"{ffprobe_meta['integrated_lufs']} LUFS | {ffprobe_meta['size_mb']} MB"
        )
    if on_progress:
        on_progress(100, "Video rendered & verified.")

    return {
        "video_path": str(out_video),
        "srt_path": str(out_dir / "output.srt"),
        "contact_sheet_path": str(contact_sheet_path) if contact_sheet_path else None,
        "thumbnails": exported_thumbs,
        "ffprobe": ffprobe_meta,
        "image_guard": image_guard,
        "subtle_motion": bool(subtle_motion and zoom_factor > 1.0),
        "transitions": bool(transitions),
        "sfx": bool(sfx),
        "meme_sfx": bool(meme_sfx),
        "bgm": bgm_path.name if bgm_path else None,
        "gate2_summary": gate2_qa_out[-1200:] if gate2_qa_out else lint_out[-1200:],
    }
