"""Persistent Channel Memory ('không bị quên') — tracks character bible, winning hooks, and QA lessons."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.config import DATA_DIR, load_completed_topics

MEMORY_PATH = DATA_DIR / "channel_memory.json"

DEFAULT_MEMORY: dict[str, Any] = {
    "character_bible": (
        "Main character ('you'): round white-headed stick figure, spiky bright RED hair, "
        "round black-rimmed glasses, expressive oval eyes, plain white t-shirt. "
        "Ancient human: messy brown hair. Modern everyman: bald white round head. "
        "Elder: gray bun + colored dress."
    ),
    "style_lock": "Flat 2D hand-drawn doodle, bold black marker outlines, zero gradients, zero shadows, 16:9.",
    "winning_hooks": [],
    "qa_lessons": [
        "Open with a vivid 2nd-person sensory moment in the first 4 lines, then contrast with a modern stat.",
        "Plant a curiosity open-loop or contrast twist every 45-60 seconds to prevent viewer drop-off.",
        "Always weave at least 3-4 real verifiable named researchers, studies, or archaeological sites.",
    ],
    "updated_at": "",
}


def load_channel_memory() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    mem = dict(DEFAULT_MEMORY)
    if MEMORY_PATH.exists():
        try:
            saved = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                mem.update(saved)
        except Exception:
            pass
    return mem


def record_video_memory(
    *,
    title: str,
    hook_opening: str = "",
    audit_score: int | None = None,
    lessons: list[str] | None = None,
) -> dict[str, Any]:
    """Save high-performing hook & QA takeaways into persistent channel memory."""
    mem = load_channel_memory()
    if hook_opening.strip() and (audit_score is None or audit_score >= 80):
        hooks = list(mem.get("winning_hooks") or [])
        entry = f"{title}: {hook_opening.strip()[:160]}"
        if entry not in hooks:
            hooks.append(entry)
        mem["winning_hooks"] = hooks[-8:]  # Keep compact top-8 memory window

    if lessons:
        cur = list(mem.get("qa_lessons") or [])
        for l in lessons:
            clean = l.strip()
            if clean and clean not in cur:
                cur.append(clean)
        mem["qa_lessons"] = cur[-10:]

    mem["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    MEMORY_PATH.write_text(json.dumps(mem, indent=2, ensure_ascii=False), encoding="utf-8")
    return mem


def build_compact_memory_context(stage: str) -> str:
    """Return an ultra-compact (<150 token) memory block so AI stays consistent without wasting tokens."""
    mem = load_channel_memory()
    if stage == "prompts":
        return f"CHANNEL MEMORY (Character Consistency): {mem.get('character_bible', '')}"
    if stage == "script":
        lessons = "; ".join((mem.get("qa_lessons") or [])[:4])
        return f"CHANNEL MEMORY (Proven Retention Rules): {lessons}"
    if stage == "topics":
        done = [c["title"] for c in load_completed_topics()]
        return f"ALREADY PRODUCED ({len(done)}): " + " | ".join(done[-15:])
    return ""
