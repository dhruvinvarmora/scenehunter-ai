"""Sequential episode-by-episode queue worker with episode-boundary play/pause."""

from __future__ import annotations

import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from src.ai.embedder import FaceEmbedderProtocol
from src.config import settings
from src.pipeline import scan_and_extract_from_url, scan_and_extract_video
from src.storage.pg_database import PGDatabase
from src.video.youtube_api import search_youtube_live


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve_youtube_episode(
    db: PGDatabase, show_name: str, episode_number: int
) -> tuple[str, str]:
    """Find the best matching YouTube URL and title for a given show episode number."""
    saved = db.get_settings_map()
    api_key = saved.get("youtube_api_key") or settings.youtube_api_key
    query = f"{show_name} Episode {episode_number}"
    data = search_youtube_live(query=query, max_results=5, api_key=api_key)
    results = data.get("results") or []
    if not results:
        raise ValueError(f"No YouTube results found for '{query}'.")
    exact = next(
        (r for r in results if r.get("episode_number") == episode_number), None
    )
    chosen = exact or results[0]
    if not chosen.get("url"):
        raise ValueError(f"YouTube result missing URL for '{query}'.")
    return str(chosen["url"]), str(chosen.get("title") or query)


def _should_pause(db: PGDatabase, lock: threading.Lock | None = None) -> bool:
    if lock is not None:
        with lock:
            return db.get_queue_control_state()["state"] in ("pausing", "paused")
    return db.get_queue_control_state()["state"] in ("pausing", "paused")


def run_sequential_queue(
    db: PGDatabase,
    job_id: int,
    embedder: Optional[FaceEmbedderProtocol] = None,
    library_dir: Optional[Path] = None,
    downloads_dir: Optional[Path] = None,
    control_lock: Optional[threading.Lock] = None,
) -> dict:
    """Process pending episodes in the queue strictly one-by-one with episode-boundary pause."""
    job = db.get_episode_queue(job_id)
    if not job:
        raise ValueError(f"Queue job {job_id} not found.")

    char = db.get_character(job["character_id"])
    if not char:
        raise ValueError(f"Character {job['character_id']} not found.")

    if _should_pause(db, control_lock):
        if db.get_queue_control_state()["state"] == "pausing":
            db.set_queue_control_state("paused", reason="user_requested")
        db.update_queue_job_progress(
            job_id,
            status="paused",
            current_episode=None,
            paused_at=_utc_now(),
            clear_pause_requested=True,
        )
        return db.get_episode_queue(job_id) or {}

    db.update_queue_job_progress(
        job_id,
        status="running",
        current_episode=None,
        clear_paused_at=True,
    )

    while True:
        job = db.get_episode_queue(job_id)
        if not job:
            return {}

        if _should_pause(db, control_lock):
            has_pending = any(it["status"] == "pending" for it in job["items"])
            if has_pending:
                if db.get_queue_control_state()["state"] == "pausing":
                    db.set_queue_control_state("paused", reason="user_requested")
                db.update_queue_job_progress(
                    job_id,
                    status="paused",
                    current_episode=None,
                    paused_at=_utc_now(),
                    clear_pause_requested=True,
                )
            else:
                db.recompute_job_counts(job_id)
            return db.get_episode_queue(job_id) or {}

        next_item = next(
            (it for it in job["items"] if it["status"] == "pending"), None
        )
        if next_item is None:
            break

        ep_num = next_item["episode_number"]
        item_id = next_item["id"]

        db.update_queue_job_progress(
            job_id,
            status="pausing" if _should_pause(db, control_lock) else "running",
            current_episode=ep_num,
        )
        db.update_queue_item(
            item_id,
            status="processing",
            stage="acquiring",
            progress_pct=0,
            clear_error=True,
        )

        def _progress(done: int, total: int, _item_id: int = item_id) -> None:
            pct = int(done * 100 / max(total, 1))
            db.update_queue_item(
                _item_id, status="processing", stage="scanning", progress_pct=pct
            )

        def _stage(stage_name: str, _item_id: int = item_id) -> None:
            db.update_queue_item(_item_id, status="processing", stage=stage_name)

        try:
            if next_item["source_path"]:
                res = scan_and_extract_video(
                    db=db,
                    character_slug=char["slug"],
                    video_path=next_item["source_path"],
                    show_name=job["show_name"],
                    episode_number=str(ep_num).zfill(4),
                    episode_title=next_item["episode_title"],
                    embedder=embedder,
                    library_dir=library_dir,
                    progress_cb=_progress,
                    stage_cb=_stage,
                )
            elif next_item["source_url"]:
                target_url = next_item["source_url"]
                ep_title = next_item["episode_title"]
                if target_url == "auto:youtube":
                    target_url, ep_title = _resolve_youtube_episode(
                        db, job["show_name"], ep_num
                    )
                res = scan_and_extract_from_url(
                    db=db,
                    character_slug=char["slug"],
                    url=target_url,
                    show_name=job["show_name"],
                    episode_number=str(ep_num).zfill(4),
                    episode_title=ep_title,
                    delete_after_scan=next_item["delete_after_scan"],
                    embedder=embedder,
                    library_dir=library_dir,
                    downloads_dir=downloads_dir,
                    progress_cb=_progress,
                    stage_cb=_stage,
                )
            else:
                raise ValueError(
                    f"Episode {ep_num} has neither source_path nor source_url."
                )

            db.update_queue_item(
                item_id,
                status="completed",
                stage="completed",
                progress_pct=100,
                seconds_matched=res["seconds_matched"],
                video_id=res.get("video_id"),
                clips_extracted=res["seconds_matched"],
                images_extracted=res.get("images_extracted", res["seconds_matched"]),
                scenes_detected=res.get("scenes_detected", 0),
            )
            try:
                from src.drive.sync_manager import drive_sync_manager

                if res.get("video_id") and drive_sync_manager.is_connected():
                    apps = db.list_appearances(character_slug=char["slug"])
                    vid_apps = [a for a in apps if a.get("video_id") == res.get("video_id")]
                    drive_sync_manager.enqueue_episode_outputs(
                        db, job["show_name"], char["slug"], ep_num, vid_apps
                    )
            except Exception:
                # Cloud upload failure must never fail or rerun completed local extraction
                pass
        except Exception as exc:
            clean_err = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).strip()
            if "403" in clean_err and "Forbidden" in clean_err:
                clean_err = (
                    f"{clean_err} — YouTube blocked automated download for this video. "
                    "Use an authorized local video file in Local Folder mode."
                )
            db.update_queue_item(
                item_id,
                status="failed",
                stage="failed",
                error_message=clean_err,
            )

        updated_job = db.recompute_job_counts(job_id) or {}
        remaining_pending = any(
            it["status"] == "pending" for it in updated_job.get("items", [])
        )

        # Episode-boundary check under lock if available
        paused_at_boundary = False
        if control_lock is not None:
            with control_lock:
                ctrl_state = db.get_queue_control_state()["state"]
                if ctrl_state in ("pausing", "paused"):
                    db.set_queue_control_state("paused", reason="user_requested")
                    paused_at_boundary = True
        else:
            ctrl_state = db.get_queue_control_state()["state"]
            if ctrl_state in ("pausing", "paused"):
                db.set_queue_control_state("paused", reason="user_requested")
                paused_at_boundary = True

        if paused_at_boundary:
            if remaining_pending:
                db.update_queue_job_progress(
                    job_id,
                    status="paused",
                    current_episode=None,
                    paused_at=_utc_now(),
                    clear_pause_requested=True,
                )
            return db.get_episode_queue(job_id) or {}

    db.recompute_job_counts(job_id)
    return db.get_episode_queue(job_id) or {}


class QueueCoordinator:
    """Singleton coordinator serializing sequential queue jobs with atomic pause/resume."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._worker_thread: Optional[threading.Thread] = None
        self._preferred_job_id: Optional[int] = None

    def enqueue_or_start(self, db: PGDatabase, job_id: Optional[int] = None) -> None:
        with self._lock:
            if job_id is not None and self._preferred_job_id is None:
                self._preferred_job_id = job_id
            if db.get_queue_control_state()["state"] == "running":
                self._spawn_worker_locked(db)

    def ensure_started(self, db: PGDatabase) -> None:
        with self._lock:
            if db.get_queue_control_state()["state"] == "running":
                self._spawn_worker_locked(db)

    def request_pause(
        self, db: PGDatabase, reason: str = "user_requested"
    ) -> dict:
        with self._lock:
            queues = db.list_episode_queues()
            active_job = next(
                (j for j in queues if j["status"] in ("running", "processing", "pausing")),
                None,
            )
            active_item = None
            if active_job:
                active_item = next(
                    (it for it in active_job["items"] if it["status"] == "processing"),
                    None,
                )

            if active_item is not None:
                ctrl = db.set_queue_control_state("pausing", reason=reason)
                db.update_queue_job_progress(
                    active_job["id"],
                    status="pausing",
                    current_episode=active_item["episode_number"],
                    pause_requested_at=_utc_now(),
                )
                return {
                    "queue_state": ctrl["state"],
                    "active_job_id": active_job["id"],
                    "active_episode": active_item["episode_number"],
                    "message": (
                        f"Pausing after Episode {active_item['episode_number']} completes."
                    ),
                }

            ctrl = db.set_queue_control_state("paused", reason=reason)
            for j in queues:
                if j["status"] in ("running", "pausing"):
                    db.update_queue_job_progress(
                        j["id"],
                        status="paused",
                        current_episode=None,
                        paused_at=_utc_now(),
                        clear_pause_requested=True,
                    )
            return {
                "queue_state": ctrl["state"],
                "active_job_id": None,
                "active_episode": None,
                "message": "Queue paused.",
            }

    def resume(self, db: PGDatabase, job_id: Optional[int] = None) -> dict:
        with self._lock:
            if job_id is not None:
                job = db.get_episode_queue(job_id)
                if not job:
                    raise KeyError(f"Queue job {job_id} not found")
                if job["status"] in ("paused", "pausing"):
                    has_pending = any(it["status"] == "pending" for it in job["items"])
                    new_status = "pending" if job["status"] == "paused" else "running"
                    if has_pending or job["status"] == "pausing":
                        db.update_queue_job_progress(
                            job_id,
                            status=new_status,
                            current_episode=job.get("current_episode"),
                            clear_paused_at=True,
                            clear_pause_requested=True,
                        )
                    else:
                        db.recompute_job_counts(job_id)
                self._preferred_job_id = job_id
            else:
                for j in db.list_episode_queues():
                    if j["status"] in ("paused", "pausing"):
                        new_status = "pending" if j["status"] == "paused" else "running"
                        db.update_queue_job_progress(
                            j["id"],
                            status=new_status,
                            current_episode=j.get("current_episode"),
                            clear_paused_at=True,
                            clear_pause_requested=True,
                        )

            db.set_queue_control_state("running", reason="")
            self._spawn_worker_locked(db)
            return {
                "queue_state": "running",
                "resumed_job_id": job_id,
                "message": "Queue resumed.",
            }

    def _spawn_worker_locked(self, db: PGDatabase) -> None:
        if self._worker_thread is not None and self._worker_thread.is_alive():
            return
        t = threading.Thread(
            target=self._worker_loop,
            args=(db,),
            name="scenehunter-queue-worker",
            daemon=True,
        )
        self._worker_thread = t
        t.start()

    def _worker_loop(self, db: PGDatabase) -> None:
        while True:
            with self._lock:
                ctrl_state = db.get_queue_control_state()["state"]
                if ctrl_state != "running":
                    if ctrl_state == "pausing":
                        db.set_queue_control_state("paused", reason="user_requested")
                    self._worker_thread = None
                    return
                pref = self._preferred_job_id
                self._preferred_job_id = None
                next_job = db.get_next_runnable_queue_job(preferred_job_id=pref)
                if not next_job:
                    self._worker_thread = None
                    return

            try:
                run_sequential_queue(
                    db=db,
                    job_id=int(next_job["id"]),
                    control_lock=self._lock,
                )
            except Exception:
                # Ensure worker loop stays resilient even if a job fails unexpectedly
                pass


queue_coordinator = QueueCoordinator()
