#!/usr/bin/env python3
"""Video pacing, silence-gap, and engagement analyzer for built videos."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

SLIDE_RE = re.compile(r"^(\d+)[_-]\[(\d{2})(\d{2})\]")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm", ".mkv"}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Analyze video pacing & engagement metrics.")
    p.add_argument("--project", required=True, help="Path to project/<topic> directory.")
    p.add_argument("--sleepy-threshold", type=float, default=8.0, help="Slide hold > Ns flagged as sleepy (default: 8.0).")
    p.add_argument("--short-threshold", type=float, default=1.5, help="Slide hold < Ns flagged as frantic (default: 1.5).")
    p.add_argument("--extract-frames", default=None, help="Optional dir to extract 5 sample frames from output.mp4.")
    return p.parse_args()


def probe_media(path: Path) -> dict:
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(path)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return {}
    return json.loads(res.stdout)


def detect_silences(audio_or_video: Path, min_dur: float = 1.2) -> list[tuple[float, float, float]]:
    cmd = [
        "ffmpeg", "-v", "info", "-i", str(audio_or_video),
        "-vn",
        "-af", f"silencedetect=noise=-35dB:d={min_dur}",
        "-f", "null", "-"
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    silences: list[tuple[float, float, float]] = []
    start = None
    for line in res.stderr.splitlines():
        if "silence_start:" in line:
            m = re.search(r"silence_start:\s*([0-9.]+)", line)
            if m:
                start = float(m.group(1))
        elif "silence_end:" in line and start is not None:
            m_end = re.search(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)", line)
            if m_end:
                silences.append((start, float(m_end.group(1)), float(m_end.group(2))))
                start = None
    return silences


def main() -> int:
    args = parse_args()
    proj = Path(args.project)
    if not proj.is_dir():
        print(f"FAIL: Project folder not found: {proj}")
        return 1

    # Find video
    video_path = proj / "out" / "output.mp4"
    if not video_path.is_file():
        video_path = proj / "output" / "output.mp4"
    audio_path = proj / "src" / "voice.mp3"

    # Prefer image_clean, fallback to image
    img_dir = proj / "src" / "image_clean"
    if not img_dir.is_dir():
        img_dir = proj / "src" / "image"

    print(f"=== VIDEO PACING & ENGAGEMENT REPORT: {proj.name} ===")

    duration = 0.0
    if video_path.is_file():
        info = probe_media(video_path)
        fmt = info.get("format", {})
        duration = float(fmt.get("duration", 0))
        v_stream = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
        a_stream = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), {})
        print(f"Video file : {video_path.relative_to(proj)} ({duration:.1f}s / {duration/60:.1f} min)")
        print(f"Resolution : {v_stream.get('width')}x{v_stream.get('height')} @ {v_stream.get('r_frame_rate')} fps ({v_stream.get('codec_name')})")
        print(f"Audio      : {a_stream.get('codec_name')} {a_stream.get('sample_rate')} Hz")
    elif audio_path.is_file():
        info = probe_media(audio_path)
        duration = float(info.get("format", {}).get("duration", 0))
        print(f"Video file : NOT BUILT YET (using voice.mp3 duration: {duration:.1f}s)")
    else:
        print("FAIL: Neither output.mp4 nor src/voice.mp3 found.")
        return 1

    # Analyze slide pacing
    if img_dir.is_dir():
        slides = []
        for f in sorted(img_dir.iterdir()):
            if f.is_file() and f.suffix.lower() in IMAGE_EXTS:
                m = SLIDE_RE.match(f.name)
                if m:
                    slides.append((int(m.group(1)), int(m.group(2)) * 60 + int(m.group(3)), f.name))
        slides.sort(key=lambda x: (x[0], x[1]))

        if slides and duration > 0:
            holds: list[tuple[int, float, float, str]] = []
            for i, (seq, ts, name) in enumerate(slides):
                next_ts = slides[i + 1][1] if i + 1 < len(slides) else duration
                hold = max(0.0, next_ts - ts)
                holds.append((seq, ts, hold, name))

            avg_hold = sum(h[2] for h in holds) / len(holds)
            max_h = max(holds, key=lambda x: x[2])
            min_h = min(holds, key=lambda x: x[2])
            hook_slides = [h for h in holds if h[1] < 30]
            sleepy = [h for h in holds if h[2] > args.sleepy_threshold]
            frantic = [h for h in holds if 0 < h[2] < args.short_threshold]

            print(f"\n--- VISUAL PACING ({img_dir.name}) ---")
            print(f"Total slides       : {len(holds)}")
            print(f"Avg slide hold     : {avg_hold:.2f}s (Ideal educational doodle: 3.5s-6.0s)")
            print(f"Min / Max hold     : {min_h[2]:.2f}s (#{min_h[0]:03d}) / {max_h[2]:.2f}s (#{max_h[0]:03d} at {int(max_h[1]//60):02d}:{int(max_h[1]%60):02d})")
            print(f"Hook (0:00-0:30)   : {len(hook_slides)} visual cuts (Ideal: 5-8 cuts)")
            print(f"Sleepy holds (>{args.sleepy_threshold}s): {len(sleepy)}")
            for seq, ts, hold, _ in sleepy[:10]:
                print(f"  - [{int(ts//60):02d}:{int(ts%60):02d}] Slide #{seq:03d} held {hold:.1f}s")
            print(f"Frantic cuts (<{args.short_threshold}s): {len(frantic)}")

    # Silence detection
    target_media = video_path if video_path.is_file() else audio_path
    if target_media.is_file():
        silences = detect_silences(target_media, min_dur=1.2)
        print(f"\n--- AUDIO SILENCE GAPS (>= 1.2s) ---")
        print(f"Dead-air gaps found: {len(silences)}")
        for s, e, d in silences[:10]:
            print(f"  - [{int(s//60):02d}:{int(s%60):02d}] silence for {d:.2f}s")

    # Optional frame extraction
    if args.extract_frames and video_path.is_file() and duration > 5:
        out_dir = Path(args.extract_frames)
        out_dir.mkdir(parents=True, exist_ok=True)
        fractions = [0.02, 0.10, 0.35, 0.65, 0.90]
        print(f"\n--- EXTRACTED SAMPLE FRAMES ({out_dir}) ---")
        for idx, frac in enumerate(fractions, 1):
            ts = round(duration * frac, 2)
            out_img = out_dir / f"sample_{idx}_{int(ts)}s.jpg"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", str(ts), "-i", str(video_path), "-frames:v", "1", "-q:v", "3", str(out_img)],
                capture_output=True, check=False
            )
            if out_img.is_file():
                print(f"  - {out_img} (at {int(ts//60):02d}:{int(ts%60):02d})")

    return 0


if __name__ == "__main__":
    sys.exit(main())
