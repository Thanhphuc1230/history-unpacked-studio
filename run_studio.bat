@echo off
cd /d "%~dp0"
if exist "dist\StudioRenderVideoAI\StudioRenderVideoAI.exe" (
  start "" "dist\StudioRenderVideoAI\StudioRenderVideoAI.exe"
) else (
  .venv\Scripts\python.exe -m backend.main
)
