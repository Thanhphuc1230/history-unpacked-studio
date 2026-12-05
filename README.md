# History Unpacked Studio

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![React](https://img.shields.io/badge/React-18%20%2B%20TypeScript-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Windows](https://img.shields.io/badge/Desktop-Windows%20.exe%20(WebView2)-0078D6?logo=windows&logoColor=white)](https://developer.microsoft.com/en-us/microsoft-edge/webview2/)

**History Unpacked Studio** is a 100% self-contained Windows desktop application that automates end-to-end English educational YouTube video production using a **GitHub Actions–style 9-stage pipeline**.

Pick a channel Master Prompt and a topic → click **Run Full Auto** → get a finished **1080p YouTube MP4** (`bt709`, `-14 LUFS`), synced **English `.srt` subtitles**, a **9:16 Promo YouTube Short**, a **0–100 YouTube Upload Readiness Audit**, and a **1-click Copy SEO pack**.

---

## Key Features

- **GitHub Actions–Style Pipeline Workbench**: 9 connected stages with live status, elapsed time, collapsible WebSocket log console, pause/stop, and **Re-run from any step** (`pipeline_state.json`).
- **2-Pass Retention Script Engine + Gate 1 QA**: Drafts 1,700–2,200 word 2nd-person English narration with real studies/archaeological sites, then runs a Retention Doctor rewrite (open loops every 45–60s, sensory immersion, contrast twists) and audits via bundled `analyze_script.py`.
- **Expressive Narration Voice Studio** *(fixes flat/monotone TTS)*:
  - **Gemini Expressive TTS** (`gemini-2.5-flash-preview-tts`) with custom documentary style direction via Google AI Studio.
  - **Dynamic Edge-TTS Pro** (free fallback) with sentence-level rate/pitch/pause prosody and FFmpeg broadcast EQ/compression.
  - Built-in **15-second Hook Voice Preview** right inside Settings.
- **Local `faster-whisper` Force-Alignment**: Runs 100% locally (no Whisper Web upload), caches the model in memory, and force-aligns timestamps to the exact ground-truth English script for zero spelling hallucinations.
- **Auto-Batch Image Prompts & `h2dev_flow` Bridge**: Automatically generates 16:9 hand-drawn doodle prompts in batches of 20 (eliminating manual `"next / yes"` loops), exports `flow_queue_<slug>.txt` for **Google Flow (Nano Banana 2.1)** via `h2dev_flow`, watches `Downloads/<slug>/`, auto-imports & fixes filenames, and resumes building automatically.
- **In-Process Clean, Lint & 1080p YouTube Render**: Removes Gemini/AI watermarks (`clean_watermarks.py`), runs Gate 2 QA (`check_images.py` + `build_video.py --lint`), renders `output.mp4` + `output.srt`, and verifies `ffprobe` (`1920x1080`, `bt709`, `-14 LUFS`).
- **Auto 9:16 Promo YouTube Short (`short_promo.mp4`)**: Selects the highest-retention 35–55s hook/twist, renders a vertical 1080×1920 Short (auto GPU encoder: NVENC/QSV/AMF fallback to `libx264`) with burned-in English captions, curiosity headline banner, and channel CTA.
- **Gate 4–5 YouTube Upload Auditor & SEO Pack**: Scores upload readiness (`0–100`), checks 0–30s hook & English subtitles, writes `qa_report.md`, and generates 3 viral title options, description with chapters & hashtags, comma-separated SEO tags, and a Google Flow thumbnail prompt.
- **Bilingual UI (Tiếng Việt / English) + Onboarding Guide**: Clean Editorial Studio Workbench UI (Light & Dark themes) with startup walkthrough modal and 1-click language switching in Settings.

---

## Pipeline Architecture

```mermaid
flowchart LR
    S1["1. Topic"] --> S2["2. 2-Pass Script<br/>+ Gate 1 QA"]
    S2 --> S3["3. Expressive<br/>Voice Studio"]
    S3 --> S4["4. Local Whisper<br/>+ EN SRT"]
    S4 --> S5["5. Auto-Batch<br/>Prompts (x20)"]
    S5 --> S6["6. Google Flow<br/>Auto-Watcher"]
    S6 --> S7["7. Clean + Lint<br/>+ Build 1080p"]
    S7 --> S8["8. Auto Promo<br/>Short (9:16)"]
    S8 --> S9["9. YT Auditor<br/>+ SEO Pack"]
```

---

## Project Structure

```text
studio-app/
├── backend/                  # FastAPI + WebSocket server, orchestrator & providers
│   ├── main.py               # API server & pywebview WebView2 desktop launcher
│   ├── config.py             # Self-contained settings & prompt profile manager
│   ├── engine_runner.py      # In-process runner for bundled engine/QA scripts
│   ├── pipeline/             # Stages 1–9 (topics, script, voice, align, prompts, build, shorts, audit_meta)
│   └── providers/            # Gemini AI Studio client, Dynamic Edge-TTS Pro, h2dev_flow bridge
├── engine/                   # Bundled video & QA engine (100% self-contained)
│   ├── build_video.py
│   ├── clean_watermarks.py
│   ├── gemini_watermark_mask.npy
│   └── qa/                   # analyze_script.py, check_images.py, analyze_video_pacing.py
├── frontend/                 # React 18 + TypeScript + Vite + Tailwind CSS Workbench UI
├── data/                     # Default Master Prompt (settings & profiles stored locally, gitignored)
├── tests/                    # Automated pytest suite
├── launcher.py               # PyInstaller entry point
├── build_exe.bat             # Build React UI + standalone Windows .exe
└── run_studio.bat            # Launch desktop app
```

---

## Requirements

- **Windows 10 / 11** (Edge WebView2 runtime built-in)
- **FFmpeg & FFprobe** available on `PATH`
- **Python 3.11+** & **Node.js 20+** *(only needed for development or building `.exe` from source)*
- **Google AI Studio API Key** (Gemini Pro / Flash)

---

## Quick Start (Development)

```powershell
# 1. Create virtualenv & install Python dependencies
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Build Frontend UI
cd frontend
npm install
npm run build
cd ..

# 3. Launch Desktop App
.\run_studio.bat
```

## Build Standalone Windows `.exe`

```bat
build_exe.bat
```

Output executable: `dist\HistoryUnpackedStudio\HistoryUnpackedStudio.exe`  
You can copy the entire `dist\HistoryUnpackedStudio\` folder to any Windows PC with FFmpeg — no Python installation required.

---

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/test_studio.py
```

---

## Output Layout per Video (`projects/<slug>/`)

```text
projects/<slug>/
├── pipeline_state.json                # Full 9-stage state & console logs
├── qa_report.md                       # 5-Gate QA & YouTube Upload Readiness report
├── src/
│   ├── script_<slug>.txt              # 2-Pass retention-polished English script
│   ├── voice.mp3                      # Expressive narration track
│   ├── timestamped_script_<slug>.txt  # Local Whisper force-aligned [MM:SS] lines
│   ├── image_prompts_<slug>.txt       # Full 16:9 doodle prompts
│   ├── flow_queue_<slug>.txt          # 1-click queue file for h2dev_flow
│   ├── image/                         # Raw frames synced from Google Flow
│   └── image_clean/                   # Watermark-free frames
└── out/
    ├── output.mp4                     # Final 1920x1080 bt709 -14 LUFS YouTube video
    ├── output.srt                     # Clean synced English subtitles
    ├── short_promo.mp4                # 1080x1920 9:16 Promo YouTube Short
    ├── short_metadata.json            # Short title, description & #shorts hashtags
    ├── youtube_metadata.json          # Viral titles, description, tags & thumbnail prompt
    └── youtube_audit.json             # Gate 4–5 pacing, ffprobe & YouTube audit JSON
```
