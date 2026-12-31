"""200-Viewer YouTube Audience Focus Group Simulator (Age 10-30) + Deterministic Anti-AI Telemetry."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from backend.services.llm_router import LLMRouter

AGE_COHORTS: list[dict[str, Any]] = [
    {
        "age_group": "10-14",
        "label_vi": "Học sinh Tiểu học / THCS (10–14 tuổi)",
        "label_en": "Kids & Tweens (10–14)",
        "sample_size": 50,
    },
    {
        "age_group": "15-18",
        "label_vi": "Học sinh THPT (15–18 tuổi)",
        "label_en": "High School Teens (15–18)",
        "sample_size": 50,
    },
    {
        "age_group": "19-24",
        "label_vi": "Sinh viên / Gen Z (19–24 tuổi)",
        "label_en": "College / Gen Z (19–24)",
        "sample_size": 50,
    },
    {
        "age_group": "25-30",
        "label_vi": "Người đi làm trẻ (25–30 tuổi)",
        "label_en": "Young Professionals (25–30)",
        "sample_size": 50,
    },
]

ADULT_FINANCE_COHORTS: list[dict[str, Any]] = [
    {
        "age_group": "18-24",
        "label_vi": "Gen Z yêu thích Kinh doanh / Tech (18–24)",
        "label_en": "Gen Z Business & Tech Viewers (18–24)",
        "sample_size": 50,
    },
    {
        "age_group": "25-34",
        "label_vi": "Chuyên viên & Analyst (25–34)",
        "label_en": "Young Professionals & Analysts (25–34)",
        "sample_size": 50,
    },
    {
        "age_group": "35-44",
        "label_vi": "Nhà đầu tư & Founders (35–44)",
        "label_en": "Investors & Founders (35–44)",
        "sample_size": 50,
    },
    {
        "age_group": "45-54",
        "label_vi": "Quản lý cấp cao High-RPM (45–54)",
        "label_en": "Senior High-RPM Executives (45–54)",
        "sample_size": 50,
    },
]

_ADULT_FINANCE_PROFILES = {"capital_chronicles", "en_capital_chronicles", "de_chroniken"}


def compute_deterministic_audience_signals(
    title: str,
    script_text: str,
    *,
    language: str = "vi",
    thumbnail_summary: str = "",
    duration_sec: float | None = None,
    has_motion_clips: bool = False,
) -> dict[str, Any]:
    """Compute objective anti-AI, readability, and packaging signals directly in Python."""
    text = (script_text or "").strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", text) if len(s.strip()) >= 4]
    total_sents = max(len(sentences), 1)
    excl_sents = sum(1 for s in sentences if s.endswith("!"))
    quest_sents = sum(1 for s in sentences if s.endswith("?"))
    ellipsis_sents = sum(1 for s in sentences if "..." in s or "…" in s)
    excl_ratio = round(excl_sents / total_sents, 3)

    words = text.split()
    avg_words_per_sent = round(len(words) / total_sents, 1)
    opening_words = " ".join(words[:75])
    opening_lower = opening_words.lower()
    has_greeting_cliche = any(
        g in opening_lower
        for g in ("xin chào", "chào mừng các bạn", "hôm nay chúng ta", "hey guys", "welcome back", "in this video")
    )
    has_opening_hook_cue = ("?" in opening_words) or bool(re.search(r"\d", opening_words))

    flags: list[str] = []
    anti_ai_penalty = 0
    if excl_ratio > 0.32:
        anti_ai_penalty += 7 if excl_ratio > 0.45 else 4
        flags.append(
            f"Mật độ dấu '!' quá cao ({excl_ratio*100:.0f}% số câu) -> TTS dễ lên giọng đều đều kiểu AI (nên giữ <= 25-30%)."
            if language.startswith("vi")
            else f"Exclamation density too high ({excl_ratio*100:.0f}%) -> causes robotic TTS cadence (keep <= 25-30%)."
        )
    if avg_words_per_sent > 22.0:
        anti_ai_penalty += 3
        flags.append(f"Câu trung bình hơi dài ({avg_words_per_sent} từ/câu) -> giảm nhịp nói tự nhiên.")
    if has_greeting_cliche:
        anti_ai_penalty += 4
        flags.append("30 giây đầu chứa câu chào sáo rỗng -> nguy cơ tụt retention sớm.")
    if not has_opening_hook_cue:
        anti_ai_penalty += 3
        flags.append("30 giây đầu thiếu con số cụ thể hoặc câu hỏi gợi tò mò.")

    # Duration honesty check vs title/thumbnail
    if duration_sec and duration_sec > 60:
        actual_min = round(duration_sec / 60.0)
        for m in re.finditer(r"(\d+)\s*(?:phút|min|minute)", f"{title} {thumbnail_summary}".lower()):
            claimed = int(m.group(1))
            if abs(claimed - actual_min) >= 1 and claimed > actual_min:
                flags.append(
                    f"Lệch thời lượng: tiêu đề/thumbnail ghi '{claimed} phút' nhưng video thật dài ~{actual_min} phút ({int(duration_sec//60)}:{int(duration_sec%60):02d})."
                )
                anti_ai_penalty += 2
                break

    # Hands-on 3D manipulation topic vs static slides check
    topic_lower = f"{title} {text[:600]}".lower()
    is_hands_on_3d = any(k in topic_lower for k in ("rubik", "origami", "gấp giấy", "thắt nút", "xoay mặt"))
    if is_hands_on_3d and not has_motion_clips:
        anti_ai_penalty += 6
        flags.append(
            "Chủ đề hướng dẫn thao tác 3D (Rubik/xoay tay) nhưng dùng 100% ảnh tĩnh AI -> người xem dễ thấy mùi AI slideshow; cần chèn clip Remotion mô phỏng mũi tên/bước xoay."
        )

    base_anti_ai = max(8, min(25, 24 - anti_ai_penalty))
    return {
        "total_sentences": total_sents,
        "exclamation_sentences": excl_sents,
        "exclamation_ratio": excl_ratio,
        "question_sentences": quest_sents,
        "ellipsis_sentences": ellipsis_sents,
        "avg_words_per_sentence": avg_words_per_sent,
        "has_greeting_cliche": has_greeting_cliche,
        "has_opening_hook_cue": has_opening_hook_cue,
        "is_hands_on_3d_static": bool(is_hands_on_3d and not has_motion_clips),
        "deterministic_anti_ai_score": base_anti_ai,
        "flags": flags,
    }


def _build_deterministic_fallback(
    title: str,
    signals: dict[str, Any],
    language: str,
    age_range: str = "10-30",
) -> dict[str, Any]:
    anti_ai = int(signals["deterministic_anti_ai_score"])
    has_num_or_q = bool(signals["has_opening_hook_cue"]) or bool(re.search(r"\d|\?", title))
    ctr_score = 20 if has_num_or_q else 16
    if len(title) > 68:
        ctr_score -= 2
    clarity_score = 21 if signals["avg_words_per_sentence"] <= 20 else 17
    share_score = 19 if not signals["is_hands_on_3d_static"] else 15
    overall = max(40, min(100, anti_ai + ctr_score + clarity_score + share_score))
    click_pct = max(45, min(92, int(round(ctr_score * 3.8))))
    ret30_pct = max(45, min(90, int(round((anti_ai + clarity_score) * 1.7))))

    cohorts = []
    offsets = [(+4, +2), (+2, -2), (-4, -5), (-2, -1)]
    for c, (c_off, r_off) in zip(AGE_COHORTS, offsets):
        clicks = max(15, min(48, int(round(50 * (click_pct + c_off) / 100.0))))
        watch = max(12, min(clicks, int(round(clicks * (ret30_pct + r_off) / 100.0))))
        cohorts.append(
            {
                "age_group": c["age_group"],
                "label": c["label_vi"] if language.startswith("vi") else c["label_en"],
                "sample_size": 50,
                "would_click_count": clicks,
                "would_watch_full_count": watch,
                "top_praise": "Tiêu đề rõ lợi ích và dễ hiểu ngay." if language.startswith("vi") else "Clear value proposition and hook.",
                "top_critique": (signals["flags"][0] if signals["flags"] else "Cần thêm 1-2 điểm nhấn thị giác chuyển động."),
            }
        )

    return {
        "total_viewers": 200,
        "age_range": age_range,
        "overall_score": overall,
        "click_intent_pct": click_pct,
        "retention_30s_pct": ret30_pct,
        "packaging_ctr_score": ctr_score,
        "anti_ai_score": anti_ai,
        "clarity_score": clarity_score,
        "share_trigger_score": share_score,
        "passed": overall >= 82 and click_pct >= 68,
        "cohorts": cohorts,
        "recommended_thumbnail_winner": "",
        "top_improvements": signals["flags"][:5] or ["Giữ nhịp hình chuyển động và tiết chế dấu cảm thán."],
        "deterministic_signals": signals,
        "provider": "deterministic_fallback",
    }


def simulate_200_viewers(
    title: str,
    script_text: str,
    *,
    settings: dict[str, Any] | None = None,
    language: str = "vi",
    channel_profile: str | None = None,
    thumbnail_candidates: list[dict[str, str]] | None = None,
    duration_sec: float | None = None,
    has_motion_clips: bool = False,
    router: LLMRouter | None = None,
) -> dict[str, Any]:
    """Simulate a 200-viewer YouTube focus group matching channel demographics (18-54 for business/finance, 10-30 for general edutainment)."""
    is_adult_finance = (channel_profile or "").strip().lower() in _ADULT_FINANCE_PROFILES
    active_cohorts = ADULT_FINANCE_COHORTS if is_adult_finance else AGE_COHORTS
    age_range_str = "18-54" if is_adult_finance else "10-30"
    cohort_desc = (
        "200 real adult business & finance documentary viewers aged 18-54 (50 viewers per cohort: 18-24, 25-34, 35-44, 45-54)"
        if is_adult_finance
        else "200 real YouTube viewers aged 10-30 (50 viewers per cohort: 10-14, 15-18, 19-24, 25-30)"
    )
    thumb_summary = " | ".join(
        f"{t.get('filename','')}: {t.get('text','')} ({t.get('visual','')})"
        for t in (thumbnail_candidates or [])
    )
    signals = compute_deterministic_audience_signals(
        title,
        script_text,
        language=language,
        thumbnail_summary=thumb_summary,
        duration_sec=duration_sec,
        has_motion_clips=has_motion_clips,
    )

    if router is None and settings is not None:
        try:
            router = LLMRouter(settings)
        except Exception:
            router = None

    if router is None:
        return _build_deterministic_fallback(title, signals, language, age_range_str)

    is_vi = (language or "vi").lower().startswith("vi")
    lang_note = "Respond in natural Vietnamese." if is_vi else "Respond in concise English."
    opening = "\n".join(script_text.splitlines()[:14])[:1200]
    body_mid = script_text[1200:3600]
    thumbs_block = (
        "\n".join(
            f"- {t.get('filename')}: text=\"{t.get('text')}\" | visual={t.get('visual')}"
            for t in (thumbnail_candidates or [])
        )
        or "(No thumbnail image candidates provided — evaluate title packaging only)"
    )

    prompt = f"""You are a realistic YouTube Audience Research Panel simulating {cohort_desc} scrolling their YouTube Home feed.
{lang_note}

VIDEO PACKAGING & TELEMETRY:
- Title: "{title}"
- Duration: {f"{int(duration_sec//60)}:{int(duration_sec%60):02d}" if duration_sec else "Unknown"}
- Has Remotion/animated motion clips: {has_motion_clips}
- Deterministic telemetry (DO NOT IGNORE):
  * Exclamation mark density: {signals['exclamation_ratio']*100:.1f}% of sentences ({signals['exclamation_sentences']}/{signals['total_sentences']})
  * Avg words/sentence: {signals['avg_words_per_sentence']}
  * Deterministic Anti-AI ceiling: {signals['deterministic_anti_ai_score']}/25
  * Detected objective flags: {json.dumps(signals['flags'], ensure_ascii=False)}

THUMBNAIL CANDIDATES:
{thumbs_block}

OPENING 30s SCRIPT:
{opening}

MID-BODY SAMPLE:
{body_mid}

TASK:
Be brutally honest like real YouTube viewers (especially Gen Z 15-24 who immediately spot "AI slop").
Score strictly (anti_ai_score MUST NOT exceed deterministic ceiling + 1):
1. `packaging_ctr_score` (0-25): Title + best thumbnail click appeal.
2. `anti_ai_score` (0-25): Does it feel human-crafted or AI-generated slideshow/TTS?
3. `clarity_score` (0-25): How easy to follow & genuinely useful?
4. `share_trigger_score` (0-25): Would viewers comment or share with a friend?
5. Break down the 200 viewers into the 4 exact cohorts (`10-14`, `15-18`, `19-24`, `25-30`, 50 viewers each) with `would_click_count` (0-50), `would_watch_full_count` (0-would_click_count), `top_praise`, and `top_critique`.
6. Pick `recommended_thumbnail_winner` (exact filename from THUMBNAIL CANDIDATES, or "") and explain why.
7. Give 3-5 concrete, immediately actionable `top_improvements`.

Return ONLY valid JSON:
{{
  "packaging_ctr_score": int,
  "anti_ai_score": int,
  "clarity_score": int,
  "share_trigger_score": int,
  "click_intent_pct": int,
  "retention_30s_pct": int,
  "recommended_thumbnail_winner": string,
  "recommended_thumbnail_reason": string,
  "cohorts": [
    {{
      "age_group": "10-14",
      "sample_size": 50,
      "would_click_count": int,
      "would_watch_full_count": int,
      "top_praise": string,
      "top_critique": string
    }}
  ],
  "top_improvements": [string]
}}"""

    try:
        data, used = router.generate_json("qa_critic", prompt, temperature=0.35, use_cache=False)
        if not isinstance(data, dict) or not isinstance(data.get("cohorts"), list) or len(data["cohorts"]) < 4:
            return _build_deterministic_fallback(title, signals, language, age_range_str)
    except Exception:
        return _build_deterministic_fallback(title, signals, language, age_range_str)

    def _c(v: Any, lo: int, hi: int, d: int) -> int:
        try:
            return max(lo, min(hi, int(round(float(v)))))
        except Exception:
            return d

    anti_ai_cap = min(25, int(signals["deterministic_anti_ai_score"]) + 1)
    pkg = _c(data.get("packaging_ctr_score"), 0, 25, 18)
    anti_ai = _c(data.get("anti_ai_score"), 0, anti_ai_cap, min(18, anti_ai_cap))
    clarity = _c(data.get("clarity_score"), 0, 25, 19)
    share = _c(data.get("share_trigger_score"), 0, 25, 17)
    overall = pkg + anti_ai + clarity + share

    cohorts_out: list[dict[str, Any]] = []
    total_clicks = 0
    for idx, meta in enumerate(active_cohorts):
        raw_c = data["cohorts"][idx] if idx < len(data["cohorts"]) and isinstance(data["cohorts"][idx], dict) else {}
        clicks = _c(raw_c.get("would_click_count"), 0, 50, 32)
        watch = _c(raw_c.get("would_watch_full_count"), 0, clicks, max(10, int(clicks * 0.65)))
        total_clicks += clicks
        cohorts_out.append(
            {
                "age_group": meta["age_group"],
                "label": meta["label_vi"] if is_vi else meta["label_en"],
                "sample_size": 50,
                "would_click_count": clicks,
                "would_watch_full_count": watch,
                "top_praise": str(raw_c.get("top_praise") or "").strip(),
                "top_critique": str(raw_c.get("top_critique") or "").strip(),
            }
        )

    click_pct = int(round(total_clicks * 100 / 200.0))
    ret30_pct = _c(data.get("retention_30s_pct"), 20, 95, max(45, min(88, overall - 4)))
    improvements = [str(x).strip() for x in (data.get("top_improvements") or []) if str(x).strip()][:5]

    return {
        "total_viewers": 200,
        "age_range": age_range,
        "overall_score": overall,
        "click_intent_pct": click_pct,
        "retention_30s_pct": ret30_pct,
        "packaging_ctr_score": pkg,
        "anti_ai_score": anti_ai,
        "clarity_score": clarity,
        "share_trigger_score": share,
        "passed": overall >= 82 and click_pct >= 68,
        "cohorts": cohorts_out,
        "recommended_thumbnail_winner": str(data.get("recommended_thumbnail_winner") or "").strip(),
        "recommended_thumbnail_reason": str(data.get("recommended_thumbnail_reason") or "").strip(),
        "top_improvements": improvements,
        "deterministic_signals": signals,
        "provider": used,
    }


def save_audience_report(out_dir: Path, report: dict[str, Any]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "audience_200_report.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


COHORTS_1000: list[dict[str, Any]] = [
    {"age_group": "14-18", "label": "Estudiantes / Curiosos Tech (14-18)", "sample_size": 150},
    {"age_group": "19-24", "label": "Universitarios / Ingeniería & Ciencia (19-24)", "sample_size": 250},
    {"age_group": "25-34", "label": "Jóvenes Profesionales / Curiosidad Documental (25-34)", "sample_size": 250},
    {"age_group": "35-44", "label": "Adultos / Historia & Tecnología (35-44)", "sample_size": 200},
    {"age_group": "45-54", "label": "Público Maduro / Documentales Científicos (45-54)", "sample_size": 150},
]


def simulate_1000_viewers(
    title: str,
    script_text: str,
    *,
    settings: dict[str, Any] | None = None,
    language: str = "es",
    thumbnail_candidates: list[dict[str, str]] | None = None,
    duration_sec: float | None = None,
    router: LLMRouter | None = None,
) -> dict[str, Any]:
    """Simulate a 1,000-viewer YouTube launch focus group (ages 14-54) to predict public CTR & retention."""
    thumb_summary = " | ".join(
        f"{t.get('filename', '')}: {t.get('text', '')} ({t.get('visual', '')})"
        for t in (thumbnail_candidates or [])
    )
    signals = compute_deterministic_audience_signals(
        title,
        script_text,
        language=language,
        thumbnail_summary=thumb_summary,
        duration_sec=duration_sec,
        has_motion_clips=False,
    )
    if router is None and settings is not None:
        try:
            router = LLMRouter(settings)
        except Exception:
            router = None

    def _fallback_1000() -> dict[str, Any]:
        anti_ai = int(signals["deterministic_anti_ai_score"])
        has_num_or_q = bool(signals["has_opening_hook_cue"]) or bool(re.search(r"\d|\?", title))
        ctr = 21 if has_num_or_q and len(title) <= 65 else 17
        clarity = 21 if signals["avg_words_per_sentence"] <= 20 else 17
        share = 20
        overall = max(40, min(100, anti_ai + ctr + clarity + share))
        click_pct = max(48, min(90, int(round(ctr * 3.6))))
        ret30 = max(50, min(90, int(round((anti_ai + clarity) * 1.75))))
        cohorts = []
        total_clicks = 0
        total_watch = 0
        for c in COHORTS_1000:
            sz = c["sample_size"]
            clicks = max(int(sz * 0.4), min(int(sz * 0.92), int(round(sz * click_pct / 100.0))))
            watch = max(int(clicks * 0.5), min(clicks, int(round(clicks * ret30 / 100.0))))
            total_clicks += clicks
            total_watch += watch
            cohorts.append(
                {
                    "age_group": c["age_group"],
                    "label": c["label"],
                    "sample_size": sz,
                    "would_click_count": clicks,
                    "would_watch_full_count": watch,
                    "top_praise": "Gancho técnico claro con misterio verificable.",
                    "top_critique": signals["flags"][0] if signals["flags"] else "Mantener ritmo visual cada 5-6s.",
                }
            )
        return {
            "total_viewers": 1000,
            "age_range": "14-54",
            "overall_score": overall,
            "click_intent_pct": round(total_clicks / 10.0, 1),
            "retention_30s_pct": ret30,
            "watch_full_pct": round(total_watch * 100.0 / max(total_clicks, 1), 1),
            "would_click_total": total_clicks,
            "would_watch_full_total": total_watch,
            "packaging_ctr_score": ctr,
            "anti_ai_score": anti_ai,
            "clarity_score": clarity,
            "share_trigger_score": share,
            "public_verdict": "PUBLISH_READY" if (overall >= 82 and total_clicks >= 680) else "NEEDS_POLISH",
            "passed": overall >= 82 and total_clicks >= 680,
            "cohorts": cohorts,
            "top_improvements": signals["flags"][:5] or ["Reforzar contraste visual en los primeros 15 segundos."],
            "deterministic_signals": signals,
            "provider": "deterministic_fallback",
        }

    if router is None:
        return _fallback_1000()

    opening = "\n".join(script_text.splitlines()[:14])[:1400]
    body_mid = script_text[1400:4000]
    ending = script_text[-900:]
    thumbs_block = (
        "\n".join(
            f"- {t.get('filename')}: text=\"{t.get('text')}\" | visual={t.get('visual')}"
            for t in (thumbnail_candidates or [])
        )
        or "(Evaluate title + thumbnail concept)"
    )

    prompt = f"""You are a realistic Spanish-speaking YouTube Audience Research Panel simulating 1,000 real viewers aged 14-54 across Spain, Mexico, Colombia, Argentina, and US Hispanic (5 cohorts: 14-18 [150], 19-24 [250], 25-34 [250], 35-44 [200], 45-54 [150]) deciding whether to CLICK and WATCH this Engineering/Mechanics/History video on their public YouTube Home feed.

VIDEO PACKAGING & TELEMETRY:
- Title: "{title}"
- Word count: {len(script_text.split())} words
- Deterministic telemetry:
  * Exclamation density: {signals['exclamation_ratio']*100:.1f}% (target <= 25%)
  * Avg words/sentence: {signals['avg_words_per_sentence']}
  * Deterministic Anti-AI ceiling: {signals['deterministic_anti_ai_score']}/25
  * Flags: {json.dumps(signals['flags'], ensure_ascii=False)}

THUMBNAIL CONCEPTS:
{thumbs_block}

OPENING 30s SCRIPT:
{opening}

MID-BODY SAMPLE:
{body_mid}

ENDING SAMPLE:
{ending}

TASK:
Be brutally honest: if this video goes PUBLIC on YouTube today, how many of the 1,000 viewers would actually CLICK and WATCH?
Score strictly (anti_ai_score <= {min(25, int(signals['deterministic_anti_ai_score']) + 1)}):
- packaging_ctr_score (0-25)
- anti_ai_score (0-25)
- clarity_score (0-25)
- share_trigger_score (0-25)
- retention_30s_pct (25-95)
- Return 5 cohorts matching exact sample_size [150, 250, 250, 200, 150] with would_click_count, would_watch_full_count, top_praise, top_critique.
- Give 3-5 concrete top_improvements.

Return ONLY valid JSON:
{{
  "packaging_ctr_score": int,
  "anti_ai_score": int,
  "clarity_score": int,
  "share_trigger_score": int,
  "retention_30s_pct": int,
  "recommended_thumbnail_winner": string,
  "cohorts": [
    {{"age_group": "14-18", "sample_size": 150, "would_click_count": int, "would_watch_full_count": int, "top_praise": string, "top_critique": string}}
  ],
  "top_improvements": [string]
}}"""

    try:
        data, used = router.generate_json("qa_critic", prompt, temperature=0.3, use_cache=False)
        if not isinstance(data, dict) or not isinstance(data.get("cohorts"), list) or len(data["cohorts"]) < 5:
            return _fallback_1000()
    except Exception:
        return _fallback_1000()

    def _c(v: Any, lo: int, hi: int, d: int) -> int:
        try:
            return max(lo, min(hi, int(round(float(v)))))
        except Exception:
            return d

    anti_ai_cap = min(25, int(signals["deterministic_anti_ai_score"]) + 1)
    pkg = _c(data.get("packaging_ctr_score"), 0, 25, 19)
    anti_ai = _c(data.get("anti_ai_score"), 0, anti_ai_cap, min(19, anti_ai_cap))
    clarity = _c(data.get("clarity_score"), 0, 25, 20)
    share = _c(data.get("share_trigger_score"), 0, 25, 19)
    overall = pkg + anti_ai + clarity + share

    cohorts_out = []
    total_clicks = 0
    total_watch = 0
    for idx, meta in enumerate(COHORTS_1000):
        sz = meta["sample_size"]
        raw_c = data["cohorts"][idx] if idx < len(data["cohorts"]) and isinstance(data["cohorts"][idx], dict) else {}
        clicks = _c(raw_c.get("would_click_count"), 0, sz, int(sz * 0.72))
        watch = _c(raw_c.get("would_watch_full_count"), 0, clicks, int(clicks * 0.68))
        total_clicks += clicks
        total_watch += watch
        cohorts_out.append(
            {
                "age_group": meta["age_group"],
                "label": meta["label"],
                "sample_size": sz,
                "would_click_count": clicks,
                "would_watch_full_count": watch,
                "top_praise": str(raw_c.get("top_praise") or "").strip(),
                "top_critique": str(raw_c.get("top_critique") or "").strip(),
            }
        )

    click_pct = round(total_clicks / 10.0, 1)
    ret30 = _c(data.get("retention_30s_pct"), 25, 95, max(55, min(90, overall - 3)))
    passed = overall >= 82 and total_clicks >= 680
    return {
        "total_viewers": 1000,
        "age_range": "14-54",
        "overall_score": overall,
        "click_intent_pct": click_pct,
        "retention_30s_pct": ret30,
        "watch_full_pct": round(total_watch * 100.0 / max(total_clicks, 1), 1),
        "would_click_total": total_clicks,
        "would_watch_full_total": total_watch,
        "packaging_ctr_score": pkg,
        "anti_ai_score": anti_ai,
        "clarity_score": clarity,
        "share_trigger_score": share,
        "public_verdict": "PUBLISH_READY" if passed else "NEEDS_POLISH",
        "passed": passed,
        "cohorts": cohorts_out,
        "recommended_thumbnail_winner": str(data.get("recommended_thumbnail_winner") or "").strip(),
        "top_improvements": [str(x).strip() for x in (data.get("top_improvements") or []) if str(x).strip()][:5],
        "deterministic_signals": signals,
        "provider": used,
    }
