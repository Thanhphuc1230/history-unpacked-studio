"""Deterministic prompt compression & stage-specific Master Prompt distillation (65-85% token savings)."""

from __future__ import annotations

import re
from typing import Literal

StageName = Literal["topics", "script", "prompts", "metadata"]


def estimate_tokens(text: str) -> int:
    """Fast local token estimator (~4 chars per English token)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def compress_markdown_noise(text: str) -> str:
    """Strip visual dividers, escaped markdown clutter, and excess whitespace without losing rules."""
    s = text.replace("\r\n", "\n")
    # Remove decorative horizontal lines & box borders (━━━, ---)
    s = re.sub(r"[━─═]{4,}", "", s)
    # Unescape noisy docx-to-md backslashes (\-, \*, \#, \[, \], \_)
    s = re.sub(r"\\([\-*#\[\]_>!])", r"\1", s)
    # Remove chat-only interactive filler lines ("Then stop. Wait for the user's reply.", "Trả lời next...")
    s = re.sub(r"(?im)^Then stop\.\s*Wait for.*$", "", s)
    s = re.sub(r"(?im)^>\s*\*\*(?:Reply|Trả lời)\s+\"next\".*$", "", s)
    s = re.sub(r"(?im)^.*(?:Reply|Trả lời)\s+\"next\".*$", "", s)
    s = re.sub(r"(?im)^.*(?:Never skip a stage|Always wait for user input|chờ phản hồi của người dùng|KHÔNG tạo file này trước khi người dùng đồng ý).*$", "", s)
    # Collapse excess spaces and blank lines
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _extract_section(text: str, start_pattern: str, end_patterns: list[str]) -> str:
    m = re.search(start_pattern, text, re.IGNORECASE | re.MULTILINE)
    if not m:
        return ""
    sub = text[m.start() :]
    end_idx = len(sub)
    for ep in end_patterns:
        em = re.search(ep, sub[10:], re.IGNORECASE | re.MULTILINE)
        if em:
            end_idx = min(end_idx, em.start() + 10)
    return sub[:end_idx].strip()


def distill_master_prompt(master_prompt: str, stage: StageName) -> tuple[str, int]:
    """Return (distilled_system_instruction, tokens_saved) tailored for the exact pipeline stage.

    Because the static distilled DNA is placed in `system_instruction`, Gemini / Claude / OpenAI
    can also apply Provider Prefix Caching across repeated calls (e.g., all 10 prompt batches!).
    """
    orig_tokens = estimate_tokens(master_prompt)
    cleaned = compress_markdown_noise(master_prompt)

    # Extract reusable sections if this follows the structured Master Prompt format (EN or VI)
    content_dna = _extract_section(
        cleaned,
        r"###\s*(?:CONTENT\s*&\s*SCRIPT\s*DNA|DNA\s*NỘI\s*DUNG\s*&\s*KỊCH\s*BẢN)",
        [r"###\s*(?:PROVEN\s*VIRAL|6\s*GÓC\s*CHỦ\s*ĐỀ)", r"###\s*(?:VISUAL\s*STYLE|DNA\s*PHONG\s*CÁCH)", r"##\s*(?:STAGE\s*1|GIAI\s*ĐOẠN\s*1)"],
    )
    viral_angles = _extract_section(
        cleaned,
        r"###\s*(?:PROVEN\s*VIRAL\s*TOPIC\s*ANGLES|6\s*GÓC\s*CHỦ\s*ĐỀ)",
        [r"###\s*(?:VISUAL\s*STYLE|DNA\s*PHONG\s*CÁCH)", r"##\s*(?:STAGE\s*1|GIAI\s*ĐOẠN\s*1)"],
    )
    visual_dna = _extract_section(
        cleaned,
        r"###\s*(?:VISUAL\s*STYLE\s*DNA|DNA\s*PHONG\s*CÁCH\s*HÌNH\s*ẢNH)",
        [r"##\s*(?:STAGE\s*1|GIAI\s*ĐOẠN\s*1)", r"##\s*(?:STAGE\s*2|GIAI\s*ĐOẠN\s*2)"],
    )
    stage2_rules = _extract_section(
        cleaned,
        r"\*\*(?:SCRIPT\s*RULES|QUY\s*TẮC\s*KỊCH\s*BẢN):\*\*",
        [r"\*\*(?:OUTPUT\s*FORMAT|ĐỊNH\s*DẠNG\s*ĐẦU\s*RA):\*\*", r"##\s*(?:STAGE\s*3|GIAI\s*ĐOẠN\s*3)"],
    )
    stage3_rules = _extract_section(
        cleaned,
        r"\*\*(?:IMAGE\s*PROMPT\s*RULES|QUY\s*TẮC\s*VIẾT\s*IMAGE\s*PROMPT):\*\*",
        [r"\*\*(?:OUTPUT\s*FORMAT|ĐỊNH\s*DẠNG\s*ĐẦU\s*RA)", r"##\s*(?:STAGE\s*4|GIAI\s*ĐOẠN\s*4)"],
    )
    stage4_rules = _extract_section(
        cleaned,
        r"\*\*(?:METADATA\s*RULES|QUY\s*TẮC\s*METADATA):\*\*",
        [r"\*\*(?:OUTPUT\s*FORMAT|ĐỊNH\s*DẠNG\s*ĐẦU\s*RA)", r"##\s*(?:OPERATOR\s*RULES|QUY\s*TẮC\s*VẬN\s*HÀNH)"],
    )
    thumb_template = _extract_section(
        cleaned,
        r"###\s*(?:MẪU\s*PROMPT\s*THUMBNAIL|THUMBNAIL\s*PROMPT\s*TEMPLATE)",
        [r"\Z"],
    )

    parts: list[str] = []
    if stage == "topics":
        parts = [p for p in (content_dna, viral_angles) if p]
    elif stage == "script":
        parts = [p for p in (content_dna, stage2_rules) if p]
    elif stage == "prompts":
        parts = [p for p in (visual_dna, stage3_rules, thumb_template) if p]
    elif stage == "metadata":
        parts = [p for p in (content_dna[:900] if content_dna else "", stage4_rules, thumb_template) if p]

    distilled = "\n\n".join(parts).strip() if parts else cleaned
    # Safety: if custom prompt didn't match standard headings, still return compressed version
    if len(distilled) < 120:
        distilled = cleaned

    saved = max(0, orig_tokens - estimate_tokens(distilled))
    return distilled, saved
