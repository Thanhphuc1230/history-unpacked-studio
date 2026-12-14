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

    Write-Host "[3/4] h2dev_flow Chrome extension syntax check (node --check)..." -ForegroundColor Cyan
    $ExtDir = "D:\youtube-claude\h2dev_flow"
    foreach ($f in @("background.js", "sidepanel.js", "content.js")) {
        $p = Join-Path $ExtDir $f
        if (Test-Path $p) {
            & node --check $p
            if ($LASTEXITCODE -ne 0) { throw "node --check failed for $p ($LASTEXITCODE)" }
        }
    }

    if ($BuildExe) {
        Write-Host "[4/4] Building standalone StudioRenderVideoAI.exe..." -ForegroundColor Cyan
        New-Item -ItemType Directory -Force -Path "$RepoRoot\build\StudioRenderVideoAI" | Out-Null
        cmd /c "$RepoRoot\build_exe.bat"
        if ($LASTEXITCODE -ne 0) { throw "build_exe.bat failed ($LASTEXITCODE)" }
    } else {
        Write-Host "[4/4] Skipping build_exe.bat (pass -BuildExe to package .exe)." -ForegroundColor DarkGray
    }

    Write-Host "ALL RELEASE CHECKS PASSED." -ForegroundColor Green
}
finally {
    if ((Get-Location).Path -ne $RepoRoot) {
        Pop-Location -ErrorAction SilentlyContinue
    }
    Pop-Location -ErrorAction SilentlyContinue
}
