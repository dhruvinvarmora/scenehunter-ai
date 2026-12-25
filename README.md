# SceneHunter AI – Character Detection & Media Extraction Studio

SceneHunter AI is a full-stack AI-powered web application and CLI that takes a **single reference image** of a target person or TV character, searches or ingests episodes sequentially (Episode 1 → Episode 2 → ...), extracts **1-second video clips** and **frame screenshots** with exact original timestamps, organizes them into a searchable media library, builds **16:9 compilations** and **9:16 Reels**, and supports approval-gated publishing to **Instagram and Facebook Fan Pages**.

It supports **linked Local + Google Colab GPU + Google Drive** execution with **one-click Google OAuth sign-in**, an **independent background Drive upload worker**, automatic episode checkpointing (`last_completed_episode` / `next_pending_episode`), duplicate prevention, and automatic source-video cleanup.

---

## Architecture

- **Frontend (`frontend/`)**: Next.js 15 + React 19 + Tailwind CSS v4 + `lucide-react`
  - **White & Light Green** default studio theme (with top-right **Light / Dark** toggle), custom geometric viewfinder logo (`BrandLogo` + `icon.svg`), `Inter` typography, `tabular-nums`, keyboard shortcuts (`Ctrl+K` Global Search, `Ctrl+1` Dashboard, `Ctrl+2` Episodes, `Ctrl+3` Media Library, `Ctrl+,` Settings), Notification Center, and Toasts.
  - **Workspace:**
    - **Studio (`/` & `/studio`)**: Guided 3-step workflow (Character → Search YouTube / Paste URL / Pick Downloaded MP4s → Download MP4 or Extract Clips & Screenshots).
    - **Dashboard (`/dashboard`)**: Real KPIs, pipeline progress, episode/character charts, recent activity, and live **Google Drive Synchronization** card.
    - **Episodes (`/episodes`)**: Grid/table views, status filters, **Sequential Episode Range (1 → N)** kept open with **Continue from Last Completed Episode** (`Continue Ep X+1 → X+10` / `+20 Eps`).
    - **Processing Queue (`/processing`)**: Live WebSocket monitor with **episode-boundary Play / Pause / Resume**, 4-stage pipeline stepper, throughput/ETA KPIs, reorder/skip/remove/retry, and **Episode Detail Drawer** (playable clips, screenshots with face-box lightbox, diagnostics, 1-click Reel builder).
  - **Media:**
    - **Media Library (`/videos`)**: **Clips | Screenshots | Downloaded MP4s** tabs, character/episode/show filters, comfortable/compact/list layouts, pagination, and preview modals.
    - **Characters (`/character`)**: Profile cards and detail drawer with appearances, clips, and timeline links.
    - **Timeline (`/timeline`)**: Multi-character visual appearance tracks across each episode with click-to-preview.
    - **Compilations (`/compilations`)**: Sequence builder for `9:16` Reels and `16:9` compilations (`face_crop` / `blur_pad`).
  - **System:**
    - **Device & Performance (`/device`)**: Real CPU, RAM, GPU, storage, Python/ONNX/OpenCV/FFmpeg telemetry and workload recommendations (`/api/system/info`).
    - **Google Drive & Colab (`/drive`)**: One-click **Sign in with Google**, connected account status, **Change Folder** (`destination_folder`), **Pause / Resume Uploads**, **Retry Failed**, live upload activity, uploaded storage stats, and unified Colab/Local checkpoints.
    - **Publishing (`/publishing`)**, **Activity Logs (`/logs`)** (with expandable details & Copy Diagnostics), and categorized **Settings (`/settings`)**.
- **Backend (`src/`)**: Python 3.13 + FastAPI + Uvicorn + WebSockets (`/ws/processing`)
  - Includes fallback local media mounts (`/media/local-library`, `/media/local-compilations`, `/media/local-references`, `/media/local-downloads`) so media scanned locally continues serving seamlessly even when `SCENEHUNTER_SHARED_ROOT` points to Google Drive.
- **AI & Computer Vision (`src/ai/embedder.py`, `src/video/scanner.py`)**:
  - ONNX Runtime (`SCRFD` `det_10g.onnx` + `ArcFace` `w600k_r50.onnx`, `CUDAExecutionProvider` / `CPUExecutionProvider`) configured with `ORT_PARALLEL` using all available CPU cores.
  - Scaled `ThreadPoolExecutor` workers (`max(2, min(os.cpu_count(), 12))`) and dynamic batch sizing (`max(32, workers * 8)`) with IoU tracking.
- **Media Processing (`src/media/extractor.py`, `composer.py`, `src/pipeline.py`)**:
  - Parallel FFmpeg 1-second clip extraction (`max(2, min(os.cpu_count(), 8))` workers).
  - Automatic NVIDIA **`h264_nvenc`** (`-hwaccel cuda -preset p1 -cq 23`) detection on GPU machines (e.g., Colab T4/L4/A100) with automatic fallback to CPU `libx264 -preset ultrafast`.
- **Google Drive OAuth & Sync (`src/drive/`)**:
  - `credentials.py`: Desktop OAuth 2.0 **PKCE** (`drive.file` + `openid email profile`), tokens stored in **Windows Credential Manager** (with DPAPI-encrypted fallback) and auto-refreshed.
  - `client.py`: Drive REST v3 client with idempotent folder creation, duplicate prevention, exponential backoff, and resumable chunked uploads with size verification.
  - `sync_manager.py`: Background upload worker (`drive-upload-worker`), startup sync & manifest reconciliation (`project_manifest.json`, `project_progress.json`), configurable `destination_folder`, strict upload boundaries (clips & screenshots only—never raw episode MP4s, temp frames, DB, or credentials), pause/resume/retry, and crash recovery via `drive_upload_items`.
- **Database (`src/storage/pg_database.py`)**: Pure-Python dual backend supporting SQLite (default) and PostgreSQL 16 (`docker-compose.yml`), zero Cython DLLs.
- **YouTube Search & Anti-403 Downloader (`src/video/downloader.py`, `youtube_search.py`, `search_and_download.py`)**: `yt-dlp[default]>=2026.12.6` with automatic JS runtime detection (`node`, `deno`, `bun`) and `ffmpeg` / `imageio-ffmpeg` fallback.
- **Integrations**: YouTube Data API v3 (`YOUTUBE_API_KEY`) and Meta Graph API (`src/social/meta_publisher.py`).

---

## Organized Media Library & Google Drive Structure

```text
<SCENEHUNTER_SHARED_ROOT or repo root>/
├── data/
│   ├── library.db               # Shared SQLite DB (characters, videos, appearances, queues, drive_upload_items)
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

When signed in via **One-Click Google Drive OAuth**, uploaded outputs are organized automatically under your chosen destination folder:

```text
<DestinationFolder>/
└── Projects/
    └── <Project>/
        ├── project_manifest.json
        ├── project_progress.json
        ├── Characters/
        │   └── <Character>/
        │       └── Episode_<NNNN>/
        │           ├── Images/
        │           └── Clips/
        ├── Episodes/
        └── Sync_Logs/
```

---

## Quick Start (Local)

### 1. Prerequisites
- **Python 3.11+** (tested on Python 3.13)
- **Node.js** (on `PATH` — for Next.js and `yt-dlp` JS challenge solving)
- **FFmpeg** (on `PATH`, or provided via `imageio-ffmpeg`)

### 2. Install Dependencies
```powershell
pip install -r requirements.txt
cd frontend
npm.cmd install
cd ..
```

### 3. Configure `.env`
Copy `.env.example` to `.env` and configure what you need:
- **Shared Drive Mount (optional):** `SCENEHUNTER_SHARED_ROOT=G:/My Drive/SceneHunter`
  *(If the configured drive letter is not mounted, `src/config.py` automatically falls back to the local repository folder instead of crashing.)*
- **One-Click Google Drive OAuth (optional, developer setup once):**
  1. Enable **Google Drive API** in Google Cloud Console.
  2. Configure OAuth consent screen (`External`, add your Gmail under **Test users**).
  3. Create an **OAuth client ID** (`Web application`) with Authorized redirect URI:
     `http://127.0.0.1:8000/api/drive/oauth/callback`
  4. Add to `.env`:
     ```env
     SCENEHUNTER_GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
     SCENEHUNTER_GOOGLE_CLIENT_SECRET=your-client-secret
     ```
  5. Test configuration: `python scripts\test_drive_credentials.py`
- **Other options:** `DATABASE_URL`, `SIMILARITY_THRESHOLD` (default `0.40`), `SCAN_FRAME_STRIDE` (default `12`), `FRAME_ACCURATE_CLIPS`, `SAVE_ALL_FRAMES`, `YOUTUBE_API_KEY`, `META_PAGE_ID`, `META_IG_USER_ID`, `META_PAGE_ACCESS_TOKEN`.

### 4. Start Both Servers (One Command)
Double-click **`start.bat`** or run:
```bat
.\start.bat
```
- **Backend:** `http://127.0.0.1:8000`
- **Frontend:** `http://localhost:3000` *(builds automatically if `frontend\.next\BUILD_ID` is missing)*

Or run manually in separate terminals:
```powershell
python -m uvicorn src.web.app:app --host 127.0.0.1 --port 8000
cd frontend; npm.cmd run build; npm.cmd run start -- -p 3000
```

---

## Linked Local + Google Colab GPU Workflow

Both **Local PC** (`run_local_drive_worker.bat`) and **Google Colab** (`colab_drive_worker.ipynb`) share `state/<show>__<char>__progress.json` and `data/library.db` on Google Drive:

- **3-Layer Duplicate Prevention:** Checks checkpoint JSON, `library/.../Episode_NNNN/`, and `library.db`.
- **Local SSD Staging on Colab:** Writes clips, screenshots, and `meta.json` to fast local SSD (`/tmp`) during extraction, then syncs the finished episode folder to Drive once (`_sync_staged_library_to_drive`) and rewrites DB paths.
- **Auto-Delete Source Video:** Cleans up each temporary MP4 after saving extracted outputs.
- **Tip:** Stop Colab before running locally on the same show/character so both resume cleanly without duplicating work.

### Running Locally Linked to Drive
```bat
.\run_local_drive_worker.bat
```

### Running on Google Colab (T4 / L4 / A100 GPU)
1. Open **`colab_drive_worker.ipynb`** in Google Colab.
2. Select **Runtime → Change runtime type → T4 GPU** (or L4/A100 on Colab Pro).
3. In **Cell 3**, set `REPO_URL = 'https://github.com/dhruvinvarmora/scenehunter-ai.git'` (or upload `SceneHunter_colab_bundle.zip` to `My Drive/SceneHunter/`).
4. Ensure your character reference image exists at `My Drive/SceneHunter/data/references/<character_slug>.jpg` for first-time enrollment.
5. In **Cell 4**, set `SCAN_STRIDE = 25` for fastest scanning (1 sample/sec, catches every 1-second appearance), or lower it (`6` or `1`) for denser frame sampling.
6. Run **Runtime → Run all**.

*(If YouTube returns `HTTP 403` on a cloud IP for specific episodes, retry later with `RETRY_FAILED = True` or place those MP4s into `My Drive/SceneHunter/inbox/`.)*

---

## Standalone Search & Download CLI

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

- **Studio & Search:** `GET /api/dashboard`, `GET /api/videos`, `GET /api/logs`, `GET /api/search/global`, `GET /api/system/info`
- **Characters:** `GET /api/characters`, `POST /api/characters`
- **YouTube & Media Import:** `GET /api/youtube/search`, `POST /api/youtube/compare`, `POST /api/youtube/download`, `GET /api/youtube/downloads`
- **Scanning & Queues:** `POST /api/scan`, `GET /api/scan/{job_id}`, `POST /api/queues`, `GET /api/queues`, `DELETE /api/queues/{job_id}`, `POST /api/queues/clear-finished`
- **Live Controls:** `POST /api/processing/pause`, `POST /api/processing/resume`, `GET /api/processing/live`, `WS /ws/processing`
- **Item Diagnostics:** `GET /api/queues/{job_id}/items/{item_id}/detail`, `POST /api/queues/{job_id}/retry-failed`, `POST /api/queues/{job_id}/items/{item_id}/retry`, `POST /api/queues/{job_id}/items/{item_id}/skip`, `DELETE /api/queues/{job_id}/items/{item_id}`, `PATCH /api/queues/{job_id}/reorder`
- **Media & Publishing:** `GET /api/appearances`, `GET /api/timeline`, `GET /api/compilations`, `POST /api/compilations`, `POST /api/compilations/{id}/approve`, `POST /api/compilations/{id}/publish`
- **Google Drive & Settings:** `GET /api/settings`, `PUT /api/settings`, `GET /api/drive/status`, `GET /api/drive/oauth/start`, `GET /api/drive/oauth/callback`, `POST /api/drive/test`, `POST /api/drive/sync`, `PATCH /api/drive/config`, `POST /api/drive/uploads/pause`, `POST /api/drive/uploads/resume`, `POST /api/drive/uploads/retry`, `POST /api/drive/disconnect`

---

## Running Tests & Build Checks

```powershell
# Backend test suite (21 tests)
python -m pytest -v

# Google Drive OAuth credential check
python scripts\test_drive_credentials.py

# Frontend production build check (21 static pages)
cd frontend
npm.cmd run build
```

---

## Copyright & Authorized Sources Notice
Use only authorized video sources and respect copyright and platform terms. YouTube search results are intended for discovery; do not attempt to bypass platform restrictions on copyrighted streams.
