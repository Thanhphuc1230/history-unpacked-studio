---
name: studio-pipeline-qa
description: >-
  10-Stage Studio pipeline guardrails, Full 3-Pillar Harness, 200-Viewer Focus Group Gate,
  Anti-AI exclamation cap, Visual-Audio Sync Gate, Remotion motion graphics, zero-jitter
  3.0x zoompan, Phase 2 Daily Why animated host pack, and audio LUFS/FFmpeg rules.
  Activate whenever debugging or running pipeline Stages 2 through 9.
---

# Studio Pipeline & Quality-Gate Harness Runbook

## 1. Script & Focus Group Gates (Stages 2 & 2.5)
- **Strict Anti-AI Exclamation Cap:** Keep `!` endings at **`<= 25–30%`** of sentences (ideally `5–15%`). Use natural `.`, curiosity questions `?` (`~12–18%` of sentences), and comedic/dramatic pauses `...`.
- **Crisp Spoken Rhythm:** Average `< 16–20` words/sentence; zero broken mid-sentence periods; zero 1st-person (`I/we`) on `"YOU"` survival channels; zero markdown/brackets inside `src/script_*.txt`.
- **200-Viewer Focus Group Gate (`backend/services/audience_simulator.py`):** Runs automatically in Stage 2.5 (`out/audience_200_report.json`). Pass criteria: **`overall_score >= 82/100` AND `click_intent_pct >= 68%`**.
  - **Adult Cohort Lock (fixed `538d454`):** NEVER evaluate mature finance/business channels (`capital_chronicles`, `en_capital_chronicles`, `de_chroniken`) with `10–30` age cohorts. Always pass `channel_profile` + `thumbnail_candidates` into `simulate_200_viewers()` (`step_script_qa.py`) so `ADULT_FINANCE_COHORTS` (`18–54`) is used.
- **Word-Count Guards (`step_script.py`):** Auto-Expand (`< floor`) and Auto-Trim (`> ceiling`) keep final audio `>= 8:00`.
- **Project Profile / Master Prompt / TTS Sync Guard (from `084`–`094` audit):** When creating or batch-importing projects (especially `Capital Chronicles` / no-host channels), **ALL fields MUST match together**: `channel_profile`, `master_prompt_id`, `master_prompt_text`, `tts_engine="edge_tts_pro"`, `voice_name`, and `category`. NEVER clone an `en_history_survival` `pipeline_state.json` template into a `Capital Chronicles` folder (causes History Unpacked's red-hair/glasses narrator to leak into Stage 5 prompts, sends Edge voices like `en-US-ChristopherNeural` into Gemini TTS → HTTP 400, and routes Stage 2.5 QA to `10–30` kids).
- **Stage 5 No-Host Leak & Beat-Pacing Check:** After generating prompts for any no-host channel (`capital_chronicles`, `cronicas_ocultas`, `de_chroniken`), run a regex check confirming **`0` hits** for `spiky|red hair|red-haired|black-rimmed|round glasses|above the glasses|boxy short-sleeve|plain flat white t-shirt|C-shaped ears` across scenes AND thumbnails. Merge ultra-short `< 3.5s` lines inside `timestamped_script_*.txt` to target `3.5–5.0s` per slide (keep `out/output.srt` untouched).

## 2. Visual–Audio Sync Gate (Stage 7 Hard Blocker)
- **File:** `engine/qa/check_sync_harness.py` (auto-called inside `backend/pipeline/step_build.py`).
- **Blocks build immediately** if:
  1. Section/chapter anchors (`Bước 1..N`, `Step 1..N`, `Day 1..N`) drift `> 18s` between `timestamped_script` and `image_prompts`.
  2. Compressed slide set stops `> 35s` before `output.srt` ends.
  3. Non-monotonic slide timestamps or `>= 5` slide/prompt count mismatch.
  4. Duplicate tail section replay (e.g. mixed old 113-slide + new 133-slide batches like `#056`).
  5. **Thumbnail-vs-Slide MD5 collision** (blocks if any `src/thumbnails/thumbnail_*` has identical bytes to a slide in `src/image/`, preventing `merge_supplement_folder` mix-ups like `#070`).
  6. **Mandatory Hook Video Gate (`>= 3` `.mp4` clips):** Hard-blocks Stage 7 long-form builds (`>= 3` min, `>= 10` slides) if fewer than `3` Hook/Motion `.mp4` clips exist in `src/image/`. Stage 5 auto-exports `src/hook_video_prompts_<slug>.txt` (`16:9 · 4–5s`).
- **CLI check:** `.venv\Scripts\python.exe engine\qa\check_sync_harness.py projects\<slug>`

## 3. Motion, Remotion & Video Engine Guardrails (Stages 7 & 8)
- **60–70% AI Art + 30–40% Clean Stat/Remotion Cards:** Drop 1080p `.mp4` clips rendered from `remotion-studio/` (`DailyWhyFormulaCard`, `CapitalChroniclesChart`) directly into `projects/<slug>/src/image/<NNN>-[<MMSS>]-remotion.mp4`.
- **Zero-Jitter `zoompan`:** ALWAYS keep `3.0×` oversampling (`5760×3240` for 1080p in `engine/build_video.py`; `3192×1800` for Shorts in `step_shorts.py`). Never lower to `1.1×`.
- **Phase 2 Daily Why Animated Host Pack:** `assets/host_packs/daily_why/*.mp4` (10 watermark-free poses), RGB `colorkey=0x10D224:0.30:0.02,despill=type=green:mix=0.6`, auto-filtered to **host-free slides only** in `build_video.py` (prevents double-host overlap).
- **Prefer `timestamped_script*.txt`** over `script*.txt` in `step_build.py` so SFX/stickers/host poses read exact `[MM:SS]` cues.
- **Intel HD 5500 `h264_qsv` Auto-Fallback:** Both `step_build.py` and `step_shorts.py` auto-fallback to `libx264` if `h264_qsv` fails mid-render.
- **Audio & SRT:** Target `-14 LUFS` (`-15.5..-13.5` pass range); `verify_ffprobe_metadata` & `analyze_video_pacing.py` use `-vn` (10× faster); preserve Stage 4's clean ground-truth `out/output.srt`.
- **Deterministic Stage 9 Scoring:** Pacing `/20`, Audio `/15`, Tech & SRT `/20`, and `check_youtube_policy_safety()` are ALWAYS computed deterministically in Python (`step_audit_meta.py`).
- **Stage 8 Native `9:16` Waveform Silence-Snap, Post-Render Audit & UI Isolation:**
  - `build_native_vertical_short()` MUST run `_snap_range_to_srt_sentences()` (never padding past `next_cue_start`) followed by `_refine_end_to_audio_silence(..., search_back=0.65, search_fwd=0.35)` + `0.12s` `afade=t=out` so zero Shorts ever bleed into the next sentence or snap backward onto a mid-sentence comma.
  - **Mandatory Post-Render Short Audit Gate (NEVER skip before upload):** After rendering any `short_XX.mp4`, ALWAYS verify with `ffprobe` + `silencedetect` + `output.srt` cue check that both the opening sentence and closing sentence are 100% complete (`start_cut == False`, `end_cut == False`, clean tail silence) before uploading to YouTube.
  - Clicking **Stage 8 (`8. Short`)** in `ProjectWorkbench.tsx` MUST render the dedicated **Shorts-only workspace** (hide 16:9 main video tabs), displaying only Native `9:16` Multi-Short plans, prompts, Downloads folder copy, inline vertical preview, separated `9:16` thumbnails, and per-Short SEO & staggered YouTube upload controls.
