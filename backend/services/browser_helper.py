"""Open external URLs using the user's preferred browser (e.g. Coc Coc on Windows)."""

from __future__ import annotations

import os
import subprocess
import sys
import webbrowser
from pathlib import Path

from backend.config import load_settings


def _find_browser_exe(preferred: str, custom_path: str = "") -> str | None:
    if custom_path:
        p = Path(custom_path.strip().strip('"'))
        if p.exists() and p.is_file():
            return str(p)

    pref = (preferred or "coccoc").lower().strip()
    if pref == "default":
        return None

    local_app = os.environ.get("LOCALAPPDATA", "")
    prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    prog_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")

    candidates: dict[str, list[Path]] = {
        "coccoc": [
            Path(local_app) / "CocCoc" / "Browser" / "Application" / "browser.exe",
            Path(prog_files) / "CocCoc" / "Browser" / "Application" / "browser.exe",
            Path(prog_x86) / "CocCoc" / "Browser" / "Application" / "browser.exe",
        ],
        "chrome": [
            Path(prog_files) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(prog_x86) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ],
        "edge": [
            Path(prog_x86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(prog_files) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        ],
    }
    for cand in candidates.get(pref, []):
        if cand.exists() and cand.is_file():
            return str(cand)
    return None


def open_url_in_preferred_browser(url: str) -> dict[str, str]:
    """Open URL in preferred browser (default: Coc Coc), falling back to OS default."""
    s = load_settings()
    pref = str(s.get("preferred_browser") or "coccoc")
    custom = str(s.get("custom_browser_path") or "")
    exe = _find_browser_exe(pref, custom)
    if exe:
        kwargs: dict = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        subprocess.Popen([exe, url], **kwargs)
        return {"ok": "true", "browser": exe}
    webbrowser.open(url)
    return {"ok": "true", "browser": "system_default"}
