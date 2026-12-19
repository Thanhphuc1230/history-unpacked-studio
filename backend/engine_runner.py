"""In-process runner for bundled engine & QA scripts (zero external Python dependency)."""

from __future__ import annotations

import io
import runpy
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable

_RUN_LOCK = threading.Lock()
_PROC_LOCK = threading.Lock()
_ACTIVE_PROCS_BY_SLUG: dict[str, set[subprocess.Popen]] = {}
_CANCELLED_SLUGS: set[str] = set()
_CURRENT_SLUG: str | None = None


def is_cancelled(slug: str | None = None) -> bool:
    """Return True if the given project slug (or active engine script) has been cancelled."""
    with _PROC_LOCK:
        target = slug if slug is not None else _CURRENT_SLUG
        return bool(target and target in _CANCELLED_SLUGS)


def clear_cancel(slug: str) -> None:
    """Clear any previous cancellation marker before starting a fresh pipeline run."""
    with _PROC_LOCK:
        _CANCELLED_SLUGS.discard(slug)


def _prune_dead_locked() -> None:
    for s in list(_ACTIVE_PROCS_BY_SLUG.keys()):
        alive = {p for p in _ACTIVE_PROCS_BY_SLUG[s] if p.poll() is None}
        if alive:
            _ACTIVE_PROCS_BY_SLUG[s] = alive
        else:
            _ACTIVE_PROCS_BY_SLUG.pop(s, None)


def cancel_active_processes(slug: str | None = None) -> int:
    """Mark slug cancelled and kill all live child subprocesses (e.g. ffmpeg) immediately."""
    to_kill: list[subprocess.Popen] = []
    with _PROC_LOCK:
        _prune_dead_locked()
        if slug:
            _CANCELLED_SLUGS.add(slug)
            procs = _ACTIVE_PROCS_BY_SLUG.pop(slug, set())
            to_kill.extend(procs)
        else:
            if _CURRENT_SLUG:
                _CANCELLED_SLUGS.add(_CURRENT_SLUG)
            for procs in _ACTIVE_PROCS_BY_SLUG.values():
                to_kill.extend(procs)
            _ACTIVE_PROCS_BY_SLUG.clear()

    killed = 0
    for proc in to_kill:
        try:
            if proc.poll() is None:
                proc.kill()
                killed += 1
        except Exception:
            pass
    return killed


def install_windows_no_window_patch() -> None:
    """Patch subprocess.Popen to suppress Windows console flashes and track active engine children."""
    if getattr(subprocess.Popen, "_studio_no_window_patched", False):
        return
    is_win = sys.platform == "win32"
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    new_console = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)
    _orig_init = subprocess.Popen.__init__

    def _patched_init(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        with _PROC_LOCK:
            cur_slug = _CURRENT_SLUG
            if cur_slug and cur_slug in _CANCELLED_SLUGS:
                raise RuntimeError(f"Cancelled by user ({cur_slug})")
        if is_win:
            flags = kwargs.get("creationflags", 0) or 0
            if not (flags & new_console):
                kwargs["creationflags"] = flags | no_window
        res = _orig_init(self, *args, **kwargs)
        if cur_slug:
            with _PROC_LOCK:
                _prune_dead_locked()
                _ACTIVE_PROCS_BY_SLUG.setdefault(cur_slug, set()).add(self)
        return res

    subprocess.Popen.__init__ = _patched_init  # type: ignore[method-assign]
    subprocess.Popen._studio_no_window_patched = True  # type: ignore[attr-defined]


install_windows_no_window_patch()


class _LineStream(io.TextIOBase):
    """Captures stdout/stderr line-by-line and forwards each line to log callback."""

    def __init__(self, sink: list[str], log: Callable[[str], None] | None) -> None:
        self._sink = sink
        self._log = log
        self._buf = ""
        self._in_log = False

    def _emit(self, clean: str) -> None:
        self._sink.append(clean)
        if self._log and not self._in_log:
            self._in_log = True
            try:
                self._log(clean)
            finally:
                self._in_log = False

    def write(self, s: str) -> int:
        if not s:
            return 0
        self._buf += s
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            clean = line.rstrip("\r")
            if clean:
                self._emit(clean)
        return len(s)

    def flush(self) -> None:
        if self._buf:
            clean = self._buf.rstrip("\r")
            self._buf = ""
            if clean:
                self._emit(clean)


def run_engine_script(
    script_path: Path,
    args: list[str],
    *,
    slug: str | None = None,
    log: Callable[[str], None] | None = None,
) -> tuple[int, str]:
    """Execute a bundled Python script in-process with isolated sys.argv and captured output."""
    if not script_path.exists():
        raise FileNotFoundError(f"Bundled engine script not found: {script_path}")

    if slug and is_cancelled(slug):
        return 130, "Cancelled by user."

    lines: list[str] = []
    stream = _LineStream(lines, log)

    with _RUN_LOCK:
        global _CURRENT_SLUG
        if slug and is_cancelled(slug):
            return 130, "Cancelled by user."
        old_argv = sys.argv
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        old_path = list(sys.path)
        old_slug = _CURRENT_SLUG
        script_dir = str(script_path.parent)
        rc = 0
        try:
            _CURRENT_SLUG = slug
            if script_dir not in sys.path:
                sys.path.insert(0, script_dir)
            sys.argv = [str(script_path), *args]
            sys.stdout = stream
            sys.stderr = stream
            runpy.run_path(str(script_path), run_name="__main__")
        except SystemExit as exc:
            if exc.code is None:
                rc = 0
            elif isinstance(exc.code, int):
                rc = exc.code
            else:
                stream.write(f"{exc.code}\n")
                rc = 1
        except Exception as exc:
            stream.write(f"Error: {exc}\n")
            rc = 1
        finally:
            _CURRENT_SLUG = old_slug
            stream.flush()
            sys.argv = old_argv
            sys.stdout = old_stdout
            sys.stderr = old_stderr
            sys.path[:] = old_path

    return rc, "\n".join(lines)
