"""Stage 1: Generate 5 viral YouTube topic ideas from a Master Prompt."""

from __future__ import annotations

import re
from typing import Any

from backend.providers.gemini_client import GeminiClient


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
    api_key: str,
    model: str = "gemini-2.5-flash",
    niche_hint: str = "",
) -> list[dict[str, str]]:
    """Return 5 structured viral topic ideas with hook angle and suggested slug."""
    client = GeminiClient(api_key)
    extra = f"\nAdditional focus requested by creator: {niche_hint.strip()}" if niche_hint.strip() else ""

    prompt = f"""You are executing STAGE 1 of the following Channel Master Prompt.

=== MASTER PROMPT ===
{master_prompt}
=== END MASTER PROMPT ===
{extra}

Generate exactly 5 high-CTR, viral English YouTube video topic ideas that strictly match the Channel DNA and Proven Viral Topic Angles above.
Return a JSON array of 5 objects, each with:
- "title": Curiosity-driven English title (< 70 chars)
- "angle": Short label of the viral angle (e.g., "Survival Hook", "Everyday Taboo", "Counterintuitive Twist", "POV Scenario", "What If")
- "hook_preview": A punchy 1-sentence 2nd-person opening hook preview ("You wake up...")
- "slug": Short lowercase_underscore_slug (4-7 words max)

Return ONLY valid JSON array."""

    data: Any = client.generate_json(prompt, model=model, temperature=0.85)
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
