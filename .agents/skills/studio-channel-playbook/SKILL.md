---
name: studio-channel-playbook
description: >-
  Canonical YouTube channel profiles, voice locks, word counts, Topic Cluster strategy,
  thumbnail rules (>40% text, top margin, empty bottom-right), @VeKhoaHoc 2-3 min Shorts
  strategy, 11-15h early Scheduled upload timing, and Global 15 Auto-Localization for all
  7 Studio Render Video AI channels (Daily Why, Chronicles of Empires, History Unpacked,
  ES, DE, PT-BR, JA). Activate before scripting, titling, designing thumbnails, or uploading.
---

# Studio Channel Playbook (7 Channels & Growth Rules)

## 1. Canonical Channel Profiles & Strict Voice Locks
| Channel | Profile ID | Lang | Voice Lock (Edge-TTS Pro) | Long-Form Target | Mascot / Host |
|---|---|---|---|---|---|
| **Daily Why (`@DailyWhy-study`)** | `vi_short_edutainment` | `vi` | `vi-VN-NamMinhNeural` *(strict single-voice)* | **1,800–2,200w** (`>=8:00`) | Fixed chalk-white red-hair glasses mascot + 35–45% host-free |
| **Chronicles of Empires (`@ChroniclesOfEmpiresUS`)** | `capital_chronicles` | `en` | `en-US-ChristopherNeural` *(documentary)* | **1,600–1,800w** (`>=8:00`) | **NO mascot** — editorial 2D business/finance charts |
| **History Unpacked (`@HistoryUnpackedLab`)** | `en_history_survival` | `en` | `en-US-AndrewNeural` *(witty survival)* | **1,600–1,800w** (`>=8:00`) | Keep recurring survival narrator (`"YOU"` POV) |
| **Crónicas Ocultas (`@CronicasOcultasES`)** | `cronicas_ocultas` | `es` | `es-ES-AlvaroNeural` | 1,550–1,800w (`>=8:00`) | No mascot — hidden history & geography |
| **Chroniken des Versagens (DE)** | `de_chroniken` | `de` | `de-DE-ConradNeural` | 1,600–1,800w (`>=8:00`) | No mascot — engineering & financial collapses |
| **Mente Oculta BR (PT-BR)** | `pt_mente_oculta` | `pt` | `pt-BR-AntonioNeural` | 1,600–1,800w (`>=8:00`) | Psychology & brain mysteries |
| **機械と歴史の謎 (JP)** | `ja_yukkuri_tech` | `ja` | `ja-JP-KeitaNeural` | 1,400–1,800w (`>=8:00`) | Ancient tech & mechanics (Yukkuri style) |

> **Batch-Creation Integrity Lock (MUST MATCH):** Every project created via UI or script MUST lock `channel_profile`, `master_prompt_id`, `master_prompt_text` (e.g. `data/capital_chronicles_master_prompt.md`), `tts_engine="edge_tts_pro"`, `voice_name`, and `category` **together**. Never inherit `en_history_survival` into a no-host channel (`capital_chronicles`, `cronicas_ocultas`, `de_chroniken`).

## 2. Mandatory Cross-Channel Content Rules
1. **NEVER hardcode runtime** (`"trong 11 phút"`, `"in the next 10 minutes"`) in scripts, hooks, or Shorts titles.
2. **Always hit `>= 8:00` min** actual audio via real evidence + 3–5 escalating Open Loops (unlocks YouTube mid-roll ads).
3. **Topic Cluster Strategy (10 videos/cluster):** Lock tightly into clusters (e.g. Daily Why: **Rubik + Chess**; History Unpacked: **Extreme Ancient Survival**; Chronicles: **Billion-Dollar Corporate Collapses**). Use `cluster_next_topic` (End-Screen Bridge) in `NewProjectView` to weave a natural closing tease into the next cluster episode.
4. **Titles (`<= 65` chars):** Max 1–2 ALL-CAPS words, curiosity-gap / paradox / concrete number, honest to script, never repeat the Short title verbatim.
5. **Thumbnails (`[THUMB01]`–`[THUMB04]`):**
   - **2–4 ultra-short words** occupying **`>40%` of frame area** (for `>58%` mobile viewers).
   - **Generous top margin** (zero clipped top letters) + **completely empty bottom-right corner** (YouTube duration badge).
   - Daily Why 4 angles: `#01` `@VeKhoaHoc` pure white `#FFFFFF` bold black/red; `#02` editorial white with faint formulas; `#03` `@animvn` pure black `#0B0D12` Before→After; `#04` Daily Why mascot extreme reaction.
6. **Metadata Hygiene:** **0 emojis** in `description`, chapters, and `pinned_comment`; `pinned_comment` = 1 open-ended question (`?`, `<= 16` words); `hashtags` = 5–8 single-token `#tags` with zero spaces; sync real **Chapters** from `out/output.srt` after build.

## 3. Shorts Strategy (`#053` Gold Standard · Native 9:16 Multi-Short ONLY)
- **HARD RULE — NO MORE 16:9 CROPPED/LETTERBOXED SHORTS:** **NEVER** generate or upload Shorts cropped from the 16:9 main video with cream top/bottom bars. **EVERY Short MUST be Native Full-Screen `9:16` (`1080×1920`)** rendered from dedicated vertical `9:16` images/clips (`src/short_0X_images/`).
- **Gold Standard Reference (`#053` `nNo3EpjCL54` — Sleep 90-Minute Cycle):** Every Daily Why video/Short MUST deliver **concrete, memorable "Aha!" mechanisms** with vivid physical metaphors (NOT hollow image slideshows, and **NEVER 3D hand-twist tutorials** like step-by-step Rubik moves with static 2D AI images).
- **NEVER** upload random 30–50s off-niche Shorts on a new Level-0 channel (destroys long-form audience targeting).
- **Multi-Short Funnel (2–3 Shorts per Long Video) + Native Full-Screen `9:16`:**
  - Extract **2–3 distinct self-contained "Aha!" cases** (`60–150s` each) from 1 long video (exported via `POST /api/projects/{slug}/shorts/export-native-prompts` → `src/short_01_prompts_*.txt`, `short_02_prompts_*.txt`, ...).
  - Generate dedicated **vertical `9:16` full-bleed images** (~20–30 per Short) and render via `POST /api/projects/{slug}/shorts/build-native` (**100% full-screen `1080×1920`**, zero cream letterbox bars!), published spaced out (`+24h`, `+72h`, `+5d`) after the main long-form video, all pointing `Related Video` back to the main video + **`Global 15`** enabled.
- **US Channels:** 45–55s climax funnel Shorts published 48h after main video with `Related Video` linked.
- **Shorts 9:16 Thumbnail Gotcha (CRITICAL):** YouTube Data API v3 `thumbnails.set` only updates the legacy 16:9 slot and **does NOT update the 9:16 Shorts cover** in YouTube Studio. After uploading any Short via API, ALWAYS attach `out/short_thumbnail_*.png` via YouTube Studio (`studio.youtube.com/video/<id>/edit` → `Hình thu nhỏ` `#file-loader` → `Lưu`, e.g. via `browsermcp`).

## 4. Upload Schedule & `Global 15` Auto-Localization
- Always use **`Scheduled` (Hẹn giờ)** uploaded **11–15 hours (or 1–2 days) early** — never `Private` manual flip.
- Target publish times (converted to **VN time UTC+7**):
  - **VN (`Daily Why`):** `18:30 – 19:00` VN
  - **US (`Chronicles`, `History Unpacked`):** `05:00 – 06:30` sáng VN (`~17:00–18:30 EST`)
  - **JP:** `16:30 – 17:00` VN (`18:30–19:00 JST`)
  - **DE:** `00:00 – 01:00` đêm VN (or `18:30` VN = German lunch)
  - **ES / LATAM:** `20:00 – 22:00` VN | **BR:** `04:30` sáng VN
- Select **`Global 15`** (includes `en, es, pt, fr, de, it, vi, id, th, ko, ja, hi, ar, tr, fil`) in the Upload panel + enable **Auto-Dubbing** in YouTube Studio.

## 7. Native Full-Screen 9:16 Multi-Short Standard (Permanent Rule)
- **NO MORE 16:9 Cropped/Letterboxed Shorts:** Stage 7 strictly builds the 16:9 main video (`output.mp4`). Stage 8 (`shorts`) NEVER crops/letterboxes 16:9 frames onto beige bars — every Short is built **100% Native Full-Screen `1080×1920` (`9:16`)** from dedicated vertical Flow images.
- **1–3 Independent Shorts per Video (`#053` Gold Standard):** Each Short isolates **1 concrete mechanism / memorable "Aha!" case** (`< 4m → 1 Short`, `4–8m → 2 Shorts`, `>= 8m → 3 Shorts`), staggered at `18:30 VN` (`+1d / +3d / +5d` after main video, zero overlapping days).
- **Bundled `+2` Vertical Thumbnails:** Every Native Short prompt pack (`src/short_XX_prompts_<slug>.txt`) automatically appends `[THUMB01]` & `[THUMB02]` (`9:16`) at the end. Download slides + thumbnails into the same `Downloads/<slug>-short-0X/` folder — `build_native_vertical_short()` auto-cleans watermarks and separates `[THUMBxx]` into `out/short_XX_thumb_01.png..`.
- **YouTube Shorts Cover Upload:** Always set the vertical `9:16` cover in YouTube Studio (`#file-loader` on `studio.youtube.com/video/<id>/edit`) because Data API v3 `thumbnails.set` does not reliably update Shorts covers.

## 8. Hybrid 30% Remotion + Editorial Motion Cards Standard (`backend/services/hybrid_motion.py`)
- **Daily Why 16:9 (`28–30%` Motion Cards + `70%` Flow AI):**
  - Bright neo-brutalist palette matching `DailyWhyFormulaCard.tsx` (`#F5F1E6` dot-grid cream, white card with `7px` `#18181B` border & hard ink shadow, `Segoe UI Bold` 100% Vietnamese diacritics, smooth `zoompan` + `0.22s` `fade-in`).
  - Script-driven selection (0 random): `BIG_NUMBER` → `VS_SPLIT` → `TIMELINE` → `VERDICT_QUOTE` (`<= 12` words). Never replace slide 1 (`00:00`), max `2` consecutive cards.
  - Stage 5 (`step_prompts.py`) auto-exports `src/image_prompts_hybrid70_<slug>.txt` so creators only render ~70% Flow images.
- **Daily Why `9:16` Shorts (`20–25%` Vertical Motion Cards via `apply_hybrid_25_to_short_dir`):**
  - Supported cleanly at `1080×1920` with the **bottom 24% kept empty** for burned ASS captions, never replacing slide 1 (`00:00` hook), max `1` card consecutive (no 2 cards back-to-back).
