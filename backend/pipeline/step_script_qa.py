"""Stage 2.5: Dual-AI Script QA Gate (Groq Critic 50 pts + Mistral Clarity 50 pts)."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from backend.config import get_channel_profile
from backend.providers.channel_memory import add_learned_rule
from backend.services.audience_simulator import save_audience_report, simulate_200_viewers
from backend.services.llm_router import LLMRouter, LLMRouterError


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(round(float(val)))))
    except (TypeError, ValueError):
        return default


def _compute_spoken_rhythm_stats(script_text: str) -> dict[str, Any]:
    """Deterministically measure sentence lengths and TTS prosody punctuation."""
    import re

    sents = [s.strip() for s in re.split(r"[.!?…\n]+", script_text) if s.strip()]
    total = max(1, len(sents))
    word_counts = [len(s.split()) for s in sents]
    long_gt_22 = sum(1 for wc in word_counts if wc > 22)
    avg_w = round(sum(word_counts) / total, 1)
    q_cnt = len(re.findall(r"\?", script_text))
    e_cnt = len(re.findall(r"!", script_text))
    el_cnt = len(re.findall(r"\.\.\.|…", script_text))
    return {
        "total_sentences": len(sents),
        "avg_words_per_sentence": avg_w,
        "long_sentences_gt_22w": long_gt_22,
        "question_marks": q_cnt,
        "exclamation_marks": e_cnt,
        "exclamation_ratio_pct": round(e_cnt * 100.0 / total, 1),
        "ellipsis_pauses": el_cnt,
    }


def _run_groq_critic(
    router: LLMRouter,
    title: str,
    script_text: str,
    language: str,
) -> tuple[dict[str, Any], str]:
    is_vi = (language or "en").lower().startswith("vi")
    lang_note = "Respond in Vietnamese for flaws/notes." if is_vi else "Respond in English."
    opening_sample = "\n".join(script_text.splitlines()[:12])[:900]
    body_sample = script_text[:5500]
    stats = _compute_spoken_rhythm_stats(script_text)
    stats_block = (
        f"VERIFIED PYTHON RHYTHM STATS (DO NOT CONTRADICT):\n"
        f"- Total sentences: {stats['total_sentences']}, avg words/sentence: {stats['avg_words_per_sentence']}\n"
        f"- Sentences > 22 words: {stats['long_sentences_gt_22w']}\n"
        f"- TTS cues: '?'={stats['question_marks']}, '!'={stats['exclamation_marks']} ({stats['exclamation_ratio_pct']}% — ideal <=25-30% to avoid robotic shouting), '...'={stats['ellipsis_pauses']}"
    )

    prompt = f"""You are a ruthless YouTube retention editor & Script QA Critic (Penalty-First mode).
Evaluate the script below for the video title: "{title}".
{lang_note}

{stats_block}

PENALTY-FIRST RULE:
Before assigning scores, identify up to 3 specific, REAL retention-killing or YouTube-policy flaws in `script_flaws`. Do NOT claim there are >22-word sentences if Python says 0, and do NOT claim TTS cues are missing if counts above are healthy.

SCORING (50 points total):
1. `hook_score` (0–25): Evaluate the first 15 seconds (~45 words). Deduct heavily for greetings ("Xin chào", "Hey guys"), slow setup, or clichés.
2. `spoken_rhythm_score` (0–25): Ground your score in the verified Python stats above plus natural spoken cadence, conversational flow, and lack of textbook stiffness.

If `hook_score < 18`, write a much sharper, cold-open `rewritten_opening` (3–5 short spoken lines, zero markdown, matching the script's language). Otherwise you may still provide an optional tighter opening or "".

OPENING SAMPLE (first ~12 lines):
{opening_sample}

FULL SCRIPT SAMPLE:
{body_sample}

Return ONLY valid JSON:
{{
  "script_flaws": ["flaw 1", "flaw 2", "flaw 3"],
  "hook_score": int (0-25),
  "spoken_rhythm_score": int (0-25),
  "rewritten_opening": string
}}"""

    data, used = router.generate_json("qa_critic", prompt, temperature=0.3, use_cache=False)
    if not isinstance(data, dict):
        raise LLMRouterError("qa_critic returned non-dict JSON")
    flaws = [str(x).strip() for x in (data.get("script_flaws") or []) if str(x).strip()]
    if len(flaws) < 3:
        flaws.extend(["Ensure every 4–6 sentences includes a concrete visual gag or punchline."] * (3 - len(flaws)))
    hook_sc = _clamp_int(data.get("hook_score"), 0, 25, 18)
    rhythm_sc = _clamp_int(data.get("spoken_rhythm_score"), 0, 25, 18)
    return (
        {
            "hook_score": hook_sc,
            "spoken_rhythm_score": rhythm_sc,
            "script_flaws": flaws[:6],
            "rewritten_opening": str(data.get("rewritten_opening") or "").strip(),
            "provider": used,
        },
        used,
    )


def _run_mistral_clarity(
    router: LLMRouter,
    title: str,
    script_text: str,
    word_count: int,
    profile: dict[str, Any],
    language: str,
) -> tuple[dict[str, Any], str]:
    is_vi = (language or "en").lower().startswith("vi")
    lang_note = "Respond in Vietnamese for clarity_notes and cut_merge_suggestions." if is_vi else "Respond in English."
    min_w = int(profile.get("min_words", 750))
    max_w = int(profile.get("max_words", 1450))

    prompt = f"""You are a YouTube Viewer Clarity & Pacing Reviewer.
Evaluate whether a first-time viewer immediately understands this script ("nghe phát hiểu ngay") without jargon overload.
{lang_note}

TITLE: {title}
CHANNEL PROFILE: {profile.get('id')} ({profile.get('duration_label')})
TARGET WORD COUNT: {min_w}–{max_w} words
ACTUAL WORD COUNT: {word_count} words

SCORING (50 points total):
1. `clarity_score` (0–25): Is the core idea crystal clear on first listen? Are metaphors concrete and easy to visualize?
2. `structure_pacing_score` (0–25): Is the progression logical, concise, and aligned with the {min_w}–{max_w} word target? Deduct points if bloated, repetitive (Inauthentic Content risk), overpromising vs title, or far outside target word count.

SCRIPT:
{script_text[:6000]}

Return ONLY valid JSON:
{{
  "clarity_score": int (0-25),
  "structure_pacing_score": int (0-25),
  "clarity_notes": "concise 1-3 sentence assessment",
  "cut_merge_suggestions": ["suggestion 1", "suggestion 2"]
}}"""

    data, used = router.generate_json("seo_optimizer", prompt, temperature=0.3, use_cache=False)
    if not isinstance(data, dict):
        raise LLMRouterError("seo_optimizer returned non-dict JSON")
    clarity_sc = _clamp_int(data.get("clarity_score"), 0, 25, 19)
    pacing_sc = _clamp_int(data.get("structure_pacing_score"), 0, 25, 19)
    suggestions = [str(x).strip() for x in (data.get("cut_merge_suggestions") or []) if str(x).strip()]
    return (
        {
            "clarity_score": clarity_sc,
            "structure_pacing_score": pacing_sc,
            "clarity_notes": str(data.get("clarity_notes") or "").strip(),
            "cut_merge_suggestions": suggestions[:5],
            "provider": used,
        },
        used,
    )


def _distill_general_rule(
    router: LLMRouter,
    flaws: list[str],
    clarity_notes: str,
    language: str,
) -> str:
    """Distill 1 generalizable, channel-wide rule (<= 1 sentence, no video-specific names) from QA flaws."""
    if not flaws:
        return ""
    is_vi = (language or "en").lower().startswith("vi")
    fallback_rule = flaws[0].strip().rstrip(".") + "."
    if not router._provider_chain("qa_critic"):
        return fallback_rule[:180]

    lang_note = "100% Vietnamese" if is_vi else "100% English"
    prompt = f"""Convert the most critical script flaw below into ONE short, generalizable channel rule (1 sentence max, {lang_note}) that applies to ALL future videos on this channel.
DO NOT mention any specific video title or topic name.

FLAWS:
{chr(10).join(f'- {f}' for f in flaws[:4])}
CLARITY NOTE: {clarity_notes}

Return ONLY valid JSON:
{{"rule": "one concise actionable rule"}}"""
    try:
        data, _ = router.generate_json("qa_critic", prompt, temperature=0.2, use_cache=False)
        if isinstance(data, dict) and str(data.get("rule") or "").strip():
            return str(data["rule"]).strip()[:200]
    except Exception:
        pass
    return fallback_rule[:180]


def run_script_qa_gate(
    project_dir: Path,
    title: str,
    *,
    settings: dict[str, Any],
    language: str = "en",
    channel_profile: str | None = None,
    extract_rule: bool = False,
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Run Stage 2.5 Dual-AI Script QA Gate (Groq 50 pts + Mistral 50 pts). Threshold >= 80."""
    src_dir = project_dir / "src"
    out_dir = project_dir / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    script_files = list(src_dir.glob("script*.txt"))
    if not script_files:
        raise FileNotFoundError(f"No script*.txt found in {src_dir}")

    script_text = script_files[0].read_text(encoding="utf-8").strip()
    word_count = len(script_text.split())
    profile = get_channel_profile(channel_profile, language)
    router = LLMRouter(settings)

    if on_progress:
        on_progress(15, "Running Groq Critic & Mistral Clarity Gate...")
    if log:
        log(
            f"[Stage 2.5] Script QA Gate: {word_count} words | profile={profile['id']} "
            f"(target {profile['min_words']}–{profile['max_words']})"
        )

    # Fallback deterministic baseline if no AI providers are configured at all
    in_range = profile["hard_floor"] <= word_count <= profile["hard_ceiling"]
    groq_res: dict[str, Any] = {
        "hook_score": 20,
        "spoken_rhythm_score": 20,
        "script_flaws": [
            "No Groq/OpenRouter/Gemini key configured for live AI critic review.",
            "Verify the first 3 lines deliver an immediate cold-open curiosity gap.",
            "Ensure punchlines are preceded by '...' for Expressive TTS pauses.",
        ],
        "rewritten_opening": "",
        "provider": "deterministic-fallback",
    }
    mistral_res: dict[str, Any] = {
        "clarity_score": 21,
        "structure_pacing_score": 21 if in_range else 14,
        "clarity_notes": f"Word count {word_count}w (target {profile['min_words']}–{profile['max_words']}w).",
        "cut_merge_suggestions": [] if in_range else [f"Adjust script length toward {profile['min_words']}–{profile['max_words']} words."],
        "provider": "deterministic-fallback",
    }

    has_any_critic = bool(router._provider_chain("qa_critic"))
    has_any_clarity = bool(router._provider_chain("seo_optimizer"))

    if has_any_critic or has_any_clarity:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_groq = (
                pool.submit(_run_groq_critic, router, title, script_text, language)
                if has_any_critic
                else None
            )
            f_mistral = (
                pool.submit(_run_mistral_clarity, router, title, script_text, word_count, profile, language)
                if has_any_clarity
                else None
            )
            if f_groq is not None:
                try:
                    groq_res, used_g = f_groq.result()
                    if log:
                        log(f"[Stage 2.5] Groq Critic ({used_g}): hook={groq_res['hook_score']}/25, rhythm={groq_res['spoken_rhythm_score']}/25")
                except Exception as exc:  # noqa: BLE001
                    if log:
                        log(f"[Stage 2.5] Groq Critic fallback used ({exc})")
            if f_mistral is not None:
                try:
                    mistral_res, used_m = f_mistral.result()
                    if log:
                        log(f"[Stage 2.5] Mistral Clarity ({used_m}): clarity={mistral_res['clarity_score']}/25, pacing={mistral_res['structure_pacing_score']}/25")
                except Exception as exc:  # noqa: BLE001
                    if log:
                        log(f"[Stage 2.5] Mistral Clarity fallback used ({exc})")

    # 200-Viewer YouTube Focus Group Gate (demographic-aware: 18-54 for business/finance, 10-30 for edutainment)
    thumb_candidates: list[dict[str, str]] = []
    yt_meta_file = out_dir / "youtube_metadata.json"
    if yt_meta_file.exists():
        try:
            ym = json.loads(yt_meta_file.read_text(encoding="utf-8"))
            t_texts = ym.get("thumbnail_texts") or []
            t_vis = str(ym.get("thumbnail_prompt") or "")[:240]
            for ti, tt in enumerate(t_texts[:4], 1):
                if str(tt).strip():
                    thumb_candidates.append(
                        {"filename": f"thumbnail_0{ti}.png", "text": str(tt).strip(), "visual": t_vis if ti == 1 else "Editorial 2D split-contrast business documentary visual"}
                    )
        except Exception:
            pass
    audience_200 = simulate_200_viewers(
        title,
        script_text,
        language=language,
        channel_profile=channel_profile,
        thumbnail_candidates=thumb_candidates or None,
        router=router,
    )
    save_audience_report(out_dir, audience_200)
    if log:
        log(
            f"[Stage 2.5] 200-Viewer Focus Group ({audience_200.get('age_range', '10-30')}): {audience_200['overall_score']}/100 | "
            f"CTR Click Intent: {audience_200['click_intent_pct']}% | Anti-AI: {audience_200['anti_ai_score']}/25"
        )

    total_score = (
        groq_res["hook_score"]
        + groq_res["spoken_rhythm_score"]
        + mistral_res["clarity_score"]
        + mistral_res["structure_pacing_score"]
    )
    passed = total_score >= 80 and bool(audience_200.get("passed", True))

    new_rules_learned: list[str] = []
    if (not passed or extract_rule) and groq_res["script_flaws"]:
        rule_text = _distill_general_rule(
            router,
            groq_res["script_flaws"],
            mistral_res.get("clarity_notes", ""),
            language,
        )
        if rule_text:
            _, added_rule = add_learned_rule(profile["id"], rule_text, auto=True)
            if added_rule:
                new_rules_learned.append(added_rule)
                if log:
                    log(f"[Stage 2.5] Learned new channel rule ({profile['id']}): {added_rule}")

    report = {
        "total_score": total_score,
        "max_score": 100,
        "threshold": 80,
        "passed": passed,
        "needs_polish": not passed,
        "word_count": word_count,
        "target_range": f"{profile['min_words']}-{profile['max_words']}",
        "channel_profile": profile["id"],
        "hook_score": groq_res["hook_score"],
        "spoken_rhythm_score": groq_res["spoken_rhythm_score"],
        "clarity_score": mistral_res["clarity_score"],
        "structure_pacing_score": mistral_res["structure_pacing_score"],
        "script_flaws": groq_res["script_flaws"],
        "rewritten_opening": groq_res["rewritten_opening"],
        "clarity_notes": mistral_res["clarity_notes"],
        "cut_merge_suggestions": mistral_res["cut_merge_suggestions"],
        "new_rules_learned": new_rules_learned,
        "critic_provider": groq_res["provider"],
        "clarity_provider": mistral_res["provider"],
        "audience_200": audience_200,
    }

    (out_dir / "script_qa.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    if on_progress:
        on_progress(100, f"Script QA: {total_score}/100 ({'Passed' if passed else 'Needs Polish'})")
    if log:
        log(f"[Stage 2.5] Total Script QA Score: {total_score}/100 -> {'PASSED' if passed else 'NEEDS POLISH (<80)'}")
    return report


def apply_rewritten_opening(project_dir: Path, rewritten_opening: str) -> tuple[Path, int]:
    """Replace the opening paragraph/lines of script_*.txt with the sharper rewritten_opening."""
    new_open = (rewritten_opening or "").strip()
    if not new_open:
        raise ValueError("rewritten_opening is empty")
    src_dir = project_dir / "src"
    script_files = list(src_dir.glob("script*.txt"))
    if not script_files:
        raise FileNotFoundError(f"No script*.txt found in {src_dir}")
    sp = script_files[0]
    text = sp.read_text(encoding="utf-8").strip()
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    if len(paragraphs) > 1:
        updated = new_open + "\n\n" + "\n\n".join(paragraphs[1:])
    else:
        lines = text.splitlines()
        rest = "\n".join(lines[4:]).strip()
        updated = (new_open + "\n\n" + rest).strip() if rest else new_open
    sp.write_text(updated + "\n", encoding="utf-8")
    return sp, len(updated.split())
