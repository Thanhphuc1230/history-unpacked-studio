"""3-Channel Prompt & Pipeline Regression Eval Harness for Studio Render Video AI.

Verifies two deterministic pillars in ~2 seconds (zero API cost):
1. Master Prompt Compliance across all 3 canonical channels:
   - Daily Why (@DailyWhy-vn): everyday_education_vi_master_prompt.md
   - History Unpacked (@HistoryUnpackedLab): default_master_prompt.md
   - Chronicles of Empires (@ChroniclesOfEmpiresUS): capital_chronicles_master_prompt.md
2. Recent Project Health & Visual-Audio Sync Audit across projects/052..066.

Usage:
    .venv/Scripts/python.exe scripts/run_eval_harness.py
    .venv/Scripts/python.exe scripts/run_eval_harness.py --ci   # exits non-zero on master prompt failure
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.qa.check_sync_harness import check_project_audio_visual_sync

MASTER_PROMPT_SPECS = [
    {
        "channel": "Daily Why (@DailyWhy-vn)",
        "profile_id": "vi_short_edutainment",
        "file": ROOT / "data" / "everyday_education_vi_master_prompt.md",
        "required_patterns": [
            (r"1[.,]?800|2[.,]?200", "Word count target 1,800-2,200"),
            (r"top margin|lề trên", "Thumbnail generous top margin rule"),
            (r"bottom-right|góc dưới.*phải", "Thumbnail empty bottom-right rule"),
            (r"35.?45%|host-free|không có nhân vật", "Anti-AI host-free visual variety rule"),
        ],
    },
    {
        "channel": "History Unpacked (@HistoryUnpackedLab)",
        "profile_id": "en_history_survival",
        "file": ROOT / "data" / "default_master_prompt.md",
        "required_patterns": [
            (r"1[.,]?600|1[.,]?800", "Word count target 1,600-1,800"),
            (r"top margin", "Thumbnail generous top margin rule"),
            (r"bottom-right", "Thumbnail empty bottom-right rule"),
            (r"NEVER hardcode|never mention.*duration|never.*minutes", "No hardcoded duration rule"),
        ],
    },
    {
        "channel": "Chronicles of Empires (@ChroniclesOfEmpiresUS)",
        "profile_id": "capital_chronicles",
        "file": ROOT / "data" / "capital_chronicles_master_prompt.md",
        "required_patterns": [
            (r"1[.,]?600|1[.,]?800", "Word count target 1,600-1,800"),
            (r"NO recurring host|no mascot|without.*mascot|zero.*mascot", "No recurring mascot rule"),
            (r"top margin", "Thumbnail generous top margin rule"),
            (r"bottom-right", "Thumbnail empty bottom-right rule"),
        ],
    },
]


def evaluate_master_prompts() -> list[dict[str, Any]]:
    results = []
    for spec in MASTER_PROMPT_SPECS:
        p = spec["file"]
        if not p.exists():
            results.append(
                {"channel": spec["channel"], "file": p.name, "passed": False, "missing": ["FILE_NOT_FOUND"]}
            )
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        missing = []
        for pat, desc in spec["required_patterns"]:
            if not re.search(pat, text, flags=re.IGNORECASE):
                missing.append(desc)
        results.append(
            {
                "channel": spec["channel"],
                "file": p.name,
                "chars": len(text),
                "passed": len(missing) == 0,
                "missing": missing,
            }
        )
    return results


def evaluate_recent_projects(limit: int = 8) -> list[dict[str, Any]]:
    proj_root = ROOT / "projects"
    if not proj_root.exists():
        return []
    dirs = sorted(
        [d for d in proj_root.iterdir() if d.is_dir() and re.match(r"^\d{3}-", d.name) and (d / "pipeline_state.json").exists()],
        key=lambda d: d.name,
    )[-limit:]

    rows = []
    for d in dirs:
        st = json.loads((d / "pipeline_state.json").read_text(encoding="utf-8"))
        sync = check_project_audio_visual_sync(d)
        # Check script exclamation ratio & hardcoded duration
        sfiles = sorted((d / "src").glob("script_*.txt"))
        excl_pct = None
        words = 0
        if sfiles:
            txt = sfiles[0].read_text(encoding="utf-8", errors="ignore")
            words = len(txt.split())
            sents = [x.strip() for x in re.split(r"(?<=[.!?…])\s+", txt) if x.strip()]
            excl = sum(1 for x in sents if x.endswith("!"))
            excl_pct = round(excl / max(1, len(sents)) * 100.0, 1)

        rows.append(
            {
                "slug": d.name,
                "channel_profile": st.get("channel_profile"),
                "words": words,
                "excl_pct": excl_pct,
                "audio_dur_sec": sync["audio_dur_sec"],
                "slides": sync["slide_count"],
                "prompts": sync["prompt_count"],
                "sync_passed": sync["passed"],
                "sync_errors": sync["errors"],
            }
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Studio Render Video AI Eval Harness")
    parser.add_argument("--ci", action="store_true", help="Exit non-zero if any master prompt check fails")
    args = parser.parse_args()

    prompt_res = evaluate_master_prompts()
    proj_res = evaluate_recent_projects(limit=8)

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "master_prompts_all_passed": all(r["passed"] for r in prompt_res),
        "master_prompts": prompt_res,
        "recent_projects": proj_res,
    }

    out_path = ROOT / "docs" / "harness_eval_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=== 1. 3-CHANNEL MASTER PROMPT EVAL ===")
    for r in prompt_res:
        status = "PASS" if r["passed"] else f"FAIL (missing: {', '.join(r['missing'])})"
        print(f"  [{status}] {r['channel']} ({r['file']})")

    print("\n=== 2. RECENT PROJECTS SYNC & ANTI-AI AUDIT ===")
    for r in proj_res:
        st_str = "SYNC_OK" if r["sync_passed"] else f"SYNC_ERR({len(r['sync_errors'])})"
        print(
            f"  {r['slug'][:42]:42s} | {r['words']:4d}w | !={str(r['excl_pct']):>4s}% | "
            f"{r['audio_dur_sec']:5.1f}s | {r['slides']:3d}/{r['prompts']:3d} | {st_str}"
        )

    print(f"\nSaved eval report -> {out_path}")
    if args.ci and not report["master_prompts_all_passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
