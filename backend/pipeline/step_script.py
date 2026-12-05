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
    """Strip accidental markdown, headings, asterisks, or stage directions."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    # Remove markdown bold/italic markers
    cleaned = cleaned.replace("**", "").replace("__", "")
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
            "passed": 1400 <= wc <= 2600,
            "word_count": wc,
            "raw_output": f"Fallback check: {wc} words",
        }

    rc, out = run_engine_script(ANALYZE_SCRIPT_PATH, [str(script_path)])
    wc_match = re.search(r"Word count:\s*(\d+)", out, re.IGNORECASE)
    word_count = int(wc_match.group(1)) if wc_match else len(script_path.read_text(encoding="utf-8").split())

    return {
        "passed": rc == 0,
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
) -> tuple[Path, dict[str, Any]]:
    """Run 2-Pass Script Generation (Draft -> Retention & Dramatic Polish) + Gate 1 QA."""
    client = AITextClient(settings)
    src_dir = project_dir / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    script_path = src_dir / f"script_{slug}.txt"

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

Write the COMPLETE English narration script now.
STRICT RULES:
1. Length: 1,700–2,200 words (solid 9–11 minute video). Do NOT write a short summary.
2. Pure spoken English narration ONLY — ZERO headings, ZERO bullet points, ZERO brackets, ZERO asterisks, ZERO stage directions, ZERO title line.
3. Strict 2nd-person voice ("you", "your ancestors", "your body", "your brain") — never "we" or "I".
4. Opening 4 lines MUST drop the viewer into an immediate, vivid sensory moment, then pivot with a reframe and a striking modern contrast.
5. Weave at least 4 REAL, verifiable named researchers, anthropological studies, or archaeological sites naturally into the story (decode any scientific term immediately in plain English).
6. Rhythm: Short sentence. Short sentence. One longer sentence that builds depth. Short sentence. A sharp rhetorical question every 4–6 sentences.
7. End with a closing line that directly echoes the very first line, completely reframed."""

    draft = _clean_plain_narration(
        client.generate_text(pass1_prompt, system_instruction=system_dna, temperature=0.75, high_quality=True)
    )
    draft_wc = len(draft.split())
    if log:
        log(f"[Stage 2] Pass 1 complete ({draft_wc} words). Starting Pass 2/2: Retention & Dramatic Polish...")

    pass2_prompt = f"""You are a senior YouTube retention script doctor for a viral English educational storytelling channel.
Your job is to elevate the draft script below so viewers NEVER get bored or click away, while keeping 100% of its factual accuracy and plain-narration format.

PROBLEMS TO FIX:
- Eliminate flat, textbook-like transitions. Every 45–60 seconds (~120–150 words), plant a subtle curiosity open-loop or contrast pivot (e.g., "Sounds brutal, right? That wasn't even the hardest part.", "And here is where the story takes a sharp turn.").
- Upgrade sensory immersion: make the viewer FEEL the cold, silence, heat, exhaustion, or relief in 2nd-person ("you").
- Sharpen pacing for spoken voiceover: break bloated 35-word sentences into punchy rhythmic beats so the narrator naturally emphasizes key reveals.
- Keep the final word count strictly between 1,650 and 2,300 words.
- Keep ALL real named researchers, studies, and archaeological sites intact.
- Output PURE plain-text English narration ONLY (no headings, no markdown, no brackets, no commentary).

=== DRAFT SCRIPT ===
{draft}
=== END DRAFT ==="""

    polished = _clean_plain_narration(
        client.generate_text(pass2_prompt, system_instruction=system_dna, temperature=0.7, high_quality=True)
    )
    script_path.write_text(polished + "\n", encoding="utf-8")

    if log:
        log(f"[Stage 2] Saved polished script ({len(polished.split())} words) -> {script_path.name}")
        log("[Stage 2] Running Gate 1 QA (script-critic / analyze_script.py)...")

    qa = run_gate1_script_critic(script_path)
    if log:
        status_str = "PASS" if qa["passed"] else "WARN"
        log(f"[Stage 2] Gate 1 Result: {status_str} ({qa['word_count']} words)")

    return script_path, qa
