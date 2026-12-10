"""Centralized configuration and directory management."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

_SHARED_ROOT_RAW = os.getenv("SCENEHUNTER_SHARED_ROOT", "").strip()
SHARED_ROOT = Path(_SHARED_ROOT_RAW).resolve() if _SHARED_ROOT_RAW else BASE_DIR


def slugify(value: str) -> str:
    """Convert arbitrary text into a filesystem-safe lowercase slug."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower()).strip("_")
    return cleaned or "unnamed"


def format_hms(seconds: int | float, for_filename: bool = False) -> str:
    """Format a second offset into HH:MM:SS (or HH-MM-SS for filenames)."""
    total_sec = max(0, int(seconds))
    hours = total_sec // 3600
    minutes = (total_sec % 3600) // 60
    secs = total_sec % 60
    sep = "-" if for_filename else ":"
    return f"{hours:02d}{sep}{minutes:02d}{sep}{secs:02d}"


@dataclass
class Settings:
    """Application settings resolved from environment variables and defaults."""

    base_dir: Path = BASE_DIR
    shared_root: Path = SHARED_ROOT
    data_dir: Path = SHARED_ROOT / "data"
    db_path: Path = SHARED_ROOT / "data" / "library.db"
    library_dir: Path = SHARED_ROOT / "library"
    compilations_dir: Path = SHARED_ROOT / "compilations"
    models_dir: Path = BASE_DIR / "models"
    references_dir: Path = SHARED_ROOT / "data" / "references"

    database_url: str = os.getenv(
        "DATABASE_URL", f"sqlite:///{(SHARED_ROOT / 'data' / 'library.db').as_posix()}"
    )
    youtube_api_key: str = os.getenv("YOUTUBE_API_KEY", "")

    similarity_threshold: float = float(os.getenv("SIMILARITY_THRESHOLD", "0.40"))
    tracker_max_gap_frames: int = int(os.getenv("TRACKER_MAX_GAP_FRAMES", "5"))
    scan_frame_stride: int = int(os.getenv("SCAN_FRAME_STRIDE", "12"))
    frame_accurate_clips: bool = (
        os.getenv("FRAME_ACCURATE_CLIPS", "true").lower() == "true"
    )
    save_all_frames: bool = os.getenv("SAVE_ALL_FRAMES", "true").lower() == "true"

    meta_app_id: str = os.getenv("META_APP_ID", "")
    meta_app_secret: str = os.getenv("META_APP_SECRET", "")
    meta_page_id: str = os.getenv("META_PAGE_ID", "")
    meta_page_access_token: str = os.getenv("META_PAGE_ACCESS_TOKEN", "")
    meta_ig_user_id: str = os.getenv("META_IG_USER_ID", "")
    public_base_url: str = os.getenv("PUBLIC_BASE_URL", "")

    def ensure_dirs(self) -> None:
        """Create required application directories if they do not exist."""
        for path in (
            self.data_dir,
            self.library_dir,
            self.compilations_dir,
            self.models_dir,
            self.references_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


settings = Settings()
