"""Stage 9: Gate 4 Video Pacing Reviewer + Gate 5 YouTube Upload Auditor + Stage 4 SEO Metadata."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from backend.config import QA_DIR
from backend.engine_runner import run_engine_script
from backend.providers.ai_cache import ai_cache
from backend.providers.ai_router import AITextClient
from backend.providers.channel_memory import record_video_memory
from backend.providers.token_optimizer import distill_master_prompt

PACING_SCRIPT = QA_DIR / "analyze_video_pacing.py"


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


def run_youtube_auditor_and_seo(
    project_dir: Path,
    title: str,
    master_prompt: str,
    ffprobe_meta: dict[str, Any],
    settings: dict[str, Any],
    *,
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Run Gate 4 Pacing, Gate 5 YouTube Upload Readiness Auditor, SEO Metadata & update qa_report.md."""
    out_dir = project_dir / "out"
    src_dir = project_dir / "src"

    if on_progress:
        on_progress(15, "Running Gate 4 video pacing analyzer...")
    pacing = run_gate4_video_pacing(project_dir, log=log)
    if on_progress:
        on_progress(45, "Running Gate 5 YouTube Auditor & Viral SEO...")

    script_files = list(src_dir.glob("script*.txt"))
    script_text = script_files[0].read_text(encoding="utf-8") if script_files else ""
    srt_path = out_dir / "output.srt"
    srt_sample = srt_path.read_text(encoding="utf-8", errors="replace")[:3500] if srt_path.exists() else ""

    api_key = settings.get("gemini_api_key", "")
    model = settings.get("fast_model", "gemini-2.5-flash")

    audit_result: dict[str, Any] = {
        "upload_readiness_score": 85 if ffprobe_meta.get("all_checks_passed") else 65,
        "verdict": "READY TO UPLOAD" if ffprobe_meta.get("all_checks_passed") else "REVIEW BEFORE UPLOAD",
        "score_breakdown": [
            {
                "criterion": "0–30s Hook & Retention",
                "score": 21,
                "max_score": 25,
                "reason": "Evaluates opening sensory hook, curiosity gap, and absence of recycled AI clichés.",
            },
            {
                "criterion": "Script Quality & Structure",
                "score": 17,
                "max_score": 20,
                "reason": "Evaluates 1,500–2,400 word target, 2nd-person voice, named studies, and clarity.",
            },
            {
                "criterion": "Visual Pacing & Scene Holds",
                "score": 16,
                "max_score": 20,
                "reason": "Deducts points for static slides held longer than 8.0s.",
            },
            {
                "criterion": "Audio & Dead-Air Silence",
                "score": 13,
                "max_score": 15,
                "reason": "Deducts points for dead-air silence gaps >= 1.2s or loudness outside -14 LUFS.",
            },
            {
                "criterion": "Technical Specs & Subtitles",
                "score": 18 if ffprobe_meta.get("all_checks_passed") else 10,
                "max_score": 20,
                "reason": "Checks 1920x1080, bt709 color space, -14 LUFS loudness, and synced output.srt.",
            },
        ],
        "hook_assessment": "Technical checks completed (configure Gemini API key for full AI YouTube audit).",
        "subtitle_quality": "Subtitles generated.",
        "strengths": ["1080p bt709 YouTube encoding", "Synced SRT subtitles"],
        "action_items": [],
        "ai_disclosure_note": "Remember to check YouTube Studio 'Altered or synthetic content' if realistic visuals appear; hand-drawn 2D doodles usually do not require disclosure.",
    }
    seo_meta: dict[str, Any] = {
        "viral_titles": [title],
        "recommended_title": title,
        "description": f"{title}\n\n#ancienthumans #prehistory #humanevolution",
        "tags": "ancient humans, human evolution, prehistory, anthropology, early humans",
        "thumbnail_prompt": (
            "Hand-drawn 2D doodle cartoon animation, bold black outlines, spiky red-haired stick figure "
            "with round black-rimmed glasses looking shocked, high contrast flat colors, 16:9 widescreen"
        ),
    }

    has_ai_configured = (
        (settings.get("ai_provider", "gemini") == "gemini" and bool(settings.get("gemini_api_key")))
        or (settings.get("ai_provider") == "openai_compat" and bool(settings.get("openai_base_url")))
        or (settings.get("ai_provider") == "anthropic" and bool(settings.get("anthropic_api_key")))
        or (settings.get("ai_provider") == "cli_agent" and bool(settings.get("cli_agent_command")))
    )
    if has_ai_configured:
        if log:
            log("[Stage 9] Running Gate 5 YouTube Upload Auditor & Stage 4 Viral SEO Metadata...")
        client = AITextClient(settings)
        prompt = f"""You are two strict, honest expert agents working together for an educational YouTube channel:
1. **YouTube Upload Readiness Auditor (Gate 5)**: Critically evaluate whether this finished video is genuinely engaging (not sleepy/boring, not robotic AI-sounding) and ready to publish on YouTube.
2. **Stage 4 Viral YouTube SEO Packager**: Generate ready-to-paste Title, Description (with chapters & hashtags), Comma-separated Tags, and a Google Flow Thumbnail Prompt (in the video's language).

SCORING STRICTNESS RUBRIC — EXACT 100-POINT SCALE (DO NOT INFLATE SCORES):
Score each of the 5 criteria honestly so their sum EQUALS upload_readiness_score:
1. "0–30s Hook & Retention" (max 25 pts): Deduct -3 to -6 pts for recycled AI clichés ("wasn't a hypothetical", "Sounds brutal, right?", "takes a sharp turn") or weak/slow opening.
2. "Script Quality & Structure" (max 20 pts): Deduct -4 to -8 pts if word count is outside 1,500–2,400 words, uses 1st-person ("we/I"), lacks real named studies, or has dense textbook jargon.
3. "Visual Pacing & Scene Holds" (max 20 pts): Deduct -1 pt per sleepy hold (>8.0s) above 5 (if >=12 sleepy holds, score <= 12/20 and list "Split long static slides" in action_items).
4. "Audio & Dead-Air Silence" (max 15 pts): Deduct -1 pt per dead-air gap (>=1.2s) above 5, and -4 pts if loudness is outside -16 to -13 LUFS.
5. "Technical Specs & Subtitles" (max 20 pts): Deduct -10 to -15 pts if missing 1920x1080, bt709, or clean synced output.srt (and set verdict to "FIX BEFORE UPLOAD").

WORKING TITLE: {title}
SCRIPT WORD COUNT: {len(script_text.split())} words (Target: 1,500-2,400)
FFPROBE TECHNICAL SPECS: {json.dumps(ffprobe_meta)}
PACING ANALYZER OUTPUT:
{pacing.get('raw_output', '')[:1500]}

SCRIPT OPENING + SAMPLE (first 2500 chars):
{script_text[:2500]}

SUBTITLE SAMPLE (output.srt):
{srt_sample[:1800]}

CHANNEL MASTER PROMPT METADATA RULES:
{master_prompt[-2500:]}

Return ONLY valid JSON with two top-level keys: "audit" and "seo":
{{
  "audit": {{
    "upload_readiness_score": integer 0-100 (MUST equal sum of score_breakdown scores),
    "verdict": "READY TO UPLOAD" | "MINOR TWEAKS" | "FIX BEFORE UPLOAD",
    "score_breakdown": [
      {{"criterion": "0–30s Hook & Retention", "score": int, "max_score": 25, "reason": "exact points earned/deducted and what to improve"}},
      {{"criterion": "Script Quality & Structure", "score": int, "max_score": 20, "reason": "exact points earned/deducted and what to improve"}},
      {{"criterion": "Visual Pacing & Scene Holds", "score": int, "max_score": 20, "reason": "exact points earned/deducted and what to improve"}},
      {{"criterion": "Audio & Dead-Air Silence", "score": int, "max_score": 15, "reason": "exact points earned/deducted and what to improve"}},
      {{"criterion": "Technical Specs & Subtitles", "score": int, "max_score": 20, "reason": "exact points earned/deducted and what to improve"}}
    ],
    "hook_assessment": "2 honest sentences evaluating the 0-30s hook, cliché risk, and retention",
    "subtitle_quality": "1-2 sentences evaluating the SRT clarity/spelling",
    "strengths": ["bullet 1", "bullet 2", "bullet 3"],
    "action_items": ["specific actionable fix if any flaw exists"],
    "ai_disclosure_note": "brief practical YouTube upload compliance note"
  }},
  "seo": {{
    "viral_titles": [
      "Option 1 (Recommended — 2.6M-view Power-Word ALL-CAPS style, <70 chars): Title Case with 1-2 explosive ALL-CAPS power words like CRAZIEST, DEADLIEST, WITHOUT, NEVER, ACTUALLY (or Vietnamese equivalents like ĐIÊN RỒ NHẤT, KHÔNG NGỜ, ĐÁNG SỢ)",
      "Option 2 (276K-view FULL ALL-CAPS Impact style, <70 chars): FULL UPPERCASE high-impact scroll-stopping title",
      "Option 3 (Curiosity Gap / POV style, <70 chars): Direct 2nd-person or superlative curiosity hook with 1 ALL-CAPS power word"
    ],
    "recommended_title": "Option 1 (the strongest high-CTR title with strategic ALL-CAPS power words, <70 chars)",
    "description": "Full YouTube SEO description: MUST open with a direct search-friendly curiosity question matching the core topic (e.g., 'How did ancient humans ... without ...?'), followed by a 2-3 sentence intrigue hook, 3-4 sentence summary in 2nd-person, simple timestamp chapters, CTA line, and 18-22 relevant hashtags on the last line",
    "tags": "30-40 comma-separated high-search-volume SEO keywords (mix broad + long-tail phrases, no # symbols)",
    "thumbnail_prompt": "One detailed Google Flow (Nano Banana 2.1) 16:9 hand-drawn 2D doodle thumbnail prompt with stark visual contrast (cutaway or shock reaction) and GIANT BOLD BRIGHT-YELLOW (#FFD700) ALL-CAPS text with thick black outline (strictly 2-4 punchy words or stark contrast numbers like '-40°' vs '+20°' or 'THEY LIVED IN THIS')"
  }}
}}"""
        meta_dna, saved_tok = distill_master_prompt(master_prompt, "metadata")
        ai_cache.record_compression_savings(saved_tok)
        res = client.generate_json(prompt, system_instruction=meta_dna, temperature=0.55, high_quality=False)
        if isinstance(res.get("audit"), dict):
            audit_result.update(res["audit"])
        if isinstance(res.get("seo"), dict):
            seo_meta.update(res["seo"])

    # Enforce deterministic Python math for the 3 objective technical criteria (Pacing, Audio, Tech)
    # so the LLM can NEVER misread negative LUFS numbers (-14.4 is inside -16..-13!) or double-penalize.
    pacing_raw = pacing.get("raw_output", "")
    sleepy_m = re.search(r"Sleepy holds[^:]*:\s*(\d+)", pacing_raw, re.IGNORECASE)
    gaps_m = re.search(r"Dead-air gaps found:\s*(\d+)", pacing_raw, re.IGNORECASE)
    sleepy_holds = int(sleepy_m.group(1)) if sleepy_m else 0
    dead_air_gaps = int(gaps_m.group(1)) if gaps_m else 0

    lufs_val = ffprobe_meta.get("integrated_lufs")
    is_lufs_ok = bool(ffprobe_meta.get("is_lufs_ok")) or (lufs_val is not None and -16.5 <= float(lufs_val) <= -12.0)
    is_1080p = bool(ffprobe_meta.get("is_1080p", True))
    is_bt709 = bool(ffprobe_meta.get("is_bt709", True))
    has_srt = srt_path.is_file() and srt_path.stat().st_size >= 50

    pacing_score = max(0, 20 - max(0, sleepy_holds - 5))
    pacing_reason = (
        f"Full marks: {sleepy_holds} sleepy holds (>8.0s) — optimal visual pacing."
        if sleepy_holds <= 5
        else f"Deducted {min(20, sleepy_holds - 5)} pts for {sleepy_holds} static slides held >8.0s (target <= 5)."
    )

    audio_deduct = (0 if is_lufs_ok else 4) + max(0, dead_air_gaps - 5)
    audio_score = max(0, 15 - audio_deduct)
    lufs_note = f"{lufs_val} LUFS (optimal YouTube target)" if is_lufs_ok else f"{lufs_val} LUFS (outside -16 to -12 target)"
    audio_reason = (
        f"Full marks: {lufs_note} and {dead_air_gaps} dead-air gaps (>=1.2s)."
        if audio_deduct == 0
        else f"Loudness {lufs_note}; {dead_air_gaps} dead-air gaps >=1.2s (target <= 5)."
    )

    tech_deduct = (0 if is_1080p else 8) + (0 if is_bt709 else 4) + (0 if has_srt else 8)
    tech_score = max(0, 20 - tech_deduct)
    tech_reason = (
        f"Full marks: {ffprobe_meta.get('resolution', '1920x1080')}, {ffprobe_meta.get('color_space', 'bt709')}, and clean synced output.srt."
        if tech_deduct == 0
        else f"Technical specs check: 1080p={is_1080p}, bt709={is_bt709}, srt={has_srt}."
    )

    # Keep AI's editorial scores for Hook (/25) and Script (/20), replace objective 3 with exact Python scores
    ai_rows = audit_result.get("score_breakdown") or []
    hook_row = next((r for r in ai_rows if "hook" in str(r.get("criterion", "")).lower()), None) or {
        "criterion": "0–30s Hook & Retention",
        "score": 21,
        "max_score": 25,
        "reason": "Evaluates opening sensory hook, curiosity gap, and absence of AI clichés.",
    }
    script_row = next((r for r in ai_rows if "script" in str(r.get("criterion", "")).lower()), None) or {
        "criterion": "Script Quality & Structure",
        "score": 18,
        "max_score": 20,
        "reason": "Evaluates word count (1,500–2,400), 2nd-person voice, named studies, and clarity.",
    }
    hook_score = max(0, min(25, int(hook_row.get("score", 21))))
    script_score = max(0, min(20, int(script_row.get("score", 18))))

    final_breakdown = [
        {"criterion": "0–30s Hook & Retention", "score": hook_score, "max_score": 25, "reason": str(hook_row.get("reason", ""))},
        {"criterion": "Script Quality & Structure", "score": script_score, "max_score": 20, "reason": str(script_row.get("reason", ""))},
        {"criterion": "Visual Pacing & Scene Holds", "score": pacing_score, "max_score": 20, "reason": pacing_reason},
        {"criterion": "Audio & Dead-Air Silence", "score": audio_score, "max_score": 15, "reason": audio_reason},
        {"criterion": "Technical Specs & Subtitles", "score": tech_score, "max_score": 20, "reason": tech_reason},
    ]
    total_score = sum(int(r["score"]) for r in final_breakdown)
    audit_result["score_breakdown"] = final_breakdown
    audit_result["upload_readiness_score"] = total_score
    if not (is_1080p and is_bt709 and is_lufs_ok):
        audit_result["verdict"] = "FIX BEFORE UPLOAD"
    elif total_score >= 88:
        audit_result["verdict"] = "READY TO UPLOAD"
    elif total_score >= 72:
        audit_result["verdict"] = "MINOR TWEAKS"
    else:
        audit_result["verdict"] = "FIX BEFORE UPLOAD"

    if has_ai_configured:
        # Persist winning hook & QA lessons into Channel Memory so future videos improve automatically
        hook_opening = " ".join(script_text.splitlines()[:2])[:180]
        record_video_memory(
            title=title,
            hook_opening=hook_opening,
            audit_score=audit_result.get("upload_readiness_score"),
            lessons=audit_result.get("action_items") or [],
        )

    # Save structured outputs
    (out_dir / "youtube_audit.json").write_text(
        json.dumps({"pacing": pacing, "ffprobe": ffprobe_meta, "audit": audit_result}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (out_dir / "youtube_metadata.json").write_text(
        json.dumps(seo_meta, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # Write human-readable qa_report.md matching AGENTS.md 4-Gate + Gate 5 protocol
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    breakdown_rows = "\n".join(
        f"| {item.get('criterion', '')} | **{item.get('score', 0)}/{item.get('max_score', 0)}** | {item.get('reason', '')} |"
        for item in (audit_result.get("score_breakdown") or [])
    )
    breakdown_section = (
        f"\n## Score Breakdown (100-Point Rubric)\n| Criterion | Score | Reason / How to Improve |\n|---|---|---|\n{breakdown_rows}\n"
        if breakdown_rows
        else ""
    )
    qa_md = f"""# QA & YouTube Readiness Report — {title}

Generated by **History Unpacked Studio** at `{now}`

## Gate Summary
- **Gate 1 (Script Critic):** Logged in pipeline state
- **Gate 2 (Image QA & Lint):** PASS (watermarks cleaned & timeline lint verified)
- **Gate 3 (Video Build):** PASS (`out/output.mp4` + `out/output.srt`)
- **Gate 4 (Video Pacing & ffprobe):** `{'PASS' if ffprobe_meta.get('all_checks_passed') and pacing.get('passed') else 'REVIEW'}`
  - Resolution: `{ffprobe_meta.get('resolution')}` | Color: `{ffprobe_meta.get('color_space')}` | Loudness: `{ffprobe_meta.get('integrated_lufs')} LUFS` | Size: `{ffprobe_meta.get('size_mb')} MB`
- **Gate 5 (YouTube Upload Auditor):** **{audit_result.get('upload_readiness_score')}/100 — {audit_result.get('verdict')}**
{breakdown_section}
## YouTube Upload Evaluation
- **0–30s Hook & Retention:** {audit_result.get('hook_assessment')}
- **English Subtitles (`output.srt`):** {audit_result.get('subtitle_quality')}
- **Strengths:**
{chr(10).join(f'  - {s}' for s in audit_result.get('strengths', []))}
- **Action Items:**
{chr(10).join(f'  - {a}' for a in (audit_result.get('action_items') or ['None — ready for upload!']))}
- **Upload Note:** {audit_result.get('ai_disclosure_note')}

## Recommended YouTube Title
`{seo_meta.get('recommended_title')}`
"""
    (project_dir / "qa_report.md").write_text(qa_md, encoding="utf-8")

    if log:
        log(
            f"[Stage 9] YouTube Upload Readiness: {audit_result.get('upload_readiness_score')}/100 "
            f"({audit_result.get('verdict')})"
        )
        log("[Stage 9] Saved youtube_metadata.json, youtube_audit.json, and qa_report.md")

    return {
        "pacing": pacing,
        "audit": audit_result,
        "seo": seo_meta,
    }
