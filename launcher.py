"""PyInstaller entry point for StudioRenderVideoAI.exe."""

import multiprocessing

from backend.engine_runner import install_windows_no_window_patch
from backend.main import launch_desktop

if __name__ == "__main__":
    multiprocessing.freeze_support()
    install_windows_no_window_patch()
    launch_desktop()
