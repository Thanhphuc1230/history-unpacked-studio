"""Hybrid 30% Remotion + Lightweight Editorial Motion Cards engine for Daily Why (VI) & EN channels.

Proven architecture ($0 API, 0 watermark):
- ~5-8% true Remotion (`DailyWhyFormulaCard` / `CapitalChroniclesChart`, pre-bundled once) for the top 2-4
  multi-step mechanisms / formulas / comparisons.
- ~22-25% lightweight Editorial Motion Cards (Pillow 1920x1080 or 1080x1920 + FFmpeg smooth zoompan + 0.22s fade-in,
  ~1.5s/card) sharing the EXACT neo-brutalist cream/white palette & Vietnamese Segoe UI Bold typography.
- ~70% Flow AI images preserved for storytelling, characters, and visual gags.

Script-driven selection (0 random):
1. BIG_NUMBER (shocking numbers, %, billions, years, steps)
2. VS_SPLIT (A vs B / Before -> After comparisons)
3. TIMELINE (centuries, years, steps 1..N, historical milestones)
4. VERDICT_QUOTE (short punchy takeaway / rhetorical question <= 12 words)
Spacing guard: never pick slide 1 (00:00 hook), never place > 2 motion cards consecutively.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import time
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw, ImageFont

FONT_BOLD_CANDIDATES = [
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\tahomabd.ttf",
]
FONT_REG_CANDIDATES = [
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\tahoma.ttf",
]


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    cands = FONT_BOLD_CANDIDATES if bold else FONT_REG_CANDIDATES
    for fp in cands:
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _parse_timestamped_script(path: Path) -> list[tuple[str, str]]:
    """Return list of (MMSS, text) from src/timestamped_script_*.txt."""
    out: list[tuple[str, str]] = []
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^\s*\[(\d{2}):(\d{2})\]\s*(.+?)\s*$", line)
        if m:
            mmss = f"{m.group(1)}{m.group(2)}"
            out.append((mmss, m.group(3).strip()))
    return out


def _extract_hero_and_type(text: str) -> tuple[str, str, int]:
    """Score a Vietnamese/English script line and classify into BIG_NUMBER, VS_SPLIT, TIMELINE, VERDICT_QUOTE."""
    t = text.strip()
    tl = t.lower()
    words = t.split()

    # 1. BIG_NUMBER: shocking numbers / percentages / large units
    num_m = re.search(
        r"(\d+(?:[.,]\d+)?\s*(?:%|tỷ\s*tỷ|tỷ|triệu|nghìn|ngàn|lần|ô|giao\s*điểm|nước|bước|tháng|năm|giây|phút|giờ|người|lớp|mặt|quân|billion|million|%|days|hours|years))",
        t,
        re.IGNORECASE,
    )
    if num_m:
        hero = num_m.group(1).strip().upper()
        # Avoid plain year like "1975" being misclassified as BIG_NUMBER if it's clearly a timeline
        if not re.match(r"^(?:1[5-9]\d{2}|20[0-2]\d)\s*$", hero):
            return "BIG_NUMBER", hero[:22], 100

    # 2. VS_SPLIT: explicit A vs B / contrast
    if any(k in tl for k in [" vs ", "so với", "ngược lại", "khác biệt", "trái ngược", "một bên", "trong khi đó", "bên trái", "bên phải"]):
        if "cờ tướng" in tl and "cờ vua" in tl:
            return "VS_SPLIT", "CỜ TƯỚNG VS CỜ VUA", 92
        if "sách giấy" in tl and "sách nói" in tl:
            return "VS_SPLIT", "SÁCH GIẤY VS SÁCH NÓI", 92
        return "VS_SPLIT", "SO SÁNH ĐỐI LẬP", 90

    # 3. TIMELINE: years, centuries, historical eras, steps
    yr_m = re.search(r"(?:năm\s+|thế\s*kỷ\s*(?:thứ\s*)?|bước\s*(?:thứ\s*)?)(\d{1,4}|[IVX]+)", t, re.IGNORECASE)
    if yr_m:
        return "TIMELINE", yr_m.group(0).strip().upper()[:22], 82
    if any(k in tl for k in ["thời nhà", "cổ đại", "đầu tiên", "thứ hai", "thứ ba", "cuối cùng", "lịch sử"]):
        return "TIMELINE", "CỘT MỐC LỊCH SỬ", 78

    # 4. VERDICT_QUOTE: short punchy rhetorical question or takeaway (<= 14 words)
    if len(words) <= 14 and (t.endswith("?") or t.endswith("!") or any(k in tl for k in ["bí mật", "sự thật", "không phải", "thực chất", "đáng sợ", "kỳ lạ"])):
        return "VERDICT_QUOTE", "ĐIỂM MẤU CHỐT", 68

    return "NONE", "", 0


def select_hybrid_slots(
    slides: list[Path],
    ts_lines: list[tuple[str, str]],
    *,
    target_ratio: float = 0.29,
    max_consecutive: int = 2,
    is_short: bool = False,
) -> list[dict[str, Any]]:
    """Select ~25-30% of slides strictly from real script content with spacing guards (0 random)."""
    n = len(slides)
    if n < 6:
        return []
    ts_map = {mmss: txt for mmss, txt in ts_lines}
    target_count = max(2, int(round(n * target_ratio)))
    if is_short:
        max_consecutive = 1  # Shorts move fast: never 2 cards back-to-back

    scored: list[dict[str, Any]] = []
    for idx, sf in enumerate(slides):
        if idx == 0:
            continue  # NEVER replace slide 1 (00:00 opening hook)
        m = re.search(r"\[(\d{4})\]", sf.name)
        mmss = m.group(1) if m else ""
        txt = ts_map.get(mmss, "")
        if not txt and idx < len(ts_lines):
            txt = ts_lines[idx][1]
        if not txt:
            continue
        ctype, hero, score = _extract_hero_and_type(txt)
        if score <= 0:
            continue
        # Slight preference for concise lines so cards are super legible on mobile
        wlen = len(txt.split())
        if wlen <= 12:
            score += 8
        elif wlen > 22:
            score -= 10
        scored.append({
            "idx": idx,
            "slot": idx + 1,
            "mmss": mmss or f"{idx:04d}",
            "slide_file": sf,
            "type": ctype,
            "hero": hero,
            "text": txt,
            "score": score,
        })

    # Sort descending by score, then spread evenly while honoring max_consecutive
    scored.sort(key=lambda x: (-x["score"], x["idx"]))
    chosen_idxs: set[int] = set()
    chosen: list[dict[str, Any]] = []

    def _violates_spacing(i: int) -> bool:
        # Check run length if i is added
        run = 1
        j = i - 1
        while j in chosen_idxs:
            run += 1
            j -= 1
        j = i + 1
        while j in chosen_idxs:
            run += 1
            j += 1
        return run > max_consecutive

    for item in scored:
        if len(chosen) >= target_count:
            break
        if _violates_spacing(item["idx"]):
            continue
        chosen_idxs.add(item["idx"])
        chosen.append(item)

    chosen.sort(key=lambda x: x["idx"])
    return chosen


def _short_caption(text: str, max_words: int = 12) -> str:
    """Keep card subtitle crisp (<= 12 words for VERDICT_QUOTE / mobile readability)."""
    words = text.strip().split()
    if len(words) <= max_words:
        return text.strip()
    # Try splitting on first clause boundary if reasonable
    for sep in (":", "—", "–", ",", ";"):
        if sep in text:
            head = text.split(sep, 1)[0].strip()
            if 5 <= len(head.split()) <= max_words:
                return head + ("?" if text.strip().endswith("?") and not head.endswith("?") else "")
    return " ".join(words[:max_words]).rstrip(",;:-") + "…"


def render_daily_why_card_png(
    card: dict[str, Any],
    out_png: Path,
    *,
    width: int = 1920,
    height: int = 1080,
    channel_badge: str = "DAILY WHY",
) -> Path:
    """Render a crisp neo-brutalist Daily Why Editorial Motion Card PNG (100% Vietnamese Segoe UI Bold)."""
    is_vertical = height > width
    ctype = card["type"]
    hero = str(card.get("hero") or "").strip()
    raw_text = str(card.get("text") or "").strip()
    body = _short_caption(raw_text, max_words=12 if ctype == "VERDICT_QUOTE" else (15 if is_vertical else 22))

    # Daily Why bright neo-brutalist palette (matches DailyWhyFormulaCard.tsx)
    BG_CREAM = (245, 241, 230)    # #F5F1E6
    DOT_COLOR = (224, 217, 198)
    INK = (24, 24, 27)            # #18181B
    WHITE = (255, 255, 255)
    ACCENTS = {
        "BIG_NUMBER": (225, 29, 72),     # #E11D48 Crimson Red
        "VS_SPLIT": (37, 99, 235),       # #2563EB Royal Blue
        "TIMELINE": (217, 119, 6),       # #D97706 Warm Amber
        "VERDICT_QUOTE": (5, 150, 105),  # #059669 Emerald
    }
    LABELS_VI = {
        "BIG_NUMBER": "CON SỐ GÂY SỐC",
        "VS_SPLIT": "SO SÁNH TRỰC DIỆN",
        "TIMELINE": "CỘT MỐC & CƠ CHẾ",
        "VERDICT_QUOTE": "ĐIỂM MẤU CHỐT",
    }
    accent = ACCENTS.get(ctype, (225, 29, 72))
    tag_label = f"{channel_badge}  ·  {LABELS_VI.get(ctype, 'PHÂN TÍCH')}"

    img = Image.new("RGB", (width, height), BG_CREAM)
    draw = ImageDraw.Draw(img)

    # Subtle notebook dot-grid background
    step = 44 if not is_vertical else 38
    for y in range(step, height, step):
        for x in range(step, width, step):
            draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=DOT_COLOR)

    # Main neo-brutalist white card with hard ink shadow (keep bottom 24% clean on 9:16 Shorts for captions!)
    if is_vertical:
        pad_x = 70
        top_y = 180
        bot_y = int(height * 0.72)
    else:
        pad_x = 130
        top_y = 115
        bot_y = height - 115

    shadow_off = 14
    card_rect = [pad_x, top_y, width - pad_x, bot_y]
    shadow_rect = [pad_x + shadow_off, top_y + shadow_off, width - pad_x + shadow_off, bot_y + shadow_off]
    draw.rounded_rectangle(shadow_rect, radius=32, fill=INK)
    draw.rounded_rectangle(card_rect, radius=32, fill=WHITE, outline=INK, width=7)

    # Top accent bar inside card
    bar_h = 20
    draw.rounded_rectangle([pad_x + 7, top_y + 7, width - pad_x - 7, top_y + 7 + bar_h], radius=10, fill=accent)

    # Top pill badge
    f_badge = _load_font(30 if not is_vertical else 28, bold=True)
    bx0, by0 = pad_x + 56, top_y + 56
    bb = draw.textbbox((0, 0), tag_label, font=f_badge)
    bw, bh = bb[2] - bb[0], bb[3] - bb[1]
    draw.rounded_rectangle([bx0, by0, bx0 + bw + 44, by0 + bh + 24], radius=16, fill=accent, outline=INK, width=4)
    draw.text((bx0 + 22, by0 + 10), tag_label, font=f_badge, fill=WHITE)

    cx = width // 2
    inner_w = (width - 2 * pad_x) - 120

    if ctype == "VS_SPLIT":
        # Two-column neo-brutalist split box
        f_hero = _load_font(64 if not is_vertical else 52, bold=True)
        hb = draw.textbbox((0, 0), hero, font=f_hero)
        draw.text((cx - (hb[2] - hb[0]) // 2, by0 + bh + 52), hero, font=f_hero, fill=INK)

        # Split body into two sides if possible
        mid_y = by0 + bh + 150
        f_body = _load_font(48 if not is_vertical else 42, bold=True)
        wrapped = textwrap.wrap(body, width=30 if not is_vertical else 20)
        box_h = max(210, len(wrapped) * 66 + 70)
        draw.rounded_rectangle([pad_x + 56, mid_y, width - pad_x - 56, min(bot_y - 45, mid_y + box_h)], radius=22, fill=(254, 249, 195), outline=INK, width=5)
        ty = mid_y + 34
        for ln in wrapped[:5]:
            lb = draw.textbbox((0, 0), ln, font=f_body)
            draw.text((cx - (lb[2] - lb[0]) // 2, ty), ln, font=f_body, fill=INK)
            ty += 64
    else:
        # Hero callout (BIG_NUMBER / TIMELINE / VERDICT_QUOTE)
        hero_size = 132 if (ctype == "BIG_NUMBER" and len(hero) <= 10) else (96 if ctype == "BIG_NUMBER" else 72)
        if is_vertical:
            hero_size = int(hero_size * 0.78)
        f_hero = _load_font(hero_size, bold=True)
        # Shrink hero font if wider than inner_w
        while hero_size > 40:
            hb = draw.textbbox((0, 0), hero, font=f_hero)
            if (hb[2] - hb[0]) <= inner_w:
                break
            hero_size -= 8
            f_hero = _load_font(hero_size, bold=True)
        hb = draw.textbbox((0, 0), hero, font=f_hero)
        hw, hh = hb[2] - hb[0], hb[3] - hb[1]
        # Vertically center hero + divider + body inside the card area below the badge
        f_body = _load_font(54 if not is_vertical else 42, bold=True)
        wrap_chars = 36 if not is_vertical else 23
        lines = textwrap.wrap(body, width=wrap_chars)[:(5 if is_vertical else 4)]
        line_h = 72 if not is_vertical else 56
        block_h = hh + 42 + 44 + len(lines) * line_h
        avail_top = by0 + bh + 44
        avail_bot = bot_y - 44
        hero_y = max(avail_top, avail_top + (avail_bot - avail_top - block_h) // 2)
        # Subtle ink offset shadow for punchy comic feel
        draw.text((cx - hw // 2 + 4, hero_y + 4), hero, font=f_hero, fill=INK)
        draw.text((cx - hw // 2, hero_y), hero, font=f_hero, fill=accent if ctype != "VERDICT_QUOTE" else INK)

        # Horizontal divider
        div_y = hero_y + hh + 42
        draw.line([(pad_x + 120, div_y), (width - pad_x - 120, div_y)], fill=INK, width=5)

        # Crisp Vietnamese body text (max 3-4 lines, centered)
        ty = div_y + 44
        for ln in lines:
            lb = draw.textbbox((0, 0), ln, font=f_body)
            draw.text((cx - (lb[2] - lb[0]) // 2, ty), ln, font=f_body, fill=INK)
            ty += line_h

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, "PNG")
    return out_png


def animate_card_png_to_mp4(
    png_path: Path,
    out_mp4: Path,
    duration_sec: float = 4.5,
    *,
    width: int = 1920,
    height: int = 1080,
) -> Path:
    """Turn a crisp Editorial Card PNG into a smooth 30fps MP4 with gentle zoom + 0.22s fade-in (~1.5s/card)."""
    dur = max(2.0, min(12.0, float(duration_sec)))
    frames = max(60, int(round(dur * 30)))
    # Smooth 1.0 -> 1.035 zoompan on 1.5x oversample + 0.22s fade-in (zero jitter, ~1.5s encode!)
    ow, oh = int(width * 1.5), int(height * 1.5)
    vf = (
        f"scale={ow}:{oh}:flags=lanczos,"
        f"zoompan=z='1+0.035*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps=30,"
        f"fade=t=in:st=0:d=0.22,"
        f"setsar=1,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709,format=yuv420p"
    )
    cmd = [
        "ffmpeg", "-y", "-i", str(png_path),
        "-vf", vf, "-t", f"{dur:.3f}", "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True, capture_output=True, stdin=subprocess.DEVNULL)
    return out_mp4


def apply_hybrid_30_to_project(
    project_dir: Path,
    slug: str,
    *,
    target_ratio: float = 0.29,
    rebuild_video: bool = True,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Upgrade a Daily Why 16:9 project to Hybrid 30% Motion Cards + Flow AI and export image_prompts_hybrid70."""
    t0 = time.time()
    src_dir = project_dir / "src"
    out_dir = project_dir / "out"
    clean_dir = src_dir / "image_clean"
    raw_dir = src_dir / "image"
    work_img_dir = clean_dir if (clean_dir.is_dir() and any(clean_dir.iterdir())) else raw_dir

    slides = sorted([
        f for f in work_img_dir.iterdir()
        if f.is_file() and f.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".mp4"}
    ])
    ts_files = sorted(src_dir.glob("timestamped_script_*.txt"))
    ts_lines = _parse_timestamped_script(ts_files[0]) if ts_files else []

    selected = select_hybrid_slots(slides, ts_lines, target_ratio=target_ratio, max_consecutive=2, is_short=False)

    # Create a dedicated hybrid build folder (preserves original image_clean/ untouched!)
    hybrid_dir = src_dir / "image_hybrid30"
    if hybrid_dir.exists():
        shutil.rmtree(hybrid_dir)
    hybrid_dir.mkdir(parents=True, exist_ok=True)

    cards_png_dir = out_dir / "hybrid_30_cards"
    if cards_png_dir.exists():
        shutil.rmtree(cards_png_dir)
    cards_png_dir.mkdir(parents=True, exist_ok=True)

    selected_by_idx = {c["idx"]: c for c in selected}
    # Compute slide durations from [MMSS] timestamps
    slide_secs: list[float] = []
    for i, sf in enumerate(slides):
        m = re.search(r"\[(\d{2})(\d{2})\]", sf.name)
        sec = (int(m.group(1)) * 60 + int(m.group(2))) if m else float(i * 4.5)
        slide_secs.append(sec)

    type_counts: dict[str, int] = {}
    sample_cards: list[dict[str, Any]] = []
    cards_t0 = time.time()

    for i, sf in enumerate(slides):
        if i in selected_by_idx:
            card = selected_by_idx[i]
            dur = (slide_secs[i + 1] - slide_secs[i]) if (i + 1 < len(slide_secs) and slide_secs[i + 1] > slide_secs[i]) else 4.5
            dur = max(2.5, min(10.0, dur + 0.5))
            png_out = cards_png_dir / f"{card['slot']:03d}_{card['mmss']}.png"
            render_daily_why_card_png(card, png_out, width=1920, height=1080)
            mp4_name = f"{sf.stem}.mp4"
            animate_card_png_to_mp4(png_out, hybrid_dir / mp4_name, duration_sec=dur, width=1920, height=1080)
            type_counts[card["type"]] = type_counts.get(card["type"], 0) + 1
            if len(sample_cards) < 10:
                sample_cards.append({
                    "slot": card["slot"],
                    "mmss": card["mmss"],
                    "type": card["type"],
                    "hero": card["hero"],
                    "text": card["text"],
                    "png": str(png_out),
                })
        else:
            shutil.copy2(sf, hybrid_dir / sf.name)

    cards_sec = round(time.time() - cards_t0, 1)

    # Export image_prompts_hybrid70_<slug>.txt (only the ~70% prompts that still need Flow AI)
    prompt_files = sorted([
        p for p in src_dir.glob("image_prompts_*.txt")
        if "hybrid70" not in p.name and "missing" not in p.name
    ])
    hybrid70_path = src_dir / f"image_prompts_hybrid70_{slug}.txt"
    if prompt_files:
        skip_mmss = {c["mmss"] for c in selected}
        kept_lines: list[str] = []
        for line in prompt_files[0].read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if not s:
                continue
            m = re.match(r"^\[(\d{2}):(\d{2})\]", s)
            if m and f"{m.group(1)}{m.group(2)}" in skip_mmss:
                continue
            kept_lines.append(s)
        hybrid70_path.write_text("\n".join(kept_lines) + "\n", encoding="utf-8")

    plan = {
        "slug": slug,
        "total_slides": len(slides),
        "static_ai_images": len(slides) - len(selected),
        "editorial_cards_new": len(selected),
        "motion_pct": round(100.0 * len(selected) / max(1, len(slides)), 1),
        "images_saved": len(selected),
        "card_type_breakdown": type_counts,
        "remaining_prompts_file": str(hybrid70_path),
        "cards_build_sec": cards_sec,
        "sample_cards": sample_cards,
    }

    # Backup original pure-flow output.mp4 and rebuild output_hybrid30.mp4
    if rebuild_video:
        orig_mp4 = out_dir / "output.mp4"
        pure_bak = out_dir / "output_pure_flow.mp4"
        if orig_mp4.is_file() and not pure_bak.is_file():
            shutil.copy2(orig_mp4, pure_bak)

        voice_mp3 = src_dir / "voice.mp3"
        out_hybrid = out_dir / "output_hybrid30.mp4"
        build_script = Path(__file__).resolve().parents[2] / "engine" / "build_video.py"
        if log:
            log(f"[Hybrid 30%] Building {out_hybrid.name} ({plan['static_ai_images']} Flow + {plan['editorial_cards_new']} motion cards = {plan['motion_pct']}%)...")
        bt0 = time.time()
        cmd = [
            "python", str(build_script),
            "--images", str(hybrid_dir),
            "--audio", str(voice_mp3),
            "--output", str(out_hybrid),
            "--encoder", "libx264",
        ]
        # Prefer active venv python
        venv_py = Path(__file__).resolve().parents[2] / ".venv" / "Scripts" / "python.exe"
        if venv_py.is_file():
            cmd[0] = str(venv_py)
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL)
        plan["video_build_sec"] = round(time.time() - bt0, 1)
        plan["pure_flow_mb"] = round(pure_bak.stat().st_size / (1024 * 1024), 2) if pure_bak.is_file() else 0.0
        plan["hybrid30_mb"] = round(out_hybrid.stat().st_size / (1024 * 1024), 2) if out_hybrid.is_file() else 0.0
        # Promote hybrid30 to active output.mp4
        shutil.copy2(out_hybrid, orig_mp4)

    plan["total_elapsed_sec"] = round(time.time() - t0, 1)
    (out_dir / "hybrid_30_plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    return plan


def export_hybrid70_prompts_for_stage5(
    project_dir: Path,
    slug: str,
    *,
    target_ratio: float = 0.28,
) -> dict[str, Any] | None:
    """Called at end of Stage 5 (Prompts) to pre-generate image_prompts_hybrid70_<slug>.txt (saves ~28-30% Flow images)."""
    src_dir = project_dir / "src"
    ts_files = sorted(src_dir.glob("timestamped_script_*.txt"))
    prompt_files = sorted([
        p for p in src_dir.glob("image_prompts_*.txt")
        if "hybrid70" not in p.name and "missing" not in p.name
    ])
    if not ts_files or not prompt_files:
        return None
    ts_lines = _parse_timestamped_script(ts_files[0])
    if len(ts_lines) < 10:
        return None
    fake_slides = [Path(f"{i+1:03d}-[{mmss}].png") for i, (mmss, _) in enumerate(ts_lines)]
    selected = select_hybrid_slots(fake_slides, ts_lines, target_ratio=target_ratio, max_consecutive=2, is_short=False)
    skip_mmss = {c["mmss"] for c in selected}
    kept: list[str] = []
    for line in prompt_files[0].read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^\[(\d{2}):(\d{2})\]", s)
        if m and f"{m.group(1)}{m.group(2)}" in skip_mmss:
            continue
        kept.append(s)
    out_p = src_dir / f"image_prompts_hybrid70_{slug}.txt"
    out_p.write_text("\n".join(kept) + "\n", encoding="utf-8")
    return {
        "hybrid70_prompts_file": str(out_p),
        "total_beats": len(ts_lines),
        "motion_cards_planned": len(selected),
        "flow_images_needed": len(ts_lines) - len(selected),
    }


def apply_hybrid_25_to_short_dir(
    short_raw_dir: Path,
    srt_items: list[tuple[float, float, str]],
    start_sec: float,
    end_sec: float,
    out_cards_dir: Path,
    *,
    target_ratio: float = 0.22,
) -> list[dict[str, Any]]:
    """Optionally replace ~20-25% of 9:16 Short slides with crisp vertical Daily Why Motion Cards (never slot 1, max 1 consecutive)."""
    slides = sorted([
        f for f in short_raw_dir.iterdir()
        if f.is_file() and f.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} and not re.search(r"THUMB\d*", f.name, re.IGNORECASE)
    ])
    if len(slides) < 8:
        return []
    seg_beats = [(max(0.0, st - start_sec), txt) for st, en, txt in srt_items if en > start_sec and st < end_sec]
    ts_lines = [(f"{int(t // 60):02d}{int(t % 60):02d}", txt) for t, txt in seg_beats]
    selected = select_hybrid_slots(slides, ts_lines, target_ratio=target_ratio, max_consecutive=1, is_short=True)
    out_cards_dir.mkdir(parents=True, exist_ok=True)
    created: list[dict[str, Any]] = []
    for card in selected:
        sf: Path = card["slide_file"]
        png_out = out_cards_dir / f"{card['slot']:03d}_{card['mmss']}_9x16.png"
        render_daily_why_card_png(card, png_out, width=1080, height=1920)
        mp4_out = short_raw_dir / f"{sf.stem}.mp4"
        animate_card_png_to_mp4(png_out, mp4_out, duration_sec=4.5, width=1080, height=1920)
        sf.unlink(missing_ok=True)
        created.append({"slot": card["slot"], "type": card["type"], "hero": card["hero"], "mp4": str(mp4_out)})
    return created

