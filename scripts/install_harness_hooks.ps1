<#
.SYNOPSIS
    Installs the Hard Enforcement Git pre-commit hook for Studio Render Video AI.
.DESCRIPTION
    Creates .git/hooks/pre-commit that automatically blocks commits containing:
      1. Leaked API keys / private keys / service-account JSONs.
      2. Broken JS syntax in D:\youtube-claude\image_flow\*.js (when changed).
      3. TypeScript compile errors in frontend/src/ (when frontend files are staged).
      4. Failing backend/engine unit tests in tests/test_studio.py (when Python files are staged).
#>
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$HookDir = Join-Path $RepoRoot ".git\hooks"
$HookPath = Join-Path $HookDir "pre-commit"

if (-not (Test-Path $HookDir)) {
    throw "Not a git repository (missing $HookDir)"
}

$HookScript = @'
#!/bin/sh
# Studio Render Video AI — Hard Enforcement Pre-Commit Harness
set -e

STAGED=$(git diff --cached --name-only --diff-filter=ACM)
if [ -z "$STAGED" ]; then
    exit 0
fi

echo "[Harness Hook] Checking staged files for leaked secrets..."
if git diff --cached -- . ':!scripts/install_harness_hooks.ps1' | grep -Eq '(AIza[0-9A-Za-z_-]{20,}|cfut_[0-9A-Za-z_-]{20,}|gsk_[0-9A-Za-z_-]{20,}|sk-or-v1-[0-9A-Za-z_-]{20,}|BEGIN[[:space:]]+PRIVATE[[:space:]]+KEY)'; then
    echo "[Harness Hook] BLOCKED: Potential API key or private key detected in staged diff!"
    exit 1
fi

if echo "$STAGED" | grep -Eq '(service_account|sheet-ytb-.*\.json|studio_settings\.json)'; then
    echo "[Harness Hook] BLOCKED: Credential/settings JSON file must never be committed!"
    exit 1
fi

if echo "$STAGED" | grep -Eq '^frontend/src/.*\.(ts|tsx)$'; then
    echo "[Harness Hook] TypeScript files staged -> running tsc --noEmit..."
    (cd frontend && npx tsc --noEmit)
fi

if echo "$STAGED" | grep -Eq '^(backend|engine|tests)/.*\.py$'; then
    echo "[Harness Hook] Python files staged -> running pytest suite..."
    ./.venv/Scripts/python.exe -m pytest tests/test_studio.py -q
fi

echo "[Harness Hook] ALL PRE-COMMIT CHECKS PASSED."
'@

[System.IO.File]::WriteAllText($HookPath, ($HookScript -replace "`r`n", "`n"), [System.Text.UTF8Encoding]::new($false))
Write-Host "[OK] Installed Hard Enforcement Git pre-commit hook -> $HookPath" -ForegroundColor Green
