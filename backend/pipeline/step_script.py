"""Stage 2: 2-Pass Retention Script Engine + Gate 1 Script Critic QA."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

from backend.config import QA_DIR
from backend.engine_runner import run_engine_script
from backend.providers.ai_cache import ai_cache
from backend.providers.ai_router import AITextClient
from backend.providers.channel_memory import build_compact_memory_context
from backend.providers.token_optimizer import distill_master_prompt

ANALYZE_SCRIPT_PATH = QA_DIR / "analyze_script.py"


def _clean_plain_narration(text: str) -> str:
    """Strip accidental markdown, headings, asterisks, italics, or stage directions."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    # Remove markdown bold/italic markers (**, __, *word*, _word_)
    cleaned = cleaned.replace("**", "").replace("__", "")
    cleaned = re.sub(r"\*([^*\n]+)\*", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\w)_([^_\n]+)_(?!\w)", r"\1", cleaned)
    # Remove lines that look like markdown headers or bracketed stage cues
    out_lines: list[str] = []
    for line in cleaned.splitlines():
        s = line.strip()
        if s.startswith("#") or (s.startswith("[") and s.endswith("]")):
            continue
        out_lines.append(s)
    result = "\n".join(out_lines)
    result = re.sub(r"\n{3,}", "\n\n", result).strip()
    return result


def run_gate1_script_critic(script_path: Path) -> dict[str, Any]:
    """Run the workspace's analyze_script.py and return parsed metrics + raw output."""
    if not ANALYZE_SCRIPT_PATH.exists():
        text = script_path.read_text(encoding="utf-8")
        wc = len(text.split())
        return {
            "passed": 1400 <= wc <= 2400,
            "word_count": wc,
            "raw_output": f"Fallback check: {wc} words",
        }

    rc, out = run_engine_script(ANALYZE_SCRIPT_PATH, ["--script", str(script_path)])
    wc_match = re.search(r"Word count\s*:\s*(\d+)", out, re.IGNORECASE)
    word_count = int(wc_match.group(1)) if wc_match else len(script_path.read_text(encoding="utf-8").split())

    return {
        "passed": rc == 0 and (1450 <= word_count <= 2450),
        "word_count": word_count,
        "raw_output": out.strip(),
    }


def generate_optimized_script(
    title: str,
    slug: str,
    master_prompt: str,
    project_dir: Path,
    *,
    settings: dict[str, Any],
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Run 2-Pass Script Generation (Draft -> Retention & Dramatic Polish) + Gate 1 QA."""
    client = AITextClient(settings)
    src_dir = project_dir / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    script_path = src_dir / f"script_{slug}.txt"

    if on_progress:
        on_progress(10, "Pass 1/2: Drafting full script...")

    system_dna, saved_tok = distill_master_prompt(master_prompt, "script")
    mem_ctx = build_compact_memory_context("script")
    if mem_ctx:
        system_dna = f"{system_dna}\n\n{mem_ctx}"
    ai_cache.record_compression_savings(saved_tok * 2)

    if log:
        log(
            f"[Stage 2] Pass 1/2: Drafting full 2nd-person script for '{title}' "
            f"using {client.label} (saved ~{saved_tok} prompt tokens via distillation)..."
        )

    pass1_prompt = f"""Execute STAGE 2 (Full Narration Script) for the selected title below.

SELECTED VIDEO TITLE: {title}

Write the COMPLETE narration script now in the exact language specified by the Channel Master Prompt (English or Vietnamese).
STRICT RULES:
1. Length: 1,650–2,200 words (tight 9–12 minute video — NEVER bloat past 2,350 words). Do NOT write a short summary.
2. Pure spoken narration ONLY — ZERO headings, ZERO bullet points, ZERO brackets, ZERO asterisks/italics (*...*), ZERO stage directions, ZERO title line.
3. Strict 2nd-person voice ("you", "your ancestors", "your body" / or "bạn", "não bộ của bạn", "cơ thể bạn") — ZERO 1st-person pronouns ("we", "our", "us", "I" / "chúng ta", "tôi").
4. Conversational, friendly Grade 7–8 clarity: explain complex ideas like a smart friend talking over coffee. Avoid heavy textbook/academic jargon walls; decode any scientific term immediately in simple everyday words.
5. Opening 4 lines MUST drop the viewer into a fresh, vivid, topic-specific sensory moment, then pivot with a surprising reframe. NEVER reuse generic AI clichés like "For ninety-nine percent of human history, this wasn't a hypothetical", "Sounds brutal/exhausting, right?", "That wasn't even the hardest part", or "Here is where the story takes a sharp turn".
6. Weave at least 4 REAL, verifiable named researchers, studies, or archaeological sites naturally into the story.
7. Rhythm: Short sentence. Short sentence. One medium sentence that builds depth. Short sentence. Include a punchy, curiosity-sparking question every 5–7 sentences so the viewer stays mentally engaged.
8. End with a closing line that directly echoes the very first line, completely reframed."""

    draft = _clean_plain_narration(
        client.generate_text(pass1_prompt, system_instruction=system_dna, temperature=0.78, high_quality=True)
    )
    draft_wc = len(draft.split())
    if on_progress:
        on_progress(52, f"Pass 2/2: Polishing script ({draft_wc} words)...")
    if log:
        log(f"[Stage 2] Pass 1 complete ({draft_wc} words). Starting Pass 2/2: Anti-Cliché & Retention Polish...")

    pass2_prompt = f"""You are a senior YouTube retention script doctor for a friendly, hand-drawn 2D doodle educational storytelling channel.
Your job is to make the draft script below feel genuinely human, crystal-clear, focused, and impossible to click away from — while keeping 100% of its factual accuracy and matching the language of the draft.

PROBLEMS TO FIX STRICTLY:
1. KILL AI CLICHÉS: Delete and rewrite any recycled stock phrases such as "For ninety-nine percent of human history, this wasn't a hypothetical", "Sounds brutal/exhausting, right?", "That wasn't even the hardest part", "Here is where the story takes a sharp turn", or "Imagine a world where". Every transition must be fresh and tailored to this exact topic.
2. SIMPLIFY TEXTBOOK JARGON: Replace stiff academic/essay phrasing with warm, vivid, everyday spoken language that a curious 15-year-old understands effortlessly on the first listen.
3. FIX VOICE & PRONOUNS: Convert EVERY stray 1st-person pronoun ("we", "our", "us", "I" / "chúng ta", "tôi") into direct 2nd-person ("you", "your" / "bạn", "của bạn").
4. ENGAGEMENT & PACING: Plant a natural, curiosity-sparking question every 5–7 sentences. Break any bloated 28+ word sentence into crisp spoken beats (<= 18 words average) so visual slides change every 4–6 seconds instead of dragging for 10+ seconds.
5. TIGHT WORD COUNT: Keep the final script strictly between 1,650 and 2,250 words (trim any repetitive filler).
6. Keep ALL real named researchers, studies, and archaeological sites intact.
7. Output PURE plain-text narration ONLY (ZERO markdown, ZERO asterisks, ZERO headings, ZERO brackets, ZERO commentary).

=== DRAFT SCRIPT ===
{draft}
=== END DRAFT ==="""

    polished = _clean_plain_narration(
        client.generate_text(pass2_prompt, system_instruction=system_dna, temperature=0.7, high_quality=True)
    )
    script_path.write_text(polished + "\n", encoding="utf-8")

    if on_progress:
        on_progress(85, "Running Gate 1 Script Critic QA...")
    if log:
        log(f"[Stage 2] Saved polished script ({len(polished.split())} words) -> {script_path.name}")
        log("[Stage 2] Running Gate 1 QA (script-critic / analyze_script.py)...")

    qa = run_gate1_script_critic(script_path)
    if on_progress:
        on_progress(100, f"Script ready ({qa['word_count']} words)")
    if log:
        status_str = "PASS" if qa["passed"] else "WARN"
        log(f"[Stage 2] Gate 1 Result: {status_str} ({qa['word_count']} words)")

    return script_path, qa
