"""Stage 1: Generate 5 viral YouTube topic ideas from a Master Prompt."""

from __future__ import annotations

import re
from typing import Any

from backend.providers.ai_cache import ai_cache
from backend.providers.ai_router import AITextClient
from backend.providers.token_optimizer import distill_master_prompt


def slugify_topic(title: str) -> str:
    """Convert a video title into a clean lowercase underscore project slug."""
    s = title.lower().strip()
    s = re.sub(r"[^a-z0-9\s]", "", s)
    s = re.sub(r"\s+", "_", s).strip("_")
    # Keep slug reasonably concise (max 8 words)
    parts = s.split("_")[:8]
    return "_".join(parts) or "untitled_video"


def generate_topic_ideas(
    master_prompt: str,
    *,
    settings: dict[str, Any],
    niche_hint: str = "",
    completed_topics: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Return 5 structured viral topic ideas, strictly excluding already-produced topics."""
    client = AITextClient(settings)
    extra = f"\nAdditional focus requested by creator: {niche_hint.strip()}" if niche_hint.strip() else ""

    avoid_block = ""
    if completed_topics:
        lines = "\n".join(
            f"- {item.get('title', item.get('slug', ''))} (slug: {item.get('slug', '')})"
            for item in completed_topics
        )
        avoid_block = f"""
ALREADY PRODUCED VIDEOS — STRICTLY DO NOT DUPLICATE OR OVERLAP THESE TOPICS/ANGLES:
{lines}
All 5 new ideas MUST explore completely fresh, distinct topics and angles (do NOT repeat the Ice Age survival / 24-hour Ice Age or any topic listed above).
"""

    system_dna, saved_tok = distill_master_prompt(master_prompt, "topics")
    ai_cache.record_compression_savings(saved_tok)

    prompt = f"""Execute STAGE 1 (Topic Ideation) for this YouTube channel.
{extra}
{avoid_block}

Generate exactly 5 high-CTR, viral English YouTube video topic ideas matching the Channel DNA and Proven Viral Topic Angles in your system instructions.
Return a JSON array of 5 objects, each with:
- "title": Curiosity-driven English title (< 70 chars)
- "angle": Short label of the viral angle (e.g., "Survival Hook", "Everyday Taboo", "Counterintuitive Twist", "POV Scenario", "What If")
- "hook_preview": A punchy 1-sentence 2nd-person opening hook preview ("You wake up...")
- "slug": Short lowercase_underscore_slug (4-7 words max)

Return ONLY valid JSON array."""

    data: Any = client.generate_json(
        prompt,
        system_instruction=system_dna,
        temperature=0.85,
        high_quality=False,
        use_cache=False,
    )
    if isinstance(data, dict) and "topics" in data:
        data = data["topics"]
    if not isinstance(data, list):
        raise ValueError("Expected JSON list of 5 topics from Gemini.")

    ideas: list[dict[str, str]] = []
    for item in data[:5]:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        title = str(item["title"]).strip()
        ideas.append(
            {
                "title": title,
                "angle": str(item.get("angle", "Viral Angle")).strip(),
                "hook_preview": str(item.get("hook_preview", "")).strip(),
                "slug": slugify_topic(str(item.get("slug") or title)),
            }
        )
    return ideas
