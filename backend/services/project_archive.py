"""Archive & temp cleanup for approved YouTube projects."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

CLEANABLE_SUBDIRS = (
    "src/image_clean",
    "src/voice_chunks",
    "out/zoom_segments",
    "out/xfade_chunks",
)


def _dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def backup_and_cleanup_projects(
    projects_dir: Path,
    *,
    backup_dir: str = "",
    only_approved: bool = True,
) -> dict[str, Any]:
    """Copy key deliverables of approved projects to backup_dir (if set) and purge temp render caches."""
    broot = Path(backup_dir.strip()) if (backup_dir or "").strip() else None
    if broot is not None:
        broot.mkdir(parents=True, exist_ok=True)

    backed_up = 0
    cleaned_projects = 0
    freed_bytes = 0

    for pdir in sorted(p for p in projects_dir.iterdir() if p.is_dir()):
        st_path = pdir / "pipeline_state.json"
        if not st_path.is_file():
            continue
        try:
            st = json.loads(st_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        is_approved = st.get("project_status") == "approved" or bool(st.get("uploaded_to_youtube"))
        if only_approved and not is_approved:
            continue

        if broot is not None:
            dst = broot / pdir.name
            dst.mkdir(parents=True, exist_ok=True)
            shutil.copy2(st_path, dst / "pipeline_state.json")
            out_dir = pdir / "out"
            if out_dir.is_dir():
                dst_out = dst / "out"
                dst_out.mkdir(parents=True, exist_ok=True)
                for f in out_dir.iterdir():
                    if f.is_file():
                        target = dst_out / f.name
                        if not target.exists() or target.stat().st_size != f.stat().st_size:
                            shutil.copy2(f, target)
            backed_up += 1

        proj_freed = 0
        for rel in CLEANABLE_SUBDIRS:
            sub = pdir / rel
            if sub.is_dir():
                proj_freed += _dir_size(sub)
                shutil.rmtree(sub, ignore_errors=True)
        if proj_freed > 0:
            freed_bytes += proj_freed
            cleaned_projects += 1

    return {
        "ok": True,
        "backed_up_projects": backed_up,
        "cleaned_projects": cleaned_projects,
        "freed_mb": round(freed_bytes / (1024 * 1024), 2),
        "backup_dir": str(broot) if broot else "",
    }
