@echo off
setlocal
cd /d "%~dp0"
taskkill /F /IM HistoryUnpackedStudio.exe >nul 2>&1

echo [1/2] Building Studio Frontend (React + Vite)...
pushd frontend
call npm run build
if errorlevel 1 (
  echo Frontend build failed!
  popd
  exit /b 1
)
popd

echo [2/2] Packaging 100%% standalone lean HistoryUnpackedStudio.exe (WebView2 native)...
.venv\Scripts\pyinstaller.exe ^
  --noconfirm ^
  --clean ^
  --windowed ^
  --onedir ^
  --name HistoryUnpackedStudio ^
  --add-data "frontend\dist;frontend_dist" ^
  --add-data "engine;engine" ^
  --add-data "data\default_master_prompt.md;data" ^
  --add-data "data\completed_topics.json;data" ^
  --exclude-module pytest ^
  --exclude-module _pytest ^
  --exclude-module tkinter ^
  --exclude-module matplotlib ^
  --exclude-module scipy ^
  --exclude-module IPython ^
  --exclude-module notebook ^
  --hidden-import uvicorn.logging ^
  --hidden-import uvicorn.loops.auto ^
  --hidden-import uvicorn.protocols.http.auto ^
  --hidden-import uvicorn.protocols.websockets.auto ^
  --hidden-import uvicorn.lifespan.on ^
  launcher.py

if errorlevel 1 (
  echo PyInstaller build failed!
  exit /b 1
)

echo.
echo Standalone build complete! You can copy the entire folder below anywhere:
echo   %~dp0dist\HistoryUnpackedStudio\HistoryUnpackedStudio.exe
endlocal
