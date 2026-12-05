@echo off
cd /d "%~dp0"
if exist "dist\HistoryUnpackedStudio\HistoryUnpackedStudio.exe" (
  start "" "dist\HistoryUnpackedStudio\HistoryUnpackedStudio.exe"
) else (
  .venv\Scripts\python.exe -m backend.main
)
