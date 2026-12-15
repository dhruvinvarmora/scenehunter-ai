"""FastAPI backend for SceneHunter AI (REST API + static media serving)."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
from pathlib import Path
from typing import Any, Optional

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from src.config import BASE_DIR, settings, slugify
from src.pipeline import (
    create_compilation_from_ids,
    enroll_character,
    scan_and_extract_from_url,
    scan_and_extract_video,
)
from src.social.meta_publisher import MetaPublisher
from src.drive.credentials import (
    create_pkce_auth_url,
    disconnect_google_drive,
    exchange_oauth_code,
    get_oauth_app_config,
)
from src.drive.sync_manager import drive_sync_manager
from src.storage.pg_database import PGDatabase
from datetime import datetime, timezone
from src.video.downloader import download_video_url, search_and_download_text
from src.video.queue_worker import queue_coordinator, run_sequential_queue
from src.video.youtube_api import search_youtube_live
from youtube_search import YouTubeSearchError, compare_search_methods
from media_import import (
    MediaImportError,
    import_authorized_url,
    import_local_file,
    inspect_media,
)
from character_detection import CharacterDetectionError, analyze_episode_for_character

settings.ensure_dirs()
app = FastAPI(title="SceneHunter AI API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DOWNLOADS_DIR = settings.data_dir / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

LOCAL_LIBRARY_DIR = BASE_DIR / "library"
LOCAL_COMPILATIONS_DIR = BASE_DIR / "compilations"
LOCAL_REFERENCES_DIR = BASE_DIR / "data" / "references"
LOCAL_DOWNLOADS_DIR = BASE_DIR / "data" / "downloads"

app.mount("/media/library", StaticFiles(directory=str(settings.library_dir)), name="library")
app.mount("/media/compilations", StaticFiles(directory=str(settings.compilations_dir)), name="compilations")
app.mount("/media/references", StaticFiles(directory=str(settings.references_dir)), name="references")
app.mount("/media/downloads", StaticFiles(directory=str(DOWNLOADS_DIR)), name="downloads")

if LOCAL_LIBRARY_DIR.exists() and LOCAL_LIBRARY_DIR.resolve() != settings.library_dir.resolve():
    app.mount("/media/local-library", StaticFiles(directory=str(LOCAL_LIBRARY_DIR)), name="local-library")
if LOCAL_COMPILATIONS_DIR.exists() and LOCAL_COMPILATIONS_DIR.resolve() != settings.compilations_dir.resolve():
    app.mount("/media/local-compilations", StaticFiles(directory=str(LOCAL_COMPILATIONS_DIR)), name="local-compilations")
if LOCAL_REFERENCES_DIR.exists() and LOCAL_REFERENCES_DIR.resolve() != settings.references_dir.resolve():
    app.mount("/media/local-references", StaticFiles(directory=str(LOCAL_REFERENCES_DIR)), name="local-references")
if LOCAL_DOWNLOADS_DIR.exists() and LOCAL_DOWNLOADS_DIR.resolve() != DOWNLOADS_DIR.resolve():
    app.mount("/media/local-downloads", StaticFiles(directory=str(LOCAL_DOWNLOADS_DIR)), name="local-downloads")

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

db = PGDatabase()
SCAN_JOBS: dict[str, dict] = {}


def _cleanup_stale_running_jobs() -> None:
    """Recover interrupted jobs on server restart without discarding pending episodes."""
    try:
        interrupted_any = False
        for job in db.list_episode_queues():
            if job.get("status") in ("running", "processing", "pausing"):
                interrupted_any = True
                for it in job.get("items", []):
                    if it.get("status") == "processing":
                        db.update_queue_item(
                            it["id"],
                            status="failed",
                            stage="failed",
                            error_message="Interrupted by server restart.",
                        )
                updated = db.recompute_job_counts(job["id"])
                if updated and any(
                    it.get("status") == "pending" for it in updated.get("items", [])
                ):
                    db.update_queue_job_progress(
                        job["id"],
                        status="paused",
                        current_episode=None,
                        paused_at=datetime.now(timezone.utc).isoformat(),
                        clear_pause_requested=True,
                    )
        if interrupted_any:
            db.set_queue_control_state("paused", reason="server_restart_recovery")
    except Exception:
        pass


_cleanup_stale_running_jobs()

import threading as _threading
_threading.Thread(
    target=lambda: drive_sync_manager.run_startup_sync(db),
    daemon=True,
).start()
drive_sync_manager.start_background_worker(db)


def _to_media_url(
    path_str: str,
    base_dir: Path,
    mount_prefix: str,
    fallback_dir: Optional[Path] = None,
    fallback_prefix: Optional[str] = None,
) -> str:
    if not path_str:
        return ""
    resolved = Path(path_str).resolve()
    try:
        rel = resolved.relative_to(base_dir.resolve())
        return f"{mount_prefix}/{rel.as_posix()}"
    except ValueError:
        if fallback_dir is not None and fallback_prefix:
            try:
                rel = resolved.relative_to(fallback_dir.resolve())
                return f"{fallback_prefix}/{rel.as_posix()}"
            except ValueError:
                pass
        return ""


def _enrich_appearance(row: dict[str, Any]) -> dict[str, Any]:
    row["clip_url"] = _to_media_url(
        row["clip_path"],
        settings.library_dir,
        "/media/library",
        LOCAL_LIBRARY_DIR,
        "/media/local-library",
    )
    row["frame_url"] = _to_media_url(
        row["frame_path"],
        settings.library_dir,
        "/media/library",
        LOCAL_LIBRARY_DIR,
        "/media/local-library",
    )
    return row


class BuildCompilationRequest(BaseModel):
    title: str
    appearance_ids: list[int]
    format: str = "9:16"
    aspect_mode: str = "face_crop"


class PublishRequest(BaseModel):
    platform: str
    caption: str = ""
    dry_run: bool = False


class QueueEpisodeInput(BaseModel):
    episode_number: int
    episode_title: Optional[str] = None
    source_path: Optional[str] = None
    source_url: Optional[str] = None
    delete_after_scan: bool = True


class CreateQueueRequest(BaseModel):
    show_name: str
    character_slug: str
    start_episode: int
    end_episode: int
    source_mode: str = "local"
    local_folder: Optional[str] = None
    licensed_url_template: Optional[str] = None
    delete_after_scan: bool = True
    episodes: list[QueueEpisodeInput] = []


class SettingsUpdateRequest(BaseModel):
    similarity_threshold: Optional[float] = None
    scan_frame_stride: Optional[int] = None
    frame_accurate_clips: Optional[bool] = None
    save_all_frames: Optional[bool] = None
    youtube_api_key: Optional[str] = None
    meta_page_id: Optional[str] = None
    meta_ig_user_id: Optional[str] = None
    meta_page_access_token: Optional[str] = None


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html", {})


@app.get("/api/dashboard")
def api_dashboard() -> dict[str, Any]:
    stats = db.get_dashboard_stats()
    queues = db.list_episode_queues()[:5]
    recent_clips = [_enrich_appearance(r) for r in db.search_appearances(limit=8)]
    return {"stats": stats, "recent_queues": queues, "recent_appearances": recent_clips}


@app.get("/api/characters")
def list_characters() -> list[dict]:
    chars = db.list_characters()
    for c in chars:
        c["reference_url"] = _to_media_url(
            c["reference_image_path"], settings.references_dir, "/media/references"
        )
    return chars


@app.post("/api/characters")
async def api_enroll_character(
    name: str = Form(...),
    image: UploadFile = File(...),
) -> dict:
    suffix = Path(image.filename or "ref.jpg").suffix or ".jpg"
    tmp_path = settings.references_dir / f"upload_{slugify(name)}{suffix}"
    with open(tmp_path, "wb") as fh:
        shutil.copyfileobj(image.file, fh)
    try:
        res = enroll_character(db, name=name, reference_image_path=tmp_path)
        res["reference_url"] = _to_media_url(
            res["reference_image_path"], settings.references_dir, "/media/references"
        )
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class YouTubeDownloadRequest(BaseModel):
    query: Optional[str] = None
    url: Optional[str] = None
    title: Optional[str] = None


@app.get("/api/youtube/search")
def api_youtube_search(
    q: str,
    max_results: int = 12,
    duration: str = "any",
    definition: str = "any",
    order: str = "relevance",
    published_after: Optional[str] = None,
) -> dict[str, Any]:
    if not q.strip():
        return {"source": "none", "results": []}
    saved = db.get_settings_map()
    api_key = saved.get("youtube_api_key") or settings.youtube_api_key
    try:
        return search_youtube_live(
            query=q.strip(),
            max_results=max_results,
            duration_filter=duration,
            definition=definition,
            order=order,
            published_after=published_after or None,
            api_key=api_key,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/youtube/download")
def api_youtube_download(req: YouTubeDownloadRequest) -> dict[str, Any]:
    """Search YouTube by text or download a specific URL to data/downloads using JS runtimes."""
    raw_url = (req.url or "").strip()
    raw_query = (req.query or "").strip()
    if not raw_url and not raw_query:
        raise HTTPException(
            status_code=400,
            detail="Provide either a search text query or a YouTube URL.",
        )

    try:
        if raw_url:
            file_path, meta = download_video_url(url=raw_url, dest_dir=DOWNLOADS_DIR)
        else:
            file_path, meta = search_and_download_text(
                query=raw_query, dest_dir=DOWNLOADS_DIR
            )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        clean_err = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).strip()
        raise HTTPException(status_code=400, detail=clean_err) from exc

    return {
        "id": meta.get("id", file_path.stem),
        "title": (req.title or "").strip() or meta.get("title") or file_path.stem,
        "channel": meta.get("channel") or "YouTube",
        "webpage_url": meta.get("webpage_url") or raw_url,
        "file_path": str(file_path),
        "filename": file_path.name,
        "size_bytes": file_path.stat().st_size if file_path.exists() else 0,
        "download_url": _to_media_url(str(file_path), DOWNLOADS_DIR, "/media/downloads"),
    }


@app.get("/api/youtube/downloads")
def api_youtube_downloads() -> list[dict[str, Any]]:
    """List downloaded MP4 videos stored in data/downloads."""
    DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    for path in sorted(
        DOWNLOADS_DIR.iterdir(),
        key=lambda p: p.stat().st_mtime if p.is_file() else 0,
        reverse=True,
    ):
        if path.is_file() and path.suffix.lower() in {".mp4", ".mkv", ".mov", ".webm"}:
            items.append(
                {
                    "id": path.stem,
                    "filename": path.name,
                    "file_path": str(path.resolve()),
                    "size_bytes": path.stat().st_size,
                    "download_url": _to_media_url(
                        str(path), DOWNLOADS_DIR, "/media/downloads"
                    ),
                }
            )
    return items


@app.post("/api/queues")
def api_create_queue(
    req: CreateQueueRequest, background_tasks: BackgroundTasks
) -> dict[str, Any]:
    char = db.get_character(req.character_slug)
    if not char:
        raise HTTPException(status_code=404, detail=f"Character '{req.character_slug}' not found.")

    episodes_payload: list[dict[str, Any]] = [e.model_dump() for e in req.episodes]
    if not episodes_payload and req.local_folder:
        folder = Path(req.local_folder)
        if not folder.exists():
            raise HTTPException(status_code=404, detail=f"Folder not found: {req.local_folder}")
        video_files = [
            p
            for p in sorted(folder.iterdir())
            if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".avi", ".mov"}
        ]
        by_ep: dict[int, Path] = {}
        for vf in video_files:
            m = re.search(r"(?:ep|episode|e)?\s*[_\-\.]?\s*(\d+)", vf.stem, re.IGNORECASE)
            if m:
                by_ep[int(m.group(1))] = vf
        for ep_num in range(req.start_episode, req.end_episode + 1):
            matched = by_ep.get(ep_num)
            episodes_payload.append(
                {
                    "episode_number": ep_num,
                    "episode_title": f"{req.show_name} - Episode {ep_num}",
                    "source_path": str(matched) if matched else None,
                    "source_url": None,
                    "delete_after_scan": False,
                }
            )
    elif not episodes_payload and req.source_mode == "youtube":
        for ep_num in range(req.start_episode, req.end_episode + 1):
            episodes_payload.append(
                {
                    "episode_number": ep_num,
                    "episode_title": f"{req.show_name} - Episode {ep_num}",
                    "source_path": None,
                    "source_url": "auto:youtube",
                    "delete_after_scan": req.delete_after_scan,
                }
            )
    elif not episodes_payload and req.source_mode == "licensed" and req.licensed_url_template:
        tmpl = req.licensed_url_template.strip()
        for ep_num in range(req.start_episode, req.end_episode + 1):
            url = tmpl.format(ep=ep_num, ep_padded=str(ep_num).zfill(4))
            episodes_payload.append(
                {
                    "episode_number": ep_num,
                    "episode_title": f"{req.show_name} - Episode {ep_num}",
                    "source_path": None,
                    "source_url": url,
                    "delete_after_scan": req.delete_after_scan,
                }
            )

    if not episodes_payload:
        raise HTTPException(status_code=400, detail="No episodes provided or matched.")

    job_id = db.create_episode_queue(
        show_name=req.show_name,
        character_id=char["id"],
        start_episode=req.start_episode,
        end_episode=req.end_episode,
        episodes=episodes_payload,
    )
    queue_coordinator.enqueue_or_start(db, job_id)
    return db.get_episode_queue(job_id) or {"id": job_id}


class PauseRequest(BaseModel):
    reason: Optional[str] = None


class ResumeRequest(BaseModel):
    job_id: Optional[int] = None


class RetryItemRequest(BaseModel):
    source_path: Optional[str] = None
    source_url: Optional[str] = None


class ReorderItemsRequest(BaseModel):
    ordered_item_ids: list[int]


@app.post("/api/processing/pause")
def api_pause_processing(req: Optional[PauseRequest] = None) -> dict[str, Any]:
    res = queue_coordinator.request_pause(
        db, reason=(req.reason if req and req.reason else "user_requested")
    )
    return {**res, "snapshot": _build_live_processing_snapshot()}


@app.post("/api/processing/resume")
def api_resume_processing(req: Optional[ResumeRequest] = None) -> dict[str, Any]:
    try:
        res = queue_coordinator.resume(db, job_id=req.job_id if req else None)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {**res, "snapshot": _build_live_processing_snapshot()}


@app.get("/api/queues")
def api_list_queues() -> list[dict[str, Any]]:
    return db.list_episode_queues()


@app.post("/api/queues/clear-finished")
def api_clear_finished_queues() -> dict[str, Any]:
    """Remove terminal completed/failed queue jobs so active/paused/pending jobs remain."""
    removed = db.clear_finished_queue_jobs()
    return {"removed": removed}


@app.get("/api/queues/{job_id}")
def api_get_queue(job_id: int) -> dict[str, Any]:
    job = db.get_episode_queue(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Queue job not found")
    return job


@app.delete("/api/queues/{job_id}")
def api_delete_queue(job_id: int) -> dict[str, Any]:
    try:
        deleted = db.delete_queue_job(job_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Queue job not found")
    return {"deleted": True, "job_id": job_id}


@app.post("/api/queues/{job_id}/retry-failed")
def api_retry_failed_items(job_id: int) -> dict[str, Any]:
    try:
        retried_count, job = db.retry_failed_items(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if retried_count > 0:
        queue_coordinator.enqueue_or_start(db, job_id)
    return {"retried_count": retried_count, "job": job}


@app.post("/api/queues/{job_id}/items/{item_id}/retry")
def api_retry_queue_item(
    job_id: int, item_id: int, req: Optional[RetryItemRequest] = None
) -> dict[str, Any]:
    src_path = req.source_path.strip() if req and req.source_path else None
    src_url = req.source_url.strip() if req and req.source_url else None
    if src_path and not Path(src_path).is_file():
        raise HTTPException(status_code=404, detail=f"Source file not found: {src_path}")
    try:
        item, job = db.retry_queue_item(
            job_id, item_id, source_path=src_path, source_url=src_url
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    queue_coordinator.enqueue_or_start(db, job_id)
    return {"item": item, "job": job}


@app.post("/api/queues/{job_id}/items/{item_id}/skip")
def api_skip_queue_item(job_id: int, item_id: int) -> dict[str, Any]:
    try:
        item, job = db.skip_queue_item(job_id, item_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"item": item, "job": job}


@app.delete("/api/queues/{job_id}/items/{item_id}")
def api_delete_queue_item(job_id: int, item_id: int) -> dict[str, Any]:
    try:
        job = db.delete_queue_item(job_id, item_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"deleted": True, "job": job}


@app.patch("/api/queues/{job_id}/reorder")
def api_reorder_queue_items(job_id: int, req: ReorderItemsRequest) -> dict[str, Any]:
    try:
        job = db.reorder_queue_items(job_id, req.ordered_item_ids)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"job": job}


@app.get("/api/queues/{job_id}/items/{item_id}/detail")
def api_get_queue_item_detail(job_id: int, item_id: int) -> dict[str, Any]:
    detail = db.get_queue_item_detail(
        job_id,
        item_id,
        library_dir=settings.library_dir,
        references_dir=settings.references_dir,
    )
    if not detail:
        raise HTTPException(status_code=404, detail="Queue item not found")
    return detail


@app.post("/api/scan")
def api_scan_video(
    background_tasks: BackgroundTasks,
    character_slug: str = Form(...),
    video_path: Optional[str] = Form(None),
    video_url: Optional[str] = Form(None),
    delete_after_scan: bool = Form(True),
    show_name: Optional[str] = Form(None),
    episode_number: Optional[str] = Form(None),
    episode_title: Optional[str] = Form(None),
    save_all_frames: bool = Form(True),
) -> dict:
    has_path = bool(video_path and video_path.strip())
    has_url = bool(video_url and video_url.strip())
    if not has_path and not has_url:
        raise HTTPException(status_code=400, detail="Provide either video_path or video_url.")
    if has_path and not Path(video_path.strip()).exists():
        raise HTTPException(status_code=404, detail=f"Video file not found: {video_path}")
    job_id = f"{character_slug}_{len(SCAN_JOBS) + 1}"
    SCAN_JOBS[job_id] = {"status": "running", "progress": "0%", "result": None, "error": None}

    def _run() -> None:
        try:
            def _cb(done: int, total: int) -> None:
                SCAN_JOBS[job_id]["progress"] = f"{int(done * 100 / max(total, 1))}%"

            if has_url:
                SCAN_JOBS[job_id]["progress"] = "downloading..."
                res = scan_and_extract_from_url(
                    db=db,
                    character_slug=character_slug,
                    url=video_url.strip(),
                    show_name=show_name or None,
                    episode_number=episode_number or None,
                    episode_title=episode_title or None,
                    save_all_frames=save_all_frames,
                    delete_after_scan=delete_after_scan,
                    progress_cb=_cb,
                )
            else:
                res = scan_and_extract_video(
                    db=db,
                    character_slug=character_slug,
                    video_path=video_path.strip(),
                    show_name=show_name or None,
                    episode_number=episode_number or None,
                    episode_title=episode_title or None,
                    save_all_frames=save_all_frames,
                    progress_cb=_cb,
                )
            SCAN_JOBS[job_id]["status"] = "completed"
            SCAN_JOBS[job_id]["result"] = res
        except Exception as exc:
            SCAN_JOBS[job_id]["status"] = "failed"
            SCAN_JOBS[job_id]["error"] = str(exc)

    background_tasks.add_task(_run)
    return {"job_id": job_id, "status": "running"}


@app.get("/api/scan/{job_id}")
def api_scan_status(job_id: str) -> dict:
    job = SCAN_JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Scan job not found")
    return job


@app.get("/api/appearances")
def api_search_appearances(
    character: Optional[str] = None,
    episode: Optional[str] = None,
    scene: Optional[str] = None,
    min_confidence: Optional[float] = None,
    q: Optional[str] = None,
    limit: int = 200,
) -> list[dict]:
    rows = db.search_appearances(
        character_slug=character or None,
        episode_slug=episode or None,
        scene_id=scene or None,
        min_confidence=min_confidence,
        query=q or None,
        limit=limit,
    )
    return [_enrich_appearance(r) for r in rows]


@app.get("/api/timeline")
def api_timeline(character: Optional[str] = None) -> list[dict[str, Any]]:
    groups = db.get_timeline(character_slug=character or None)
    for g in groups:
        g["appearances"] = [_enrich_appearance(a) for a in g["appearances"]]
    return groups


@app.get("/api/compilations")
def api_list_compilations() -> list[dict]:
    comps = db.list_compilations()
    for c in comps:
        c["video_url"] = _to_media_url(
            c["output_path"], settings.compilations_dir, "/media/compilations"
        )
        c["publish_logs"] = db.list_publish_logs(c["id"])
    return comps


@app.post("/api/compilations")
def api_create_compilation(req: BuildCompilationRequest) -> dict:
    try:
        res = create_compilation_from_ids(
            db=db,
            title=req.title,
            appearance_ids=req.appearance_ids,
            fmt=req.format,
            aspect_mode=req.aspect_mode,
        )
        res["video_url"] = _to_media_url(
            res["output_path"], settings.compilations_dir, "/media/compilations"
        )
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/compilations/{compilation_id}/approve")
def api_approve_compilation(compilation_id: int) -> dict:
    if not db.approve_compilation(compilation_id):
        raise HTTPException(status_code=404, detail="Compilation not found")
    return {"id": compilation_id, "status": "approved"}


@app.post("/api/compilations/{compilation_id}/publish")
def api_publish_compilation(compilation_id: int, req: PublishRequest) -> dict:
    saved = db.get_settings_map()
    pub = MetaPublisher(
        db,
        page_id=saved.get("meta_page_id") or settings.meta_page_id,
        ig_user_id=saved.get("meta_ig_user_id") or settings.meta_ig_user_id,
        access_token=saved.get("meta_page_access_token") or settings.meta_page_access_token,
    )
    try:
        return pub.publish(
            compilation_id=compilation_id,
            platform=req.platform,
            caption=req.caption,
            dry_run=req.dry_run,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/settings")
def api_get_settings() -> dict[str, Any]:
    saved = db.get_settings_map()
    return {
        "database_url": settings.database_url,
        "library_dir": str(settings.library_dir),
        "similarity_threshold": float(
            saved.get("similarity_threshold", settings.similarity_threshold)
        ),
        "scan_frame_stride": int(
            saved.get("scan_frame_stride", settings.scan_frame_stride)
        ),
        "frame_accurate_clips": saved.get(
            "frame_accurate_clips", str(settings.frame_accurate_clips).lower()
        ) == "true",
        "save_all_frames": saved.get(
            "save_all_frames", str(settings.save_all_frames).lower()
        ) == "true",
        "youtube_api_key": saved.get("youtube_api_key", settings.youtube_api_key),
        "meta_page_id": saved.get("meta_page_id", settings.meta_page_id),
        "meta_ig_user_id": saved.get("meta_ig_user_id", settings.meta_ig_user_id),
        "meta_page_access_token": saved.get(
            "meta_page_access_token", settings.meta_page_access_token
        ),
    }


@app.put("/api/settings")
def api_update_settings(req: SettingsUpdateRequest) -> dict[str, Any]:
    updates: dict[str, str] = {}
    if req.similarity_threshold is not None:
        updates["similarity_threshold"] = str(req.similarity_threshold)
        settings.similarity_threshold = req.similarity_threshold
    if req.scan_frame_stride is not None:
        updates["scan_frame_stride"] = str(max(1, req.scan_frame_stride))
        settings.scan_frame_stride = max(1, req.scan_frame_stride)
    if req.frame_accurate_clips is not None:
        updates["frame_accurate_clips"] = str(req.frame_accurate_clips).lower()
        settings.frame_accurate_clips = req.frame_accurate_clips
    if req.save_all_frames is not None:
        updates["save_all_frames"] = str(req.save_all_frames).lower()
        settings.save_all_frames = req.save_all_frames
    if req.youtube_api_key is not None:
        updates["youtube_api_key"] = req.youtube_api_key
        settings.youtube_api_key = req.youtube_api_key
    if req.meta_page_id is not None:
        updates["meta_page_id"] = req.meta_page_id
        settings.meta_page_id = req.meta_page_id
    if req.meta_ig_user_id is not None:
        updates["meta_ig_user_id"] = req.meta_ig_user_id
        settings.meta_ig_user_id = req.meta_ig_user_id
    if req.meta_page_access_token is not None:
        updates["meta_page_access_token"] = req.meta_page_access_token
        settings.meta_page_access_token = req.meta_page_access_token

    db.save_settings_map(updates)
    return api_get_settings()


class CompareSearchRequest(BaseModel):
    show_name: str
    episode_number: int = 1
    alternative_queries: Optional[list[str]] = None
    manual_url: Optional[str] = None
    official_channel_hint: str = "Sony SAB"
    max_results: int = 8
    allow_ytdlp_fallback: bool = True


class MediaInspectRequest(BaseModel):
    file_path: str


class MediaImportRequest(BaseModel):
    source_path: Optional[str] = None
    source_url: Optional[str] = None
    show_name: str = "Taarak Mehta Ka Ooltah Chashmah"
    character_name: str = "Jethalal"
    episode_number: int = 1


@app.post("/api/youtube/compare")
def api_youtube_compare(req: CompareSearchRequest) -> dict[str, Any]:
    saved = db.get_settings_map()
    api_key = saved.get("youtube_api_key") or settings.youtube_api_key
    result = compare_search_methods(
        show_name=req.show_name,
        episode_number=req.episode_number,
        alternative_queries=req.alternative_queries,
        manual_url=req.manual_url,
        official_channel_hint=req.official_channel_hint,
        max_results=req.max_results,
        api_key=api_key,
        allow_ytdlp_fallback=req.allow_ytdlp_fallback,
    )
    report_dir = settings.base_dir / "SceneHunter" / "Reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "latest_search_comparison.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    return result


@app.get("/api/youtube/compare")
def api_youtube_compare_get(
    show_name: str = "Taarak Mehta Ka Ooltah Chashmah",
    episode_number: int = 1,
    manual_url: Optional[str] = None,
    official_channel_hint: str = "Sony SAB",
    max_results: int = 8,
    allow_ytdlp_fallback: bool = True,
) -> dict[str, Any]:
    return api_youtube_compare(
        CompareSearchRequest(
            show_name=show_name,
            episode_number=episode_number,
            manual_url=manual_url,
            official_channel_hint=official_channel_hint,
            max_results=max_results,
            allow_ytdlp_fallback=allow_ytdlp_fallback,
        )
    )


@app.post("/api/media/inspect")
def api_media_inspect(req: MediaInspectRequest) -> dict[str, Any]:
    try:
        return inspect_media(req.file_path).to_dict()
    except MediaImportError as exc:
        raise HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message}) from exc


@app.post("/api/media/import")
def api_media_import(req: MediaImportRequest) -> dict[str, Any]:
    from character_detection import build_episode_folder_structure

    folders = build_episode_folder_structure(
        base_root=settings.base_dir / "SceneHunter",
        show_name=req.show_name,
        character_name=req.character_name,
        episode_number=req.episode_number,
    )
    try:
        if req.source_path:
            return import_local_file(req.source_path, folders["original"])
        if req.source_url:
            return import_authorized_url(req.source_url, folders["original"])
        raise HTTPException(status_code=400, detail="Provide source_path or source_url.")
    except MediaImportError as exc:
        raise HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message}) from exc


@app.get("/api/reports")
def api_reports() -> dict[str, Any]:
    scenehunter_root = settings.base_dir / "SceneHunter"
    search_report_path = scenehunter_root / "Reports" / "latest_search_comparison.json"
    latest_search_comparison = None
    if search_report_path.exists():
        try:
            latest_search_comparison = json.loads(search_report_path.read_text(encoding="utf-8"))
        except Exception:
            latest_search_comparison = None

    episode_reports: list[dict[str, Any]] = []
    shows_dir = scenehunter_root / "Shows"
    if shows_dir.exists():
        for rpt in sorted(shows_dir.rglob("episode_*_report.json"), reverse=True):
            try:
                episode_reports.append(json.loads(rpt.read_text(encoding="utf-8")))
            except Exception:
                continue

    return {
        "latest_search_comparison": latest_search_comparison,
        "episode_reports": episode_reports,
        "stats": db.get_dashboard_stats(),
    }


def _build_live_processing_snapshot() -> dict[str, Any]:
    queues = db.list_episode_queues()
    stats = db.get_dashboard_stats()
    ctrl = db.get_queue_control_state()
    durations: list[float] = []
    for q in queues:
        total = max(int(q.get("total_episodes", 0)), 1)
        done = (
            int(q.get("completed_episodes", 0))
            + int(q.get("failed_episodes", 0))
            + int(q.get("skipped_episodes", 0))
        )
        active_item_in_q = next(
            (it for it in q.get("items", []) if it.get("status") == "processing"),
            None,
        )
        in_flight_frac = (
            (int(active_item_in_q.get("progress_pct", 0)) / 100.0)
            if active_item_in_q
            else 0.0
        )
        q["processing_percentage"] = min(
            100, int(round(((done + in_flight_frac) / total) * 100))
        )
        for it in q.get("items", []):
            if (
                it.get("status") == "completed"
                and it.get("started_at")
                and it.get("completed_at")
            ):
                try:
                    t0 = datetime.fromisoformat(it["started_at"])
                    t1 = datetime.fromisoformat(it["completed_at"])
                    sec = (t1 - t0).total_seconds()
                    if sec > 0:
                        durations.append(sec)
                except Exception:
                    pass

    active_job = next(
        (
            q
            for q in queues
            if q.get("status") in ("running", "processing", "pausing")
        ),
        queues[0] if queues else None,
    )

    total_queued = sum(int(q.get("total_episodes", 0)) for q in queues)
    completed_eps = sum(int(q.get("completed_episodes", 0)) for q in queues)
    failed_eps = sum(int(q.get("failed_episodes", 0)) for q in queues)
    skipped_eps = sum(int(q.get("skipped_episodes", 0)) for q in queues)
    pending_eps = max(0, total_queued - completed_eps - failed_eps - skipped_eps)

    avg_ep_sec = round(sum(durations) / len(durations), 1) if durations else None
    eta_sec = (
        round(avg_ep_sec * pending_eps, 1)
        if avg_ep_sec is not None and pending_eps > 0
        else None
    )

    active_item = None
    active_stage = "idle"
    current_stage = "Idle"
    if active_job:
        if active_job.get("status") in ("running", "processing", "pausing"):
            active_item = next(
                (
                    it
                    for it in active_job.get("items", [])
                    if it.get("status") == "processing"
                ),
                None,
            )
            if active_item:
                active_stage = str(active_item.get("stage") or "scanning")
                pct = int(active_item.get("progress_pct", 0))
                if active_stage == "acquiring":
                    current_stage = "Downloading / acquiring episode..."
                elif active_stage == "detecting_scenes":
                    current_stage = "Detecting scenes..."
                elif active_stage == "extracting":
                    current_stage = "Extracting clips & screenshots..."
                elif pct < 100:
                    current_stage = f"Scanning frames (stride {settings.scan_frame_stride}) — {pct}%"
                else:
                    current_stage = "Finalizing episode..."
            else:
                active_stage = "pending"
                current_stage = "Preparing next episode..."
        else:
            active_stage = str(active_job.get("status", "idle"))
            current_stage = active_stage

    return {
        "queue_state": ctrl["state"],
        "pause_requested_at": active_job.get("pause_requested_at") if active_job else None,
        "queue_pause_reason": ctrl.get("reason"),
        "current_show": active_job.get("show_name") if active_job else None,
        "current_episode": active_job.get("current_episode") if active_job else None,
        "current_stage": current_stage,
        "active_stage": active_stage,
        "active_item": active_item,
        "total_episodes_queued": total_queued,
        "completed_episodes": completed_eps,
        "failed_episodes": failed_eps,
        "skipped_episodes": skipped_eps,
        "pending_episodes": pending_eps,
        "avg_episode_sec": avg_ep_sec,
        "eta_sec": eta_sec,
        "clips_extracted": stats.get("total_clips_extracted", 0),
        "images_extracted": stats.get("total_images_extracted", 0),
        "processing_percentage": active_job.get("processing_percentage", 0) if active_job else 0,
        "queues": queues,
    }


@app.get("/api/processing/live")
def api_processing_live() -> dict[str, Any]:
    return _build_live_processing_snapshot()


@app.get("/api/drive/status")
def api_drive_status() -> dict[str, Any]:
    """Return unified Google Drive OAuth, cloud sync, upload queue, and Colab checkpoint status."""
    state_dir = settings.shared_root / "state"
    checkpoints: list[dict[str, Any]] = []
    if state_dir.exists():
        for p in sorted(state_dir.glob("*__progress.json")):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                checkpoints.append(
                    {
                        "file": p.name,
                        "show_name": data.get("show_name", ""),
                        "character_slug": data.get("character_slug", ""),
                        "last_completed_episode": data.get("last_completed_episode"),
                        "next_pending_episode": data.get("next_pending_episode"),
                        "completed_count": len(data.get("completed_episodes") or []),
                        "failed_count": len(data.get("failed_episodes") or {}),
                        "updated_at": data.get("updated_at"),
                    }
                )
            except Exception:
                pass
    summary = drive_sync_manager.get_status_summary(db)
    return {
        "shared_root": str(settings.shared_root),
        "is_shared_drive": settings.shared_root != settings.base_dir or summary["connected"],
        "db_path": str(settings.db_path),
        "library_dir": str(settings.library_dir),
        "inbox_dir": str(settings.shared_root / "inbox"),
        "checkpoints": checkpoints,
        **summary,
    }


@app.get("/api/drive/oauth/start")
def api_drive_oauth_start(return_to: str = "/drive") -> dict[str, str]:
    """Start one-click Google OAuth PKCE flow for Desktop/Local app."""
    cfg = get_oauth_app_config()
    if not cfg.configured:
        raise HTTPException(
            status_code=503,
            detail="Google Drive sign-in is not configured in this application build.",
        )
    auth_url, _state = create_pkce_auth_url(cfg, return_to=return_to)
    return {"auth_url": auth_url}


@app.get("/api/drive/oauth/callback")
def api_drive_oauth_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
) -> RedirectResponse:
    """Handle Google OAuth loopback callback, persist tokens securely, and redirect to UI."""
    frontend_base = "http://localhost:3000"
    if error:
        return RedirectResponse(url=f"{frontend_base}/drive?oauth_error={error}")
    if not code or not state:
        return RedirectResponse(url=f"{frontend_base}/drive?oauth_error=missing_code")
    try:
        cfg = get_oauth_app_config()
        _tokens, return_to = exchange_oauth_code(cfg, code, state)
        drive_sync_manager.run_startup_sync(db)
        safe_path = return_to if return_to.startswith("/") else "/drive"
        sep = "&" if "?" in safe_path else "?"
        return RedirectResponse(url=f"{frontend_base}{safe_path}{sep}connected=1")
    except Exception as exc:
        import urllib.parse

        msg = urllib.parse.quote(str(exc)[:180])
        return RedirectResponse(url=f"{frontend_base}/drive?oauth_error={msg}")


@app.post("/api/drive/test")
def api_drive_test() -> dict[str, Any]:
    """Verify Google Drive connection and permissions."""
    return drive_sync_manager.run_startup_sync(db)


@app.post("/api/drive/sync")
def api_drive_sync(project_name: str = "Taarak Mehta Ka Ooltah Chashmah") -> dict[str, Any]:
    """Synchronize project manifest, reconcile progress, and flush pending uploads."""
    status = drive_sync_manager.run_startup_sync(db, project_name=project_name)
    if drive_sync_manager.is_connected():
        upload_res = drive_sync_manager.process_pending_uploads(db, limit=50)
        status = drive_sync_manager.get_status_summary(db)
        status["last_upload_run"] = upload_res
    return status


class DriveConfigUpdateRequest(BaseModel):
    destination_folder: str


@app.patch("/api/drive/config")
def api_drive_update_config(req: DriveConfigUpdateRequest) -> dict[str, Any]:
    """Update Google Drive destination folder without re-authorizing."""
    drive_sync_manager.set_destination_folder(req.destination_folder)
    if drive_sync_manager.is_connected():
        return drive_sync_manager.run_startup_sync(db)
    return drive_sync_manager.get_status_summary(db)


@app.post("/api/drive/uploads/pause")
def api_drive_pause_uploads() -> dict[str, Any]:
    """Pause background Google Drive upload queue (local extraction continues)."""
    drive_sync_manager.pause_uploads()
    return drive_sync_manager.get_status_summary(db)


@app.post("/api/drive/uploads/resume")
def api_drive_resume_uploads() -> dict[str, Any]:
    """Resume background Google Drive upload queue."""
    drive_sync_manager.resume_uploads()
    return drive_sync_manager.get_status_summary(db)


@app.post("/api/drive/uploads/retry")
def api_drive_retry_uploads() -> dict[str, Any]:
    """Retry failed uploads in the durable Google Drive upload queue."""
    res = drive_sync_manager.retry_failed_uploads(db)
    status = drive_sync_manager.get_status_summary(db)
    status["last_upload_run"] = res
    return status


@app.post("/api/drive/disconnect")
def api_drive_disconnect() -> dict[str, Any]:
    """Disconnect Google Drive locally without deleting any cloud files."""
    disconnect_google_drive()
    drive_sync_manager.startup_state = "not_connected"
    drive_sync_manager.connection_verified = False
    drive_sync_manager.startup_message = "Disconnected. Your files in Google Drive were preserved."
    return drive_sync_manager.get_status_summary(db)


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for p in path.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def _get_memory_info() -> dict[str, Any]:
    import ctypes
    import platform

    if platform.system() == "Windows":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            total = int(mem.ullTotalPhys)
            avail = int(mem.ullAvailPhys)
            used = max(0, total - avail)
            return {
                "total_bytes": total,
                "available_bytes": avail,
                "used_bytes": used,
                "usage_pct": float(mem.dwMemoryLoad),
            }
    try:
        info: dict[str, int] = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split(":")
            if len(parts) == 2:
                val = int(parts[1].strip().split()[0]) * 1024
                info[parts[0].strip()] = val
        total = info.get("MemTotal", 0)
        avail = info.get("MemAvailable", info.get("MemFree", 0))
        used = max(0, total - avail)
        pct = round((used / total) * 100.0, 1) if total > 0 else 0.0
        return {
            "total_bytes": total,
            "available_bytes": avail,
            "used_bytes": used,
            "usage_pct": pct,
        }
    except Exception:
        return {"total_bytes": 0, "available_bytes": 0, "used_bytes": 0, "usage_pct": 0.0}


@app.get("/api/system/info")
def api_system_info() -> dict[str, Any]:
    """Return real detected hardware, storage, software versions, and recommendations."""
    import os
    import platform
    import subprocess
    import cv2
    import onnxruntime as ort

    providers = ort.get_available_providers()
    has_cuda = "CUDAExecutionProvider" in providers
    active_provider = "CUDAExecutionProvider" if has_cuda else "CPUExecutionProvider"

    # CPU model & usage
    cpu_model = platform.processor() or platform.machine() or "Unknown CPU"
    cpu_usage_pct: Optional[float] = None
    if platform.system() == "Windows":
        try:
            out = subprocess.check_output(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "(Get-CimInstance Win32_Processor | Select-Object -First 1 Name, LoadPercentage | ConvertTo-Json -Compress)",
                ],
                text=True,
                timeout=3,
            ).strip()
            if out:
                cdata = json.loads(out)
                if cdata.get("Name"):
                    cpu_model = str(cdata["Name"]).strip()
                if cdata.get("LoadPercentage") is not None:
                    cpu_usage_pct = float(cdata["LoadPercentage"])
        except Exception:
            pass

    # GPU info via nvidia-smi if available
    gpu_info: dict[str, Any] = {
        "available": has_cuda,
        "model": None,
        "vendor": "NVIDIA" if has_cuda else None,
        "vram_total_mb": None,
        "utilization_pct": None,
        "active_provider": active_provider,
        "providers": providers,
    }
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.total,utilization.gpu",
                    "--format=csv,noheader,nounits",
                ],
                text=True,
                timeout=3,
            ).strip()
            if out:
                parts = [p.strip() for p in out.splitlines()[0].split(",")]
                if len(parts) >= 3:
                    gpu_info["model"] = parts[0]
                    gpu_info["vendor"] = "NVIDIA"
                    gpu_info["vram_total_mb"] = int(float(parts[1]))
                    gpu_info["utilization_pct"] = float(parts[2])
        except Exception:
            pass

    # FFmpeg version
    ffmpeg_path = shutil.which("ffmpeg")
    ffmpeg_version = None
    if ffmpeg_path:
        try:
            out = subprocess.check_output(
                [ffmpeg_path, "-version"], text=True, timeout=3
            ).splitlines()[0]
            ffmpeg_version = out.strip()
        except Exception:
            ffmpeg_version = "Installed"

    # Disk usage for shared_root
    disk_target = settings.shared_root if settings.shared_root.exists() else settings.base_dir
    usage = shutil.disk_usage(str(disk_target))
    mem = _get_memory_info()
    logical_cores = os.cpu_count() or 1

    # Recommendations based on real hardware
    recommendations: list[dict[str, str]] = []
    if has_cuda:
        recommendations.append(
            {
                "category": "GPU Acceleration",
                "level": "optimal",
                "message": f"CUDA GPU detected ({gpu_info['model'] or 'NVIDIA'}). Full-resolution 640x640 detection and stride 1-12 recommended.",
            }
        )
    else:
        recommendations.append(
            {
                "category": "Execution Provider",
                "level": "info",
                "message": f"Running on CPU ({logical_cores} logical threads, no CUDA GPU). Stride 12 (0.5s) gives best balance of speed and coverage.",
            }
        )
    free_gb = usage.free / (1024**3)
    if free_gb < 10:
        recommendations.append(
            {
                "category": "Storage",
                "level": "warning",
                "message": f"Low free disk space ({free_gb:.1f} GB left). Enable delete_after_scan for YouTube/batch queues.",
            }
        )
    else:
        recommendations.append(
            {
                "category": "Storage",
                "level": "optimal",
                "message": f"{free_gb:.1f} GB free on {disk_target}. Sufficient for batch clip & screenshot extraction.",
            }
        )

    return {
        "cpu": {
            "model": cpu_model,
            "logical_cores": logical_cores,
            "usage_pct": cpu_usage_pct,
            "architecture": platform.machine(),
            "os": f"{platform.system()} {platform.release()}",
        },
        "ram": mem,
        "gpu": gpu_info,
        "storage": {
            "root": str(disk_target),
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
            "library_bytes": _dir_size_bytes(settings.library_dir),
            "downloads_bytes": _dir_size_bytes(DOWNLOADS_DIR),
            "compilations_bytes": _dir_size_bytes(settings.compilations_dir),
            "references_bytes": _dir_size_bytes(settings.references_dir),
        },
        "software": {
            "python_version": platform.python_version(),
            "onnxruntime_version": ort.__version__,
            "opencv_version": cv2.__version__,
            "ffmpeg_available": bool(ffmpeg_path),
            "ffmpeg_version": ffmpeg_version,
            "active_model": "SCRFD 10G + ArcFace W600K R50",
            "cuda_available": has_cuda,
            "active_provider": active_provider,
        },
        "recommendations": recommendations,
    }


@app.get("/api/videos")
def api_list_videos() -> list[dict[str, Any]]:
    """Return all scanned video episodes with aggregated clip/screenshot counts."""
    with db._connect() as conn:  # noqa: SLF001
        v_rows = conn.execute(
            "SELECT * FROM videos ORDER BY episode_number ASC, scanned_at DESC"
        ).fetchall()
        app_rows = conn.execute(
            """
            SELECT a.video_id, a.all_frames_json, c.name AS character_name, c.slug AS character_slug
            FROM appearances a
            JOIN characters c ON c.id = a.character_id
            """
        ).fetchall()

    stats_by_vid: dict[int, dict[str, Any]] = {}
    for r in app_rows:
        vid = int(r["video_id"])
        st = stats_by_vid.setdefault(
            vid, {"clips": 0, "screenshots": 0, "characters": set()}
        )
        st["clips"] += 1
        try:
            frames = json.loads(r["all_frames_json"] or "[]")
            st["screenshots"] += len(frames) if frames else 1
        except Exception:
            st["screenshots"] += 1
        st["characters"].add(r["character_name"])

    out: list[dict[str, Any]] = []
    for vr in v_rows:
        v = dict(vr)
        st = stats_by_vid.get(int(v["id"]), {"clips": 0, "screenshots": 0, "characters": set()})
        out.append(
            {
                **v,
                "clips_count": st["clips"],
                "screenshots_count": st["screenshots"],
                "characters": sorted(st["characters"]),
            }
        )
    return out


@app.get("/api/logs")
def api_activity_logs(limit: int = 100) -> list[dict[str, Any]]:
    """Return chronological activity logs aggregated from queue items, scanned videos, compilations, and publish logs."""
    events: list[dict[str, Any]] = []
    for q in db.list_episode_queues():
        char_name = q.get("character_name") or f"Char #{q['character_id']}"
        for it in q.get("items", []):
            ts = it.get("completed_at") or it.get("started_at") or q.get("created_at")
            if it["status"] == "completed":
                events.append(
                    {
                        "id": f"qi-{it['id']}-done",
                        "level": "success",
                        "timestamp": ts,
                        "episode": f"Ep {it['episode_number']}",
                        "character": char_name,
                        "job_id": q["id"],
                        "description": f"Completed {it['episode_title']} ({it.get('seconds_matched', 0)}s matched)",
                        "details": json.dumps(it, default=str),
                    }
                )
            elif it["status"] == "failed":
                events.append(
                    {
                        "id": f"qi-{it['id']}-fail",
                        "level": "error",
                        "timestamp": ts,
                        "episode": f"Ep {it['episode_number']}",
                        "character": char_name,
                        "job_id": q["id"],
                        "description": f"Failed {it['episode_title']}",
                        "details": it.get("error_message") or "Unknown error",
                    }
                )
            elif it["status"] == "processing":
                events.append(
                    {
                        "id": f"qi-{it['id']}-run",
                        "level": "info",
                        "timestamp": ts,
                        "episode": f"Ep {it['episode_number']}",
                        "character": char_name,
                        "job_id": q["id"],
                        "description": f"Processing {it['episode_title']} ({it.get('stage', 'scanning')} {it.get('progress_pct', 0)}%)",
                        "details": json.dumps(it, default=str),
                    }
                )
            elif it["status"] == "skipped":
                events.append(
                    {
                        "id": f"qi-{it['id']}-skip",
                        "level": "warning",
                        "timestamp": ts,
                        "episode": f"Ep {it['episode_number']}",
                        "character": char_name,
                        "job_id": q["id"],
                        "description": f"Skipped {it['episode_title']}",
                        "details": "",
                    }
                )

    for c in db.list_compilations():
        events.append(
            {
                "id": f"comp-{c['id']}",
                "level": "info",
                "timestamp": c.get("created_at"),
                "episode": "Compilation",
                "character": "",
                "job_id": None,
                "description": f"Compilation '{c['title']}' ({c['format']}, {c['status']})",
                "details": json.dumps(c, default=str),
            }
        )
        for pl in c.get("publish_logs", []):
            events.append(
                {
                    "id": f"pub-{pl['id']}",
                    "level": "error" if pl["status"] == "failed" else "success",
                    "timestamp": pl.get("published_at"),
                    "episode": "Publish",
                    "character": "",
                    "job_id": None,
                    "description": f"{pl['platform'].title()} publish ({pl['status']}): {c['title']}",
                    "details": pl.get("error_message") or pl.get("post_id") or "",
                }
            )

    events.sort(key=lambda e: str(e.get("timestamp") or ""), reverse=True)
    return events[:limit]


@app.get("/api/search/global")
def api_global_search(q: str = "") -> dict[str, Any]:
    """Search across characters, episodes, clips/screenshots, downloaded MP4s, and compilations."""
    term = q.strip().lower()
    if not term:
        return {
            "characters": [],
            "episodes": [],
            "appearances": [],
            "downloads": [],
            "compilations": [],
        }

    chars = [
        {
            **c,
            "reference_url": _to_media_url(
                c["reference_image_path"], settings.references_dir, "/media/references"
            ),
        }
        for c in db.list_characters()
        if term in c["name"].lower() or term in c["slug"].lower()
    ]
    episodes = [
        v
        for v in api_list_videos()
        if term in v["episode_title"].lower()
        or term in v["show_name"].lower()
        or term in str(v["episode_number"]).lower()
    ][:12]
    apps = [_enrich_appearance(a) for a in db.search_appearances(query=q.strip())[:12]]
    downloads = [
        d for d in api_youtube_downloads() if term in d["filename"].lower()
    ][:12]
    comps = [
        {
            **c,
            "video_url": _to_media_url(
                c["output_path"], settings.compilations_dir, "/media/compilations"
            ),
        }
        for c in db.list_compilations()
        if term in c["title"].lower()
    ][:12]

    return {
        "characters": chars,
        "episodes": episodes,
        "appearances": apps,
        "downloads": downloads,
        "compilations": comps,
    }


@app.websocket("/ws/processing")
async def ws_processing(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        while True:
            await websocket.send_json(_build_live_processing_snapshot())
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        return
    except Exception:
        return
