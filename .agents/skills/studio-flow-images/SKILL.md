---
name: studio-flow-images
description: >-
  Stage 6 image generation, Google Flow (image_flow) bridge, Cloudflare 8-thread fallback,
  6 Hook Video Motion Prompts (16:9 4-5s), watermark removal (Gemini star, bright-bg AI pill,
  9:16 portrait mask), duplicate MD5/pHash guard, and stale image_clean cleanup.
  Activate whenever working on Stage 5/6 prompts, images, thumbnails, or image_flow extension.
---

# Stage 6 Images, Google Flow & Watermark Runbook

## 1. Stage 6 4-Step Workflow (in `ProjectWorkbench.tsx`)
1. **Quick-Open Files:** Open `script`, `image_prompts`, or `src/` via `POST /api/projects/{slug}/open-prompts?kind=prompts|script|hook_video`.
2. **Image Gen Mode (`image_gen_mode`):**
   - `manual_flow` *(default, highest quality)*: Load `src/image_prompts_<slug>.txt` into `image_flow` Chrome/Edge extension (`16:9` for YouTube, `9:16` for 3D vertical).
   - `cloudflare`: 8-thread FLUX.1-schnell (`steps=4`, `_pad_square_to_16_9()`, multi-account 429 failover).
3. **MANDATORY 3–6 Hook Video Clips (`0:00–0:30`):** Auto-exported at the end of Stage 5 to `src/hook_video_prompts_<slug>.txt` (also re-exportable via `POST /api/projects/{slug}/export-hook-video-prompts`) for Google Flow Veo Image-to-Video (`16:9 · 4–5s/clip`). Stage 7 Sync Harness **hard-blocks** long-form builds (`>=3` min) that have `< 3` `.mp4` Hook/Motion clips in `src/image/`.
4. **Sync & Build:** Watch `Downloads/<slug>/`, separate `[THUMB01]`–`[THUMB04]` into `src/thumbnails/`, accept both `001-[MMSS]` and `001_[MMSS]`.

## 2. Pre-Build Image Hygiene (Critical Gotchas)
- **Always delete stale `src/image_clean/`** whenever replacing/upgrading images or re-running Stages 3–5 (prevents old v1 slides from mixing with new timestamps).
- **Pre-Build Sanitizer (`_sanitize_raw_image_folder` in `step_build.py`):** Auto-deduplicates same-serial files (`.mp4` > `.webp`/`.png` > `.jpg`), reconciles `[MMSS]` filenames when counts match, and purges stale `src/image_clean/`.
- **Check `md5_duplicates` & Visual Contact Sheet:** Google Flow bulk downloads can silently duplicate bytes at a fixed offset (`+7` slots) or shift slots by ±1. Always inspect `out/contact_sheet.png` and `run_prebuild_image_guard()` before final upload.
- **Idempotent `[MMSS]`-First Supplement Merge (`merge_supplement_folder` in `image_flow_bridge.py`, from `#094`):** NEVER blindly `zip(supp_files, missing_nums)` on timestamped Flow files — re-merging the same `Downloads\<slug>-bosung` folder while downloading (or when `image_flow` emits duplicate serials like `052-[0341]` & `052-[0344]`) previously copied `001..052` twice onto `053..104`, shifted later scenes by `+52` slots, and spilled scenes into `src/thumbnails/` so UI falsely reported `182/182`. `merge_supplement_folder()` now matches **1) `[THUMBxx]`/`[STHUMBxx]` → 2) exact `[MMSS]` timestamp → 3) untagged positional fallback**, skips existing MD5/filled slots, and never spills scene slides into thumbnails. Also rebuild `StudioRenderVideoAI.exe` after closing the Desktop app so the running `.exe` picks up backend fixes!
- **Watermark Removal (`engine/clean_watermarks.py`):** Handles Gemini 4-point star (including near bright outlines + uniform long-edge scaling for 9:16 portraits) AND subtle bright-background `"AI"` pills.

## 3. `image_flow` Extension (`D:\youtube-claude\image_flow\`)
- Validate edits with `node --check background.js sidepanel.js content.js` (`background.js` auto-reloads within ~6s).
- Folder input element is `els.folder` (never `els.folderName`). Preserve `THUMB01-`..`THUMB04-` prefixes without `padStart`.
- Reject `<250KB` Character Sheet thumbnails when `ref_images` present; never search `document` for `+` in `r.left < 240` sidebar.
- Keep `browser=chrome|edge` polling isolation and `10-min` `limitedCooldownUntil` on `report-limit`.
