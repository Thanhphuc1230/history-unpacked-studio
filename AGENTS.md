# AGENTS.md — Studio Render Video AI (`studio-app`)

> **Read this file first in any new conversation.** It gives a complete, fast-to-scan map of the entire project, pipeline, optimizations, gotchas, and build/test workflow so you can work immediately without scanning the whole repo.

---

## 1. Project Overview
- **Product:** **Studio Render Video AI** — 100% standalone Windows desktop application (`.exe`) that automates end-to-end YouTube educational doodle video production (English & Vietnamese).
- **Repo:** `https://github.com/Thanhphuc1230/history-unpacked-studio` (branch `main`), located at `D:\youtube-claude\History-Unpacked\studio-app\`.
- **Companion Extension:** `D:\youtube-claude\h2dev_flow\` (Chrome/Edge sidepanel extension for Google Flow / Nano Banana 2.1 bulk image downloads into `C:\Users\Dell\Downloads\<flow_folder_name>\`).
- **Tech Stack:**
  - **Backend:** FastAPI + WebSockets + Python 3.14 (`.venv`), packaged via PyInstaller (`StudioRenderVideoAI.spec`, `launcher.py`) + `pywebview` (WebView2 native window with `text_select=True`).
  - **Frontend:** React 18 + TypeScript + Vite + Tailwind CSS (`frontend/`), bundled into `frontend/dist` and served by FastAPI.
  - **Bundled Engine:** `engine/` (`build_video.py`, `clean_watermarks.py`, `gemini_watermark_mask.npy`, `engine/qa/*.py`) executed **in-process** via `backend/engine_runner.py` (`runpy.run_path`) so frozen `.exe` never relies on `sys.executable`.
- **Persistent User Data:**
  - Settings, API keys, cache & memory: `C:\Users\Dell\AppData\Roaming\HistoryUnpackedStudio\` (`studio_settings.json`, `completed_topics.json`, `channel_memory.json`, `ai_cache/`). **NEVER print, log, or commit API keys.**
  - Projects root: `D:\youtube-claude\History-Unpacked\studio-app\projects\` (each folder is auto-numbered `001-<slug>`, `002-<slug>`, ..., `013-<slug>` in kebab-case).

---

## 2. 10-Stage Pipeline (+ Script QA & YouTube Upload Tracker)
Managed by `backend/pipeline/orchestrator.py` (`PipelineOrchestrator`), persisted atomically (`tmp` → `os.replace`) in `<project>/pipeline_state.json`:

| Stage | ID | File | What it does |
|---|---|---|---|
| **1. Topic** | `topics` | `backend/pipeline/step_topics.py` | Generates 5 viral EN/VI topic ideas (with ALL-CAPS power words), excludes `completed_topics.json`, creates kebab-case ASCII slug + `001-` sequential prefix. |
| **2. Script** | `script` | `backend/pipeline/step_script.py` | **Option 1:** 2-Pass **Witty Spoken Storytelling** AI Script (EN *Casually Explained* & VI *Vui Vẻ* cold-open, bait-and-switch comedy, `?`/`!`/`...` prosody cues, auto duration-to-word calibration: VI `~245–280 w/min`, EN `~170–195 w/min`) + Auto-Expansion QA Guard + Gate 1 QA. Optional **Pause after Stage 2**. **Option 2:** User imports script (paste or `.txt`) → skips AI, jumps straight to Stage 3. |
| **2.5. Script QA** | `script_qa` | `backend/pipeline/step_script_qa.py` | Dual-AI Script QA Gate (`qa_critic` Groq 50 pts + `seo_optimizer` OpenRouter `:free` 50 pts). Flags `< 80/100` as `Needs Polish`, auto-extracts `learned_rules` into `channel_memory`, offers `Apply New Hook` / `Re-run Pass 2`. |
| **3. Voice** | `voice` | `backend/pipeline/step_voice.py` | Multi-engine TTS: **Dynamic Edge-TTS Pro** (`edge_tts_pro.py` — expressive EN & VI comedic prosody with `...` punchline splitting, pitch/rate contrast, deadpan markers, anti-`1006` `Semaphore(4)`), **Gemini 3.8 Interactions TTS** (`gemini-3.8-flash-tts`, `gemini_client.py`), **VieNeu v4** (`vieneu_tts.py`), with auto-fallback on 429/503/timeout. |
| **4. Align** | `align` | `backend/pipeline/step_align.py` | **Zero-Whisper Fast Path (0.05s)** when `voice.edge_timings.json` exists from Edge-TTS Pro; otherwise local `faster-whisper` (`tiny`/`tiny.en` on CPU, `batch_size=16`, FFmpeg 16kHz PCM decode) force-aligned to ground-truth script → `src/timestamped_script_<slug>.txt` + 100% clean `out/output.srt` + `out/output.mp4.transcript.json`. |
| **5. Prompts** | `prompts` | `backend/pipeline/step_prompts.py` | Parallel `ThreadPoolExecutor(max_workers=6)` generates 16:9 **Comedy Comic-Panel** doodle prompts (batches of 20, `temp=0.68`, literal visual puns, meme expressions, zero academic/chart filler) + `[THUMB01]` & `[THUMB02]` **concurrently** with distilled Visual DNA & Flow safety sanitizer → `src/image_prompts_<slug>.txt`. |
| **6. Images** | `images` | `backend/providers/h2dev_bridge.py` | Watches `Downloads/<flow_folder_name>/`, separates `[THUMBxx]` into `src/thumbnails/`, accepts both `001-[MMSS]` and `001_[MMSS]`. UI provides **missing-range detector**, **1-click Export Missing Prompts**, **1-click Merge Supplement Folder**, and **Thumbnail Gallery + Lightbox**. |
| **7. Build** | `build` | `backend/pipeline/step_build.py` + `engine/` | 1) Thumbnails (`1280x720`, `<2MB`) → 2) `clean_watermarks.py` → 3) Gate 2 `check_images.py` + `build_video.py --lint` → 4) `build_video.py` 1080p `bt709` `-14 LUFS` MP4 (auto-fallback `h264_qsv` → `libx264`; **preserves Stage 4's clean `output.srt`**) → 5) `ffprobe` + `-vn` LUFS check. |
| **8. Short** | `shorts` | `backend/pipeline/step_shorts.py` | **Runs IN PARALLEL with Stage 9** right after Stage 7. Selects best 35–55s hook/twist clip, renders 1080×1920 9:16 vertical Short with burned ASS captions. |
| **9. QA & SEO** | `audit_meta` | `backend/pipeline/step_audit_meta.py` | **Runs IN PARALLEL with Stage 8.** Gate 4 Pacing (`analyze_video_pacing.py`) + Gate 5 **100-Point Rubric** (Hook `/25` + Script `/20` by AI; **Pacing `/20`, Audio `/15`, Tech & SRT `/20` computed deterministically in Python**) + Viral YouTube SEO metadata + `qa_report.md` + Channel Memory update. |
| **10. YouTube** | `uploaded_to_youtube` | `App.tsx` / `PipelineStrip.tsx` | Toggleable `done` badge for tracking uploaded videos + 1-click `YT Studio` shortcut. |

---

## 3. Key Optimizations Already Implemented (Do Not Regress!)
- **AI Token, Cost & Resilience Optimization:** `token_optimizer.py` distills both EN & VI Master Prompts by stage (66–75% token reduction) + `diskcache` SQLite (`ai_cache.py`) + `channel_memory.py`. `ai_router.py` auto-retries `504 DEADLINE_EXCEEDED` (dropping `thinking_config` on retry) and falls back across live Gemini 3.x models (`gemini-3.8-flash` → `gemini-3.7-flash` → `gemini-3.5-flash` → `gemini-3.5-flash-lite` → `gemini-2.5-flash`).
- **Stage 3 (Voice — Expressive Edge-TTS Pro):** Both EN & VI split mid-sentence `...` into setup + `0.30s` comedic pause + tonal flip (`-5Hz` deadpan / `+6–7Hz` question/exclamation), apply alternating cadence + deadpan markers, micro-batch neutral beats (`<=240–260` chars), use `Semaphore(4)` + `0.08s` stagger (prevents Microsoft `1006` rate limits), trim dead lead/trail padding (`0.025s`/`0.045s`) + bright `3.2kHz` vocal presence EQ, and write `voice.edge_timings.json`. Gemini TTS uses `max_workers=4`.
- **Stage 4 (Align):** Edge-TTS Pro uses **Zero-Whisper exact timing (`~0.05s`)**; non-Edge audio uses `tiny`/`tiny.en` on CPU with `batch_size=16` + live `%` progress.
- **Stage 5 (Prompts):** `max_workers=6` + `[THUMB01]/[THUMB02]` generated in the same parallel pool.
- **Stage 7 (Build):**
  - `build_video.py` uses a `3.0×` oversampled canvas (`5760×3240` for 1080p) for `zoompan` — NEVER drop `oversample` down to `1.1×` (`2112×1188`), because `zoompan` truncates `x/y` to integer pixels and `1.1×` causes visible `~1px` staircase jitter ("run run") on thin doodle outlines (`3.0×` reduces step variance `5.5×`). Similarly, `step_shorts.py` uses `3192×1800` (`3.0×` of `1064×600`) with a smooth cosine curve `0.5-0.5*cos(...)`.
  - `clean_watermarks.py` uses `ThreadPoolExecutor` + mtime skip cache + outline-immune Gemini star detector (3-tier check: `diff/corr` + high-diff + core-vs-bg median).
  - `verify_ffprobe_metadata()` uses **`-vn`** for `ebur128` LUFS (~4.7s instead of ~45s).
  - Preserves Stage 4's clean ground-truth `out/output.srt` (does NOT pass `--srt` when valid `output.srt` already exists).
  - Auto-fallback `--encoder auto` → `--encoder libx264` if Intel HD 5500 `h264_qsv` throws `Invalid FrameType:0`.
- **Stage 8 + 9:** Run **concurrently** (`ThreadPoolExecutor(max_workers=2)`). Short background blur downscales to `270×480` → `boxblur=6:2` → upscales `1080×1920` (16× faster, identical bokeh). `analyze_video_pacing.py` uses **`-vn`** for `silencedetect` (~4.8s).
- **Crash Safety & UX:** Atomic `pipeline_state.json` writes + auto-recovery from 0-byte state; `text_select=True` in `pywebview` + global `user-select: text`; live `%` + `mm:ss` timer + Web Audio completion chime; Sidebar search & status filters; inline `.srt` editor; custom `assets/app_icon.ico`.

---

## 4. Important Files & Directories Map
- **Backend entry & API:** `backend/main.py`, `backend/models.py`, `backend/config.py`, `backend/engine_runner.py`
- **Pipeline stages:** `backend/pipeline/orchestrator.py`, `step_topics.py`, `step_script.py`, `step_script_qa.py`, `step_voice.py`, `step_align.py`, `step_prompts.py`, `step_build.py`, `step_shorts.py`, `step_audit_meta.py`
- **Services:** `backend/services/llm_router.py`, `youtube_uploader.py`, `sheets_sync.py`, `browser_helper.py`, `character_cast.py`, `character_voices.py`, `series_importer.py`, `series_studio.py`
- **Providers:** `backend/providers/ai_router.py`, `gemini_client.py`, `edge_tts_pro.py`, `vieneu_tts.py`, `h2dev_bridge.py`, `token_optimizer.py`, `ai_cache.py`, `channel_memory.py`
- **Master Prompts (Default):** `data/default_master_prompt.md` (EN — witty spoken comedy + comic-panel visual gags), `data/everyday_education_vi_master_prompt.md` (VI — văn nói dí dỏm kiểu Vui Vẻ + truyện tranh meme). Both auto-calibrate word count when the title specifies a duration (e.g. `"in 6 minutes"` / `"trong 6 phút"`).
- **Frontend:** `frontend/src/App.tsx`, `api.ts`, `types.ts`, `i18n.ts`, `index.css`, `components/{NewProjectView,PipelineStrip,ProjectWorkbench,CharacterCastPanel,SettingsView,OnboardingModal}.tsx`
- **Tests:** `tests/test_studio.py` (**23 unit tests**).
- **Packaging:** `StudioRenderVideoAI.spec`, `build_exe.bat`, `launcher.py`, `assets/app_icon.ico`.

---

## 5. Known Gotchas & Lessons Learned
1. **PyInstaller `--windowed` (`console=False`):** `sys.stdout`/`sys.stderr` can be `None` — `backend/main.py` redirects them to `os.devnull` and passes `log_config=None` to `uvicorn`.
2. **PyInstaller `frontend_dist` sync:** After `cmd /c build_exe.bat`, verify `dist\StudioRenderVideoAI\_internal\frontend_dist\assets\` has both `.js` and `.css` (or `Copy-Item frontend\dist\* ...\_internal\frontend_dist\ -Recurse -Force`) to prevent stale-hash misses.
3. **`faster-whisper` + PyAV 19:** Always decode audio via FFmpeg 16kHz float32 PCM (`_decode_audio_16k_float32`) before calling `transcribe()`.
4. **Hardware Machine Context:** Windows 10, 4-core CPU, Intel HD Graphics 5500 (`h264_qsv` works for Shorts/short clips; long static concat can hit `Invalid FrameType:0` → auto-falls back to `libx264`), NVIDIA GT 920M (no `h264_nvenc`).
5. **QA Auditor Negative-Number Hallucination:** LLMs misread `-14.4 LUFS` vs `-16..-13`. Always keep Pacing, Audio, and Tech scores **deterministic in Python** (`step_audit_meta.py`).
6. **File Naming Compatibility:** Both `001-[MMSS]` (new hyphenated `h2dev_flow`) and `001_[MMSS]` (legacy) are supported across `h2dev_bridge.py`, `build_video.py`, and `analyze_video_pacing.py`.
7. **Editorial & Educational Tone Guardrails (from `#013`):**
   - Never overpromise (`"Tất cả"`, `"Trọn bộ"`) when covering a finite list — use exact counts (e.g. `"7 Chiêu ... Phổ Biến Nhất"`).
   - Add nuance distinguishing normal human reactions vs repeated manipulation/control patterns; avoid mental-illness slurs/jokes (`tâm thần`, `khối u`, `lò sát sinh`, `ác ma`); always include a practical actionable takeaway at the end.
   - For multi-item educational videos, include **1 Master Roadmap Board** early + **Chapter Pointer slides** (character pointing at the highlighted box `1..N`) before each section, and reuse the Master Board during the recap.
8. **Google Flow / `h2dev_flow` Duplicate & Slot-Shift Guard (from `#013`):**
   - Bulk Flow downloads can silently duplicate one image's exact bytes into another slot and shift subsequent images by ±1 slot.
   - **Always verify before rendering:** check for **duplicate byte sizes** across `src/image/` AND generate a quick visual **contact sheet** (`PIL` grid) for new/reused batches to catch shifted slots, mismatched reused images, or Vietnamese diacritic typos (`7 CHIỀU` vs `7 CHIÊU`, `CẮT RĂNG` vs `CẮN RĂNG`) before running Stage 7.
9. **Prompt Text & Opposite-Meaning Guard (from `#013`):**
   - Avoid putting `no English text` on prompts that intentionally display English psychological terms (e.g., `GASLIGHTING`, `LOVE BOMBING`, `GUILT TRIP`) on a whiteboard.
   - When a scene doesn't need text (e.g., unpaid debt, exhausted/anxious seeking therapy), explicitly specify `no text, no words, no letters, all signs blank` so Imagen never invents opposite-meaning Vietnamese signs like `"+500.000đ Đã nhận tiền!"` or `"KẾT QUẢ: SỨC KHỎE TỐT!"`.
10. **Stale `src/image_clean/` & `Downloads` Archive Cleanup (from `#013`):**
   - When upgrading/replacing images in an existing project, **always delete `src/image_clean/`** before Stage 7 (otherwise old v1 cleaned images linger and trigger `Non-increasing timestamp` / count-mismatch errors in `check_images.py` & `build_video.py --lint`), and archive old v1 files out of `Downloads/<slug>/` + `src/image_prompts*.txt` so `glob("image_prompts*.txt")` matches only the active file.
11. **Subtle `"AI"` Pill Watermarks on Bright Backgrounds (from `#013`):**
   - On cream/white backgrounds, the `"AI"` corner badge has a bright white pill (`p85_diff ≈ +9`) with dark gray text (`p10_dark ≈ 78`, `inner_std ≈ 35`), which cancel out in `mean_diff`. Fixed permanently in `engine/clean_watermarks.py` (`f9439df`).
12. **Gemini API Model Availability & Multi-Key Pool (from `#013`):**
   - New Google AI Studio keys return `404` for `gemini-3-flash-preview` / `gemini-2.5-flash-lite`; `GEMINI_FALLBACK_MODELS` is locked to `("gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash")` with round-robin + instant `429` failover across multiple keys.
13. **YouTube Shorts Quality & Safe-Zone Guardrails (`step_shorts.py`, from `#001`, `#003`, `#007`):**
   - **Clean Sentence Boundaries:** Both `start_sec` and `end_sec` MUST start and end on complete sentences — never cut mid-phrase at 0:00 or before the CTA.
   - **No Clipped Headlines or Captions:** Top banner headlines > 26 chars are auto-wrapped into `<= 2` balanced lines (`_wrap_ass_headline`, `54px`, `MarginL/R=80`); captions use `48px`, `MarginL/R=85`, `MarginV=430` (above Shorts bottom UI), `max_words=7`, `max_chars=36`.
   - **Sketchbook 9:16 Canvas + Motion:** Always render on `#F5F1E6` cream canvas with crisp `1064×600` framed art + 4% `zoompan` (never muddy blurred bars that shrink on-screen text).
   - **Language- & Topic-Matched Post-Sentence CTA:** Match CTA text & Edge-TTS voice to EN vs VI and general vs manipulation-tactics topics, and play the CTA tail *after* the final sentence completes so it never overlaps captions.
   - **100% Same-Niche & 3-Second Hook Rule (Loop > 100%):** Every Short MUST be clipped strictly from the exact full video's core topic/turning point (e.g., Blockbuster rejecting Netflix for $50M). Seconds `0–3` MUST hit with a shocking number or paradox immediately (no greetings, no intro logo), paired with a bold 3–6 word headline and fast 2–3s visual pacing to maximize Loop > 100%.
   - **SRT Proper-Noun Check:** Fix any Whisper proper-noun misrecognitions in `out/output.srt` (e.g., `real tear` → `real terror`, `El Cidron` → `El Sidrón`, `our lineage`) before rendering Shorts.
14. **Gemini Star Near Bright Objects/Outlines & Scientific Proper-Noun TTS (`#005`):**
   - `engine/clean_watermarks.py`: `detect_gemini_star` includes `(core_diff > 15.0 and corr > 0.02)` so stars next to bright objects/thick outlines are still caught; always delete stale `src/image_clean/` before re-cleaning.
   - `backend/providers/edge_tts_pro.py`: `_has_scientific_proper_noun` slows sentences containing Latin/scientific creature names (e.g. `Jaekelopterus`, `Meganeura`, `Arthropleura`, `Dunkleosteus`, `Anomalocaris`) to `+2%` (`+1Hz`, `0.26s` pause) instead of `+13%` so syllables are never swallowed.
15. **Sequential Project Numbering:**
   - Ensure every project folder in `projects/` has a `001-`..`NNN-` prefix matching `pipeline_state.json["slug"]` so it displays its `#NNN` badge cleanly in the sidebar.
16. **Multi-AI Router (`LLMRouter`) & `GeminiClient` Signature Gotchas (Must Not Regress):**
   - `GeminiKeyPool` only exposes `ordered_keys(keys)` and `mark_rate_limited(key)` — NEVER call nonexistent `has_available_key` / `acquire_key`.
   - `GeminiClient.generate_text(prompt, *, model, system_instruction, temperature)` does NOT accept `thinking` or `json_mode` kwargs; use `GeminiClient.generate_json(...)` for JSON mode.
   - Direct Mistral (`api.mistral.ai`) requires billing (`402`) and `mistralai/mistral-small-3.1-24b-instruct:free` on OpenRouter returns `404`. Route `seo_optimizer` & `:free` fallback through `openrouter/free` → `google/gemma-4-26b-a4b-it:free` → `google/gemma-4-31b-it:free` → `nvidia/nemotron-3-ultra-550b-a55b:free` → Groq → Gemini, and strip `<think>...</think>` tags before `json.loads()`.
17. **Natural Pinned Comments, Zero AI-Giveaway Emojis, TikTok Full 9:16 & Publish Checklist:**
   - Pinned first comments (`pinned_comment` in `youtube_metadata.json` & `short_metadata.json`) AND video descriptions / chapter headers (`description`, `MỤC LỤC`) MUST use **0 emojis / 0 icons** (plain human text only — NEVER use AI-giveaway icons like `🧠🔥⏱️👍😂🚀✨💡📌`) and **zero AI clichés** (ban `"It blows my mind"`, `"Makes you wonder"`, `"Do you ever feel"`, `"Watch the full video linked below to see"`, `"Ai trong các bạn"`, `"Vào xem cùng mình"`), passing `_qa_evaluate_pinned_comments` + `_strip_excess_emojis(..., max_emojis=0)`. Main video `pinned_comment` MUST be **one open-ended question (`?`, <= 16 words)** inviting viewer replies (never a statement or like/subscribe call).
   - `generate_tiktok_full_video` exports the entire `out/output.mp4` into `out/tiktok_full.mp4` (`1080×1920`, `bt709`, burned ASS captions) when `generate_tiktok=True` or triggered on demand.
   - `publish_checklist` tracks 8 deliverable states (`in_review`, `uploaded_main`, `uploaded_short`, `uploaded_tiktok`, `commented_main`, `commented_short`, `commented_tiktok`, `needs_check`) and is filterable in the sidebar's compact multi-select filter popover alongside EN/VI language filters.
18. **Zero-Jitter `zoompan` Motion Rule (Never Regress):**
   - Never run FFmpeg `zoompan` on a `1.1×` canvas (`2112×1188` in `build_video.py` or `1134×638` in `step_shorts.py`) or with `-loop 1` + `abs(sin(...))` reversals. Always oversample `3.0×` (`5760×3240` for 1080p, `3192×1800` for Shorts `1064×600`) so `zoompan`'s integer `x/y` truncation stays sub-pixel (`<= 0.33px`) with zero shaky/jittery outlines.
19. **Image Context-Mismatch & Format Role Guard (`#005`):**
   - Never ship a video with `[Image Guard] Duplicate MD5` warnings on key story beats — inspect flagged slots against `image_prompts_*.txt` and regenerate any mismatched/duplicated frames before final render.
   - Shorts (`short_promo.mp4`) must start at `0.0s` (or a complete opening sentence, never mid-hook like `5.0s`); `tiktok_full.mp4` (> 3 min 9:16) is strictly for TikTok, whereas YouTube main episodes must always be 16:9 (`output.mp4`).
20. **`script_qa` Rhythm & 4-Thumbnail Prompt Check (`#011`):**
   - If `script_qa` scores `<= 80` (especially `spoken_rhythm < 18/25` due to >22-word textbook sentences, dry academic citations, or sparse `?`/`!`/`...` prosody cues), polish the script into punchy 8–16 word spoken beats within the profile's `target_range` and re-run `script_qa` + `voice` + `align` + `prompts` **before** downloading Flow images.
   - Always verify `src/image_prompts_*.txt` includes all **4 thumbnail prompts (`[THUMB01]`–`[THUMB04]`)** (legacy runs only generated 2).
   - **Pre-Upload Duplicate & Metadata Check (`#011`):** `h2dev_flow` batch downloads can silently duplicate images at a fixed offset (e.g. `+7` slots apart, causing `dup_hashes=16`). Always check `run_prebuild_image_guard()` for `md5_duplicates` (especially in `0:00–0:30` / Short range) and verify `youtube_metadata.json` `description` has clean line-broken Chapters (no mid-word truncation) and no duplicate hashtags before uploading.
20. **Gate 5 High-Score Guardrails — Dead-Air, Scene Holds & 0–30s Hook (`#001`):**
   - **Zero Dead-Air (`>= 1.2s`) & Max `<= 5` Holds `> 8.0s`:** Always use `edge_tts_pro` (with lead/trail silence trim) so `dead_air >= 1.2s` stays near `0`, and keep visual beats spaced `<= 6–7s` (never let >5 slides hold `> 8.0s` or Gate 5 deducts up to 26 pts across Pacing + Audio).
   - **0–30s Curiosity-Gap Hook & Punchy CTR Title:** Never open with 30s of bleak exposition without a sharp question or paradox, and never ship a purely descriptive title lacking a curiosity gap.
21. **App ↔ `h2dev_flow` Bridge & Multi-Chrome Profile Rotation Gotchas:**
   - In `D:\youtube-claude\h2dev_flow\sidepanel.js`, the folder input element is `els.folder` (NEVER `els.folderName`), and `buildFilename` must preserve `THUMB01-` / `THUMB02-` prefixes without `padStart(3, "0")`.
   - `api_project_flow_start_auto` in `backend/main.py` must parse both `[MM:SS]` scenes and `[THUMB01]`/`[THUMB02]` prompts, skip already-downloaded serials, and rotate through `settings["flow_accounts"]` via `/api/flow/report-limit` when Google Flow hits limits.
22. **0–30s Hook Pacing & Curiosity Gap (from `#006`, Groq Critic `13/25`):**
   - Avoid writing >10 choppy 3–5 word micro-lines in the first 30 seconds (causes `13+` frantic cuts in `0:00–0:30` and `<3.0s` avg slide hold); aim for `5–7` medium spoken beats in the opening 30s and open with an unresolved curiosity-gap question/paradox before revealing the explanation (saved in `channel_memory` for both `vi_short_edutainment` and `en_history_survival`).
23. **3D MetaHuman Series Isolation, Unified Series Studio, Character Voices & Stage 9 Guardrails (`#019`):**
   - **Strict 2D vs 3D Isolation:** All 3D style locks (`STYLE_ANCHOR_3D`, `STYLE_LOCK_3D`, `STYLE_LOCK_3D_VI` in `step_prompts.py`), character locks (`_FIXED_3D_LOCKS` in `series_importer.py` + `series_bibles/*.json` in `series_studio.py`), and multi-speaker casting (`character_voices.py`) MUST only activate when `visual_style == "3d_animation"` or `series_scenes.json` is present — never alter `2d_doodle` prompts or single-narrator 2D YouTube videos.
   - **Unified 3D Series Studio (`series_studio.py`, `chinese_drama_3d_master_prompt.md`, `3d_chinese_drama` profile):** Selecting `3d_chinese_drama` in `NewProjectView` auto-selects `visual_style = "3d_animation"`, `edge_tts_pro`, and `chinese_drama_3d_default`. Series Bibles (`DATA_DIR/series_bibles/*.json`) lock Chinese character names, MetaHuman 3D `lock_3d` strings, and role-matched Edge-TTS voices (`auto_cast_character_voice`) across Episodes `1..30`, enforcing `LOI-CAN-TRANH.md` rules (direct face-slap dialogue, proactive lead, non-repeating conflict motifs, logical clues, 60–90s pacing).
   - **Persistent Character Voice Map:** `series_character_voices.json` in `%APPDATA%\HistoryUnpackedStudio\` pins each 3D character's Edge-TTS voice + `@preset` across all episodes (`Tô Niệm` = `vi-VN-HoaiMyNeural`, `Lục Cẩn Thần` = `vi-VN-NamMinhNeural@deep`, etc.) and strips `[Speaker]:` tags before `.srt` / timing output.
   - **Stage 9 3D & Vietnamese SEO Guard:** Pass `visual_style` into `run_youtube_auditor_and_seo` so 3D episodes use the 3D drama rubric (not 2D explainer), 3D MetaHuman `thumbnail_prompt`, realistic-human `ai_disclosure_note`, word-boundary `_truncate_words` chapters, and `writer` (Gemini) for Vietnamese 3D SEO to prevent `openrouter/free` diacritic typos.
24. **Frontend Typecheck, `pywebview` Downloads, Stage 6 Gate & Veo Frames-to-Video Guardrails:**
   - **Always run `tsc --noEmit` before `build_exe.bat`:** Vite `esbuild` strips types without checking undefined identifiers, which caused a blank white screen in Stage 6 (`setNotice`, `copyText`, `flowFolder`). Run `cd frontend; .\node_modules\.bin\tsc --noEmit` after any `.ts`/`.tsx` edit.
   - **`pywebview` Export vs `<a download>`:** WebView2 ignores or hides `<a download>` prompts; export text files (`video_motion_prompts_<slug>.txt`) via a backend `POST` endpoint into `flow_downloads_dir/<flow_folder_name>/` and display the exact filename + folder path in the UI.
   - **Stage 6 Count & Missing-Image Block:** `artifacts.image_count` must sum both `src/image/` and `src/thumbnails/` so it matches `prompts_count` (`11/11`), and `api_project_flow_start_auto` must block Stage 7 `build` whenever `missing_count > 0`.
   - **Veo Video 3D Identity Lock & Stop Flow:** Text-only Veo drifts to Caucasian/South-Asian live-action actors. Always lock `Hyper-realistic Unreal Engine 5 MetaHuman 3D CGI animation, young Chinese East Asian characters...` in `video_motion_prompt` AND attach each scene's clean keyframe (`image_url` from `src/image_clean/` via `h2dev_flow` `ATTACH_REF` with `replace: true`, scanning `<video>` in `getCompletedImages()` and saving `.mp4`). Keep `POST /api/flow/stop` wired so `h2dev_flow` halts immediately when `status === "stopped"`.
25. **3D Character Cast Lock Gate & Zero Costume/Hair Drift Rule (`#019`):**
   - **Never put negative ethnic words (`NEVER Caucasian / Western / South Asian`) in Imagen/Veo prompts:** Diffusion/video models latch onto the named noun and draw Caucasian actors anyway; always use 100% positive Han Chinese locks (`100% Han Chinese East Asian cast, authentic Chinese facial features, fair porcelain skin, dark almond eyes`).
   - **Character Cast Lock Before Production (`character_cast.py`, `CharacterCastPanel.tsx`):** Every 3D episode automatically extracts all characters appearing in the episode (`GET/POST /api/projects/{slug}/characters`, `POST/GET .../ref-image`), showing each character's canonical Google Flow portrait prompt, reference image upload, persistent Edge-TTS voice, and verbatim `lock_3d` (saved across all 30 episodes of the series).
   - **Strict Verbatim Costume & Hair Lock in Stage 5 (`_build_3d_scene_render_plan`):** Never allow LLM motion-prompt refinement to invent new outfits or hairstyles (e.g., knit sweater, loose hair, low bun, blue shirt) between scenes — always pass `characters_lock` verbatim and enforce identical hairstyle, gold star hairpin, and outfit colors across every scene.
   - **Google Flow `video_3d` Mode:** In Google Flow UI, always use **Khung hình (Frames to Video)** + **16:9** + **5s** + **x1** (not `Thành phần` / 8s), and `h2dev_flow` `WAIT_IMAGE` must run with `videoOnly: true` for `video_3d` items so it never downloads `34 KB` `.jpg` preview thumbnails instead of `.mp4`.
26. **Extension Auto-Reload, `Windows-MCP` Desktop Control & Build Gotchas:**
   - **`h2dev_flow` Auto-Reload (`ef15eb8`):** `backend/main.py` exposes `GET /api/flow/extension-version` (max `mtime` of `manifest.json`, `background.js`, `content.js`, `sidepanel.js`, `sidepanel.html`), and `D:\youtube-claude\h2dev_flow\background.js` runs `checkExtensionAutoReload()` every 6s when idle (`!bgRunningJob`), calling `chrome.runtime.reload()` automatically when files change on disk (no manual `chrome://extensions` Reload needed once loaded).
   - **`Windows-MCP` (`CursorTouch/Windows-MCP`) Setup:** Installed in an isolated venv (`C:\Users\Dell\.gemini\antigravity\windows-mcp-venv\Scripts\windows-mcp.exe`) and registered in `C:\Users\Dell\.gemini\antigravity\mcp_config.json` with `args: ["serve", "--transport", "stdio"]`. Never install `windows-mcp` into `studio-app\.venv` (bloats PyInstaller `.exe`), and never omit `serve --transport stdio` (bare `windows-mcp.exe` only prints Click CLI `--help` and exits).
   - **`build_exe.bat` Mandatory Rebuild:** Always run `.\.venv\Scripts\python.exe -m pytest tests/test_studio.py -q` and `New-Item -ItemType Directory -Force -Path build\StudioRenderVideoAI | Out-Null; cmd /c build_exe.bat` after any backend/frontend change because the user launches `Desktop\Studio Render Video AI.lnk` (`.exe`).
27. **Google Sheets Multi-Channel Sync & `Schedule` Rules:**
   - **Service Account & Gitignore:** Key lives locally at `secrets/google_service_account.json` (gitignored) and auto-mirrors to `%APPDATA%\HistoryUnpackedStudio\google_service_account.json` for `.exe`. Never commit any `*service_account*.json` or `sheet-ytb-*.json`.
   - **Spreadsheet (`YTB Calendar`):** ID `1_tgzRdsMw2ykgxPftdTe01Vtt690EXmKdwlZhrHBxbY` (configured in `studio_settings.json`, NOT hardcoded in repo). Managed tabs: `Dashboard`, `Schedule`, `Daily Why`, `History Unpacked`, `Phim 3D`, `Kênh Mèo`, `All Projects`.
   - **`Schedule` Tab Mandatory Rules (A..I: `Channel`, `Video_ID_Main`, `Main_Publish_Time`, `Main_Status`, `Main_Commented`, `Video_ID_Short`, `Short_Status`, `Short_Linked`, `Short_Commented`):** Always read the last 10 rows of `Schedule` before adding a new slot to avoid duplicate `Channel + Main_Publish_Time`; default `Main_Status=Scheduled`, `Short_Status=Private`, booleans `FALSE`.
   - **Vietnamese Sheets Locale Gotcha:** Custom formulas and conditional formatting rules on this spreadsheet MUST use `;` (semicolon) as argument separator (`=AND($C2<>"";...)`), never `,`, or Google Sheets API returns `400 INVALID_ARGUMENT`.
   - **`mcp-google-sheets` Venv:** Installed in `C:\Users\Dell\.gemini\antigravity\google-sheets-mcp-venv` with `mcp<2` pinned (required by `FastMCP`).
28. **Stage 6 In-App Auto Image Generation (`Cloudflare Workers AI`) Gotcha:**
   - Adding a manual button (`Tạo ảnh trong App (8 luồng)`) in `ProjectWorkbench.tsx` alone does NOT make new projects auto-generate images during pipeline runs. `PipelineOrchestrator._execute_step` (`step_id == "images"`) MUST call `fill_missing_images_cloudflare(..., workers=8, include_thumbnails=True)` automatically whenever `cloudflare_account_id` + `cloudflare_api_token` are configured in `studio_settings.json` (and log an explicit warning if keys are missing before falling back to `WAITING_FLOW` for `h2dev_flow`).
   - Also check `parse_prompt_file()` return signature: it yields `(MM, SS, full_prompt_line)` — strip `[MM:SS]` prefix and format `NNN-[MMSS]_cf_flux.png`, and format thumbnails as `THUMB{tag}_cf_flux.png`.

27. **4-Angle Character Sheet Workflow, Hard Gate & `h2dev_flow` Anti-Spam Guard:**
    - **4-Angle Sheet + Narrator + Hard Gate (`character_cast.py`, `CharacterCastPanel.tsx`, `orchestrator.py`):** 3D episodes generate a fixed 4-angle turnaround sheet prompt (`_default_portrait_prompt`), separate `__narrator__` for voice-only selection with in-UI **Nghe thử** preview, and enforce `validate_3d_cast_ready` on Stage 5–7 & `flow/start-auto` (strictly isolated from `2d_doodle`).
    - **`h2dev_flow` Image-Mode & Sidebar Protection:** Never search `document` for `+` / `add` in `GET_START_BTN` / `GET_UPLOAD_BTN` (hits `Thư viện +` on left sidebar `r.left < 240`, spamming `Bộ sưu tập chưa có tên`); restrict to `composer !== document.body` with `r.left >= 240`. Always require `debugEnsureImageMode` to confirm `Hình ảnh ·` (never proceed in `Video` mode), and in `debugAttachStartFrame`, reuse existing picker items by filename (`prePick.item`) before triggering upload so Character Sheets are uploaded at most once per project.
    - **`sendTabMsg` Timeout:** Always pass a timeout (25s default, 180s for `WAIT_IMAGE`) in `h2dev_flow/background.js` so tab navigation/SPA reloads never hang `bgRunningJob` indefinitely.
28. **Chrome/Edge Isolation, Anti-Duplicate/Sheet Download & Profile Rotation Guards:**
    - **Reject `<250KB` Character Sheets & Duplicate Hashes (`h2dev_flow/background.js`):** In `downloadFlowImage`, verify `byteLength >= 250000` whenever `item.ref_images?.length > 0` (Flow Character Sheet thumbnails are `~109–140 KB` vs `~1 MB` generated scenes) and track SHA-256 hashes in `_seenDownloadHashes` before calling `chrome.downloads.download`. When cleaning bad slots, always delete them from **both** `Downloads/<slug>/` and `projects/<slug>/src/image/` + `src/image_clean/`.
    - **Browser & `report-limit` Job Isolation (`backend/main.py`):** Poll with `?browser=chrome|edge` so Chrome 3D and Edge 2D never collide. In `api_flow_report_limit`, ignore requests whose `slug` is empty or differs from `_flow_bridge_job["slug"]` while a job is active so an Edge manual/2D batch can never overwrite Chrome's `prompts` list.
    - **10-Min Limit Cooldown & Explicit `profile_dir` Opening:** Set `limitedCooldownUntil = Date.now() + 600000` (not `30s`) after `report-limit` so the limited profile's extension never wakes up and steals a `"switching"` job meant for the next Chrome profile. In `api_project_flow_start_auto`, never force `skip_open = True` when `req.profile_dir` is explicitly specified.
29. **Real SRT Chapters, Mandatory `pinned_comment`, LUFS Target & `qa_report.md` Sync (`#004`):**
    - **Real Chapters & `pinned_comment`:** Always verify `youtube_metadata.json` `description` chapters match real `output.srt` timestamps (never rounded AI guesses like `01:30`, `04:00`, `07:00`), always include a valid `pinned_comment` (`?`, `<=16` words, 0 emojis), and check for Vietnamese hashtag typos (e.g. `#tailichinh` → `#taichinh`).
    - **LUFS & `qa_report.md` Sync:** Always verify `integrated_lufs` lands in `-15.5..-13.5 LUFS` (target `-14 LUFS`, pre-gaining quiet `-17 LUFS` tracks if single-pass `loudnorm` settles near `-16.2`) and update `qa_report.md` whenever audio is re-normalized post-build.
30. **YouTube `400 invalidTags` Upload Guard (`youtube_uploader.py`):**
    - YouTube Data API v3 counts **`+2` quote chars** around every multi-word tag containing spaces against the 500-char `tags` limit and rejects `<>"'#`. Always compute `len(t) + (2 if " " in t else 0)` in `_trim_tags(..., max_total_chars=460)` and keep the `400 invalidTags` retry fallback in `upload_video_to_youtube`.
31. **Canonical 3-Channel System Context & 5 Mandatory Production Rules (ALWAYS ENFORCE):**
    - **Channel 1 — `Chronicles of Empires (@ChroniclesOfEmpiresUS)` (`capital_chronicles`, EN-US):** Business Case Study / Corporate Collapse / Empire Documentary (25–54 high-RPM). **NO recurring host**, flat 2D editorial doodle (deep blue/red/gold), authoritative documentary voice (`en-US-ChristopherNeural`), **`1,600–1,800` words** (`~9:30–11:00 min`, `>= 8:00`), avoid clichés (`"rewind to the 1990s..."`). Shorts: **`40–55s`** climax funnel clip via `Related Video` (NO 3-min Shorts).
    - **Channel 2 — `Daily Why (@DailyWhy-vn)` (`vi_short_edutainment`, VI):** Everyday science/brain/behavioral psychology (`@VeKhoaHoc` model). **Keep fixed mascot** (white chalk head, spiky red hair, round glasses, white t-shirt) + Anti-AI variety (`35–45%` host-free scenes, 10-pose cameo at `~25%`). **`1,800–2,200` words** (`~9:00–11:00 min`, `>= 8:00`). Shorts: `40–60s` funnel OR **`90–150s`** standalone complete-paradox Short.
    - **Channel 3 — `History Unpacked (@HistoryUnpackedLab)` (`en_history_survival`, EN-US):** **STRICTLY LOCKED** to immersive `"I / You"` survival & extreme ancient history (Ice Age, poisons, prehistoric life) — **ban off-niche modern topics** (modern parenting/dating). **Keep recurring narrator** for survival reactions. **`1,600–1,800` words** (`~9:30–11:00 min`, `>= 8:00`).
    - **5 Mandatory Cross-Channel Rules:** (1) **NEVER hardcode duration** (`"In the next 11 minutes..."`, `"trong 11 phút tới..."`) in script/Hook/Shorts title; (2) Always hit `>= 8:00` via real evidence + **3–5 escalating Open Loops** (never fabricate stats); (3) Crisp `< 20–22` word sentences, `3.5s–5.0s`/slide, `5–8` cuts in 0:00–0:30, avoid `< 1.5s` frantic cuts; (4) Thumbnails MUST leave a **generous top margin** (no clipped top letters) + **empty bottom-right corner**, `2–4` high-contrast words not repeating title; (5) Sync real **Chapters** from `output.srt` after build, title `<= 65` chars with max 1–2 ALL-CAPS words.
    - Whenever re-running Stages `3–5` on an existing project, clear stale `src/image/` and `src/image_clean/` so leftover serials from the old script don't mix with the new timestamps in Stage 6.
32. **FFmpeg `ffconcat` Mixed Image Format Guard (`build_video.py`, `#050`):**
    - Mixing `.jpg` + `.webp` (or `.png`) in static `ffconcat` causes FFmpeg exit status `69` (`Invalid data found when processing input`) because `ffconcat` locks onto the first slide's decoder (`mjpeg`). `_normalize_mixed_concat_images` in `engine/build_video.py` automatically converts minority formats to the dominant format before writing `concat.txt`.
33. **YouTube Channel Safety & Anti-Strike/Demonetization Guardrails (2D Channels):**
    - **Anti-Inauthentic / Repetitious Content (`default_master_prompt.md`, `everyday_education_vi_master_prompt.md`, `step_script_qa.py`):** Every 2D episode MUST have a distinct cold-open hook, concrete real-world examples/evidence, and fresh transitions — never copy-paste cookie-cutter template filler across videos.
    - **Metadata Stuffing & Clickbait Honesty (`step_audit_meta.py`):** Keep `hashtags` to **5–8** (hard cap `[:8]`, never `>10`), `tags` to **12–18** focused keywords (`<= 350–420` chars, no `#`, no celebrity/unrelated stuffing), and ensure titles never overpromise (`"Tất cả"`/`"Trọn bộ"` without exact counts) or mismatch the script.
    - **Community Guidelines & Deterministic Safety Check (`check_youtube_policy_safety`):** Never include mental-illness/appearance slurs, graphic violence, 18+ innuendo, or unsafe medical/financial guarantees; keep general/adult audience (never mark 2D educational videos `"Made for Kids"`). Stage 9 runs `check_youtube_policy_safety()` deterministically and logs blockers/warnings in `youtube_audit.json`.
34. **5-Formula High-CTR Long-Form Titles (`<= 65` chars), Thumbnail Texts & Single-Token Hashtags (`step_audit_meta.py`, `step_topics.py`):**
    - Generate **5 long-form `viral_titles`** (1 per psychological CTR formula: *Nghịch lý/Đối lập*, *Con số gây sốc có thật*, *Bị đánh lừa/Góc khuất*, *Thử nghiệm cực đoan/Hậu quả*, *So sánh đối đầu A vs B*), **strictly `<= 65` chars**, max 1–2 ALL-CAPS emphasis words, honest to script, zero dry textbook phrasing (`"Tổng quan về..."`, `"Cách để..."`, `"3 hiệu ứng tâm lý..."`), and **never repeating the related Shorts title verbatim** (`short_metadata.json`). Include `recommended_title_reason` (1 short sentence).
    - Keep `thumbnail_texts` to 3 ultra-short **2–4 word** mobile-readable phrases that do **not** repeat the title verbatim. `_sanitize_viral_title(..., max_len=65)` enforces word-safe length & casing in Python.
    - Keep `hashtags` to **5–8 single-token `#tags`** with **zero spaces** (`_normalize_hashtags` strips diacritics/spaces so `#tâm lý học` never truncates to `#tâm`, and falls back to `tags`/defaults so `hashtags` is never empty).
35. **Daily Why 3-Minute Short Mode (`short_mode`), Stage 6 Manual-vs-Cloudflare Toggle & Thumbnail Template Distill (`5cced7b`, `73dc6ff`, `fdfa4c7`):**
    - `short_mode` supports `"short_30s"` (`30–55s` hook) and `"full_3m"` (`90–175s` / `<176s` complete self-contained idea, Vẽ Khoa Học style); `_snap_end_to_sentence(..., max_clip_sec=176.0)` respects `full_3m`.
    - Stage 6 `image_gen_mode`: `"manual_flow"` (default, highest quality via `h2dev_flow`) vs `"cloudflare"` (fast 8-thread FLUX.1-schnell with `_pad_square_to_16_9()`, `steps=4`, multi-account 429 failover). Obsolete Flow Auto buttons are removed from `ProjectWorkbench.tsx`.
    - `token_optimizer.py` preserves `### MẪU PROMPT THUMBNAIL` in `prompts` & `metadata` distill.
36. **Instant Stop & FFmpeg Subprocess Kill (`7f74af6`):**
    - `engine_runner.py` tracks live child `subprocess.Popen` processes by `slug` (`cancel_active_processes`, `is_cancelled`, `clear_cancel`). `orchestrator.stop_pipeline()` immediately kills active `ffmpeg` workers and resets `RUNNING` steps to `IDLE`, and `step_build.py` skips `libx264` fallback retry when cancelled.
37. **Phase 1 Dynamic Doodle FX, Phase 2 Daily Why Animated Host Pack & `timestamped_script` Priority (`8c44c44`, `de9c748`, `0e7f2ad`, `559dea7`):**
    - `step_build.py` MUST prefer `timestamped_script*.txt` over `script*.txt` so Meme SFX, Phase 1 doodle stickers (`?`, `!`, `X ĐỎ`, `spark`) + punchline shake, and Phase 2 host pose selection all read exact `[MM:SS]` cues.
    - Phase 2 Animated Host Pack (`assets/host_packs/daily_why/*.mp4`, bundled in `StudioRenderVideoAI.spec`, active ONLY for `vi` + `2d_doodle`): crops `864:720:208:0` (removes Veo corner star), keys with RGB `colorkey=0x10D224:0.30:0.02,despill=type=green:mix=0.6` (solid opaque chalk-white head/shirt & black ink), jumps `-ss 1.2` into action poses, applies `hflip` when placed on right corner, renders at `0.36` height with `0.18s` alpha fade-out, and uses selective cameo cadence (`~22–28%`, `>= 12s` strong / `>= 22s` neutral cooldown, anti-repeat pose).
38. **3-Channel Tailored Voice Prosody, Script Auto-Trim Ceiling Guard & Anti-AI Visual Variety (`559dea7`):**
    - `step_script.py` enforces BOTH Auto-Expand (`< floor_w`) AND Auto-Trim (`> ceil_w`) guards, logs prosody punctuation counts (`?`, `!`, `...`) in Gate 1, and uses a dedicated investigative documentary Pass 2 for `en_capital_chronicles`.
    - `step_voice.py` + `edge_tts_pro.py` auto-route per channel: **Daily Why (`vi_short_edutainment`)** → `vi-VN-NamMinhNeural` (`witty`, quoted dialogue `+5Hz`, shock keywords `-3Hz` + `0.32s` pause); **History Unpacked (`en_history_survival`)** → `en-US-AndrewNeural` (`witty`); **Capital Chronicles (`en_capital_chronicles`)** → `en-US-ChristopherNeural` (`documentary`, `-3Hz` gravity on dollar figures/years, `0.38s` reveal pauses).
    - `step_prompts.py` & all 2D master prompts (`everyday_education_vi_master_prompt.md`, `default_master_prompt.md`, `capital_chronicles_master_prompt.md`) enforce **35–45% host-free variety**, **6-angle camera rotation**, and **16 vivid comic expressions** to eliminate repetitive AI look.
39. **Pre-Build Duplicate-Serial, Supplement Timestamp & Stale `image_clean` Guard (`step_build.py`, `#056`):**
    - When `voice.mp3` is re-generated after initial Flow downloads, old slides (`#001`–`#113`) keep estimated timestamps while supplement slides (`#114`–`#133`) receive real shorter timestamps, triggering `Timestamp out of order` & `Non-increasing timestamp` lint failures; low-res `512×288` `.jpg` previews can also collide with `.webp`/`.mp4` on the same serial (`#042`, `#043`).
    - `_sanitize_raw_image_folder()` in `backend/pipeline/step_build.py` now runs automatically before `clean_watermarks.py`: (1) deduplicates same-serial files preferring `.mp4` > `.webp`/`.png` > `.jpg`, (2) auto-reconciles all slide `[MMSS]` filenames to the active `image_prompts_*.txt` when counts match, and (3) purges stale files from `src/image_clean/`.
    - Always check title duration honesty (e.g. `7m56s` voiceover → `"trong 8 phút"`, never `"trong 9 phút"`) and replace any `h2dev_flow` `+7` MD5 duplicate pairs before final render.
40. **YouTube Auto-Localization, Kokoro-82M Local CPU TTS & Remotion Agent Skills (`f9a3366`+):**
    - **YouTube Multi-Language Auto-Localization (`youtube_uploader.py`):** Upload UI supports `localization_preset` (`"none"`, `"high_rpm"` 7 rich markets, `"global_15"` 15 markets `@TOI-Histoire` strategy). `generate_youtube_localizations()` translates title (`<=100` chars) & description (preserving `00:00` chapters & `#hashtags`, 0 emojis) in 1 JSON call via `LLMRouter`, caches to `out/youtube_localizations.json`, and attaches `part=snippet,status,localizations` with automatic 400 fallback so uploads never fail.
    - **Kokoro-82M Local CPU Broadcast English TTS (`backend/providers/kokoro_tts.py`, `tts_engine="kokoro_tts"`):** Runs `kokoro-onnx` (`kokoro-v1.0.int8.onnx` ~88MB + `voices-v1.0.bin` ~27MB auto-cached in `%APPDATA%\HistoryUnpackedStudio\kokoro_models\`) locally on CPU with 8 curated EN voices (`am_michael` default, `am_adam`, `am_fenrir`, `am_echo`, `bm_george`, `af_heart`, `af_bella`, `bf_emma`), writes `<output>.edge_timings.json` for **0.05s Zero-Whisper Stage 4 Align**, and auto-falls back to `edge_tts_pro` (`vi-VN-NamMinhNeural`) if selected on a Vietnamese project.
    - **Remotion Motion Graphics Studio & Agent Skills (`remotion-studio/`, `C:\Users\Dell\.gemini\config\skills\remotion-*`):** Official `remotion-best-practices`, `remotion-create`, `remotion-captions`, and `remotion-render` skills are installed globally, paired with the local `remotion-studio/` workspace containing 2 parameterized 1080p templates: `DailyWhyFormulaCard` (sketchbook 4-step visual/Rubik motion) and `CapitalChroniclesChart` (dark documentary animated bar chart + count-up metric). Render any clip via `npx remotion render <CompId> out/<clip>.mp4 --props=<json> --is-production=false` and drop directly into `projects/<slug>/src/image/<NNN>-[<MMSS>]-motion.mp4` (`build_video.py` natively supports `.mp4` slide clips).

---

## 6. Standard Dev, Test & Build Commands (PowerShell)
```powershell
# 1. Run full unit test suite (61 tests)
cd D:\youtube-claude\History-Unpacked\studio-app
.\.venv\Scripts\python.exe -m pytest tests/test_studio.py -q

# 2. Build React frontend
cd D:\youtube-claude\History-Unpacked\studio-app\frontend
npm run build

# 3. One-command pre-release verification gate (tsc + pytest + h2dev_flow node --check)
.\scripts\verify_release.ps1

# 4. Build standalone StudioRenderVideoAI.exe + Desktop shortcut
# ALWAYS run this after any backend/frontend fix because the user runs the Desktop .exe!
cd D:\youtube-claude\History-Unpacked\studio-app
.\scripts\verify_release.ps1 -BuildExe
```

---

## 7. Agent Standard Operating Procedure (SOP)
1. **Pre-Flight Check:** Read `AGENTS.md` and run `git status -s` first; use targeted `read_file` ranges or symbol search instead of reading whole large files.
2. **Extension Auto-Reload (`h2dev_flow`):** After editing `D:\youtube-claude\h2dev_flow\*.js`, validate with `node --check`. `background.js` auto-reloads within ~6s whenever the backend is running — do not ask the user to click Reload manually.
3. **Desktop & UI Verification (`Windows-MCP`):** When debugging Chrome/Google Flow or the desktop `.exe` UI, use `Windows-MCP` tools (`Snapshot` / `Screenshot`) to inspect live windows directly instead of asking the user for screenshots.
4. **Pre-Release Gate (Mandatory Before Reporting Done):** Always run `.\scripts\verify_release.ps1 -BuildExe` after backend/frontend edits, confirm `git status -s` is clean, and commit/push changes to `main`.
