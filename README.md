# SceneHunter AI – Character Detection & Media Extraction Studio

SceneHunter AI is a full-stack AI-powered web application and CLI that takes a **single reference image** of a target person or TV character, searches or ingests episodes sequentially (Episode 1 → Episode 2 → ...), extracts **1-second video clips** and **frame screenshots** with exact original timestamps, organizes them into a searchable media library, builds **16:9 compilations** and **9:16 Reels**, and supports approval-gated publishing to **Instagram and Facebook Fan Pages**.

It supports **linked Local + Google Colab + Google Drive (5 TB)** execution with automatic episode checkpointing (`last_completed_episode` / `next_pending_episode`), duplicate prevention, and automatic source-video cleanup.

---

## Architecture

- **Frontend (`frontend/`)**: Next.js 15 + React 19 + Tailwind CSS v4 + `lucide-react`
  - **Studio (`/` & `/studio`)**: Guided 3-step workspace (Pick/Enroll Character → Search YouTube / Paste URL / Pick Downloaded MP4s → Download MP4 or Extract Clips & Screenshots → Build Reel).
  - **Batch & Queue (`/episodes` & `/processing`)**: Multi-episode range runner + live monitor with **episode-boundary Play / Pause / Resume**, 4-stage pipeline stepper (`acquiring → detecting_scenes → scanning → extracting`), throughput & ETA KPIs, search & status filters, pending reorder/skip/remove, failed retry with source edit, and **clickable Episode Detail Drawer** (playable clips, screenshots gallery with face-box lightbox, diagnostics, and 1-click Reel builder).
  - **Media Library (`/videos`)**: Unified **Clips | Screenshots | Downloaded MP4s** tabs with Character & Episode filters, episode/timestamp badges, and Reel compilation builder.
  - **Publish (`/publishing`) & Settings (`/settings`)**: Approval-gated Meta publishing, AI sensitivity & API key config, and **Google Drive & Colab Shared Sync** checkpoint viewer (`/api/drive/status`).
- **Backend (`src/`)**: Python 3.13 + FastAPI + Uvicorn + WebSockets (`/ws/processing`)
- **AI & Computer Vision**: ONNX Runtime (`SCRFD` `det_10g.onnx` face detection + `ArcFace` `w600k_r50.onnx` 512-d embeddings, supporting `CUDAExecutionProvider` and 4-thread CPU batch inference), PySceneDetect (`ContentDetector` overlapped concurrently with scanning), OpenCV frame scanner with IoU tracking
- **YouTube Search & Anti-403 Downloader (`src/video/downloader.py`, `youtube_search.py`, `search_and_download.py`)**: `yt-dlp[default]>=2026.12.6` (`yt-dlp-ejs`) with automatic JS runtime detection (`node`, `deno`, `bun`) and `ffmpeg` / `imageio-ffmpeg` fallback
- **Media Processing (`src/media/extractor.py`, `composer.py`)**: Parallel FFmpeg 1-second clip extraction (`-preset ultrafast`, `-movflags +faststart`), best/all `.jpg` screenshots, 9:16 face-cropped / blur-padded Reels, 16:9 compilations
- **Database (`src/storage/pg_database.py`, `models.py`)**: SQLite (default, or stored on synced Google Drive via `SCENEHUNTER_SHARED_ROOT`) and PostgreSQL 16 via Docker (`docker-compose.yml`) with idempotent schema migrations
- **Integrations**: YouTube Data API v3 (`YOUTUBE_API_KEY`, with `yt-dlp` discovery fallback) and Meta Graph API (`src/social/meta_publisher.py`)

---

## Organized Media Library & Shared Drive Structure

```text
<SCENEHUNTER_SHARED_ROOT or repo root>/
├── data/
│   ├── library.db               # Shared SQLite DB (characters, videos, appearances, queues)
│   ├── references/              # Character reference images
│   └── downloads/               # Downloaded MP4s via Studio / Search
├── inbox/                       # Optional pre-downloaded MP4s for Colab/Local worker
├── state/
│   └── <show>__<char>__progress.json  # Checkpoint: last_completed_episode, next_pending_episode
└── library/
    └── <show_slug>/
        └── <character_slug>/
            └── Episode_<NNNN>/
                └── scene_<NNN>/
                    └── <HH-MM-SS>/
                        ├── clip_<HH-MM-SS>.mp4
                        ├── frame_<HH-MM-SS>_best.jpg
                        ├── frame_<HH-MM-SS>_f<frame_idx>.jpg  # when save_all_frames=true
                        └── meta.json
```

---

## Quick Start (Local)

### 1. Prerequisites
- **Python 3.11+** (tested on Python 3.13)
- **Node.js** (on `PATH` — used for both the Next.js frontend and `yt-dlp` JS challenge solving to prevent HTTP 403)
- **FFmpeg** (on `PATH`, or provided via `imageio-ffmpeg`)

### 2. Install Backend & Frontend Dependencies
```powershell
pip install -r requirements.txt
cd frontend
npm.cmd install
cd ..
```

### 3. Configure `.env` (Optional — Required for Shared Google Drive)
Copy `.env.example` to `.env` and configure:
- `SCENEHUNTER_SHARED_ROOT` — e.g. `G:/My Drive/SceneHunter` when using Google Drive for Desktop so Local + Colab share the exact same `library.db`, `library/`, `inbox/`, and `state/` checkpoints.
- `DATABASE_URL` — defaults to `sqlite:///<SHARED_ROOT>/data/library.db` (or PostgreSQL via `docker compose up -d db`).
- `SIMILARITY_THRESHOLD` (default `0.40`), `SCAN_FRAME_STRIDE` (default `12`), `FRAME_ACCURATE_CLIPS` (`true`), `SAVE_ALL_FRAMES` (`false` for fast `0.5s` mode, `true` for every-frame screenshots).
- `YOUTUBE_API_KEY` (optional YouTube Data API v3 key).
- `META_PAGE_ID`, `META_IG_USER_ID`, `META_PAGE_ACCESS_TOKEN` (optional Meta Graph API credentials).

### 4. Start the Backend (FastAPI)
```powershell
python -m uvicorn src.web.app:app --host 127.0.0.1 --port 8000
```

### 5. Start the Frontend (Next.js)
In a separate terminal:
```powershell
cd frontend
npm.cmd run build
npm.cmd run start -- -p 3000
```
*(Or `npm.cmd run dev` during active frontend development.)*
Open **http://localhost:3000** in your browser.

---

## Linked Local + Google Colab + 5 TB Google Drive Workflow

Both **Local PC** (`scripts/colab_drive_worker.py` / `run_local_drive_worker.bat`) and **Google Colab** (`colab_drive_worker.ipynb`) share the same checkpoint file (`state/<show>__<char>__progress.json`) and `data/library.db` on Google Drive:

- **3-Layer Duplicate Prevention:** Skips any episode already in `completed_episodes`, already present with `meta.json` under `library/.../Episode_NNNN/`, or already recorded in `library.db` for that character.
- **Auto-Resume:** Always records `last_completed_episode`, `next_pending_episode`, and `failed_episodes`. Stopping mid-batch or switching between Colab and Local picks up at the next pending episode automatically.
- **Auto-Delete Source Video:** Processes episodes in a temporary directory and deletes each source MP4 after saving clips and screenshots to Drive.

### Running Locally Linked to Drive
Double-click **`run_local_drive_worker.bat`** or run:
```powershell
python -u scripts\colab_drive_worker.py --show "Taarak Mehta Ka Ooltah Chashmah" --character "Anjali Mehta(Neha Mehta)" --start 1 --end 4850 --best-frame-only --stride 12
```
Pass `--retry-failed` to retry only episodes recorded in `failed_episodes`.

### Running on Google Colab (T4 GPU)
1. Upload `SceneHunter_colab_bundle.zip` and `colab_drive_worker.ipynb` into `My Drive/SceneHunter/` (no GitHub required).
2. Open `colab_drive_worker.ipynb` in Google Colab, set **Runtime → Change runtime type → T4 GPU**, and click **Runtime → Run all**.

---

## Standalone Search & Download CLI

Download a single YouTube video by text query to `data/downloads/` (using `yt-dlp[default]` + JS runtime):
```powershell
python search_and_download.py "Taarak Mehta Ka Ooltah Chashmah Episode 2"
```

---

## Core Pipeline CLI Usage

```powershell
# Enroll a character
python -m src.cli enroll --name "Jethalal" --image path\to\jethalal.jpg

# Scan a local video
python -m src.cli scan --character jethalal --video "path\to\TMKOC - Ep 124.mp4" --show "TMKOC" --episode 124

# Search extracted appearances
python -m src.cli search --character jethalal --scene scene_001

# Build a 9:16 Reel, approve, and dry-run publish
python -m src.cli build-reel --title "Jethalal Best Moments" --ids 1,2,3 --format 9:16 --aspect-mode face_crop
python -m src.cli approve --id 1
python -m src.cli publish --id 1 --platform instagram --caption "Jethalal!" --dry-run
```

---

## Key REST & WebSocket Endpoints

- `GET /api/characters`, `POST /api/characters`
- `GET /api/youtube/search`, `POST /api/youtube/compare`, `POST /api/youtube/download`, `GET /api/youtube/downloads`
- `POST /api/scan`, `GET /api/scan/{job_id}`
- `POST /api/queues`, `GET /api/queues`, `DELETE /api/queues/{job_id}`, `POST /api/queues/clear-finished`
- `POST /api/processing/pause`, `POST /api/processing/resume`, `GET /api/processing/live`, `WS /ws/processing`
- `GET /api/queues/{job_id}/items/{item_id}/detail`, `POST /api/queues/{job_id}/retry-failed`, `POST /api/queues/{job_id}/items/{item_id}/retry`, `POST /api/queues/{job_id}/items/{item_id}/skip`, `DELETE /api/queues/{job_id}/items/{item_id}`, `PATCH /api/queues/{job_id}/reorder`
- `GET /api/appearances`, `GET /api/timeline`, `GET /api/compilations`, `POST /api/compilations`, `POST /api/compilations/{id}/approve`, `POST /api/compilations/{id}/publish`
- `GET /api/settings`, `PUT /api/settings`, `GET /api/drive/status`

---

## Running Tests & Build Checks

```powershell
# Backend test suite (17 tests)
python -m pytest -v

# Frontend production build check
cd frontend
npm.cmd run build
```

---

## Copyright & Authorized Sources Notice
Use only authorized video sources and respect copyright and platform terms. YouTube search results are intended for discovery; do not attempt to bypass platform restrictions on copyrighted streams.
