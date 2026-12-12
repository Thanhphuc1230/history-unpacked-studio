"""Open external URLs and manage multi-profile browser launching (Chrome, Coc Coc, Edge)."""

from __future__ import annotations

import json
import os
import subprocess
import webbrowser
from pathlib import Path
from typing import Any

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


def discover_browser_profiles(browser: str = "chrome") -> list[dict[str, str]]:
    """Read Chromium Local State info_cache to list user profiles (name, email, profile_dir)."""
    local_app = os.environ.get("LOCALAPPDATA", "")
    if not local_app:
        return []
    b = (browser or "chrome").lower().strip()
    user_data_map = {
        "chrome": Path(local_app) / "Google" / "Chrome" / "User Data" / "Local State",
        "coccoc": Path(local_app) / "CocCoc" / "Browser" / "User Data" / "Local State",
        "edge": Path(local_app) / "Microsoft" / "Edge" / "User Data" / "Local State",
    }
    ls_path = user_data_map.get(b)
    if not ls_path or not ls_path.exists():
        return []
    try:
        data = json.loads(ls_path.read_text(encoding="utf-8"))
        cache = (data.get("profile") or {}).get("info_cache") or {}
        profiles: list[dict[str, str]] = []
        for prof_dir, info in cache.items():
            if not isinstance(info, dict):
                continue
            profiles.append(
                {
                    "browser": b,
                    "profile_dir": str(prof_dir),
                    "name": str(info.get("name") or prof_dir),
                    "email": str(info.get("user_name") or info.get("gaia_name") or ""),
                }
            )
        profiles.sort(key=lambda x: (0 if x["profile_dir"] == "Default" else 1, x["profile_dir"]))
        return profiles
    except Exception:
        return []


def open_url_in_browser_profile(
    url: str,
    *,
    browser: str = "chrome",
    profile_dir: str | None = None,
    custom_path: str = "",
) -> dict[str, Any]:
    """Open a URL in a specific browser & profile directory (e.g. Chrome Profile 3)."""
    exe = _find_browser_exe(browser, custom_path)
    if exe:
        args = [exe]
        if profile_dir:
            args.append(f"--profile-directory={profile_dir}")
        args.append(url)
        subprocess.Popen(args)
        return {"ok": True, "browser": exe, "profile_dir": profile_dir or ""}
    webbrowser.open(url)
    return {"ok": True, "browser": "system_default", "profile_dir": ""}


def open_url_in_preferred_browser(url: str) -> dict[str, Any]:
    """Open URL in preferred browser (default: Coc Coc), falling back to OS default."""
    s = load_settings()
    pref = str(s.get("preferred_browser") or "coccoc")
    custom = str(s.get("custom_browser_path") or "")
    return open_url_in_browser_profile(url, browser=pref, custom_path=custom)
