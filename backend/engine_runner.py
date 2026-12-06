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


def install_windows_no_window_patch() -> None:
    """On Windows, ensure child subprocesses (ffmpeg/ffprobe/etc.) never pop up CMD windows."""
    if sys.platform != "win32":
        return
    if getattr(subprocess.Popen, "_studio_no_window_patched", False):
        return
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    new_console = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)
    _orig_init = subprocess.Popen.__init__

    def _patched_init(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        flags = kwargs.get("creationflags", 0) or 0
        if not (flags & new_console):
            kwargs["creationflags"] = flags | no_window
        return _orig_init(self, *args, **kwargs)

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
    log: Callable[[str], None] | None = None,
) -> tuple[int, str]:
    """Execute a bundled Python script in-process with isolated sys.argv and captured output."""
    if not script_path.exists():
        raise FileNotFoundError(f"Bundled engine script not found: {script_path}")

    lines: list[str] = []
    stream = _LineStream(lines, log)

    with _RUN_LOCK:
        old_argv = sys.argv
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        old_path = list(sys.path)
        script_dir = str(script_path.parent)
        rc = 0
        try:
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
            stream.flush()
            sys.argv = old_argv
            sys.stdout = old_stdout
            sys.stderr = old_stderr
            sys.path[:] = old_path

    return rc, "\n".join(lines)
