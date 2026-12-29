---
name: studio-release-harness
description: >-
  Mandatory pre-release verification gate, Hard Git pre-commit hook, 3-channel regression
  eval harness, PyInstaller Desktop EXE packaging (including Windows folder-lock workaround),
  API key security rules, and Conventional Commits SOP for Studio Render Video AI.
  Activate before committing, pushing, or building StudioRenderVideoAI.exe.
---

# Studio Release, Testing & Packaging Harness

## 1. Mandatory Pre-Release Verification Gate
Always run before reporting any backend/frontend change done:
```powershell
cd D:\youtube-claude\History-Unpacked\studio-app
.\scripts\verify_release.ps1
```
This runs all 4 automated checks:
1. `[1/5]` Frontend TypeScript (`npx tsc --noEmit`)
2. `[2/5]` Backend & Engine unit tests (`pytest tests/test_studio.py -q`, 63+ tests)
3. `[3/5]` `image_flow` Chrome extension syntax (`node --check`)
4. `[4/5]` 3-Channel Master Prompt & Project Sync Eval Harness (`scripts/run_eval_harness.py --ci`)

## 2. Hard Enforcement Git Pre-Commit Hook
- Installed via `.\scripts\install_harness_hooks.ps1` → `.git/hooks/pre-commit`.
- Automatically blocks commits with leaked secrets (`AIza*`, `cfut_*`, `gsk_*`, `sk-or-v1-*`, private keys, credential JSONs), runs `tsc --noEmit` if `.ts/.tsx` staged, and runs `pytest` if `.py` staged.

## 3. Desktop `.exe` Packaging & Windows Lock Workaround
- User runs the packaged Desktop `.exe` (`dist\StudioRenderVideoAI\StudioRenderVideoAI.exe`) — **always rebuild after backend/frontend edits**.
- Standard command: `.\scripts\verify_release.ps1 -BuildExe`
- If `dist\StudioRenderVideoAI` is locked by Windows Explorer (`WinError 32`), package to `dist_tmp` and sync:
```powershell
cd frontend; npm run build; cd ..
.\.venv\Scripts\pyinstaller.exe --noconfirm --distpath dist_tmp StudioRenderVideoAI.spec
Copy-Item "dist_tmp\StudioRenderVideoAI\*" "dist\StudioRenderVideoAI\" -Recurse -Force
Copy-Item "frontend\dist\*" "dist\StudioRenderVideoAI\_internal\frontend_dist\" -Recurse -Force
Remove-Item "dist_tmp" -Recurse -Force -ErrorAction SilentlyContinue
```
- **Always verify** `dist\StudioRenderVideoAI\_internal\frontend_dist\index.html` references the exact `.js`/`.css` hashes present in `frontend_dist\assets\`.

## 4. Security & Git Rules
- **NEVER** print, log, or commit API keys, tokens, or `studio_settings.json` / Google Sheets service account JSONs.
- Use **Conventional Commits** (`feat(...)`, `fix(...)`, `refactor(...)`, `docs(...)`) and confirm `git status -s` is clean after pushing to `origin/main`.
