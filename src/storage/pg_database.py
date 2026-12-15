"""Pure-Python dual-backend repository (PostgreSQL & SQLite) with zero Cython DLLs."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import numpy as np

from src.config import settings

# Ensure psycopg uses pure-Python implementation when Windows App Control blocks .pyd DLLs
os.environ.setdefault("PSYCOPG_IMPL", "python")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class PGDatabase:
    """Repository supporting PostgreSQL (postgresql://) and SQLite (sqlite:///)."""

    def __init__(self, database_url: str | Path | None = None) -> None:
        if database_url is None:
            url = settings.database_url
        elif isinstance(database_url, Path) or "://" not in str(database_url):
            p = Path(database_url)
            p.parent.mkdir(parents=True, exist_ok=True)
            url = f"sqlite:///{p.as_posix()}"
        else:
            url = str(database_url)

        self.url = url
        self.is_postgres = url.startswith("postgresql")
        if not self.is_postgres:
            db_file = Path(url.replace("sqlite:///", "", 1))
            db_file.parent.mkdir(parents=True, exist_ok=True)
            self.sqlite_path = db_file
        else:
            self.sqlite_path = None
        self._init_schema()

    def _connect(self):
        if self.is_postgres:
            import psycopg
            from psycopg.rows import dict_row

            clean_url = self.url.replace("postgresql+psycopg://", "postgresql://", 1)
            return psycopg.connect(clean_url, row_factory=dict_row)
        conn = sqlite3.connect(str(self.sqlite_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _ph(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.is_postgres else sql

    def _init_schema(self) -> None:
        pk = "SERIAL PRIMARY KEY" if self.is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        blob = "BYTEA" if self.is_postgres else "BLOB"
        stmts = [
            f"""CREATE TABLE IF NOT EXISTS characters (
                id {pk},
                name TEXT NOT NULL,
                slug TEXT NOT NULL UNIQUE,
                reference_image_path TEXT NOT NULL,
                embedding_blob {blob} NOT NULL,
                created_at TEXT NOT NULL
            )""",
            f"""CREATE TABLE IF NOT EXISTS videos (
                id {pk},
                source_path TEXT NOT NULL UNIQUE,
                show_name TEXT NOT NULL,
                episode_number TEXT NOT NULL,
                episode_title TEXT NOT NULL,
                episode_slug TEXT NOT NULL,
                fps REAL NOT NULL,
                duration_sec REAL NOT NULL,
                width INTEGER NOT NULL,
                height INTEGER NOT NULL,
                scanned_at TEXT NOT NULL
            )""",
            f"""CREATE TABLE IF NOT EXISTS appearances (
                id {pk},
                character_id INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
                video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
                scene_id TEXT NOT NULL,
                second_offset INTEGER NOT NULL,
                timestamp_hms TEXT NOT NULL,
                confidence REAL NOT NULL,
                clip_path TEXT NOT NULL,
                frame_path TEXT NOT NULL,
                all_frames_json TEXT NOT NULL,
                bbox_json TEXT NOT NULL,
                meta_path TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE (character_id, video_id, second_offset)
            )""",
            f"""CREATE TABLE IF NOT EXISTS compilations (
                id {pk},
                title TEXT NOT NULL,
                character_id INTEGER REFERENCES characters(id) ON DELETE SET NULL,
                format TEXT NOT NULL,
                aspect_mode TEXT NOT NULL,
                clip_ids_json TEXT NOT NULL,
                output_path TEXT NOT NULL,
                duration_sec REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                created_at TEXT NOT NULL,
                approved_at TEXT
            )""",
            f"""CREATE TABLE IF NOT EXISTS publish_logs (
                id {pk},
                compilation_id INTEGER NOT NULL REFERENCES compilations(id) ON DELETE CASCADE,
                platform TEXT NOT NULL,
                status TEXT NOT NULL,
                post_id TEXT,
                caption TEXT,
                error_message TEXT,
                published_at TEXT NOT NULL
            )""",
            f"""CREATE TABLE IF NOT EXISTS episode_queue_jobs (
                id {pk},
                show_name TEXT NOT NULL,
                character_id INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
                start_episode INTEGER NOT NULL,
                end_episode INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                current_episode INTEGER,
                total_episodes INTEGER NOT NULL DEFAULT 0,
                completed_episodes INTEGER NOT NULL DEFAULT 0,
                failed_episodes INTEGER NOT NULL DEFAULT 0,
                pause_requested_at TEXT,
                paused_at TEXT,
                started_at TEXT,
                completed_at TEXT,
                created_at TEXT NOT NULL
            )""",
            f"""CREATE TABLE IF NOT EXISTS episode_queue_items (
                id {pk},
                job_id INTEGER NOT NULL REFERENCES episode_queue_jobs(id) ON DELETE CASCADE,
                episode_number INTEGER NOT NULL,
                episode_title TEXT NOT NULL,
                source_path TEXT,
                source_url TEXT,
                delete_after_scan INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'pending',
                stage TEXT NOT NULL DEFAULT 'pending',
                progress_pct INTEGER NOT NULL DEFAULT 0,
                seconds_matched INTEGER NOT NULL DEFAULT 0,
                video_id INTEGER REFERENCES videos(id) ON DELETE SET NULL,
                clips_extracted INTEGER NOT NULL DEFAULT 0,
                images_extracted INTEGER NOT NULL DEFAULT 0,
                scenes_detected INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                error_message TEXT,
                started_at TEXT,
                completed_at TEXT
            )""",
            """CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            f"""CREATE TABLE IF NOT EXISTS drive_upload_items (
                id {pk},
                project_name TEXT NOT NULL,
                character_slug TEXT NOT NULL,
                episode_number INTEGER NOT NULL,
                media_type TEXT NOT NULL,
                local_path TEXT UNIQUE NOT NULL,
                filename TEXT NOT NULL,
                file_size_bytes INTEGER NOT NULL DEFAULT 0,
                drive_folder_id TEXT,
                drive_file_id TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                retry_count INTEGER NOT NULL DEFAULT 0,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
        ]
        with self._connect() as conn:
            for stmt in stmts:
                conn.execute(stmt)
            self._ensure_column(conn, "episode_queue_jobs", "pause_requested_at", "TEXT")
            self._ensure_column(conn, "episode_queue_jobs", "paused_at", "TEXT")
            self._ensure_column(conn, "episode_queue_jobs", "started_at", "TEXT")
            self._ensure_column(conn, "episode_queue_jobs", "completed_at", "TEXT")
            self._ensure_column(
                conn, "episode_queue_items", "stage", "TEXT NOT NULL DEFAULT 'pending'"
            )
            self._ensure_column(
                conn,
                "episode_queue_items",
                "video_id",
                "INTEGER REFERENCES videos(id) ON DELETE SET NULL",
            )
            self._ensure_column(
                conn, "episode_queue_items", "clips_extracted", "INTEGER NOT NULL DEFAULT 0"
            )
            self._ensure_column(
                conn, "episode_queue_items", "images_extracted", "INTEGER NOT NULL DEFAULT 0"
            )
            self._ensure_column(
                conn, "episode_queue_items", "scenes_detected", "INTEGER NOT NULL DEFAULT 0"
            )
            self._ensure_column(
                conn, "episode_queue_items", "sort_order", "INTEGER NOT NULL DEFAULT 0"
            )
            conn.execute(
                "UPDATE episode_queue_items SET sort_order = episode_number WHERE sort_order = 0"
            )
            conn.commit()

    def _ensure_column(self, conn: Any, table: str, column: str, ddl: str) -> None:
        if self.is_postgres:
            row = conn.execute(
                self._ph(
                    "SELECT 1 FROM information_schema.columns WHERE table_name = ? AND column_name = ?"
                ),
                (table, column),
            ).fetchone()
            exists = row is not None
        else:
            cols = conn.execute(f"PRAGMA table_info({table})").fetchall()
            exists = any(c["name"] == column for c in cols)
        if not exists:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    # ── Characters ────────────────────────────────────────────────────────────
    def upsert_character(
        self,
        name: str,
        slug: str,
        reference_image_path: str,
        embedding: np.ndarray,
    ) -> int:
        blob = np.asarray(embedding, dtype=np.float32).tobytes()
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                self._ph(
                    """
                    INSERT INTO characters (name, slug, reference_image_path, embedding_blob, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(slug) DO UPDATE SET
                        name = excluded.name,
                        reference_image_path = excluded.reference_image_path,
                        embedding_blob = excluded.embedding_blob
                    """
                ),
                (name, slug, reference_image_path, blob, now),
            )
            row = conn.execute(
                self._ph("SELECT id FROM characters WHERE slug = ?"), (slug,)
            ).fetchone()
            conn.commit()
            return int(row["id"])

    def get_character(self, slug_or_id: str | int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            if isinstance(slug_or_id, int) or str(slug_or_id).isdigit():
                row = conn.execute(
                    self._ph("SELECT * FROM characters WHERE id = ?"), (int(slug_or_id),)
                ).fetchone()
            else:
                row = conn.execute(
                    self._ph("SELECT * FROM characters WHERE slug = ?"), (str(slug_or_id),)
                ).fetchone()
        if not row:
            return None
        data = dict(row)
        data["embedding"] = np.frombuffer(bytes(data["embedding_blob"]), dtype=np.float32)
        return data

    def list_characters(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, slug, reference_image_path, created_at FROM characters ORDER BY id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Videos ────────────────────────────────────────────────────────────────
    def upsert_video(
        self,
        source_path: str,
        show_name: str,
        episode_number: str,
        episode_title: str,
        episode_slug: str,
        fps: float,
        duration_sec: float,
        width: int,
        height: int,
    ) -> int:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                self._ph(
                    """
                    INSERT INTO videos (
                        source_path, show_name, episode_number, episode_title,
                        episode_slug, fps, duration_sec, width, height, scanned_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(source_path) DO UPDATE SET
                        show_name = excluded.show_name,
                        episode_number = excluded.episode_number,
                        episode_title = excluded.episode_title,
                        episode_slug = excluded.episode_slug,
                        fps = excluded.fps,
                        duration_sec = excluded.duration_sec,
                        width = excluded.width,
                        height = excluded.height,
                        scanned_at = excluded.scanned_at
                    """
                ),
                (
                    source_path,
                    show_name,
                    episode_number,
                    episode_title,
                    episode_slug,
                    fps,
                    duration_sec,
                    width,
                    height,
                    now,
                ),
            )
            row = conn.execute(
                self._ph("SELECT id FROM videos WHERE source_path = ?"), (source_path,)
            ).fetchone()
            conn.commit()
            return int(row["id"])

    def list_videos(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM videos ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    # ── Appearances ───────────────────────────────────────────────────────────
    def upsert_appearance(
        self,
        character_id: int,
        video_id: int,
        scene_id: str,
        second_offset: int,
        timestamp_hms: str,
        confidence: float,
        clip_path: str,
        frame_path: str,
        all_frames: list[str],
        bbox: list[float],
        meta_path: str,
    ) -> int:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                self._ph(
                    """
                    INSERT INTO appearances (
                        character_id, video_id, scene_id, second_offset, timestamp_hms,
                        confidence, clip_path, frame_path, all_frames_json, bbox_json,
                        meta_path, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(character_id, video_id, second_offset) DO UPDATE SET
                        scene_id = excluded.scene_id,
                        timestamp_hms = excluded.timestamp_hms,
                        confidence = excluded.confidence,
                        clip_path = excluded.clip_path,
                        frame_path = excluded.frame_path,
                        all_frames_json = excluded.all_frames_json,
                        bbox_json = excluded.bbox_json,
                        meta_path = excluded.meta_path
                    """
                ),
                (
                    character_id,
                    video_id,
                    scene_id,
                    second_offset,
                    timestamp_hms,
                    confidence,
                    clip_path,
                    frame_path,
                    json.dumps(all_frames),
                    json.dumps(bbox),
                    meta_path,
                    now,
                ),
            )
            row = conn.execute(
                self._ph(
                    "SELECT id FROM appearances WHERE character_id = ? AND video_id = ? AND second_offset = ?"
                ),
                (character_id, video_id, second_offset),
            ).fetchone()
            conn.commit()
            return int(row["id"])

    def search_appearances(
        self,
        character_slug: Optional[str] = None,
        episode_slug: Optional[str] = None,
        scene_id: Optional[str] = None,
        min_confidence: Optional[float] = None,
        start_sec: Optional[int] = None,
        end_sec: Optional[int] = None,
        query: Optional[str] = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        clauses = ["1=1"]
        params: list[Any] = []
        if character_slug:
            clauses.append("c.slug = ?")
            params.append(character_slug)
        if episode_slug:
            clauses.append("v.episode_slug = ?")
            params.append(episode_slug)
        if scene_id:
            clauses.append("a.scene_id = ?")
            params.append(scene_id)
        if min_confidence is not None:
            clauses.append("a.confidence >= ?")
            params.append(float(min_confidence))
        if start_sec is not None:
            clauses.append("a.second_offset >= ?")
            params.append(int(start_sec))
        if end_sec is not None:
            clauses.append("a.second_offset <= ?")
            params.append(int(end_sec))
        if query:
            like = f"%{query}%"
            op = "ILIKE" if self.is_postgres else "LIKE"
            clauses.append(
                f"(c.name {op} ? OR v.show_name {op} ? OR v.episode_title {op} ? OR v.episode_number {op} ? OR a.scene_id {op} ? OR a.timestamp_hms {op} ?)"
            )
            params.extend([like, like, like, like, like, like])

        params.append(int(limit))
        sql = f"""
            SELECT
                a.*,
                c.name AS character_name,
                c.slug AS character_slug,
                v.source_path,
                v.show_name,
                v.episode_number,
                v.episode_title,
                v.episode_slug,
                v.fps AS video_fps
            FROM appearances a
            JOIN characters c ON c.id = a.character_id
            JOIN videos v ON v.id = a.video_id
            WHERE {' AND '.join(clauses)}
            ORDER BY v.episode_number ASC, a.second_offset ASC
            LIMIT ?
        """
        with self._connect() as conn:
            rows = conn.execute(self._ph(sql), params).fetchall()
        results = []
        for r in rows:
            item = dict(r)
            item["all_frames"] = json.loads(item["all_frames_json"])
            item["bbox"] = json.loads(item["bbox_json"])
            results.append(item)
        return results

    def get_appearances_by_ids(self, appearance_ids: list[int]) -> list[dict[str, Any]]:
        if not appearance_ids:
            return []
        placeholders = ",".join("?" for _ in appearance_ids)
        sql = f"""
            SELECT
                a.*,
                c.name AS character_name,
                c.slug AS character_slug,
                v.source_path,
                v.show_name,
                v.episode_number,
                v.episode_title,
                v.episode_slug
            FROM appearances a
            JOIN characters c ON c.id = a.character_id
            JOIN videos v ON v.id = a.video_id
            WHERE a.id IN ({placeholders})
        """
        with self._connect() as conn:
            rows = conn.execute(self._ph(sql), appearance_ids).fetchall()
        by_id = {}
        for r in rows:
            item = dict(r)
            item["all_frames"] = json.loads(item["all_frames_json"])
            item["bbox"] = json.loads(item["bbox_json"])
            by_id[int(item["id"])] = item
        return [by_id[aid] for aid in appearance_ids if aid in by_id]

    def get_timeline(self, character_slug: Optional[str] = None) -> list[dict[str, Any]]:
        items = self.search_appearances(character_slug=character_slug, limit=2000)
        grouped: dict[str, dict[str, Any]] = {}
        for item in items:
            key = f"{item['show_name']}__{item['episode_number']}__{item['episode_slug']}"
            if key not in grouped:
                grouped[key] = {
                    "show_name": item["show_name"],
                    "episode_number": item["episode_number"],
                    "episode_title": item["episode_title"],
                    "episode_slug": item["episode_slug"],
                    "appearances": [],
                }
            grouped[key]["appearances"].append(item)
        return list(grouped.values())

    # ── Compilations & Publishing ─────────────────────────────────────────────
    def create_compilation(
        self,
        title: str,
        character_id: Optional[int],
        fmt: str,
        aspect_mode: str,
        clip_ids: list[int],
        output_path: str,
        duration_sec: float,
    ) -> int:
        now = _utc_now()
        returning = " RETURNING id" if self.is_postgres else ""
        sql = self._ph(
            f"""
            INSERT INTO compilations (
                title, character_id, format, aspect_mode,
                clip_ids_json, output_path, duration_sec, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'draft', ?){returning}
            """
        )
        with self._connect() as conn:
            cur = conn.execute(
                sql,
                (
                    title,
                    character_id,
                    fmt,
                    aspect_mode,
                    json.dumps(clip_ids),
                    output_path,
                    duration_sec,
                    now,
                ),
            )
            cid = int(cur.fetchone()["id"]) if self.is_postgres else int(cur.lastrowid)
            conn.commit()
            return cid

    def get_compilation(self, compilation_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                self._ph("SELECT * FROM compilations WHERE id = ?"), (compilation_id,)
            ).fetchone()
        if not row:
            return None
        data = dict(row)
        data["clip_ids"] = json.loads(data["clip_ids_json"])
        return data

    def list_compilations(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM compilations ORDER BY id DESC").fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["clip_ids"] = json.loads(item["clip_ids_json"])
            out.append(item)
        return out

    def approve_compilation(self, compilation_id: int) -> bool:
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                self._ph(
                    "UPDATE compilations SET status = 'approved', approved_at = ? WHERE id = ?"
                ),
                (now, compilation_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def mark_compilation_published(self, compilation_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                self._ph("UPDATE compilations SET status = 'published' WHERE id = ?"),
                (compilation_id,),
            )
            conn.commit()

    def log_publish(
        self,
        compilation_id: int,
        platform: str,
        status: str,
        post_id: Optional[str] = None,
        caption: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> int:
        now = _utc_now()
        returning = " RETURNING id" if self.is_postgres else ""
        sql = self._ph(
            f"""
            INSERT INTO publish_logs (
                compilation_id, platform, status, post_id, caption, error_message, published_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?){returning}
            """
        )
        with self._connect() as conn:
            cur = conn.execute(
                sql,
                (compilation_id, platform, status, post_id, caption, error_message, now),
            )
            lid = int(cur.fetchone()["id"]) if self.is_postgres else int(cur.lastrowid)
            conn.commit()
            return lid

    def list_publish_logs(
        self, compilation_id: Optional[int] = None
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if compilation_id is not None:
                rows = conn.execute(
                    self._ph("SELECT * FROM publish_logs WHERE compilation_id = ? ORDER BY id DESC"),
                    (compilation_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM publish_logs ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    # ── Sequential Episode Queue ──────────────────────────────────────────────
    def create_episode_queue(
        self,
        show_name: str,
        character_id: int,
        start_episode: int,
        end_episode: int,
        episodes: list[dict[str, Any]],
    ) -> int:
        ordered = sorted(episodes, key=lambda e: int(e["episode_number"]))
        now = _utc_now()
        returning = " RETURNING id" if self.is_postgres else ""
        with self._connect() as conn:
            cur = conn.execute(
                self._ph(
                    f"""
                    INSERT INTO episode_queue_jobs (
                        show_name, character_id, start_episode, end_episode,
                        status, total_episodes, completed_episodes, failed_episodes, created_at
                    )
                    VALUES (?, ?, ?, ?, 'pending', ?, 0, 0, ?){returning}
                    """
                ),
                (show_name, character_id, start_episode, end_episode, len(ordered), now),
            )
            job_id = int(cur.fetchone()["id"]) if self.is_postgres else int(cur.lastrowid)
            for ep in ordered:
                ep_num = int(ep["episode_number"])
                conn.execute(
                    self._ph(
                        """
                        INSERT INTO episode_queue_items (
                            job_id, episode_number, episode_title, source_path,
                            source_url, delete_after_scan, status, stage, sort_order
                        )
                        VALUES (?, ?, ?, ?, ?, ?, 'pending', 'pending', ?)
                        """
                    ),
                    (
                        job_id,
                        ep_num,
                        ep.get("episode_title") or f"Episode {ep['episode_number']}",
                        ep.get("source_path"),
                        ep.get("source_url"),
                        1 if ep.get("delete_after_scan", True) else 0,
                        int(ep.get("sort_order", ep_num)),
                    ),
                )
            conn.commit()
            return job_id

    @staticmethod
    def _to_media_url(path_str: str | None, base_dir: Path, prefix: str) -> str:
        if not path_str:
            return ""
        try:
            rel = Path(path_str).resolve().relative_to(base_dir.resolve())
            return f"{prefix}/{rel.as_posix()}"
        except ValueError:
            return ""

    def _serialize_queue(
        self,
        job_row: Any,
        item_rows: list[Any],
        char_map: dict[int, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        job = dict(job_row)
        items = []
        for r in item_rows:
            it = dict(r)
            it["delete_after_scan"] = bool(it["delete_after_scan"])
            items.append(it)
        skipped = sum(1 for it in items if it.get("status") == "skipped")
        completed = int(job["completed_episodes"])
        failed = int(job["failed_episodes"])
        done = completed + failed + skipped
        total = int(job["total_episodes"])
        job["skipped_episodes"] = skipped
        job["processing_percentage"] = int((done * 100) / total) if total > 0 else 0
        job["pending_episodes"] = max(0, total - done)
        if char_map and job.get("character_id") in char_map:
            ch = char_map[job["character_id"]]
            job["character_name"] = ch.get("name")
            job["character_slug"] = ch.get("slug")
            job["character_reference_url"] = self._to_media_url(
                ch.get("reference_image_path"),
                settings.references_dir,
                "/media/references",
            )
        job["items"] = items
        return job

    def _get_character_map(self, conn: Any) -> dict[int, dict[str, Any]]:
        rows = conn.execute(
            "SELECT id, name, slug, reference_image_path FROM characters"
        ).fetchall()
        return {int(r["id"]): dict(r) for r in rows}

    def get_episode_queue(self, job_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            job = conn.execute(
                self._ph("SELECT * FROM episode_queue_jobs WHERE id = ?"), (job_id,)
            ).fetchone()
            if not job:
                return None
            items = conn.execute(
                self._ph(
                    "SELECT * FROM episode_queue_items WHERE job_id = ? ORDER BY sort_order ASC, episode_number ASC"
                ),
                (job_id,),
            ).fetchall()
            char_map = self._get_character_map(conn)
        return self._serialize_queue(job, items, char_map)

    def list_episode_queues(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            jobs = conn.execute(
                "SELECT * FROM episode_queue_jobs ORDER BY id DESC"
            ).fetchall()
            char_map = self._get_character_map(conn)
            out = []
            for j in jobs:
                items = conn.execute(
                    self._ph(
                        "SELECT * FROM episode_queue_items WHERE job_id = ? ORDER BY sort_order ASC, episode_number ASC"
                    ),
                    (j["id"],),
                ).fetchall()
                out.append(self._serialize_queue(j, items, char_map))
        return out

    def update_queue_item(
        self,
        item_id: int,
        status: str,
        progress_pct: int | None = None,
        seconds_matched: int | None = None,
        error_message: str | None = None,
        stage: str | None = None,
        video_id: int | None = None,
        clips_extracted: int | None = None,
        images_extracted: int | None = None,
        scenes_detected: int | None = None,
        clear_error: bool = False,
    ) -> None:
        fields = ["status = ?"]
        params: list[Any] = [status]
        if stage is not None:
            fields.append("stage = ?")
            params.append(stage)
        elif status in ("completed", "failed", "skipped"):
            fields.append("stage = ?")
            params.append(status)
        if progress_pct is not None:
            fields.append("progress_pct = ?")
            params.append(progress_pct)
        if seconds_matched is not None:
            fields.append("seconds_matched = ?")
            params.append(seconds_matched)
        if video_id is not None:
            fields.append("video_id = ?")
            params.append(video_id)
        if clips_extracted is not None:
            fields.append("clips_extracted = ?")
            params.append(clips_extracted)
        if images_extracted is not None:
            fields.append("images_extracted = ?")
            params.append(images_extracted)
        if scenes_detected is not None:
            fields.append("scenes_detected = ?")
            params.append(scenes_detected)
        if clear_error:
            fields.append("error_message = NULL")
        elif error_message is not None:
            fields.append("error_message = ?")
            params.append(error_message)
        if status == "processing":
            fields.append("started_at = COALESCE(started_at, ?)")
            params.append(_utc_now())
        if status in ("completed", "failed", "skipped"):
            fields.append("completed_at = ?")
            params.append(_utc_now())
        params.append(item_id)
        with self._connect() as conn:
            conn.execute(
                self._ph(f"UPDATE episode_queue_items SET {', '.join(fields)} WHERE id = ?"),
                params,
            )
            conn.commit()

    def update_queue_job_progress(
        self,
        job_id: int,
        status: str,
        current_episode: int | None = None,
        completed_episodes: int | None = None,
        failed_episodes: int | None = None,
        pause_requested_at: str | None = None,
        clear_pause_requested: bool = False,
        paused_at: str | None = None,
        clear_paused_at: bool = False,
    ) -> None:
        fields = ["status = ?", "current_episode = ?"]
        params: list[Any] = [status, current_episode]
        if completed_episodes is not None:
            fields.append("completed_episodes = ?")
            params.append(completed_episodes)
        if failed_episodes is not None:
            fields.append("failed_episodes = ?")
            params.append(failed_episodes)
        if clear_pause_requested:
            fields.append("pause_requested_at = NULL")
        elif pause_requested_at is not None:
            fields.append("pause_requested_at = ?")
            params.append(pause_requested_at)
        if clear_paused_at:
            fields.append("paused_at = NULL")
        elif paused_at is not None:
            fields.append("paused_at = ?")
            params.append(paused_at)
        if status == "running":
            fields.append("started_at = COALESCE(started_at, ?)")
            params.append(_utc_now())
        if status in ("completed", "completed_with_errors", "failed"):
            fields.append("completed_at = COALESCE(completed_at, ?)")
            params.append(_utc_now())
        elif status in ("pending", "running", "paused", "pausing"):
            fields.append("completed_at = NULL")
        params.append(job_id)
        with self._connect() as conn:
            conn.execute(
                self._ph(f"UPDATE episode_queue_jobs SET {', '.join(fields)} WHERE id = ?"),
                params,
            )
            conn.commit()

    # ── Queue Control & Operator Actions ─────────────────────────────────────
    def get_queue_control_state(self) -> dict[str, Any]:
        saved = self.get_settings_map()
        state = saved.get("queue_control_state", "running")
        if state not in ("running", "pausing", "paused"):
            state = "running"
        return {
            "state": state,
            "updated_at": saved.get("queue_control_updated_at"),
            "reason": saved.get("queue_pause_reason") or None,
        }

    def set_queue_control_state(
        self, state: str, reason: str | None = None
    ) -> dict[str, Any]:
        if state not in ("running", "pausing", "paused"):
            raise ValueError(f"Invalid queue control state: {state}")
        now = _utc_now()
        self.save_settings_map(
            {
                "queue_control_state": state,
                "queue_control_updated_at": now,
                "queue_pause_reason": reason or "",
            }
        )
        return self.get_queue_control_state()

    def get_next_runnable_queue_job(
        self, preferred_job_id: int | None = None
    ) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            if preferred_job_id is not None:
                row = conn.execute(
                    self._ph(
                        """
                        SELECT j.id FROM episode_queue_jobs j
                        WHERE j.id = ?
                          AND j.status IN ('pending', 'running')
                          AND EXISTS (
                              SELECT 1 FROM episode_queue_items i
                              WHERE i.job_id = j.id AND i.status = 'pending'
                          )
                        """
                    ),
                    (preferred_job_id,),
                ).fetchone()
                if row:
                    return self.get_episode_queue(int(row["id"]))

            row = conn.execute(
                """
                SELECT j.id FROM episode_queue_jobs j
                WHERE j.status IN ('pending', 'running')
                  AND EXISTS (
                      SELECT 1 FROM episode_queue_items i
                      WHERE i.job_id = j.id AND i.status = 'pending'
                  )
                ORDER BY CASE WHEN j.status = 'running' THEN 0 ELSE 1 END, j.id ASC
                LIMIT 1
                """
            ).fetchone()
        return self.get_episode_queue(int(row["id"])) if row else None

    def recompute_job_counts(self, job_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            items = conn.execute(
                self._ph("SELECT status FROM episode_queue_items WHERE job_id = ?"),
                (job_id,),
            ).fetchall()
            total = len(items)
            completed = sum(1 for r in items if r["status"] == "completed")
            failed = sum(1 for r in items if r["status"] == "failed")
            pending = sum(1 for r in items if r["status"] == "pending")
            processing = sum(1 for r in items if r["status"] == "processing")

            job_row = conn.execute(
                self._ph("SELECT status FROM episode_queue_jobs WHERE id = ?"),
                (job_id,),
            ).fetchone()
            if not job_row:
                return None

            cur_status = job_row["status"]
            new_status = cur_status
            completed_at_sql = ""
            if pending == 0 and processing == 0:
                if total == 0 or failed == 0:
                    new_status = "completed"
                elif completed == 0:
                    new_status = "failed"
                else:
                    new_status = "completed_with_errors"
                completed_at_sql = f", current_episode = NULL, completed_at = '{_utc_now()}'"
            elif cur_status in ("completed", "completed_with_errors", "failed"):
                new_status = "pending"
                completed_at_sql = ", current_episode = NULL, completed_at = NULL"

            conn.execute(
                self._ph(
                    f"""
                    UPDATE episode_queue_jobs
                    SET total_episodes = ?, completed_episodes = ?, failed_episodes = ?, status = ?
                    {completed_at_sql}
                    WHERE id = ?
                    """
                ),
                (total, completed, failed, new_status, job_id),
            )
            conn.commit()
        return self.get_episode_queue(job_id)

    def retry_queue_item(
        self,
        job_id: int,
        item_id: int,
        source_path: str | None = None,
        source_url: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                self._ph(
                    "SELECT * FROM episode_queue_items WHERE id = ? AND job_id = ?"
                ),
                (item_id, job_id),
            ).fetchone()
            if not row:
                raise KeyError("Queue item not found")
            if row["status"] == "processing":
                raise RuntimeError("Cannot retry an item that is currently processing")

            fields = [
                "status = 'pending'",
                "stage = 'pending'",
                "progress_pct = 0",
                "error_message = NULL",
                "started_at = NULL",
                "completed_at = NULL",
            ]
            params: list[Any] = []
            if source_path is not None:
                fields.append("source_path = ?")
                params.append(source_path or None)
            if source_url is not None:
                fields.append("source_url = ?")
                params.append(source_url or None)
            params.append(item_id)
            conn.execute(
                self._ph(
                    f"UPDATE episode_queue_items SET {', '.join(fields)} WHERE id = ?"
                ),
                params,
            )
            conn.commit()
        job = self.recompute_job_counts(job_id)
        item = next(it for it in job["items"] if it["id"] == item_id)
        return item, job

    def retry_failed_items(self, job_id: int) -> tuple[int, dict[str, Any]]:
        job = self.get_episode_queue(job_id)
        if not job:
            raise KeyError("Queue job not found")
        with self._connect() as conn:
            cur = conn.execute(
                self._ph(
                    """
                    UPDATE episode_queue_items
                    SET status = 'pending', stage = 'pending', progress_pct = 0,
                        error_message = NULL, started_at = NULL, completed_at = NULL
                    WHERE job_id = ? AND status = 'failed'
                    """
                ),
                (job_id,),
            )
            retried = cur.rowcount if cur.rowcount is not None else 0
            conn.commit()
        updated_job = self.recompute_job_counts(job_id) or job
        return int(retried), updated_job

    def skip_queue_item(self, job_id: int, item_id: int) -> tuple[dict[str, Any], dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                self._ph(
                    "SELECT * FROM episode_queue_items WHERE id = ? AND job_id = ?"
                ),
                (item_id, job_id),
            ).fetchone()
            if not row:
                raise KeyError("Queue item not found")
            if row["status"] == "processing":
                raise RuntimeError("Cannot skip an item that is currently processing")
            conn.execute(
                self._ph(
                    """
                    UPDATE episode_queue_items
                    SET status = 'skipped', stage = 'skipped', completed_at = ?
                    WHERE id = ?
                    """
                ),
                (_utc_now(), item_id),
            )
            conn.commit()
        job = self.recompute_job_counts(job_id)
        item = next(it for it in job["items"] if it["id"] == item_id)
        return item, job

    def delete_queue_item(self, job_id: int, item_id: int) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                self._ph(
                    "SELECT * FROM episode_queue_items WHERE id = ? AND job_id = ?"
                ),
                (item_id, job_id),
            ).fetchone()
            if not row:
                raise KeyError("Queue item not found")
            if row["status"] == "processing":
                raise RuntimeError("Cannot delete an item that is currently processing")
            conn.execute(
                self._ph("DELETE FROM episode_queue_items WHERE id = ?"),
                (item_id,),
            )
            conn.commit()
        job = self.recompute_job_counts(job_id)
        if not job:
            raise KeyError("Queue job not found")
        return job

    def reorder_queue_items(
        self, job_id: int, ordered_item_ids: list[int]
    ) -> dict[str, Any]:
        if len(ordered_item_ids) != len(set(ordered_item_ids)):
            raise ValueError("Duplicate item IDs in ordered_item_ids")
        with self._connect() as conn:
            rows = conn.execute(
                self._ph(
                    "SELECT id, status, sort_order FROM episode_queue_items WHERE job_id = ?"
                ),
                (job_id,),
            ).fetchall()
            if not rows:
                job_exists = conn.execute(
                    self._ph("SELECT 1 FROM episode_queue_jobs WHERE id = ?"), (job_id,)
                ).fetchone()
                if not job_exists:
                    raise KeyError("Queue job not found")
            by_id = {int(r["id"]): dict(r) for r in rows}
            pending_ids = {iid for iid, r in by_id.items() if r["status"] == "pending"}
            for iid in ordered_item_ids:
                if iid not in by_id:
                    raise ValueError(f"Item {iid} does not belong to job {job_id}")
                if by_id[iid]["status"] != "pending":
                    raise RuntimeError(f"Item {iid} is not pending")
            if set(ordered_item_ids) != pending_ids:
                raise ValueError(
                    "ordered_item_ids must match the exact set of pending items for this job"
                )
            max_non_pending = max(
                (int(r["sort_order"]) for r in by_id.values() if r["status"] != "pending"),
                default=0,
            )
            for idx, iid in enumerate(ordered_item_ids, start=1):
                conn.execute(
                    self._ph(
                        "UPDATE episode_queue_items SET sort_order = ? WHERE id = ?"
                    ),
                    (max_non_pending + idx, iid),
                )
            conn.commit()
        return self.get_episode_queue(job_id)  # type: ignore[return-value]

    def delete_queue_job(self, job_id: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                self._ph("SELECT status FROM episode_queue_jobs WHERE id = ?"),
                (job_id,),
            ).fetchone()
            if not row:
                return False
            if row["status"] in ("running", "processing", "pausing"):
                raise RuntimeError("Cannot delete an active queue job")
            conn.execute(
                self._ph("DELETE FROM episode_queue_items WHERE job_id = ?"),
                (job_id,),
            )
            conn.execute(
                self._ph("DELETE FROM episode_queue_jobs WHERE id = ?"),
                (job_id,),
            )
            conn.commit()
        return True

    def clear_finished_queue_jobs(self) -> int:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id FROM episode_queue_jobs
                WHERE status IN ('completed', 'completed_with_errors', 'failed')
                """
            ).fetchall()
            removed = 0
            for r in rows:
                jid = int(r["id"])
                conn.execute(
                    self._ph("DELETE FROM episode_queue_items WHERE job_id = ?"),
                    (jid,),
                )
                conn.execute(
                    self._ph("DELETE FROM episode_queue_jobs WHERE id = ?"),
                    (jid,),
                )
                removed += 1
            conn.commit()
        return removed

    def get_queue_item_detail(
        self,
        job_id: int,
        item_id: int,
        library_dir: Path | None = None,
        references_dir: Path | None = None,
    ) -> Optional[dict[str, Any]]:
        lib_dir = library_dir or settings.library_dir
        ref_dir = references_dir or settings.references_dir
        with self._connect() as conn:
            job_row = conn.execute(
                self._ph("SELECT * FROM episode_queue_jobs WHERE id = ?"), (job_id,)
            ).fetchone()
            if not job_row:
                return None
            item_row = conn.execute(
                self._ph(
                    "SELECT * FROM episode_queue_items WHERE id = ? AND job_id = ?"
                ),
                (item_id, job_id),
            ).fetchone()
            if not item_row:
                return None
            char_map = self._get_character_map(conn)
            job = dict(job_row)
            item = dict(item_row)
            item["delete_after_scan"] = bool(item["delete_after_scan"])

            # Processing duration
            proc_sec: float | None = None
            if item.get("started_at") and item.get("completed_at"):
                try:
                    t0 = datetime.fromisoformat(item["started_at"])
                    t1 = datetime.fromisoformat(item["completed_at"])
                    proc_sec = max(0.0, (t1 - t0).total_seconds())
                except Exception:
                    proc_sec = None
            item["processing_duration_sec"] = proc_sec

            target_char = char_map.get(int(job["character_id"]), {})
            job_payload = {
                "id": int(job["id"]),
                "show_name": job["show_name"],
                "character_id": int(job["character_id"]),
                "character_name": target_char.get("name", ""),
                "character_slug": target_char.get("slug", ""),
                "character_reference_url": self._to_media_url(
                    target_char.get("reference_image_path"), ref_dir, "/media/references"
                ),
                "status": job["status"],
            }

            # Resolve video (primary by video_id, fallback by show_name + 4-digit episode_number)
            video_row = None
            if item.get("video_id"):
                video_row = conn.execute(
                    self._ph("SELECT * FROM videos WHERE id = ?"),
                    (int(item["video_id"]),),
                ).fetchone()
            if not video_row:
                ep_padded = str(item["episode_number"]).zfill(4)
                video_row = conn.execute(
                    self._ph(
                        """
                        SELECT * FROM videos
                        WHERE show_name = ? AND episode_number = ?
                        ORDER BY scanned_at DESC LIMIT 1
                        """
                    ),
                    (job["show_name"], ep_padded),
                ).fetchone()

            video_payload: dict[str, Any] | None = None
            all_app_rows: list[Any] = []
            if video_row:
                v = dict(video_row)
                video_payload = {
                    "id": int(v["id"]),
                    "episode_slug": v["episode_slug"],
                    "duration_sec": float(v["duration_sec"]),
                    "fps": float(v["fps"]),
                    "width": int(v["width"]),
                    "height": int(v["height"]),
                    "scanned_at": v["scanned_at"],
                }
                all_app_rows = conn.execute(
                    self._ph(
                        """
                        SELECT a.*, c.name AS character_name, c.slug AS character_slug,
                               c.reference_image_path AS character_ref_path
                        FROM appearances a
                        JOIN characters c ON c.id = a.character_id
                        WHERE a.video_id = ?
                        ORDER BY a.second_offset ASC
                        """
                    ),
                    (int(v["id"]),),
                ).fetchall()

        target_cid = int(job["character_id"])
        findings: list[dict[str, Any]] = []
        clips_on_disk = 0
        total_screenshots = 0
        screenshots_on_disk = 0
        scenes_map: dict[str, dict[str, Any]] = {}
        char_breakdown_map: dict[int, dict[str, Any]] = {}

        for r in all_app_rows:
            row = dict(r)
            cid = int(row["character_id"])
            conf = float(row["confidence"])

            cb = char_breakdown_map.setdefault(
                cid,
                {
                    "character_id": cid,
                    "character_name": row["character_name"],
                    "character_slug": row["character_slug"],
                    "reference_url": self._to_media_url(
                        row.get("character_ref_path"), ref_dir, "/media/references"
                    ),
                    "matched_seconds": 0,
                    "sum_conf": 0.0,
                    "max_confidence": 0.0,
                    "is_job_target": cid == target_cid,
                },
            )
            cb["matched_seconds"] += 1
            cb["sum_conf"] += conf
            cb["max_confidence"] = max(cb["max_confidence"], conf)

            if cid != target_cid:
                continue

            clip_p = Path(row["clip_path"])
            frame_p = Path(row["frame_path"])
            clip_exists = clip_p.is_file()
            frame_exists = frame_p.is_file()
            if clip_exists:
                clips_on_disk += 1

            raw_all_frames = json.loads(row.get("all_frames_json") or "[]")
            if not raw_all_frames and row.get("frame_path"):
                raw_all_frames = [row["frame_path"]]

            all_frames_out: list[dict[str, Any]] = []
            for fp_str in raw_all_frames:
                fp = Path(fp_str)
                exists = fp.is_file()
                if exists:
                    screenshots_on_disk += 1
                total_screenshots += 1
                all_frames_out.append(
                    {
                        "url": self._to_media_url(fp_str, lib_dir, "/media/library"),
                        "filename": fp.name,
                        "exists": exists,
                        "is_best": fp.name == frame_p.name,
                    }
                )

            bbox_val = json.loads(row.get("bbox_json") or "[]")
            findings.append(
                {
                    "id": int(row["id"]),
                    "character_id": cid,
                    "character_name": row["character_name"],
                    "character_slug": row["character_slug"],
                    "scene_id": row["scene_id"],
                    "second_offset": int(row["second_offset"]),
                    "timestamp_hms": row["timestamp_hms"],
                    "confidence": conf,
                    "bbox": bbox_val,
                    "clip_url": self._to_media_url(
                        row["clip_path"], lib_dir, "/media/library"
                    ),
                    "clip_exists": clip_exists,
                    "frame_url": self._to_media_url(
                        row["frame_path"], lib_dir, "/media/library"
                    ),
                    "frame_exists": frame_exists,
                    "all_frames": all_frames_out,
                }
            )

            sc = scenes_map.setdefault(
                row["scene_id"],
                {
                    "scene_id": row["scene_id"],
                    "count": 0,
                    "first_timestamp_hms": row["timestamp_hms"],
                    "last_timestamp_hms": row["timestamp_hms"],
                    "max_confidence": conf,
                },
            )
            sc["count"] += 1
            sc["last_timestamp_hms"] = row["timestamp_hms"]
            sc["max_confidence"] = max(sc["max_confidence"], conf)

        char_breakdown = []
        for cb in char_breakdown_map.values():
            cnt = cb.pop("matched_seconds")
            sum_c = cb.pop("sum_conf")
            char_breakdown.append(
                {
                    **cb,
                    "matched_seconds": cnt,
                    "avg_confidence": round(sum_c / cnt, 4) if cnt > 0 else 0.0,
                }
            )
        char_breakdown.sort(key=lambda x: (not x["is_job_target"], -x["matched_seconds"]))

        other_chars_count = sum(
            1 for cb in char_breakdown if not cb["is_job_target"]
        )
        avg_conf = (
            round(sum(f["confidence"] for f in findings) / len(findings), 4)
            if findings
            else 0.0
        )
        max_conf = max((f["confidence"] for f in findings), default=0.0)

        return {
            "job": job_payload,
            "item": item,
            "video": video_payload,
            "summary": {
                "total_findings": len(findings),
                "total_clips": len(findings),
                "clips_available_on_disk": clips_on_disk,
                "total_screenshots": total_screenshots,
                "screenshots_available_on_disk": screenshots_on_disk,
                "avg_confidence": avg_conf,
                "max_confidence": round(max_conf, 4),
                "other_characters_matched_count": other_chars_count,
                "scenes_matched": list(scenes_map.values()),
                "character_breakdown": char_breakdown,
            },
            "findings": findings,
        }

    # ── Settings & Dashboard ──────────────────────────────────────────────────
    def get_settings_map(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
        return {r["key"]: r["value"] for r in rows}

    def save_settings_map(self, updates: dict[str, str]) -> dict[str, str]:
        now = _utc_now()
        with self._connect() as conn:
            for k, v in updates.items():
                conn.execute(
                    self._ph(
                        """
                        INSERT INTO app_settings (key, value, updated_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(key) DO UPDATE SET
                            value = excluded.value,
                            updated_at = excluded.updated_at
                        """
                    ),
                    (k, str(v), now),
                )
            conn.commit()
        return self.get_settings_map()

    def get_dashboard_stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            chars = conn.execute("SELECT COUNT(*) AS c FROM characters").fetchone()["c"]
            videos = conn.execute("SELECT COUNT(*) AS c FROM videos").fetchone()["c"]
            clips = conn.execute("SELECT COUNT(*) AS c FROM appearances").fetchone()["c"]
            comps = conn.execute("SELECT COUNT(*) AS c FROM compilations").fetchone()["c"]
            queues = conn.execute("SELECT COUNT(*) AS c FROM episode_queue_jobs").fetchone()["c"]
            frame_rows = conn.execute("SELECT all_frames_json FROM appearances").fetchall()
        total_images = 0
        for r in frame_rows:
            try:
                frames = json.loads(r["all_frames_json"] or "[]")
                total_images += len(frames) if frames else 1
            except Exception:
                total_images += 1
        return {
            "total_characters": int(chars),
            "total_episodes_scanned": int(videos),
            "total_clips_extracted": int(clips),
            "total_images_extracted": int(total_images),
            "total_compilations": int(comps),
            "total_queue_jobs": int(queues),
        }
