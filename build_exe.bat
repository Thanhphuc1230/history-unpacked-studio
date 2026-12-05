@echo off
setlocal
cd /d "%~dp0"
taskkill /F /IM StudioRenderVideoAI.exe >nul 2>&1
taskkill /F /IM HistoryUnpackedStudio.exe >nul 2>&1

echo [1/3] Building Studio Frontend (React + Vite)...
pushd frontend
call npm run build
if errorlevel 1 (
  echo Frontend build failed!
  popd
  exit /b 1
)
popd

echo [2/3] Packaging 100%% standalone StudioRenderVideoAI.exe (WebView2 native)...
.venv\Scripts\pyinstaller.exe ^
  --noconfirm ^
  --clean ^
  --windowed ^
  --onedir ^
  --name StudioRenderVideoAI ^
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

echo [3/3] Creating Desktop Shortcut (Studio Render Video AI)...
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $desk = [Environment]::GetFolderPath('Desktop'); $lnk = $ws.CreateShortcut((Join-Path $desk 'Studio Render Video AI.lnk')); $lnk.TargetPath = '%~dp0dist\StudioRenderVideoAI\StudioRenderVideoAI.exe'; $lnk.WorkingDirectory = '%~dp0dist\StudioRenderVideoAI'; $lnk.Description = 'Studio Render Video AI - Automated YouTube Video Pipeline'; $lnk.Save()"

echo.
echo Standalone build complete!
echo   EXE:      %~dp0dist\StudioRenderVideoAI\StudioRenderVideoAI.exe
echo   Shortcut: Desktop\Studio Render Video AI.lnk
endlocal
