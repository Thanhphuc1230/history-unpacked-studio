param(
    [switch]$BuildExe
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    Write-Host "[1/4] Frontend TypeScript check (tsc --noEmit)..." -ForegroundColor Cyan
    Push-Location "$RepoRoot\frontend"
    & ".\node_modules\.bin\tsc.cmd" --noEmit
    if ($LASTEXITCODE -ne 0) { throw "Frontend tsc --noEmit failed ($LASTEXITCODE)" }
    Pop-Location

    Write-Host "[2/4] Backend pytest suite (tests/test_studio.py)..." -ForegroundColor Cyan
    & "$RepoRoot\.venv\Scripts\python.exe" -m pytest tests/test_studio.py -q
    if ($LASTEXITCODE -ne 0) { throw "Pytest failed ($LASTEXITCODE)" }

    Write-Host "[3/5] image_flow Chrome extension syntax check (node --check)..." -ForegroundColor Cyan
    $ExtDir = "D:\youtube-claude\image_flow"
    foreach ($f in @("background.js", "sidepanel.js", "content.js")) {
        $p = Join-Path $ExtDir $f
        if (Test-Path $p) {
            & node --check $p
            if ($LASTEXITCODE -ne 0) { throw "node --check failed for $p ($LASTEXITCODE)" }
        }
    }

    Write-Host "[4/5] 3-Channel Master Prompt & Sync Eval Harness..." -ForegroundColor Cyan
    & "$RepoRoot\.venv\Scripts\python.exe" "$RepoRoot\scripts\run_eval_harness.py" --ci
    if ($LASTEXITCODE -ne 0) { throw "Eval harness failed ($LASTEXITCODE)" }

    if ($BuildExe) {
        Write-Host "[5/5] Building standalone StudioRenderVideoAI.exe..." -ForegroundColor Cyan
        New-Item -ItemType Directory -Force -Path "$RepoRoot\build\StudioRenderVideoAI" | Out-Null
        cmd /c "$RepoRoot\build_exe.bat"
        if ($LASTEXITCODE -ne 0) { throw "build_exe.bat failed ($LASTEXITCODE)" }
    } else {
        Write-Host "[5/5] Skipping build_exe.bat (pass -BuildExe to package .exe)." -ForegroundColor DarkGray
    }

    Write-Host "ALL RELEASE CHECKS PASSED." -ForegroundColor Green
}
finally {
    if ((Get-Location).Path -ne $RepoRoot) {
        Pop-Location -ErrorAction SilentlyContinue
    }
    Pop-Location -ErrorAction SilentlyContinue
}
