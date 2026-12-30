"""Visual-Audio Sync Harness — prevents slide drift, compressed batches & duplicate-tail replays.

Detects real-world failure modes missed by filename-only checks:
1. Section/Chapter anchor drift (>15s between timestamped_script and image_prompts).
2. Duplicate chapter/section replay in image_prompts (e.g., Step 7 + Outro repeated twice).
3. Compressed/truncated slide span vs actual voice/SRT duration (e.g., slides stop 45s early).
4. Missing 00:00 opening slide or severe slide-vs-prompt count mismatch.

Can be imported by Stage 7 (`step_build.py`) OR run standalone via CLI:
    python engine/qa/check_sync_harness.py projects/<slug>
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

# Matches numbered section anchors in EN and VI: "Bước 1", "Step 2", "Day 3", "Week 2", "Phần 4"
_SECTION_RE = re.compile(
    r"\b(bước\s*\d+|step\s*\d+|phần\s*\d+|chương\s*\d+|day\s*\d+|week\s*\d+|month\s*\d+)\b",
    re.IGNORECASE,
)
_TS_LINE_RE = re.compile(r"^\s*\[(\d{1,2}):(\d{2})\]\s*(.*)$")
_SLIDE_FILE_RE = re.compile(r"^(\d{3})[-_]\[(\d{2})(\d{2})\].*\.(?:png|jpe?g|webp|mp4)$", re.IGNORECASE)


def _norm_anchor(raw: str) -> str:
    return re.sub(r"\s+", " ", raw.strip().lower())


def _parse_ts_lines(path: Path) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = _TS_LINE_RE.match(line)
        if m:
            sec = int(m.group(1)) * 60 + int(m.group(2))
            out.append((sec, m.group(3).strip()))
    return out


def _extract_first_anchors(items: list[tuple[int, str]]) -> dict[str, int]:
    """Return first occurrence timestamp (sec) for each numbered section anchor."""
    anchors: dict[str, int] = {}
    for sec, text in items:
        for m in _SECTION_RE.finditer(text):
            key = _norm_anchor(m.group(1))
            if key not in anchors:
                anchors[key] = sec
    return anchors


def _detect_duplicate_tail_anchors(prompt_items: list[tuple[int, str]], min_gap_sec: int = 45) -> list[dict[str, Any]]:
    """Detect when a numbered section anchor (e.g. 'bước 7') reappears >=45s later in prompts."""
    seen: dict[str, int] = {}
    dups: list[dict[str, Any]] = []
    for sec, text in prompt_items:
        for m in _SECTION_RE.finditer(text):
            key = _norm_anchor(m.group(1))
            if key in seen and (sec - seen[key]) >= min_gap_sec:
                dups.append({"anchor": key, "first_sec": seen[key], "repeat_sec": sec})
            elif key not in seen:
                seen[key] = sec
    return dups


def _last_srt_sec(srt_path: Path) -> float:
    if not srt_path.exists():
        return 0.0
    text = srt_path.read_text(encoding="utf-8", errors="ignore")
    matches = re.findall(r"-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})", text)
    if not matches:
        return 0.0
    h, m, s, ms = map(int, matches[-1])
    return h * 3600 + m * 60 + s + ms / 1000.0


def check_project_audio_visual_sync(
    project_dir: Path,
    *,
    max_anchor_drift_sec: int = 18,
    max_tail_gap_sec: int = 35,
    require_hook_videos: bool = True,
    min_hook_clips: int = 3,
) -> dict[str, Any]:
    """Run deterministic audio-visual sync verification on a Studio project folder."""
    pdir = Path(project_dir)
    src = pdir / "src"
    out = pdir / "out"
    errors: list[str] = []
    warnings: list[str] = []

    ts_files = sorted(src.glob("timestamped_script*.txt"))
    pr_files = sorted(
        p for p in src.glob("image_prompts*.txt")
        if "missing" not in p.name and "short" not in p.name and "backup" not in p.name
    )

    ts_items = _parse_ts_lines(ts_files[0]) if ts_files else []
    pr_items = _parse_ts_lines(pr_files[0]) if pr_files else []

    img_dir = src / "image"
    slides: list[tuple[int, int, str]] = []
    if img_dir.exists():
        for p in sorted(img_dir.iterdir()):
            if not p.is_file():
                continue
            m = _SLIDE_FILE_RE.match(p.name)
            if m:
                serial = int(m.group(1))
                sec = int(m.group(2)) * 60 + int(m.group(3))
                slides.append((serial, sec, p.name))

    srt_dur = _last_srt_sec(out / "output.srt")
    expected_dur = srt_dur or (float(ts_items[-1][0]) if ts_items else 0.0)

    # 1. Check opening slide starts at 00:00
    if slides:
        if slides[0][1] > 2:
            errors.append(f"First slide starts late at {slides[0][1]}s ({slides[0][2]}), expected <= 2s.")

        # 2. Check monotonic timestamps across slides
        for i in range(1, len(slides)):
            if slides[i][1] < slides[i - 1][1]:
                errors.append(
                    f"Non-monotonic slide timestamp: {slides[i - 1][2]} ({slides[i - 1][1]}s) -> "
                    f"{slides[i][2]} ({slides[i][1]}s)."
                )
                break

        # 3. Check tail coverage vs audio/SRT duration
        if expected_dur > 60:
            tail_gap = expected_dur - slides[-1][1]
            if tail_gap > max_tail_gap_sec:
                errors.append(
                    f"Compressed slide set: last slide starts at {slides[-1][1]}s while audio/SRT runs to "
                    f"{expected_dur:.1f}s (gap {tail_gap:.1f}s > {max_tail_gap_sec}s)."
                )
            elif slides[-1][1] > expected_dur + 5:
                warnings.append(
                    f"Last slide timestamp ({slides[-1][1]}s) exceeds audio/SRT duration ({expected_dur:.1f}s)."
                )

    # 4. Check slide count vs prompt count
    if pr_items and slides and len(slides) != len(pr_items):
        diff = abs(len(slides) - len(pr_items))
        msg = f"Slide/prompt count mismatch: {len(slides)} slides in src/image vs {len(pr_items)} prompts."
        if diff >= 5:
            errors.append(msg)
        else:
            warnings.append(msg)

    # 5. Check section/chapter anchor alignment between timestamped_script and image_prompts
    drifted_anchors: list[dict[str, Any]] = []
    if ts_items and pr_items:
        ts_anchors = _extract_first_anchors(ts_items)
        pr_anchors = _extract_first_anchors(pr_items)
        for key, v_sec in ts_anchors.items():
            if key in pr_anchors:
                p_sec = pr_anchors[key]
                drift = abs(p_sec - v_sec)
                if drift > max_anchor_drift_sec:
                    drifted_anchors.append(
                        {"anchor": key, "voice_sec": v_sec, "prompt_sec": p_sec, "drift_sec": drift}
                    )
        if drifted_anchors:
            worst = max(drifted_anchors, key=lambda x: x["drift_sec"])
            errors.append(
                f"Section anchor drift detected ({len(drifted_anchors)} anchors > {max_anchor_drift_sec}s): "
                f"worst '{worst['anchor']}' voice={worst['voice_sec']}s vs prompt={worst['prompt_sec']}s "
                f"(drift {worst['drift_sec']}s)."
            )

    # 6. Check duplicate tail section replay in prompts
    dup_tail = _detect_duplicate_tail_anchors(pr_items) if pr_items else []
    if len(dup_tail) >= 2:
        warnings.append(
            f"Repeated section anchors in prompts ({len(dup_tail)}x, e.g. '{dup_tail[0]['anchor']}' "
            f"at {dup_tail[0]['first_sec']}s & {dup_tail[0]['repeat_sec']}s) — check for duplicate-tail splice."
        )

    # 7. Thumbnail-vs-Slide MD5 Collision Guard (prevents normal story slides from masquerading as thumbnails)
    thumb_slide_collisions: list[dict[str, str]] = []
    thumb_dir = src / "thumbnails"
    if thumb_dir.is_dir() and img_dir.is_dir():
        import hashlib
        slide_md5_map: dict[str, str] = {}
        for sf in img_dir.iterdir():
            if sf.is_file():
                try:
                    slide_md5_map[hashlib.md5(sf.read_bytes()).hexdigest()] = sf.name
                except Exception:
                    pass
        for tf in sorted(thumb_dir.iterdir()):
            if tf.is_file() and tf.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                try:
                    th = hashlib.md5(tf.read_bytes()).hexdigest()
                except Exception:
                    continue
                if th in slide_md5_map:
                    thumb_slide_collisions.append({"thumbnail": tf.name, "matched_slide": slide_md5_map[th]})
        if thumb_slide_collisions:
            sample = ", ".join(f"{c['thumbnail']}=={c['matched_slide']}" for c in thumb_slide_collisions[:3])
            errors.append(
                f"Thumbnail-vs-Slide collision ({len(thumb_slide_collisions)} thumbnail(s) are copies of story slides: "
                f"{sample}) — regenerate real thumbnails!"
            )

    # 8. Mandatory Hook Video Gate (Quality-first: >=3 .mp4 Hook/Motion clips for long-form videos >=3 min)
    mp4_slides = [s for s in slides if s[2].lower().endswith(".mp4")]
    if require_hook_videos and expected_dur >= 180.0 and len(slides) >= 10:
        if len(mp4_slides) < min_hook_clips:
            errors.append(
                f"Hook Video Gate BLOCKED: Cần tối thiểu {min_hook_clips} clip Video Hook động (.mp4) "
                f"trong 0:00–0:30 (hiện có {len(mp4_slides)}/{min_hook_clips}). "
                f"Mở src/hook_video_prompts_*.txt chạy Google Flow Veo (16:9 · 4–5s) rồi lưu vào src/image/ trước khi Build!"
            )

    return {
        "project": pdir.name,
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "slide_count": len(slides),
        "hook_mp4_count": len(mp4_slides),
        "prompt_count": len(pr_items),
        "voice_beat_count": len(ts_items),
        "audio_dur_sec": round(expected_dur, 1),
        "last_slide_sec": slides[-1][1] if slides else 0,
        "drifted_anchors": drifted_anchors,
        "duplicate_tail_anchors": dup_tail,
        "thumb_slide_collisions": thumb_slide_collisions,
    }


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python engine/qa/check_sync_harness.py <project_dir>")
        return 2
    res = check_project_audio_visual_sync(Path(sys.argv[1]))
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
