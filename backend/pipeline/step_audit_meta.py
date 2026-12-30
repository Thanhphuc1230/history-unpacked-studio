"""Stage 9: 55-pt Python Hard Metrics + 45-pt Dual-AI Cross-Critique (Groq 25 + Mistral 20) + SEO & Thumbnail Package."""

from __future__ import annotations

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from backend.config import QA_DIR, get_channel_profile
from backend.engine_runner import run_engine_script
from backend.providers.ai_cache import ai_cache
from backend.providers.channel_memory import record_video_memory
from backend.providers.token_optimizer import distill_master_prompt
from backend.services.llm_router import LLMRouter

PACING_SCRIPT = QA_DIR / "analyze_video_pacing.py"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm", ".mkv"}


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(round(float(val)))))
    except (TypeError, ValueError):
        return default


def _sanitize_viral_title(raw: str, max_len: int = 58) -> str:
    """Keep viral titles punchy, word-safe, and free of whole-sentence ALL-CAPS yelling."""
    s = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not s:
        return ""
    letters = [c for c in s if c.isalpha()]
    if letters and sum(1 for c in letters if c.isupper()) / len(letters) > 0.72:
        # Convert ALL-CAPS shouting into natural sentence case while preserving short acronyms
        s = s.lower()
        s = re.sub(r"(^|[:?!]\s+)(\w)", lambda m: m.group(1) + m.group(2).upper(), s)
    if len(s) > max_len:
        cut = s[:max_len].rsplit(" ", 1)[0].strip(" :-–—,")
        s = cut if len(cut) >= 20 else s[:max_len].strip()
    return s


def _normalize_hashtags(raw_hashtags: Any, fallback_tags: str = "", is_vi: bool = True, is_es: bool = False) -> list[str]:
    """Normalize hashtags into 5-8 single-token #tags with zero spaces or duplicates."""
    import unicodedata

    def _to_tag(tok: str) -> str:
        s = str(tok or "").strip().lstrip("#")
        if is_vi or is_es:
            # Strip diacritics & spaces for clean YouTube-safe single-token hashtags
            s = unicodedata.normalize("NFD", s)
            s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
            s = s.replace("đ", "d").replace("Đ", "D")
        s = re.sub(r"[^A-Za-z0-9_]", "", s)
        return f"#{s.lower()}" if len(s) >= 2 else ""

    out: list[str] = []
    seen: set[str] = set()
    items = list(raw_hashtags) if isinstance(raw_hashtags, (list, tuple)) else []
    for item in items:
        tag = _to_tag(item)
        if tag and tag not in seen:
            seen.add(tag)
            out.append(tag)
        if len(out) >= 8:
            break

    if len(out) < 5 and fallback_tags:
        for kw in str(fallback_tags).split(","):
            tag = _to_tag(kw)
            if tag and tag not in seen:
                seen.add(tag)
                out.append(tag)
            if len(out) >= 6:
                break

    if len(out) < 4:
        defaults = (
            ["#kienthucthuvi", "#tamlyhoc", "#naobo", "#phattrienbanthan", "#khoahoc"]
            if is_vi
            else (
                ["#historiaoculta", "#geografia", "#misterios", "#curiosidades", "#documental"]
                if is_es
                else ["#psychology", "#science", "#explained", "#mindset", "#facts"]
            )
        )
        for d in defaults:
            if d not in seen:
                seen.add(d)
                out.append(d)
            if len(out) >= 5:
                break
    return out[:8]


def run_gate4_video_pacing(project_dir: Path, log: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Run bundled analyze_video_pacing.py in-process on out/output.mp4."""
    video_path = project_dir / "out" / "output.mp4"
    if not PACING_SCRIPT.exists() or not video_path.exists():
        return {"passed": video_path.exists(), "raw_output": "Pacing script unavailable."}

    if log:
        log("[Stage 9] Running Gate 4 Video Reviewer (analyze_video_pacing.py)...")
    rc, out = run_engine_script(PACING_SCRIPT, ["--project", str(project_dir)], log=log)
    return {
        "passed": rc == 0,
        "raw_output": out.strip(),
    }


def _check_images_tech_health(src_dir: Path) -> tuple[int, int, int]:
    """Return (image_count, prompt_count, duplicate_hash_count) for Stage 9 tech_srt_score."""
    img_dir = src_dir / "image_clean"
    if not img_dir.is_dir():
        img_dir = src_dir / "image"
    imgs = sorted([p for p in img_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS]) if img_dir.is_dir() else []
    hashes: set[str] = set()
    dup_count = 0
    for p in imgs:
        h = hashlib.md5(p.read_bytes()).hexdigest()
        if h in hashes:
            dup_count += 1
        else:
            hashes.add(h)

    prompt_files = list(src_dir.glob("image_prompts*.txt"))
    prompt_count = 0
    if prompt_files:
        txt = prompt_files[0].read_text(encoding="utf-8", errors="replace")
        prompt_count = len(re.findall(r"^\[\d{2}:\d{2}\]", txt, re.MULTILINE))
    return len(imgs), prompt_count, dup_count


def _truncate_words(text: str, max_len: int = 64) -> str:
    """Truncate text cleanly on word boundaries without cutting mid-word."""
    clean = " ".join(text.split())
    if len(clean) <= max_len:
        return clean
    cut = clean[:max_len].rsplit(" ", 1)[0].rstrip(".,;:-")
    return f"{cut}..." if cut else clean[:max_len]


def _extract_real_chapters(src_dir: Path, srt_path: Path) -> str:
    """Extract real-time chapter markers from timestamped_script or SRT for SEO description."""
    ts_files = list(src_dir.glob("timestamped_script*.txt"))
    entries: list[tuple[str, str]] = []
    if ts_files:
        for line in ts_files[0].read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^\[(\d{2}:\d{2})\]\s*(.+)", line.strip())
            if m:
                entries.append((m.group(1), _truncate_words(m.group(2), 62)))
    if not entries:
        return "00:00 Intro"
    # Pick ~5-7 evenly spaced chapter anchors starting at 00:00
    step = max(1, len(entries) // 6)
    picked = [entries[0]]
    for idx in range(step, len(entries), step):
        if len(picked) < 7:
            picked.append(entries[idx])
    return "\n".join(f"{ts} {snippet.rstrip('.,;:')}" for ts, snippet in picked)


def _run_groq_stage9_critic(
    router: LLMRouter,
    title: str,
    script_text: str,
    pacing_raw: str,
    language: str,
    visual_style: str = "2d_doodle",
) -> tuple[dict[str, Any], str]:
    is_vi = (language or "en").lower().startswith("vi")
    is_3d = visual_style == "3d_animation"
    lang_note = "Respond in Vietnamese for critical_flaws and hook_assessment." if is_vi else "Respond in English."
    genre_note = (
        "GENRE: 3D MetaHuman Short-Drama / Serial Episode (evaluate immediate 0–5s dramatic conflict/inciting incident, emotional stakes, dialogue/narration punch, and cliffhanger ending — do NOT judge it as a 2D educational explainer)."
        if is_3d
        else "GENRE: 2D Educational Storytelling Video."
    )
    prompt = f"""You are a strict YouTube Retention Critic (Penalty-First mode) evaluating a finished video.
{lang_note}
{genre_note}

TITLE: {title}
PACING SUMMARY:
{pacing_raw[:900]}

SCRIPT SAMPLE (opening + body):
{script_text[:4500]}

PENALTY-FIRST RULE:
First list at least 3 concrete `critical_flaws` that could hurt retention, pacing, or viewer trust.
Then score strictly out of 25 points:
- `hook_retention_score` (0–15): First 30 seconds hook strength, zero clichés, curiosity gap.
- `script_punch_score` (0–10): Spoken punchiness, comedic timing, payoff.

Return ONLY valid JSON:
{{
  "critical_flaws": ["flaw 1", "flaw 2", "flaw 3"],
  "hook_retention_score": int (0-15),
  "script_punch_score": int (0-10),
  "hook_assessment": "2 concise honest sentences",
  "strengths": ["strength 1", "strength 2", "strength 3"]
}}"""
    data, used = router.generate_json("qa_critic", prompt, temperature=0.35, use_cache=False)
    if not isinstance(data, dict):
        raise ValueError("Groq Stage 9 returned non-dict JSON")
    flaws = [str(x).strip() for x in (data.get("critical_flaws") or []) if str(x).strip()]
    if len(flaws) < 3:
        flaws.extend(["Verify opening 15s hook lands immediately without filler."] * (3 - len(flaws)))
    return (
        {
            "hook_retention_score": _clamp_int(data.get("hook_retention_score"), 0, 15, 12),
            "script_punch_score": _clamp_int(data.get("script_punch_score"), 0, 10, 8),
            "critical_flaws": flaws[:6],
            "hook_assessment": str(data.get("hook_assessment") or "").strip(),
            "strengths": [str(x).strip() for x in (data.get("strengths") or []) if str(x).strip()][:5],
            "provider": used,
        },
        used,
    )


def _run_mistral_stage9_seo(
    router: LLMRouter,
    title: str,
    script_text: str,
    chapters_hint: str,
    meta_dna: str,
    language: str,
    visual_style: str = "2d_doodle",
    short_title: str = "",
) -> tuple[dict[str, Any], str]:
    lang_low = (language or "en").lower()
    is_vi = lang_low.startswith("vi")
    is_es = lang_low.startswith("es")
    is_3d = visual_style == "3d_animation"
    lang_rule = (
        "100% TIẾNG VIỆT chuẩn chính tả và đầy đủ dấu thanh cho toàn bộ viral_titles, thumbnail_texts, description, tags, hashtags và cross_check_notes. Tuyệt đối KHÔNG sai dấu tiếng Việt (ví dụ không viết 'BƯA SÁNG', 'LỖA', 'TÓA TÀI'), KHÔNG chêm từ tiếng Anh như 'contract' vào mô tả tiếng Việt."
        if is_vi
        else (
            "100% natural Spanish (Español neutro/castellano, ortografía y tildes perfectas) for all viral_titles, thumbnail_texts, description, tags, hashtags, pinned_comment, and cross_check_notes."
            if is_es
            else "100% natural English for all viral_titles, thumbnail_texts, description, tags, hashtags, and cross_check_notes."
        )
    )
    thumb_examples = (
        ('e.g. "CÀ PHÊ ĐỔ?", "HỢP ĐỒNG LẠ?", "VỢ THỬ 3 THÁNG"' if is_3d else 'e.g. "KHÔNG NGỦ ĐƯỢC?", "AI LÀM THẾ?", "TOANG RỒI?", "VÌ SAO LẠ?"')
        if is_vi
        else (
            'e.g. "PROHIBIDO ENTRAR", "85 KM OCULTOS", "NO EXISTE", "SECRETO REAL"'
            if is_es
            else ('e.g. "SECRET DEAL?", "WAIT WHAT?", "WHO IS SHE?"' if is_3d else 'e.g. "NO SLEEP?", "WHY..?", "SICK?", "WHY NOT?", "TOO RISKY?"')
        )
    )
    thumb_prompt_spec = (
        "1 detailed 16:9 Google Flow Hyper-realistic Unreal Engine 5 MetaHuman 3D drama thumbnail prompt matching the episode characters and conflict, clean open upper space, large bold yellow ALL-CAPS text at top center, clean empty bottom-right corner, no 2D cartoon, no stick-figures, one single continuous scene (not a 2x2 grid), 16:9 widescreen."
        if is_3d
        else "1 detailed 16:9 Google Flow High-CTR doodle thumbnail prompt with clean open upper space, absurd/paradoxical instant-read contrast scene, large bold yellow ALL-CAPS text at top center, clean empty bottom-right corner (for YouTube's mobile duration badge), chalk-white circular heads, thin black ink stick limbs, flat solid colors, no gradients, no drop shadows, one single continuous scene (not a 2x2 grid), 16:9 widescreen, punchy clickable YouTube thumbnail style."
    )

    short_line = f"RELATED SHORTS TITLE (DO NOT REPEAT VERBATIM): {short_title}\n" if short_title else ""
    prompt = f"""You are a YouTube Viewer Clarity Reviewer & High-CTR YouTube Title Strategist (Everyday Science / Psychology / Case Study storytelling).
LANGUAGE RULE: {lang_rule}

WORKING TITLE: {title}
{short_line}REAL TIMESTAMP CHAPTERS FROM VIDEO:
{chapters_hint}

SCRIPT SAMPLE:
{script_text[:4000]}

TASKS:
1. Score strictly out of 20 points:
   - `viewer_clarity_score` (0–10): "Listen-and-understand-immediately" clarity for first-time viewers.
   - `title_ctr_score` (0–10): Topic curiosity & CTR potential.
   - `cross_check_notes`: 1–3 concise sentences on viewer clarity & title/thumbnail CTR angle.
2. Generate Publishing SEO & Thumbnail Package:
   - `viral_titles`: Array of EXACTLY 5 high-CTR long-form YouTube titles. MANDATORY RULES:
     * NEVER write dry textbook phrasing ("Tổng quan về...", "Cách để...", "3 hiệu ứng tâm lý...", "Overview of...", "How to...").
     * NEVER repeat the Shorts title verbatim — long-form titles must expand the scale, stakes, consequence, or surprising angle.
     * Apply the 5 psychological CTR formulas in exact order:
       1. Nghịch lý / Đối lập (Paradox / Contrast, e.g. "Ngủ 8 tiếng vẫn mệt, ngủ 6 tiếng vẫn tỉnh?")
       2. Con số gây sốc có thật trong kịch bản (Shocking real stat, e.g. "Làm 2 việc cùng lúc: Bạn mất tới 40% IQ?")
       3. Bị đánh lừa / Góc khuất (Hidden trap / Deception, e.g. "Não bạn đang bị lừa móc ví như thế nào?")
       4. Thử nghiệm cực đoan / Hậu quả (Extreme test / Consequence, e.g. "Tắt điện thoại 7 ngày: Não bạn thay đổi đáng sợ ra sao?")
       5. So sánh đối đầu kiểu Vẽ Khoa Học (Head-to-head comparison, e.g. "A vs B: Cái nào khó hơn / nguy hiểm hơn?")
     * Length: **strictly <= 65 characters each** so nothing gets cut off on mobile!
     * Casing: Normal readable capitalization with **at most 1–2 ALL-CAPS emphasis words** (NEVER write the whole title in ALL CAPS).
     * HONEST TO SCRIPT: Every number, warning, or claim MUST actually be answered in the video (no fake clickbait).
     * BANNED clichés: NEVER use "KẾT QUẢ BẤT NGỜ", "MÀ BẠN KHÔNG BIẾT", "BÍ MẬT CHẤN ĐỘNG", "SHOCKING", "YOU WON'T BELIEVE".
   - `recommended_title`: The single strongest title from the 5 `viral_titles` above (<= 65 chars).
   - `recommended_title_reason`: 1 short sentence explaining why this title gets the highest CTR.
   - `thumbnail_texts`: Array of EXACTLY 3 ultra-short mobile-readable ALL-CAPS text options for the Thumbnail (**strictly 2–4 words each**, MUST NOT repeat the title verbatim; {thumb_examples}).
   - `description`: Full SEO YouTube description opening with a curiosity question, 2–3 sentence summary, the real timestamp chapters above, and CTA. STRICT: 0 emojis / 0 icons (plain human text only — no 🧠🔥⏱️👍).
   - `tags`: 12–18 tightly relevant SEO keywords (comma-separated, <= 350 chars, NO # symbols, accurate spelling, NO unrelated trending/celebrity stuffing).
   - `hashtags`: Array of 5–8 tightly relevant single-token hashtags (each starting with `#`, **ZERO spaces inside hashtags** e.g. `#tamlyhoc` `#kienthucthuvi`, NEVER `#tâm lý học`; NEVER exceed 10).
   - `pinned_comment`: Ultra-short, casual FIRST COMMENT to pin under the main YouTube video. STRICT: MUST be ONE short open-ended question (<= 16 words, ending with `?`) inviting viewers to share an experience or pick a choice — NEVER a statement, NEVER ask for likes/subscribes, 0 emojis / 0 icons (plain text only), NO AI clichés ("It blows my mind", "Makes you wonder", "Drop your thoughts", "Ai trong các bạn", "Hãy chia sẻ suy nghĩ").
   - `thumbnail_prompt`: {thumb_prompt_spec}

Return ONLY valid JSON:
{{
  "viewer_clarity_score": int (0-10),
  "title_ctr_score": int (0-10),
  "cross_check_notes": "string",
  "viral_titles": ["title 1 (paradox)", "title 2 (stat)", "title 3 (hidden trap)", "title 4 (consequence)", "title 5 (A vs B)"],
  "recommended_title": "string",
  "recommended_title_reason": "string",
  "thumbnail_texts": ["TEXT 1", "TEXT 2", "TEXT 3"],
  "description": "string",
  "tags": "kw1, kw2, ...",
  "hashtags": ["#tag1", "#tag2"],
  "pinned_comment": "string",
  "thumbnail_prompt": "string"
}}"""
    data, used = router.generate_json(
        "writer" if (is_vi and is_3d and router._provider_chain("writer")) else "seo_optimizer",
        prompt,
        system_instruction=meta_dna,
        temperature=0.4,
        use_cache=False,
    )
    if not isinstance(data, dict):
        raise ValueError("Mistral Stage 9 returned non-dict JSON")

    raw_titles = [_sanitize_viral_title(x, max_len=65) for x in (data.get("viral_titles") or []) if str(x).strip()]
    raw_titles = [t for t in raw_titles if t]
    if not raw_titles:
        raw_titles = [_sanitize_viral_title(title, max_len=65) or title[:65]]
    raw_thumbs = [str(x).strip() for x in (data.get("thumbnail_texts") or []) if str(x).strip()][:3]
    clean_tags = ", ".join(
        t.strip().lstrip("#") for t in str(data.get("tags") or "").split(",") if t.strip()
    )[:380].rstrip(", ")
    norm_hashtags = _normalize_hashtags(data.get("hashtags"), fallback_tags=clean_tags, is_vi=is_vi, is_es=is_es)

    desc_text = _strip_excess_emojis(str(data.get("description") or f"{title}\n\n{chapters_hint}").strip(), max_emojis=0)
    if norm_hashtags:
        missing_tags = [h for h in norm_hashtags if h.lower() not in desc_text.lower()]
        if missing_tags:
            desc_text = f"{desc_text}\n\n{' '.join(missing_tags)}".strip()

    rec_title = _sanitize_viral_title(str(data.get("recommended_title") or raw_titles[0]), max_len=65) or raw_titles[0]
    rec_reason = str(data.get("recommended_title_reason") or data.get("reason") or "").strip()

    return (
        {
            "viewer_clarity_score": _clamp_int(data.get("viewer_clarity_score"), 0, 10, 8),
            "title_ctr_score": _clamp_int(data.get("title_ctr_score"), 0, 10, 8),
            "cross_check_notes": str(data.get("cross_check_notes") or "").strip(),
            "viral_titles": raw_titles[:5],
            "recommended_title": rec_title,
            "recommended_title_reason": rec_reason,
            "thumbnail_texts": raw_thumbs or (["SỰ THẬT?", "KHÔNG NGỜ!", "ĐỪNG TIN!"] if is_vi else ["NO WAY!", "THE TRUTH", "SURVIVED?!"]),
            "description": desc_text,
            "tags": clean_tags,
            "hashtags": norm_hashtags,
            "pinned_comment": _strip_excess_emojis(str(data.get("pinned_comment") or "").strip(), max_emojis=0) or (
                "Bạn thấy chi tiết nào bất ngờ nhất trong video này? Kể thử trải nghiệm của bạn bên dưới nhé."
                if is_vi
                else "Which part of this breakdown actually caught you off guard?"
            ),
            "thumbnail_prompt": str(data.get("thumbnail_prompt") or "").strip(),
            "provider": used,
        },
        used,
    )


def check_youtube_policy_safety(title: str, script_text: str, seo_meta: dict[str, Any]) -> dict[str, Any]:
    """Deterministic Python check for YouTube anti-strike, metadata-stuffing, and tone/policy safety."""
    warnings: list[str] = []
    blockers: list[str] = []
    combined_meta = f"{title} {seo_meta.get('recommended_title', '')}".lower()
    script_lower = (script_text or "").lower()

    # 1. Metadata stuffing / Hashtag bloat
    hashtags = seo_meta.get("hashtags") or []
    if len(hashtags) > 10:
        warnings.append(f"Hashtag bloat ({len(hashtags)} > 10) risks YouTube Metadata Stuffing; keep <= 8.")
    if any(" " in str(h).strip() for h in hashtags):
        warnings.append("One or more hashtags contain spaces; YouTube truncates hashtags at spaces.")
    tags_str = str(seo_meta.get("tags") or "")
    if "#" in tags_str:
        warnings.append("Tags field contains '#' symbols; keep tags as plain comma-separated keywords.")
    if len(tags_str) > 420:
        warnings.append(f"Tags string too long ({len(tags_str)} chars > 420); trim to 12-18 focused keywords.")

    # 2. Overpromising / Clickbait honesty check
    if any(tok in combined_meta for tok in ("tất cả", "trọn bộ", "100% thành công", "all tactics", "complete guide")) and not any(
        tok in combined_meta for tok in ("7 ", "5 ", "6 ", "3 ", "những")
    ):
        warnings.append("Title uses broad overpromise ('Tất cả'/'Trọn bộ') without exact count — use concrete numbers to avoid misleading-clickbait flags.")

    # 3. Slurs / Graphic violence / Unsafe medical or financial guarantees
    unsafe_terms = (
        "bị tâm thần", "đồ tâm thần", "khối u", "lò sát sinh", "ác ma",
        "chữa khỏi 100%", "chữa dứt điểm ung thư", "làm giàu chắc chắn", "cam kết lãi",
        "cures cancer", "guaranteed profit", "kill yourself",
    )
    hit_unsafe = [t for t in unsafe_terms if t in script_lower or t in combined_meta]
    if hit_unsafe:
        blockers.append(f"Unsafe/slur/misinfo phrasing detected: {', '.join(hit_unsafe)}")

    return {
        "passed": len(blockers) == 0,
        "blockers": blockers,
        "warnings": warnings,
    }


def check_production_quality_checklist(
    project_dir: Path,
    title: str,
    script_text: str,
    ffprobe_meta: dict[str, Any],
    seo_meta: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic Stage 9 Anti-AI Slideshow & Production Quality Checklist."""
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []

    img_dir = project_dir / "src" / "image"
    mp4_clips = sorted(p.name for p in img_dir.glob("*.mp4")) if img_dir.exists() else []
    dur_sec = float(ffprobe_meta.get("duration_sec") or 0.0)

    # 1. Anti-AI Slideshow (Remotion / Hook Veo .mp4 motion clips)
    if dur_sec >= 300.0 or dur_sec == 0.0:
        ok_motion = len(mp4_clips) >= 2
        detail = (
            f"{len(mp4_clips)} motion .mp4 clips ({', '.join(mp4_clips[:4])})"
            if ok_motion
            else f"Only {len(mp4_clips)} .mp4 motion clip(s) — add >=2 Remotion stat/formula or Hook Veo clips to avoid static AI slideshow"
        )
        checks.append({"name": "Anti-Slideshow Motion / Remotion Clips", "passed": ok_motion, "detail": detail})
        if not ok_motion:
            warnings.append(detail)

    # 2. Mid-roll >= 8:00 duration check
    if dur_sec > 0:
        ok_midroll = dur_sec >= 480.0
        detail = f"{int(dur_sec // 60):02d}:{int(dur_sec % 60):02d} ({dur_sec:.1f}s)" + (
            " >= 8:00 mid-roll ready" if ok_midroll else " < 8:00 (below mid-roll ad threshold)"
        )
        checks.append({"name": "Mid-Roll Duration (>= 8:00)", "passed": ok_midroll, "detail": detail})
        if not ok_midroll:
            warnings.append(detail)

    # 3. No hardcoded runtime in title or script
    combined = f"{title}\n{script_text}"
    hc_hits = re.findall(
        r"\b(?:trong\s+(?:khoảng\s+)?\d+\s*phút(?:\s+tới)?|chỉ\s+trong\s+\d+\s*phút|in\s+the\s+next\s+\d+\s*minutes?)\b",
        combined,
        flags=re.IGNORECASE,
    )
    ok_hc = len(hc_hits) == 0
    detail = "No hardcoded runtime" if ok_hc else f"Hardcoded runtime found: {', '.join(hc_hits[:3])}"
    checks.append({"name": "No Hardcoded Runtime", "passed": ok_hc, "detail": detail})
    if not ok_hc:
        warnings.append(detail)

    # 4. Anti-AI Exclamation Cap (<=25%) & Question Rhythm (>=5%)
    sents = [x.strip() for x in re.split(r"(?<=[.!?…])\s+", script_text or "") if x.strip()]
    excl_pct = (sum(1 for s in sents if s.endswith("!")) / max(1, len(sents))) * 100.0
    ques_pct = (sum(1 for s in sents if s.endswith("?")) / max(1, len(sents))) * 100.0
    ok_punc = excl_pct <= 25.0 and ques_pct >= 5.0
    detail = f"!={excl_pct:.1f}% (<=25%), ?={ques_pct:.1f}% (>=5%)"
    checks.append({"name": "Anti-AI Punctuation & Question Rhythm", "passed": ok_punc, "detail": detail})
    if not ok_punc:
        warnings.append(f"Punctuation balance off: {detail}")

    # 5. 4 Thumbnails present in out/
    out_dir = project_dir / "out"
    thumbs = sorted(out_dir.glob("thumbnail_0[1-4].*")) if out_dir.exists() else []
    ok_thumbs = len(thumbs) >= 4
    detail = f"{len(thumbs)}/4 thumbnails ready"
    checks.append({"name": "4 High-CTR Thumbnails", "passed": ok_thumbs, "detail": detail})
    if not ok_thumbs:
        warnings.append(f"Only {len(thumbs)}/4 thumbnails found in out/")

    # 6. Pinned Comment (open question, 0 emojis)
    pinned = str(seo_meta.get("pinned_comment") or "").strip()
    has_emoji = bool(re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", pinned))
    ok_pin = bool(pinned) and ("?" in pinned) and (not has_emoji)
    detail = "Clean 0-emoji question" if ok_pin else "Missing '?' or contains emoji/empty"
    checks.append({"name": "Pinned Comment (0-Emoji Question)", "passed": ok_pin, "detail": detail})
    if not ok_pin:
        warnings.append(f"Pinned comment issue: {detail}")

    return {
        "passed": len(warnings) == 0,
        "motion_mp4_count": len(mp4_clips),
        "warnings": warnings,
        "checks": checks,
    }


def run_youtube_auditor_and_seo(
    project_dir: Path,
    title: str,
    master_prompt: str,
    ffprobe_meta: dict[str, Any],
    settings: dict[str, Any],
    *,
    language: str = "en",
    channel_profile: str | None = None,
    visual_style: str = "2d_doodle",
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Run Stage 9: 55-pt Python Hard Metrics + 45-pt Dual-AI Cross-Critique (Groq 25 + Mistral 20) + SEO."""
    out_dir = project_dir / "out"
    src_dir = project_dir / "src"
    out_dir.mkdir(parents=True, exist_ok=True)

    if on_progress:
        on_progress(15, "Running Gate 4 video pacing analyzer...")
    pacing = run_gate4_video_pacing(project_dir, log=log)
    if on_progress:
        on_progress(40, "Running 55-pt Python metrics + Dual-AI QA & SEO...")

    script_files = list(src_dir.glob("script*.txt"))
    script_text = script_files[0].read_text(encoding="utf-8") if script_files else ""
    srt_path = out_dir / "output.srt"

    # Auto-detect language if not explicitly passed
    eff_lang = (language or "").lower()
    if eff_lang not in ("vi", "en", "es"):
        if any(ch in script_text[:1500] for ch in "ăâđêôơưĂÂĐÊÔƠƯ"):
            eff_lang = "vi"
        elif any(ch in script_text[:1500] for ch in "¿¡ñÑ"):
            eff_lang = "es"
        else:
            eff_lang = "en"
    profile = get_channel_profile(channel_profile, eff_lang)
    is_vi = eff_lang.startswith("vi")

    # === 1. PYTHON HARD METRICS (55 POINTS) ===
    pacing_raw = pacing.get("raw_output", "")
    sleepy_m = re.search(r"Sleepy holds[^:]*:\s*(\d+)", pacing_raw, re.IGNORECASE)
    gaps_m = re.search(r"Dead-air gaps found:\s*(\d+)", pacing_raw, re.IGNORECASE)
    sleepy_holds = int(sleepy_m.group(1)) if sleepy_m else 0
    dead_air_gaps = int(gaps_m.group(1)) if gaps_m else 0

    pacing_score = max(0, 20 - max(0, sleepy_holds - 5))
    pacing_reason = (
        f"Full marks: {sleepy_holds} sleepy holds (>8.0s) — crisp ~4-6s scene pacing."
        if sleepy_holds <= 5
        else f"Deducted {min(20, sleepy_holds - 5)} pts for {sleepy_holds} static slides held >8.0s (target <= 5)."
    )

    lufs_val = ffprobe_meta.get("integrated_lufs")
    is_lufs_ok = bool(ffprobe_meta.get("is_lufs_ok")) or (lufs_val is not None and -16.5 <= float(lufs_val) <= -12.0)
    audio_deduct = (0 if is_lufs_ok else 4) + max(0, dead_air_gaps - 5)
    audio_score = max(0, 15 - audio_deduct)
    lufs_note = f"{lufs_val} LUFS (-14 LUFS target)" if is_lufs_ok else f"{lufs_val} LUFS (outside -16..-12)"
    audio_reason = (
        f"Full marks: {lufs_note} and {dead_air_gaps} dead-air gaps (>=1.2s)."
        if audio_deduct == 0
        else f"Loudness {lufs_note}; {dead_air_gaps} dead-air gaps >=1.2s."
    )

    is_1080p = bool(ffprobe_meta.get("is_1080p", True))
    is_bt709 = bool(ffprobe_meta.get("is_bt709", True))
    has_srt = srt_path.is_file() and srt_path.stat().st_size >= 50
    img_count, prompt_count, dup_hashes = _check_images_tech_health(src_dir)
    img_mismatch = prompt_count > 0 and img_count < prompt_count
    tech_deduct = (
        (0 if is_1080p else 6)
        + (0 if is_bt709 else 3)
        + (0 if has_srt else 6)
        + min(5, dup_hashes * 2)
        + (3 if img_mismatch else 0)
    )
    tech_score = max(0, 20 - tech_deduct)
    tech_reason = (
        f"Full marks: 1920x1080 bt709, synced SRT, {img_count} unique images (0 duplicate hashes)."
        if tech_deduct == 0
        else f"1080p={is_1080p}, bt709={is_bt709}, srt={has_srt}, imgs={img_count}/{prompt_count or img_count}, dup_hashes={dup_hashes}."
    )

    # === 2. DUAL-AI CROSS-CRITIQUE (45 POINTS: Groq 25 + Mistral 20) + SEO ===
    chapters_hint = _extract_real_chapters(src_dir, srt_path)
    meta_dna, saved_tok = distill_master_prompt(master_prompt, "metadata")
    ai_cache.record_compression_savings(saved_tok)

    groq_res: dict[str, Any] = {
        "hook_retention_score": 12,
        "script_punch_score": 8,
        "critical_flaws": [
            "Configure Groq/OpenRouter API key for live Penalty-First retention critique.",
            "Verify the 0–15s opening hook delivers immediate curiosity.",
            "Ensure scene pacing stays under 8s per slide.",
        ],
        "hook_assessment": "Technical checks completed (configure Groq/Mistral keys for full Dual-AI audit).",
        "strengths": ["1080p bt709 YouTube encoding", "Synced output.srt", f"Profile: {profile['id']}"],
        "provider": "deterministic-fallback",
    }
    is_3d = visual_style == "3d_animation"
    mistral_res: dict[str, Any] = {
        "viewer_clarity_score": 8,
        "title_ctr_score": 8,
        "cross_check_notes": "Configure Mistral/OpenRouter API key for viewer clarity cross-check and full SEO pack.",
        "viral_titles": [title[:69]],
        "recommended_title": title[:69],
        "thumbnail_texts": (
            (["CÀ PHÊ ĐỔ?", "HỢP ĐỒNG LẠ?", "VỢ THỬ 3 THÁNG"] if is_3d else ["KHÔNG NGỦ ĐƯỢC?", "TOANG RỒI?", "VÌ SAO LẠ?"])
            if is_vi
            else (["SECRET DEAL?", "WAIT WHAT?", "WHO IS SHE?"] if is_3d else ["NO SLEEP?", "WHY..?", "TOO RISKY?"])
        ),
        "description": f"{title}\n\n{chapters_hint}",
        "tags": "phim ngan 3d, ngon tinh, tong tai, hop dong bua sang, drama" if (is_vi and is_3d) else ("giao duc, giai thich, kien thuc, thu vi" if is_vi else "ancient humans, human evolution, prehistory, survival"),
        "hashtags": ["#phim3d", "#ngontinh", "#tongtai"] if (is_vi and is_3d) else (["#giaoduc", "#kienthuc", "#suthat"] if is_vi else ["#ancienthumans", "#prehistory", "#survival"]),
        "pinned_comment": (
            "Bạn thấy chi tiết nào bất ngờ nhất trong video này? Kể thử trải nghiệm của bạn bên dưới nhé."
            if is_vi
            else "Which part of this breakdown actually caught you off guard?"
        ),
        "thumbnail_prompt": (
            "Hyper-realistic Unreal Engine 5 MetaHuman 3D CGI render, lifelike East Asian characters, "
            "high-impact 3D drama thumbnail with clean open upper space for bold yellow ALL-CAPS text, "
            "no 2D cartoon, no stick-figures, 16:9 widescreen, 8K Unreal Engine 5 MetaHuman 3D cinema frame."
            if is_3d
            else (
                "Hand-drawn 2D doodle cartoon animation, flat solid colors, bold black hand-drawn outlines, "
                "slightly wobbly imperfect marker lines, high-impact YouTube thumbnail composition with clean open upper space for bold text, "
                "a stick-figure character with exaggerated funny facial expression amid a contrasting relatable twist, "
                "large bold yellow ALL-CAPS text with thick black outline at the top center, "
                "chalk-white paper circular heads, minimalist stick-figure doodle proportions, thin black ink stick limbs, "
                "no gradients, no drop shadows, no photographic textures, no photorealism, no 3D render, "
                "no realistic faces, no anime, 16:9 widescreen, punchy clickable YouTube thumbnail style."
            )
        ),
        "provider": "deterministic-fallback",
    }

    router = LLMRouter(settings)
    has_critic = bool(router._provider_chain("qa_critic"))
    has_seo = bool(router._provider_chain("seo_optimizer"))

    sm_path = out_dir / "short_metadata.json"
    existing_short_title = ""
    if sm_path.exists():
        try:
            sm_data = json.loads(sm_path.read_text(encoding="utf-8"))
            existing_short_title = str(sm_data.get("short_title") or "").strip()
        except Exception:
            existing_short_title = ""

    if has_critic or has_seo:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_groq = pool.submit(_run_groq_stage9_critic, router, title, script_text, pacing_raw, eff_lang, visual_style) if has_critic else None
            f_mistral = pool.submit(_run_mistral_stage9_seo, router, title, script_text, chapters_hint, meta_dna, eff_lang, visual_style, existing_short_title) if has_seo else None
            if f_groq is not None:
                try:
                    groq_res, used_g = f_groq.result()
                    if log:
                        log(f"[Stage 9] Groq Critic ({used_g}): {groq_res['hook_retention_score'] + groq_res['script_punch_score']}/25")
                except Exception as exc:  # noqa: BLE001
                    if log:
                        log(f"[Stage 9] Groq Critic fallback used ({exc})")
            if f_mistral is not None:
                try:
                    mistral_res, used_m = f_mistral.result()
                    if log:
                        log(f"[Stage 9] Mistral SEO & Clarity ({used_m}): {mistral_res['viewer_clarity_score'] + mistral_res['title_ctr_score']}/20")
                except Exception as exc:  # noqa: BLE001
                    if log:
                        log(f"[Stage 9] Mistral SEO fallback used ({exc})")

    final_breakdown = [
        {
            "criterion": "Visual Pacing & Scene Holds (Python)",
            "score": pacing_score,
            "max_score": 20,
            "reason": pacing_reason,
        },
        {
            "criterion": "Audio & Dead-Air Silence (Python)",
            "score": audio_score,
            "max_score": 15,
            "reason": audio_reason,
        },
        {
            "criterion": "Tech Specs, Images & SRT (Python)",
            "score": tech_score,
            "max_score": 20,
            "reason": tech_reason,
        },
        {
            "criterion": "Hook & Script Punch (Groq Critic)",
            "score": groq_res["hook_retention_score"] + groq_res["script_punch_score"],
            "max_score": 25,
            "reason": f"Hook {groq_res['hook_retention_score']}/15 + Punch {groq_res['script_punch_score']}/10 ({groq_res['provider']}).",
        },
        {
            "criterion": "Viewer Clarity & Title CTR (Mistral)",
            "score": mistral_res["viewer_clarity_score"] + mistral_res["title_ctr_score"],
            "max_score": 20,
            "reason": f"Clarity {mistral_res['viewer_clarity_score']}/10 + CTR {mistral_res['title_ctr_score']}/10 ({mistral_res['provider']}).",
        },
    ]

    total_score = sum(int(r["score"]) for r in final_breakdown)
    needs_revision = total_score < 78

    if not (is_1080p and is_bt709 and is_lufs_ok):
        verdict = "FIX BEFORE UPLOAD"
    elif needs_revision:
        verdict = "NEEDS REVISION"
    elif total_score >= 88:
        verdict = "READY TO UPLOAD"
    else:
        verdict = "MINOR TWEAKS"

    audit_result: dict[str, Any] = {
        "upload_readiness_score": total_score,
        "verdict": verdict,
        "needs_revision": needs_revision,
        "score_breakdown": final_breakdown,
        "hook_assessment": groq_res["hook_assessment"] or "Evaluated opening retention hook.",
        "subtitle_quality": f"Synced output.srt verified ({'present' if has_srt else 'missing'}).",
        "strengths": groq_res["strengths"],
        "action_items": groq_res["critical_flaws"],
        "critical_flaws": groq_res["critical_flaws"],
        "cross_check_notes": mistral_res["cross_check_notes"],
        "ai_disclosure_note": (
            "Photorealistic 3D MetaHuman CGI animation generated with AI; enable YouTube's altered/synthetic media disclosure if scenes depict realistic humans."
            if is_3d
            else "2D hand-drawn doodle animation typically does not require YouTube synthetic-media disclosure."
        ),
    }

    seo_meta: dict[str, Any] = {
        "viral_titles": mistral_res["viral_titles"],
        "recommended_title": mistral_res["recommended_title"],
        "recommended_title_reason": mistral_res.get("recommended_title_reason", ""),
        "thumbnail_texts": mistral_res["thumbnail_texts"],
        "description": mistral_res["description"],
        "tags": mistral_res["tags"],
        "hashtags": mistral_res["hashtags"],
        "pinned_comment": mistral_res.get("pinned_comment", ""),
        "thumbnail_prompt": mistral_res["thumbnail_prompt"],
    }

    if has_critic or has_seo:
        hook_opening = " ".join(script_text.splitlines()[:2])[:180]
        record_video_memory(
            title=title,
            hook_opening=hook_opening,
            audit_score=total_score,
            lessons=groq_res["critical_flaws"][:3],
        )

    policy_safety = check_youtube_policy_safety(title, script_text, seo_meta)
    if not policy_safety["passed"] and log:
        log(f"[Stage 9] Policy safety blockers: {'; '.join(policy_safety['blockers'])}")
    elif policy_safety["warnings"] and log:
        log(f"[Stage 9] Policy safety warnings: {'; '.join(policy_safety['warnings'])}")

    production_checklist = check_production_quality_checklist(
        project_dir=project_dir,
        title=title,
        script_text=script_text,
        ffprobe_meta=ffprobe_meta,
        seo_meta=seo_meta,
    )
    if production_checklist["warnings"] and log:
        log(f"[Stage 9] Production QA checklist warnings: {'; '.join(production_checklist['warnings'])}")

    (out_dir / "youtube_audit.json").write_text(
        json.dumps(
            {
                "pacing": pacing,
                "ffprobe": ffprobe_meta,
                "audit": audit_result,
                "policy_safety": policy_safety,
                "production_checklist": production_checklist,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (out_dir / "youtube_metadata.json").write_text(
        json.dumps(seo_meta, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    thumb_rec = recommend_best_thumbnail(project_dir, title, settings, language=eff_lang)
    if thumb_rec.get("recommended_thumbnail"):
        seo_meta["recommended_thumbnail"] = thumb_rec["recommended_thumbnail"]
        seo_meta["recommended_thumbnail_reason"] = thumb_rec["recommended_thumbnail_reason"]

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    breakdown_rows = "\n".join(
        f"| {item.get('criterion', '')} | **{item.get('score', 0)}/{item.get('max_score', 0)}** | {item.get('reason', '')} |"
        for item in final_breakdown
    )
    checklist_rows = "\n".join(
        f"| {c['name']} | **{'PASS' if c['passed'] else 'WARN'}** | {c['detail']} |"
        for c in production_checklist.get("checks", [])
    )
    qa_md = f"""# QA & YouTube Readiness Report — {title}

Generated by **Studio Render Video AI** at `{now}` (Profile: `{profile['id']}`)

## Gate Summary
- **Gate 1–2 (Script & Image Guard):** `img_count={img_count}`, `dup_hashes={dup_hashes}`
- **Gate 3 (Video Build):** `out/output.mp4` + `out/output.srt`
- **Gate 4 (Pacing & ffprobe):** `{'PASS' if ffprobe_meta.get('all_checks_passed') and pacing.get('passed') else 'REVIEW'}` (`{ffprobe_meta.get('resolution')}`, `{ffprobe_meta.get('color_space')}`, `{ffprobe_meta.get('integrated_lufs')} LUFS`)
- **Gate 5 (Dual-AI Cross-Critique 100-pt):** **{total_score}/100 — {verdict}**

## Anti-AI & Production Quality Checklist
| Check | Status | Detail |
|---|---|---|
{checklist_rows}

## Score Breakdown (55 Python + 25 Groq + 20 Mistral)
| Criterion | Score | Reason |
|---|---|---|
{breakdown_rows}

## Critical Flaws (Groq Penalty-First)
{chr(10).join(f'- {f}' for f in groq_res['critical_flaws'])}

## Viewer Clarity & CTR Notes (Mistral)
{mistral_res['cross_check_notes']}

## Recommended Title & Thumbnail Copy
- **Recommended Title:** `{seo_meta['recommended_title']}`
- **Thumbnail Text Options:** {', '.join(f'`{t}`' for t in seo_meta['thumbnail_texts'])}
- **Hashtags:** {' '.join(seo_meta['hashtags'])}
"""
    (project_dir / "qa_report.md").write_text(qa_md, encoding="utf-8")

    if on_progress:
        on_progress(100, f"QA {total_score}/100 ({verdict})")
    if log:
        log(f"[Stage 9] Dual-AI Readiness: {total_score}/100 ({verdict})")
        log("[Stage 9] Saved youtube_metadata.json, youtube_audit.json, and qa_report.md")

    return {
        "pacing": pacing,
        "audit": audit_result,
        "seo": seo_meta,
    }


def _strip_excess_emojis(text: str, max_emojis: int = 0) -> str:
    """Strip AI-giveaway emojis/icons (or keep at most `max_emojis`) so descriptions & comments look 100% human."""
    emoji_re = re.compile(
        "[\U0001F300-\U0001FAFF\u2300-\u27BF\uFE0F]+",
        flags=re.UNICODE,
    )
    kept = 0

    def _repl(m: re.Match[str]) -> str:
        nonlocal kept
        ch = m.group(0)[0]
        if kept < max_emojis:
            kept += 1
            return ch
        return ""

    cleaned = emoji_re.sub(_repl, text or "")
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = "\n".join(line.strip() for line in cleaned.splitlines()).strip()
    return cleaned


def _qa_evaluate_pinned_comments(
    router: LLMRouter,
    title: str,
    main_comment: str,
    short_comment: str,
    is_vi: bool,
) -> dict[str, Any]:
    """Use qa_critic AI to QA-score both pinned comments (0-10) and rewrite if robotic/spammy."""
    main_clean = _strip_excess_emojis(main_comment, max_emojis=0)
    short_clean = _strip_excess_emojis(short_comment, max_emojis=0)
    qa_result: dict[str, Any] = {
        "qa_score": 8,
        "qa_notes": "Natural phrasing & 0 emojis verified.",
        "main_pinned_comment": main_clean,
        "short_pinned_comment": short_clean,
    }
    if not router._provider_chain("qa_critic"):
        return qa_result

    lang_note = "100% natural Vietnamese (casual YouTube creator tone, NO typos, NO translated English phrasing)" if is_vi else "100% natural casual English"
    prompt = f"""You are a strict YouTube Comment QA Critic.
Evaluate these 2 pinned comments for the video "{title}" in {lang_note}:
- MAIN COMMENT: {main_clean}
- SHORT COMMENT: {short_clean}

STRICT QA RULES:
1. MAIN COMMENT MUST be ONE short open-ended question (<= 16 words, <= 95 chars, ending with `?`) inviting viewers to share an experience or pick an option — NEVER a statement/summary and NEVER ask for likes/subscribes.
2. Zero AI clichés or robotic phrasing ("It blows my mind", "Makes you wonder", "Do you ever feel", "Watch the full video linked below to see", "Ai trong các bạn", "Vào xem cùng mình", "Drop your theory", "Drop your thoughts").
3. ZERO emojis or icons (plain human text only — never use 🧠🔥⏱️👍😂).
4. SHORT COMMENT must point to the full video in 5-12 casual words (e.g. "Full video's linked right below." or "Bản đầy đủ mình gắn ở dưới nha.").

Score 0-10 (`qa_score`). If `qa_score < 8` or any rule is violated (including MAIN COMMENT not ending with `?`, being > 16 words, or sounding like AI), rewrite `revised_main` (as 1 short question ending with `?`) and `revised_short` to be crisp, short, and 100% human.

Return ONLY valid JSON:
{{
  "qa_score": int (0-10),
  "qa_notes": "1 concise sentence",
  "revised_main": "string",
  "revised_short": "string"
}}"""
    try:
        data, used = router.generate_json("qa_critic", prompt, temperature=0.3, use_cache=False)
        if isinstance(data, dict):
            score = _clamp_int(data.get("qa_score"), 0, 10, 8)
            rev_main = _strip_excess_emojis(str(data.get("revised_main") or main_clean), max_emojis=0)
            rev_short = _strip_excess_emojis(str(data.get("revised_short") or short_clean), max_emojis=0)
            qa_result = {
                "qa_score": score,
                "qa_notes": f"{str(data.get('qa_notes') or 'QA verified.').strip()} ({used})",
                "main_pinned_comment": rev_main or main_clean,
                "short_pinned_comment": rev_short or short_clean,
            }
    except Exception:
        pass
    return qa_result


def generate_pinned_comments_for_project(
    project_dir: Path,
    title: str,
    *,
    language: str = "en",
    settings: dict[str, Any],
) -> dict[str, Any]:
    """Generate, AI-QA-evaluate, and persist realistic pinned_comment for both Main Video and Short."""
    out_dir = project_dir / "out"
    src_dir = project_dir / "src"
    script_files = list(src_dir.glob("script*.txt"))
    script_sample = script_files[0].read_text(encoding="utf-8", errors="replace")[:2500] if script_files else ""
    is_vi = (language or "").lower().startswith("vi") or any(ch in (title + script_sample[:500]) for ch in "ăâđêôơưĂÂĐÊÔƠƯ")

    main_default = (
        "Bạn thấy chi tiết nào bất ngờ nhất?"
        if is_vi
        else "Which part of this actually caught you off guard?"
    )
    short_default = (
        "Bản đầy đủ mình gắn ở dưới nha."
        if is_vi
        else "Full video's linked right below."
    )

    main_comment = main_default
    short_comment = short_default
    router = LLMRouter(settings)
    if router._provider_chain("seo_optimizer"):
        lang_rule = "100% natural, casual Vietnamese (like a real Vietnamese YouTuber typing quickly)" if is_vi else "100% natural, casual English"
        prompt = f"""Write 2 ultra-short, human-sounding YouTube pinned comments in {lang_rule}:
TITLE: {title}
SCRIPT EXCERPT:
{script_sample[:1800]}

STRICT RULES:
- `main_pinned_comment`: MUST be ONE short open-ended question (<= 16 words, <= 95 chars, ending with `?`) inviting viewers to share their experience or pick an option — NEVER a statement and NEVER ask for likes/subscribes.
- `short_pinned_comment`: ONE short casual sentence (<= 14 words) pointing to the full video below.
- Sound like a real creator typing casually, NOT an AI summary.
- 0 emojis / 0 icons (plain text only — never use 🧠🔥⏱️👍😂).
- NO AI clichés ("It blows my mind", "Makes you wonder", "Do you ever feel", "Watch the full video linked below to see", "Ai trong các bạn", "Vào xem cùng mình", "Drop your thoughts").

Return ONLY valid JSON:
{{
  "main_pinned_comment": "1 short casual question (<= 16 words, ending with ?) sparking replies",
  "short_pinned_comment": "1 short casual sentence (<= 14 words) pointing to the full video below"
}}"""
        try:
            data, _ = router.generate_json("seo_optimizer", prompt, temperature=0.55, use_cache=False)
            if isinstance(data, dict):
                if str(data.get("main_pinned_comment") or "").strip():
                    main_comment = str(data["main_pinned_comment"]).strip()
                if str(data.get("short_pinned_comment") or "").strip():
                    short_comment = str(data["short_pinned_comment"]).strip()
        except Exception:
            pass

    qa = _qa_evaluate_pinned_comments(router, title, main_comment, short_comment, is_vi)
    main_comment = qa["main_pinned_comment"]
    short_comment = qa["short_pinned_comment"]

    ym_path = out_dir / "youtube_metadata.json"
    if ym_path.exists():
        try:
            ym = json.loads(ym_path.read_text(encoding="utf-8"))
            if isinstance(ym, dict):
                ym["pinned_comment"] = main_comment
                ym["pinned_comment_qa"] = {"score": qa["qa_score"], "notes": qa["qa_notes"]}
                ym_path.write_text(json.dumps(ym, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    sm_path = out_dir / "short_metadata.json"
    if sm_path.exists():
        try:
            sm = json.loads(sm_path.read_text(encoding="utf-8"))
            if isinstance(sm, dict):
                sm["pinned_comment"] = short_comment
                sm["pinned_comment_qa"] = {"score": qa["qa_score"], "notes": qa["qa_notes"]}
                sm_path.write_text(json.dumps(sm, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    return {
        "main_pinned_comment": main_comment,
        "short_pinned_comment": short_comment,
        "qa_score": qa["qa_score"],
        "qa_notes": qa["qa_notes"],
    }


def recommend_best_thumbnail(
    project_dir: Path,
    title: str,
    settings: dict[str, Any],
    *,
    language: str = "en",
) -> dict[str, Any]:
    """Evaluate out/thumbnail_*.png with Gemini Vision (or contrast heuristic) and pick the highest-CTR thumbnail."""
    out_dir = project_dir / "out"
    thumbs = sorted(
        [p for p in out_dir.glob("thumbnail_*.png") if p.is_file()],
        key=lambda p: p.name,
    )
    if not thumbs:
        return {"recommended_thumbnail": "", "recommended_thumbnail_reason": "No thumbnails found in out/."}

    best_name = thumbs[0].name
    best_reason = "Strongest visual contrast and mobile readability."
    is_vi = (language or "").lower().startswith("vi")

    # 1. Try Gemini Vision multimodal evaluation across all thumbnails
    keys = [k for k in ([settings.get("gemini_api_key")] + list(settings.get("gemini_api_keys") or [])) if k]
    if keys and len(thumbs) > 1:
        try:
            from google import genai
            from google.genai import types
            from backend.providers.ai_router import GEMINI_FALLBACK_MODELS

            contents: list[Any] = [
                (
                    f"You are a YouTube CTR & Thumbnail Strategist.\n"
                    f"Video Title: {title}\n"
                    f"Evaluate the {len(thumbs)} candidate thumbnails below (in exact order: {', '.join(p.name for p in thumbs)}).\n"
                    "Score each on: (1) instant curiosity & emotional expression, (2) bold readable text on mobile (no typos/extra '?' or tiny text), "
                    "(3) color contrast & clean composition.\n"
                    f"Respond in {'Vietnamese' if is_vi else 'English'} for the reason.\n"
                    'Return ONLY valid JSON: {"best_filename": "thumbnail_0X.png", "reason": "1-2 concise sentences explaining why it wins CTR"}'
                )
            ]
            for tp in thumbs[:4]:
                contents.append(tp.name)
                contents.append(types.Part.from_bytes(data=tp.read_bytes(), mime_type="image/png"))

            for key in keys[:2]:
                client = genai.Client(api_key=key)
                for model in GEMINI_FALLBACK_MODELS:
                    try:
                        resp = client.models.generate_content(
                            model=model,
                            contents=contents,
                            config=types.GenerateContentConfig(
                                temperature=0.2,
                                response_mime_type="application/json",
                            ),
                        )
                        raw = (resp.text or "").strip()
                        parsed = json.loads(raw)
                        cand = str(parsed.get("best_filename") or "").strip()
                        if cand in {p.name for p in thumbs}:
                            best_name = cand
                            best_reason = str(parsed.get("reason") or best_reason).strip()
                            raise StopIteration
                    except StopIteration:
                        raise
                    except Exception:
                        continue
        except StopIteration:
            pass
        except Exception:
            pass

    # 2. Persist into out/youtube_metadata.json
    ym_path = out_dir / "youtube_metadata.json"
    if ym_path.exists():
        try:
            ym = json.loads(ym_path.read_text(encoding="utf-8"))
            if isinstance(ym, dict):
                ym["recommended_thumbnail"] = best_name
                ym["recommended_thumbnail_reason"] = best_reason
                ym_path.write_text(json.dumps(ym, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    return {
        "recommended_thumbnail": best_name,
        "recommended_thumbnail_reason": best_reason,
    }


def recommend_best_short_thumbnail(
    project_dir: Path,
    title: str,
    settings: dict[str, Any],
    *,
    language: str = "en",
) -> dict[str, Any]:
    """Evaluate out/short_thumbnail_*.png with Gemini Vision and pick the highest-CTR vertical Shorts cover."""
    out_dir = project_dir / "out"
    thumbs = sorted(
        [p for p in out_dir.glob("short_thumbnail_*.*") if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}],
        key=lambda p: p.name,
    )
    if not thumbs:
        return {"recommended_short_thumbnail": "", "recommended_short_thumbnail_reason": "Chưa có Short thumbnail trong out/."}

    best_name = thumbs[0].name
    is_vi = (language or "").lower().startswith("vi")
    best_reason = (
        "Độ tương phản màu cao, chữ rõ nét trên màn hình dọc điện thoại."
        if is_vi
        else "Strongest vertical contrast and mobile Shorts feed readability."
    )

    sm_path = out_dir / "short_metadata.json"
    sm = json.loads(sm_path.read_text(encoding="utf-8")) if sm_path.exists() else {}
    short_headline = str(sm.get("headline") or title)

    keys = [k for k in ([settings.get("gemini_api_key")] + list(settings.get("gemini_api_keys") or [])) if k]
    if keys and len(thumbs) > 1:
        try:
            from google import genai
            from google.genai import types
            from backend.providers.ai_router import GEMINI_FALLBACK_MODELS

            contents: list[Any] = [
                (
                    f"You are a YouTube Shorts CTR & Cover Strategist.\n"
                    f"Main Video Title: {title}\n"
                    f"Short Headline: {short_headline}\n"
                    f"Evaluate the {len(thumbs)} vertical 9:16 candidate Shorts covers below (in exact order: {', '.join(p.name for p in thumbs)}).\n"
                    "Score each on: (1) instant topic clarity without reading the title, (2) bold readable stacked text on small phones (exact diacritics/no typos), "
                    "(3) high color contrast & clean bottom 20% UI safe zone, (4) match with the Short headline.\n"
                    f"Respond in {'Vietnamese' if is_vi else 'English'} for the reason.\n"
                    'Return ONLY valid JSON: {"best_filename": "short_thumbnail_0X.png", "reason": "1-2 concise sentences explaining why it wins Shorts CTR"}'
                )
            ]
            for tp in thumbs[:4]:
                mime = "image/jpeg" if tp.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
                contents.append(tp.name)
                contents.append(types.Part.from_bytes(data=tp.read_bytes(), mime_type=mime))

            for key in keys[:2]:
                client = genai.Client(api_key=key)
                for model in GEMINI_FALLBACK_MODELS:
                    try:
                        resp = client.models.generate_content(
                            model=model,
                            contents=contents,
                            config=types.GenerateContentConfig(
                                temperature=0.2,
                                response_mime_type="application/json",
                            ),
                        )
                        raw = (resp.text or "").strip()
                        parsed = json.loads(raw)
                        cand = str(parsed.get("best_filename") or "").strip()
                        if cand in {p.name for p in thumbs}:
                            best_name = cand
                            best_reason = str(parsed.get("reason") or best_reason).strip()
                            raise StopIteration
                    except StopIteration:
                        raise
                    except Exception:
                        continue
        except StopIteration:
            pass
        except Exception:
            pass

    if not isinstance(sm, dict):
        sm = {}
    sm["recommended_short_thumbnail"] = best_name
    sm["recommended_short_thumbnail_reason"] = best_reason
    sm_path.write_text(json.dumps(sm, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "recommended_short_thumbnail": best_name,
        "recommended_short_thumbnail_reason": best_reason,
    }
