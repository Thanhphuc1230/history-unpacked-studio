@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ============================================================
echo   STUDIO RENDER VIDEO AI - ALL-IN-ONE SETUP ^& LAUNCHER
echo   (Tu dong cai moi truong, tai Extension & mo phan mem)
echo ============================================================
echo.

:: Helper to refresh PATH from Windows registry after winget installs
set "REFRESH_PATH=powershell -NoProfile -Command "$env:Path = [System.Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [System.Environment]::GetEnvironmentVariable('Path','User'); Write-Output $env:Path""

:: 1. Check / Install Python
where python >nul 2>&1
if errorlevel 1 (
  echo [1/6] Python chua duoc cai. Dang tu dong cai Python 3.12 qua winget...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  for /f "delims=" %%P in ('%REFRESH_PATH%') do set "PATH=%%P"
) else (
  echo [1/6] Python: OK
)

:: 2. Check / Install Node.js
where node >nul 2>&1
if errorlevel 1 (
  echo [2/6] Node.js chua duoc cai. Dang tu dong cai Node.js LTS qua winget...
  winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements
  for /f "delims=" %%P in ('%REFRESH_PATH%') do set "PATH=%%P"
) else (
  echo [2/6] Node.js: OK
)

:: 3. Check / Install FFmpeg
where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo [3/6] FFmpeg chua duoc cai. Dang tu dong cai FFmpeg qua winget...
  winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
  for /f "delims=" %%P in ('%REFRESH_PATH%') do set "PATH=%%P"
) else (
  echo [3/6] FFmpeg: OK
)

:: Verify critical tools exist
where python >nul 2>&1 || (echo [LOI] Khong tim thay Python. Hay cai Python 3.11+ va bat 'Add Python to PATH' roi chay lai! & pause & exit /b 1)
where npm >nul 2>&1 || (echo [LOI] Khong tim thay Node.js/npm. Hay cai Node.js LTS roi chay lai! & pause & exit /b 1)
where ffmpeg >nul 2>&1 || (echo [CANH BAO] Chua tim thay FFmpeg tren PATH. Neu vua cai xong, hay dong cua so nay va mo lai setup_and_run.bat!)

:: 4. Python Virtualenv & Dependencies
if not exist ".venv\Scripts\python.exe" (
  echo [4/6] Dang tao moi truong ao .venv va cai thu vien Python...
  python -m venv .venv
  if errorlevel 1 (echo [LOI] Tao .venv that bai! & pause & exit /b 1)
  .venv\Scripts\python.exe -m pip install --upgrade pip
  .venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 (echo [LOI] Cai requirements.txt that bai! & pause & exit /b 1)
) else (
  echo [4/6] Moi truong .venv: OK
)

:: 5. Build Frontend UI (only if not yet built)
if not exist "frontend\dist\index.html" (
  echo [5/6] Dang cai dat va build giao dien React/Vite...
  pushd frontend
  call npm install
  call npm run build
  if errorlevel 1 (popd & echo [LOI] Build frontend that bai! & pause & exit /b 1)
  popd
) else (
  echo [5/6] Giao dien Frontend: OK
)

:: 6. Auto-download Google Flow Extension (All-in-One)
if not exist "extension\manifest.json" (
  where git >nul 2>&1
  if not errorlevel 1 (
    echo [6/6] Dang tai Extension Google Flow ^(Bulk-image-for-google-flow^) vao thu muc extension\...
    git clone https://github.com/Thanhphuc1230/Bulk-image-for-google-flow.git extension
  ) else (
    echo [6/6] Bo qua tu dong tai Extension ^(khong thay git^). Tai thu cong tai:
    echo       https://github.com/Thanhphuc1230/Bulk-image-for-google-flow
  )
) else (
  echo [6/6] Extension Google Flow ^(extension\^): OK
)

echo.
echo ============================================================
echo   HOAN TAT! Dang khoi chay Studio Render Video AI...
echo   Thu muc Extension de nap vao Chrome/Edge:
echo   %~dp0extension
echo ============================================================
echo.

if exist "dist\StudioRenderVideoAI\StudioRenderVideoAI.exe" (
  start "" "dist\StudioRenderVideoAI\StudioRenderVideoAI.exe"
) else (
  start "" ".venv\Scripts\pythonw.exe" launcher.py
)
endlocal
