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

## 3. Shorts Strategy (`@VeKhoaHoc` Model vs Level-0 Trap)
- **NEVER** upload random 30–50s off-niche Shorts on a new Level-0 channel (destroys long-form audience targeting).
- **Daily Why (`full_3m`):** Upload **2–3 min self-contained Shorts** locked 100% to the same Topic Cluster (Rubik/Chess), published **24–48h AFTER** the main long-form video, with **`Related Video`** linked + **`Global 15`** enabled.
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
