"""Stage 5: Automated Batched Image Prompt Generator (eliminates manual next/next/yes)."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from backend.providers.ai_router import AITextClient
from backend.providers.h2dev_bridge import export_h2dev_flow_queue

STYLE_ANCHOR = (
    "Hand-drawn 2D doodle cartoon animation, flat solid colors, bold black hand-drawn outlines, "
    "slightly wobbly imperfect marker lines,"
)
STYLE_LOCK = (
    "no gradients, no drop shadows, no photographic textures, no photorealism, no 3D render, "
    "no realistic faces, no anime, 16:9 widescreen, simple educational YouTube explainer doodle style."
)
TS_LINE_RE = re.compile(r"^\[(\d{2}:\d{2})\]\s*(.+)$")


def _normalize_prompt_line(ts: str, raw_desc: str) -> str:
    """Guarantee exact `[MM:SS] <anchor> <scene>, <lock>` format."""
    desc = raw_desc.strip()
    # Strip any duplicate leading timestamp
    desc = re.sub(r"^\[\d{2}:\d{2}\]\s*", "", desc).strip()
    if not desc.lower().startswith("hand-drawn 2d doodle"):
        desc = f"{STYLE_ANCHOR} {desc}"
    if "simple educational youtube explainer doodle style" not in desc.lower():
        desc = desc.rstrip("., ") + f", {STYLE_LOCK}"
    return f"[{ts}] {desc}"


def generate_all_image_prompts(
    timestamped_script_path: Path,
    master_prompt: str,
    out_prompts_path: Path,
    out_flow_queue_path: Path,
    *,
    settings: dict[str, Any],
    batch_size: int = 15,
    log: Callable[[str], None] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Generate one visual prompt per timestamp in batches of 20 with cross-batch continuity."""
    raw_lines = [l.strip() for l in timestamped_script_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    entries: list[tuple[str, str]] = []
    for line in raw_lines:
        m = TS_LINE_RE.match(line)
        if m:
            entries.append((m.group(1), m.group(2)))

    if not entries:
        raise ValueError(f"No valid [MM:SS] lines found in {timestamped_script_path}")

    client = AITextClient(settings)
    all_prompts: list[str] = []
    total_batches = (len(entries) + batch_size - 1) // batch_size

    # Trim master prompt to Visual Style DNA & Stage 3 rules so each batch is lean and fast
    visual_dna = master_prompt
    dna_idx = master_prompt.find("VISUAL STYLE DNA")
    stage4_idx = master_prompt.find("STAGE 4")
    if dna_idx != -1:
        visual_dna = master_prompt[dna_idx : stage4_idx if stage4_idx > dna_idx else len(master_prompt)]

    batches = [entries[i * batch_size : (i + 1) * batch_size] for i in range(total_batches)]
    batch_results: dict[int, list[str]] = {}
    done_batches = 0

    def _run_batch(b_idx: int, batch: list[tuple[str, str]]) -> tuple[int, list[str]]:
        batch_input = "\n".join(f"[{ts}] {txt}" for ts, txt in batch)
        prompt = f"""You are executing STAGE 3 (Image Prompt Generation for Google Flow / Nano Banana 2.1).

=== VISUAL STYLE DNA ===
{visual_dna[:4200]}
=== END VISUAL STYLE DNA ===

Generate EXACTLY {len(batch)} image prompts—one for EVERY timestamp below, in the EXACT same chronological order.
STRICT OUTPUT RULES:
- Return ONLY the {len(batch)} prompt lines (no markdown code fences, no intro, no batch header, no commentary).
- Every line MUST start with its exact `[MM:SS]` timestamp followed by `{STYLE_ANCHOR}`
- Every line MUST end with `{STYLE_LOCK}`
- Describe specific characters (spiky red hair + round black-rimmed glasses + plain white t-shirt for "you"; messy brown hair for ancient humans; bald white head for neutral modern everyman), exact expression, objects, flat background color, and any bold red/white hand-lettered on-screen text.
- Hold scenes across consecutive timestamps when they describe the same moment.

TIMESTAMPS TO ILLUSTRATE:
{batch_input}"""

        raw_out = client.generate_text(prompt, temperature=0.55, high_quality=False)
        raw_out = re.sub(r"^```[a-zA-Z]*\s*", "", raw_out.strip())
        raw_out = re.sub(r"\s*```$", "", raw_out)

        parsed_by_ts: dict[str, str] = {}
        fallback_list: list[str] = []
        for line in raw_out.splitlines():
            s = line.strip()
            if not s:
                continue
            m = TS_LINE_RE.match(s)
            if m:
                parsed_by_ts[m.group(1)] = _normalize_prompt_line(m.group(1), m.group(2))
            elif len(s) > 40:
                fallback_list.append(s)

        out_lines: list[str] = []
        for idx_in_batch, (ts, narr) in enumerate(batch):
            if ts in parsed_by_ts:
                out_lines.append(parsed_by_ts[ts])
            elif idx_in_batch < len(fallback_list):
                out_lines.append(_normalize_prompt_line(ts, fallback_list[idx_in_batch]))
            else:
                safe_scene = (
                    f"a round white-headed stick figure with spiky red hair, round black-rimmed glasses, "
                    f"and a plain white t-shirt looking thoughtful on a clean cream background, "
                    f"illustrating: {narr[:120]}"
                )
                out_lines.append(_normalize_prompt_line(ts, safe_scene))
        return b_idx, out_lines

    if log:
        log(f"[Stage 5] Generating {len(entries)} prompts in {total_batches} parallel batches (3 workers)...")

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(_run_batch, i, b): i for i, b in enumerate(batches)}
        for fut in as_completed(futures):
            b_idx, lines = fut.result()
            batch_results[b_idx] = lines
            done_batches += 1
            pct = int((done_batches * 100) / max(total_batches, 1))
            msg = f"Completed prompt batch {done_batches}/{total_batches}..."
            if on_progress:
                on_progress(pct, msg)
            if log:
                log(f"[Stage 5] {msg}")

    for b_idx in range(total_batches):
        all_prompts.extend(batch_results[b_idx])

    out_prompts_path.parent.mkdir(parents=True, exist_ok=True)
    out_prompts_path.write_text("\n\n".join(all_prompts) + "\n", encoding="utf-8")

    queued_count = export_h2dev_flow_queue(out_prompts_path, out_flow_queue_path)
    if on_progress:
        on_progress(100, f"Generated {len(all_prompts)} prompts ready for Google Flow.")
    if log:
        log(f"[Stage 5] Saved {len(all_prompts)} prompts -> {out_prompts_path.name}")
        log(f"[Stage 5] Exported h2dev_flow queue ({queued_count} lines) -> {out_flow_queue_path.name}")

    return {
        "prompt_count": len(all_prompts),
        "batches": total_batches,
        "prompts_path": str(out_prompts_path),
        "flow_queue_path": str(out_flow_queue_path),
    }
