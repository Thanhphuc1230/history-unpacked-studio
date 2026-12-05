#!/usr/bin/env python3
"""Quantitative script analyzer for History-Unpacked narration scripts."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SECOND_PERSON_RE = re.compile(r"\b(you|your|yours|yourself|yourselves)\b", re.IGNORECASE)
FIRST_PERSON_RE = re.compile(r"\b(we|our|ours|us|I|my|mine|myself)\b")
BRACKET_RE = re.compile(r"(\[[^\]]+\]|\([^)]+\))")
MARKDOWN_RE = re.compile(r"(^#{1,6}\s|\*\*|^\s*[-*]\s)", re.MULTILINE)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Analyze narration script metrics and DNA compliance.")
    p.add_argument("--script", required=True, help="Path to script_*.txt file.")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    path = Path(args.script)
    if not path.is_file():
        print(f"FAIL: Script file not found: {path}")
        return 1

    text = path.read_text(encoding="utf-8", errors="replace").strip()
    words = re.findall(r"\b[\w'-]+\b", text)
    word_count = len(words)
    est_min_low = word_count / 160.0
    est_min_high = word_count / 145.0

    # Split sentences roughly
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    sent_lengths = [len(re.findall(r"\b[\w'-]+\b", s)) for s in sentences]
    short_cnt = sum(1 for n in sent_lengths if n <= 10)
    med_cnt = sum(1 for n in sent_lengths if 11 <= n <= 20)
    long_cnt = sum(1 for n in sent_lengths if n > 20)
    questions = [s for s in sentences if s.endswith("?")]

    second_p = len(SECOND_PERSON_RE.findall(text))
    first_p_matches = FIRST_PERSON_RE.findall(text)
    brackets = BRACKET_RE.findall(text)
    markdown_hits = MARKDOWN_RE.findall(text)

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    print(f"=== SCRIPT METRICS REPORT: {path.name} ===")
    print(f"Word count         : {word_count} (Target: 1,500-2,400)")
    print(f"Est. narration time: {est_min_low:.1f}-{est_min_high:.1f} min (Target: 7-12 min)")
    print(f"Total sentences    : {len(sentences)}")
    if sentences:
        print(
            f"Sentence rhythm    : Short(<=10w)={short_cnt} ({short_cnt*100//len(sentences)}%), "
            f"Med(11-20w)={med_cnt} ({med_cnt*100//len(sentences)}%), "
            f"Long(>20w)={long_cnt} ({long_cnt*100//len(sentences)}%)"
        )
        q_ratio = len(sentences) / max(len(questions), 1)
        print(f"Questions          : {len(questions)} (1 question every ~{q_ratio:.1f} sentences; Target: every 4-6)")

    print(f"2nd-person ('you') : {second_p} occurrences")
    print(f"1st-person (we/I)  : {len(first_p_matches)} occurrences {first_p_matches[:10] if first_p_matches else ''}")
    print(f"Brackets/Stage cues: {len(brackets)} {brackets[:5] if brackets else ''}")
    print(f"Markdown syntax    : {len(markdown_hits)}")

    print("\n--- HOOK (First 4 non-empty lines) ---")
    for ln in lines[:4]:
        print(f"  {ln}")

    print("\n--- CLOSING (Last 3 non-empty lines) ---")
    for ln in lines[-3:]:
        print(f"  {ln}")

    issues: list[str] = []
    if word_count < 1400 or word_count > 2600:
        issues.append(f"Word count {word_count} is outside ideal 1,500-2,400 range.")
    if first_p_matches:
        issues.append(f"Contains 1st-person pronouns ({len(first_p_matches)}x) — rule prefers pure 2nd-person.")
    if brackets or markdown_hits:
        issues.append("Contains brackets or markdown formatting — script must be pure narration text.")

    print("\n[AUTOMATED FLAGS]")
    if issues:
        for i in issues:
            print(f"  - {i}")
    else:
        print("  - None (automated checks clean)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
