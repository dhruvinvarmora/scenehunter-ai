"""Automatic Google Drive project initialization, manifest sync, upload queue, and progress recovery."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from src.config import settings, slugify
from src.drive.client import DriveApiError, DriveClient
from src.drive.credentials import (
    CredentialStore,
    get_oauth_app_config,
    get_valid_tokens,
)

PROJECT_SCHEMA_VERSION = 1
APP_ROOT_FOLDER_NAME = "SceneHunter AI"


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


class DriveSyncManager:
    """Coordinates Google Drive auth validation, folder tree, manifests, uploads, and recovery."""

    def __init__(self, store: Optional[CredentialStore] = None) -> None:
        self._store = store or CredentialStore()
        self._lock = threading.Lock()
        self.startup_state: str = "not_connected"
        self.startup_message: str = "Connect your Google Drive to store clips, screenshots, and project progress."
        self.connection_verified: bool = False
        self.last_sync_at: Optional[str] = None
        self.reconciliation: dict[str, Any] = {}
        self.uploads_paused: bool = False
        self.active_upload: Optional[dict[str, Any]] = None
        self.max_retries: int = 5
        self._worker_started: bool = False
        self._folder_cache_path = settings.data_dir / "drive_folder_cache.json"

    def get_destination_folder(self) -> str:
        cache = self._load_folder_cache()
        return cache.get("destination_folder") or APP_ROOT_FOLDER_NAME

    def set_destination_folder(self, folder_name: str) -> str:
        cleaned = (folder_name or "").strip() or APP_ROOT_FOLDER_NAME
        cache = self._load_folder_cache()
        if cache.get("destination_folder") != cleaned:
            # Reset cached folder IDs so next sync creates/finds the new destination tree
            cache = {"destination_folder": cleaned}
            self._save_folder_cache(cache)
        return cleaned

    def pause_uploads(self) -> None:
        self.uploads_paused = True

    def resume_uploads(self) -> None:
        self.uploads_paused = False

    def start_background_worker(self, db: Any) -> None:
        """Start independent background upload worker (recovers stale uploading rows on boot)."""
        if self._worker_started:
            return
        self._worker_started = True
        try:
            with db._connect() as conn:
                conn.execute(
                    db._ph(
                        "UPDATE drive_upload_items SET status = 'pending', updated_at = ? WHERE status = 'uploading'"
                    ),
                    (_utc_iso(),),
                )
        except Exception:
            pass

        import time as _time

        def _loop() -> None:
            while True:
                try:
                    if self.is_connected() and not self.uploads_paused:
                        self.process_pending_uploads(db, limit=10)
                except Exception:
                    pass
                _time.sleep(3.0)

        threading.Thread(target=_loop, daemon=True, name="drive-upload-worker").start()

    def _load_folder_cache(self) -> dict[str, str]:
        if self._folder_cache_path.exists():
            try:
                return json.loads(self._folder_cache_path.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _save_folder_cache(self, cache: dict[str, str]) -> None:
        _atomic_write_json(self._folder_cache_path, cache)

    def _make_client(self) -> DriveClient:
        def _token() -> str:
            tok = get_valid_tokens(store=self._store)
            if not tok or not tok.get("access_token"):
                raise PermissionError("Google Drive is not connected.")
            return tok["access_token"]

        return DriveClient(_token)

    def is_connected(self) -> bool:
        return self._store.load_tokens() is not None

    def get_account_info(self) -> dict[str, Any]:
        tok = self._store.load_tokens()
        if not tok:
            return {"connected": False, "email": None, "name": None, "scope": ""}
        return {
            "connected": True,
            "email": tok.get("email") or None,
            "name": tok.get("name") or None,
            "scope": tok.get("scope", ""),
        }

    def ensure_project_folders(
        self,
        client: DriveClient,
        project_name: str,
        character_names: Optional[list[str]] = None,
    ) -> dict[str, str]:
        """Idempotently ensure SceneHunter AI/Projects/<Project>/... folder tree exists."""
        cache = self._load_folder_cache()
        proj_slug = slugify(project_name)

        dest_name = cache.get("destination_folder") or APP_ROOT_FOLDER_NAME
        root_id = cache.get("app_root")
        if not root_id:
            root_id = client.find_or_create_folder(dest_name, None)
            cache["app_root"] = root_id
            cache["destination_folder"] = dest_name

        projects_id = cache.get("projects_root")
        if not projects_id:
            projects_id = client.find_or_create_folder("Projects", root_id)
            cache["projects_root"] = projects_id

        proj_key = f"project:{proj_slug}"
        proj_id = cache.get(proj_key)
        if not proj_id:
            proj_id = client.find_or_create_folder(project_name.strip() or "Default Project", projects_id)
            cache[proj_key] = proj_id

        chars_key = f"chars:{proj_slug}"
        chars_id = cache.get(chars_key)
        if not chars_id:
            chars_id = client.find_or_create_folder("Characters", proj_id)
            cache[chars_key] = chars_id

        for sub in ("Episodes", "Sync_Logs"):
            sk = f"{sub.lower()}:{proj_slug}"
            if not cache.get(sk):
                cache[sk] = client.find_or_create_folder(sub, proj_id)

        for cname in character_names or []:
            cslug = slugify(cname)
            ck = f"char:{proj_slug}:{cslug}"
            if not cache.get(ck):
                cache[ck] = client.find_or_create_folder(cname.strip() or cslug, chars_id)

        self._save_folder_cache(cache)
        return {
            "app_root_id": root_id,
            "projects_root_id": projects_id,
            "project_folder_id": proj_id,
            "characters_folder_id": chars_id,
        }

    def ensure_episode_output_folders(
        self,
        client: DriveClient,
        project_name: str,
        character_slug: str,
        episode_number: int,
    ) -> tuple[str, str]:
        """Return (clips_folder_id, screenshots_folder_id) for a character & episode."""
        cache = self._load_folder_cache()
        proj_slug = slugify(project_name)
        folders = self.ensure_project_folders(client, project_name, [character_slug])
        char_id = cache.get(f"char:{proj_slug}:{character_slug}") or client.find_or_create_folder(
            character_slug, folders["characters_folder_id"]
        )
        ep_name = f"Episode_{int(episode_number):04d}"
        ep_key = f"ep:{proj_slug}:{character_slug}:{ep_name}"
        ep_id = cache.get(ep_key) or client.find_or_create_folder(ep_name, char_id)
        cache[ep_key] = ep_id

        clips_key = f"{ep_key}:clips"
        shots_key = f"{ep_key}:shots"
        clips_id = cache.get(clips_key) or client.find_or_create_folder("Clips", ep_id)
        shots_id = cache.get(shots_key) or client.find_or_create_folder("Images", ep_id)
        cache[clips_key] = clips_id
        cache[shots_key] = shots_id
        self._save_folder_cache(cache)
        return clips_id, shots_id

    def run_startup_sync(self, db: Any, project_name: str = "Taarak Mehta Ka Ooltah Chashmah") -> dict[str, Any]:
        """Execute startup Drive validation, folder init, manifest read, and reconciliation."""
        with self._lock:
            if not self.is_connected():
                self.startup_state = "not_connected"
                self.connection_verified = False
                self.startup_message = (
                    "Google Drive is not connected. Connect your Google account before starting automated processing."
                )
                return self.get_status_summary(db)

            try:
                self.startup_state = "checking_connection"
                self.startup_message = "Checking Google Drive connection..."
                tokens = get_valid_tokens(store=self._store)
                if not tokens:
                    self.startup_state = "not_connected"
                    self.connection_verified = False
                    return self.get_status_summary(db)

                self.startup_state = "authenticating"
                self.startup_message = "Authenticating Google account..."
                client = self._make_client()
                about = client.verify_access()
                email = (about.get("user") or {}).get("emailAddress") or tokens.get("email")
                if email and email != tokens.get("email"):
                    tokens["email"] = email
                    self._store.save_tokens(tokens)

                self.connection_verified = True
                self.startup_state = "finding_root_folder"
                self.startup_message = "Finding SceneHunter AI folder..."
                chars = db.list_characters() if hasattr(db, "list_characters") else []
                char_names = [c["name"] for c in chars]
                folders = self.ensure_project_folders(client, project_name, char_names)

                self.startup_state = "checking_project"
                self.startup_message = "Checking project manifest & progress..."
                proj_id = folders["project_folder_id"]

                # Read cloud progress if present
                cloud_progress: dict[str, Any] = {}
                prog_file = client.find_file("project_progress.json", proj_id)
                if prog_file:
                    try:
                        cloud_progress = client.read_json_file(prog_file["id"])
                    except Exception:
                        cloud_progress = {}

                self.startup_state = "reconciling_checkpoints"
                self.startup_message = "Comparing local and cloud checkpoints..."
                reconciled = self._reconcile_progress(db, project_name, chars, cloud_progress)
                self.reconciliation = reconciled

                # Write/update durable project_manifest.json and project_progress.json
                manifest = {
                    "project_schema_version": PROJECT_SCHEMA_VERSION,
                    "project_id": slugify(project_name),
                    "project_name": project_name,
                    "show_name": project_name,
                    "characters": [{"id": c["id"], "name": c["name"], "slug": c["slug"]} for c in chars],
                    "created_at": cloud_progress.get("created_at") or _utc_iso(),
                    "last_updated_at": _utc_iso(),
                    "last_successful_sync": _utc_iso(),
                }
                client.upsert_json_file("project_manifest.json", proj_id, manifest)
                client.upsert_json_file(
                    "project_progress.json",
                    proj_id,
                    reconciled,
                    existing_file_id=prog_file["id"] if prog_file else None,
                )

                self.last_sync_at = _utc_iso()
                self.startup_state = "ready"
                self.startup_message = "Google Drive synchronized and ready."
            except (PermissionError, DriveApiError) as exc:
                self.connection_verified = False
                self.startup_state = "error"
                self.startup_message = str(exc)
            except Exception as exc:
                self.connection_verified = False
                self.startup_state = "error"
                self.startup_message = f"Drive sync error: {exc}"

            return self.get_status_summary(db)

    def _reconcile_progress(
        self,
        db: Any,
        project_name: str,
        chars: list[dict[str, Any]],
        cloud_progress: dict[str, Any],
    ) -> dict[str, Any]:
        """Reconcile local DB/queues with cloud project_progress.json without discarding completed work."""
        local_completed: set[int] = set()
        interrupted_eps: set[int] = set()

        for v in db.list_videos():
            try:
                if v.get("show_name", "").lower() == project_name.lower():
                    ep_num = int(v.get("episode_number") or 0)
                    if ep_num > 0:
                        local_completed.add(ep_num)
            except (TypeError, ValueError):
                pass

        for q in db.list_episode_queues():
            if q.get("show_name", "").lower() != project_name.lower():
                continue
            for it in q.get("items", []):
                ep_n = int(it.get("episode_number") or 0)
                if it.get("status") == "completed" and ep_n > 0:
                    local_completed.add(ep_n)
                elif it.get("status") in ("failed", "processing", "paused") and ep_n > 0:
                    interrupted_eps.add(ep_n)

        cloud_completed = {
            int(x) for x in (cloud_progress.get("completed_episodes") or []) if int(x) > 0
        }
        merged_completed = sorted(local_completed | cloud_completed)
        last_completed = max(merged_completed) if merged_completed else 0

        # If cloud had completed episodes missing from local DB, note recovery
        recovered_from_cloud = sorted(cloud_completed - local_completed)
        next_pending = (
            min(interrupted_eps)
            if interrupted_eps
            else (last_completed + 1 if last_completed > 0 else 1)
        )

        # Persist merged progress locally too
        state_dir = settings.shared_root / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        for c in chars:
            prog_path = state_dir / f"{slugify(project_name)}__{c['slug']}__progress.json"
            existing = {}
            if prog_path.exists():
                try:
                    existing = json.loads(prog_path.read_text(encoding="utf-8"))
                except Exception:
                    existing = {}
            ep_set = sorted({int(x) for x in (existing.get("completed_episodes") or [])} | set(merged_completed))
            _atomic_write_json(
                prog_path,
                {
                    "show_name": project_name,
                    "character_slug": c["slug"],
                    "completed_episodes": ep_set,
                    "failed_episodes": existing.get("failed_episodes") or {},
                    "last_completed_episode": max(ep_set) if ep_set else 0,
                    "next_pending_episode": (max(ep_set) + 1) if ep_set else 1,
                    "updated_at": _utc_iso(),
                },
            )

        return {
            "project_schema_version": PROJECT_SCHEMA_VERSION,
            "project_id": slugify(project_name),
            "project_name": project_name,
            "show_name": project_name,
            "completed_episodes": merged_completed,
            "completed_count": len(merged_completed),
            "interrupted_episodes": sorted(interrupted_eps),
            "last_completed_episode": last_completed,
            "next_pending_episode": next_pending,
            "recovered_from_cloud": recovered_from_cloud,
            "last_updated_at": _utc_iso(),
            "last_successful_sync": _utc_iso(),
        }

    def enqueue_episode_outputs(
        self,
        db: Any,
        project_name: str,
        character_slug: str,
        episode_number: int,
        appearances: list[dict[str, Any]],
    ) -> int:
        """Queue accepted clips and screenshots for durable Drive upload (never raw episode MP4s)."""
        added = 0
        now = _utc_iso()
        valid_exts = {"clip": {".mp4", ".mov", ".mkv"}, "screenshot": {".jpg", ".jpeg", ".png", ".webp"}}
        with db._connect() as conn:
            for app in appearances:
                for media_type, path_key in (("clip", "clip_path"), ("screenshot", "frame_path")):
                    p_str = (app.get(path_key) or "").strip()
                    if not p_str:
                        continue
                    p = Path(p_str)
                    if not p.exists() or not p.is_file():
                        continue
                    if p.suffix.lower() not in valid_exts[media_type]:
                        continue
                    if p.stat().st_size <= 0:
                        continue
                    existing = conn.execute(
                        db._ph("SELECT id FROM drive_upload_items WHERE local_path = ?"),
                        (str(p),),
                    ).fetchone()
                    if existing:
                        continue
                    conn.execute(
                        db._ph(
                            """INSERT INTO drive_upload_items (
                                project_name, character_slug, episode_number, media_type,
                                local_path, filename, file_size_bytes, status, retry_count,
                                created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""
                        ),
                        (
                            project_name,
                            character_slug,
                            episode_number,
                            media_type,
                            str(p),
                            p.name,
                            p.stat().st_size,
                            "pending",
                            0,
                            now,
                            now,
                        ),
                    )
                    added += 1
        return added

    def process_pending_uploads(self, db: Any, limit: int = 50) -> dict[str, int]:
        """Upload pending/failed items (within retry limit) in durable queue to Google Drive."""
        if not self.is_connected() or self.uploads_paused:
            return {"uploaded": 0, "failed": 0}
        client = self._make_client()
        uploaded = 0
        failed = 0
        with db._connect() as conn:
            rows = conn.execute(
                db._ph(
                    "SELECT * FROM drive_upload_items WHERE status = 'pending' OR (status = 'failed' AND retry_count < ?) ORDER BY id ASC LIMIT ?"
                ),
                (self.max_retries, limit),
            ).fetchall()
            for row in rows:
                if self.uploads_paused:
                    break
                self.active_upload = {
                    "id": row["id"],
                    "filename": row["filename"],
                    "character_slug": row["character_slug"],
                    "episode_number": row["episode_number"],
                    "media_type": row["media_type"],
                    "file_size_bytes": row["file_size_bytes"],
                    "retry_count": row["retry_count"],
                }
                try:
                    conn.execute(
                        db._ph("UPDATE drive_upload_items SET status = 'uploading', updated_at = ? WHERE id = ?"),
                        (_utc_iso(), row["id"]),
                    )
                    clips_id, shots_id = self.ensure_episode_output_folders(
                        client, row["project_name"], row["character_slug"], int(row["episode_number"])
                    )
                    target_folder = clips_id if row["media_type"] == "clip" else shots_id
                    res = client.upload_file_resumable(
                        Path(row["local_path"]), target_folder, row["filename"]
                    )
                    conn.execute(
                        db._ph(
                            """UPDATE drive_upload_items
                                SET drive_folder_id = ?, drive_file_id = ?,
                                    status = 'completed', error_message = NULL, updated_at = ?
                                WHERE id = ?"""
                        ),
                        (target_folder, res["id"], _utc_iso(), row["id"]),
                    )
                    uploaded += 1
                except Exception as exc:
                    conn.execute(
                        db._ph(
                            """UPDATE drive_upload_items
                                SET status = 'failed', retry_count = retry_count + 1,
                                    error_message = ?, updated_at = ?
                                WHERE id = ?"""
                        ),
                        (str(exc)[:500], _utc_iso(), row["id"]),
                    )
                    failed += 1
                finally:
                    self.active_upload = None
        if uploaded > 0:
            self.last_sync_at = _utc_iso()
        return {"uploaded": uploaded, "failed": failed}

    def retry_failed_uploads(self, db: Any) -> dict[str, int]:
        with db._connect() as conn:
            conn.execute(
                db._ph(
                    "UPDATE drive_upload_items SET status = 'pending', error_message = NULL, updated_at = ? WHERE status = 'failed'"
                ),
                (_utc_iso(),),
            )
        return self.process_pending_uploads(db)

    def get_status_summary(self, db: Any) -> dict[str, Any]:
        cfg = get_oauth_app_config()
        acct = self.get_account_info()
        cache = self._load_folder_cache()

        uploads_items: list[dict[str, Any]] = []
        pending_cnt = active_cnt = completed_cnt = failed_cnt = 0
        clips_up = shots_up = total_uploaded_bytes = 0
        try:
            with db._connect() as conn:
                rows = conn.execute(
                    "SELECT * FROM drive_upload_items ORDER BY id DESC LIMIT 50"
                ).fetchall()
                for r in rows:
                    st = r["status"]
                    if st == "pending":
                        pending_cnt += 1
                    elif st == "uploading":
                        active_cnt += 1
                    elif st == "completed":
                        completed_cnt += 1
                        total_uploaded_bytes += int(r["file_size_bytes"] or 0)
                        if r["media_type"] == "clip":
                            clips_up += 1
                        else:
                            shots_up += 1
                    elif st == "failed":
                        failed_cnt += 1
                    uploads_items.append(
                        {
                            "id": r["id"],
                            "project_name": r["project_name"],
                            "character_slug": r["character_slug"],
                            "episode_number": r["episode_number"],
                            "media_type": r["media_type"],
                            "filename": r["filename"],
                            "file_size_bytes": r["file_size_bytes"],
                            "status": st,
                            "retry_count": r["retry_count"],
                            "error_message": r["error_message"],
                            "drive_file_id": r["drive_file_id"],
                        }
                    )
        except Exception:
            pass

        return {
            "oauth_configured": cfg.configured,
            "connected": acct["connected"],
            "account_email": acct["email"],
            "account_name": acct["name"],
            "permission_scope": acct["scope"],
            "connection_verified": self.connection_verified,
            "startup_state": self.startup_state,
            "startup_message": self.startup_message,
            "last_sync_at": self.last_sync_at,
            "destination_folder": self.get_destination_folder(),
            "app_root_folder_id": cache.get("app_root"),
            "uploads_paused": self.uploads_paused,
            "active_upload": self.active_upload,
            "reconciliation": self.reconciliation,
            "uploads": {
                "pending": pending_cnt,
                "active": active_cnt,
                "completed": completed_cnt,
                "failed": failed_cnt,
                "total_clips_uploaded": clips_up,
                "total_screenshots_uploaded": shots_up,
                "total_uploaded_bytes": total_uploaded_bytes,
                "items": uploads_items,
            },
        }


drive_sync_manager = DriveSyncManager()
