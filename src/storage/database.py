"""SQLite database management for characters, videos, appearances, and compilations."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np

from src.config import settings


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Thread-safe SQLite wrapper for the searchable media library."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path else settings.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS characters (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    slug TEXT NOT NULL UNIQUE,
                    reference_image_path TEXT NOT NULL,
                    embedding_blob BLOB NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS videos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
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
                );

                CREATE TABLE IF NOT EXISTS appearances (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    character_id INTEGER NOT NULL,
                    video_id INTEGER NOT NULL,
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
                    FOREIGN KEY (character_id) REFERENCES characters(id) ON DELETE CASCADE,
                    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE,
                    UNIQUE (character_id, video_id, second_offset)
                );

                CREATE INDEX IF NOT EXISTS idx_appearances_char_ep
                    ON appearances(character_id, video_id, scene_id, second_offset);

                CREATE TABLE IF NOT EXISTS compilations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    character_id INTEGER,
                    format TEXT NOT NULL,
                    aspect_mode TEXT NOT NULL,
                    clip_ids_json TEXT NOT NULL,
                    output_path TEXT NOT NULL,
                    duration_sec REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'draft',
                    created_at TEXT NOT NULL,
                    approved_at TEXT,
                    FOREIGN KEY (character_id) REFERENCES characters(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS publish_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    compilation_id INTEGER NOT NULL,
                    platform TEXT NOT NULL,
                    status TEXT NOT NULL,
                    post_id TEXT,
                    caption TEXT,
                    error_message TEXT,
                    published_at TEXT NOT NULL,
                    FOREIGN KEY (compilation_id) REFERENCES compilations(id) ON DELETE CASCADE
                );
                """
            )

    def upsert_character(
        self,
        name: str,
        slug: str,
        reference_image_path: str,
        embedding: np.ndarray,
    ) -> int:
        """Insert or update a character profile with its normalized 512-d embedding."""
        blob = np.asarray(embedding, dtype=np.float32).tobytes()
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO characters (name, slug, reference_image_path, embedding_blob, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    name = excluded.name,
                    reference_image_path = excluded.reference_image_path,
                    embedding_blob = excluded.embedding_blob
                """,
                (name, slug, reference_image_path, blob, now),
            )
            row = conn.execute(
                "SELECT id FROM characters WHERE slug = ?", (slug,)
            ).fetchone()
            return int(row["id"])

    def get_character(self, slug_or_id: str | int) -> Optional[dict[str, Any]]:
        """Fetch a character by ID or slug, including decoded numpy embedding."""
        with self._connect() as conn:
            if isinstance(slug_or_id, int) or str(slug_or_id).isdigit():
                row = conn.execute(
                    "SELECT * FROM characters WHERE id = ?", (int(slug_or_id),)
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM characters WHERE slug = ?", (str(slug_or_id),)
                ).fetchone()
        if not row:
            return None
        data = dict(row)
        data["embedding"] = np.frombuffer(data["embedding_blob"], dtype=np.float32)
        return data

    def list_characters(self) -> list[dict[str, Any]]:
        """List all enrolled characters."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, slug, reference_image_path, created_at FROM characters ORDER BY id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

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
        """Insert or update a scanned source video record."""
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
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
                """,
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
                "SELECT id FROM videos WHERE source_path = ?", (source_path,)
            ).fetchone()
            return int(row["id"])

    def list_videos(self) -> list[dict[str, Any]]:
        """List all registered source videos."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM videos ORDER BY id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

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
        """Insert or update a 1-second character appearance record."""
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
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
                """,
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
                """
                SELECT id FROM appearances
                WHERE character_id = ? AND video_id = ? AND second_offset = ?
                """,
                (character_id, video_id, second_offset),
            ).fetchone()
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
        """Search extracted character appearances across videos, scenes, and timestamps."""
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
            clauses.append(
                "(c.name LIKE ? OR v.show_name LIKE ? OR v.episode_title LIKE ? OR a.scene_id LIKE ? OR a.timestamp_hms LIKE ?)"
            )
            params.extend([like, like, like, like, like])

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
            ORDER BY v.episode_slug ASC, a.second_offset ASC
            LIMIT ?
        """
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        results = []
        for r in rows:
            item = dict(r)
            item["all_frames"] = json.loads(item["all_frames_json"])
            item["bbox"] = json.loads(item["bbox_json"])
            results.append(item)
        return results

    def get_appearances_by_ids(self, appearance_ids: list[int]) -> list[dict[str, Any]]:
        """Fetch appearance rows preserving the caller's requested ID order."""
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
            rows = conn.execute(sql, appearance_ids).fetchall()
        by_id = {}
        for r in rows:
            item = dict(r)
            item["all_frames"] = json.loads(item["all_frames_json"])
            item["bbox"] = json.loads(item["bbox_json"])
            by_id[int(item["id"])] = item
        return [by_id[aid] for aid in appearance_ids if aid in by_id]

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
        """Register a newly built compilation or reel in draft status."""
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO compilations (
                    title, character_id, format, aspect_mode,
                    clip_ids_json, output_path, duration_sec, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'draft', ?)
                """,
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
            return int(cur.lastrowid)

    def get_compilation(self, compilation_id: int) -> Optional[dict[str, Any]]:
        """Fetch a compilation by ID."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM compilations WHERE id = ?", (compilation_id,)
            ).fetchone()
        if not row:
            return None
        data = dict(row)
        data["clip_ids"] = json.loads(data["clip_ids_json"])
        return data

    def list_compilations(self) -> list[dict[str, Any]]:
        """List all compilations ordered newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM compilations ORDER BY id DESC"
            ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["clip_ids"] = json.loads(item["clip_ids_json"])
            out.append(item)
        return out

    def approve_compilation(self, compilation_id: int) -> bool:
        """Mark a compilation as approved for social media publishing."""
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE compilations
                SET status = 'approved', approved_at = ?
                WHERE id = ?
                """,
                (now, compilation_id),
            )
            return cur.rowcount > 0

    def mark_compilation_published(self, compilation_id: int) -> None:
        """Update compilation status to published."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE compilations SET status = 'published' WHERE id = ?",
                (compilation_id,),
            )

    def log_publish(
        self,
        compilation_id: int,
        platform: str,
        status: str,
        post_id: Optional[str] = None,
        caption: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> int:
        """Record a social media publish attempt."""
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO publish_logs (
                    compilation_id, platform, status, post_id, caption, error_message, published_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (compilation_id, platform, status, post_id, caption, error_message, now),
            )
            return int(cur.lastrowid)

    def list_publish_logs(
        self, compilation_id: Optional[int] = None
    ) -> list[dict[str, Any]]:
        """List publish logs, optionally filtered by compilation ID."""
        with self._connect() as conn:
            if compilation_id is not None:
                rows = conn.execute(
                    "SELECT * FROM publish_logs WHERE compilation_id = ? ORDER BY id DESC",
                    (compilation_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM publish_logs ORDER BY id DESC"
                ).fetchall()
        return [dict(r) for r in rows]
