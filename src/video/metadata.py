"""Video stream probing and episode metadata parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2

from src.config import slugify


@dataclass
class VideoMetadata:
    """Probed video stream properties and episode details."""

    source_path: str
    show_name: str
    episode_number: str
    episode_title: str
    episode_slug: str
    fps: float
    frame_count: int
    duration_sec: float
    width: int
    height: int


def probe_video_stream(video_path: Path | str) -> tuple[float, int, float, int, int]:
    """Read FPS, frame count, duration, width, and height via OpenCV."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Unable to open video file: {video_path}")
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        if fps <= 0:
            fps = 25.0
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        duration_sec = frame_count / fps if frame_count > 0 else 0.0
        return fps, frame_count, duration_sec, width, height
    finally:
        cap.release()


def parse_episode_metadata(
    video_path: Path | str,
    show_name: Optional[str] = None,
    episode_number: Optional[str] = None,
    episode_title: Optional[str] = None,
) -> VideoMetadata:
    """Infer episode metadata from filename when explicit values are omitted."""
    path = Path(video_path).resolve()
    stem = path.stem

    inferred_show = show_name or "Unknown Show"
    inferred_ep = episode_number or "0000"
    inferred_title = episode_title or stem

    # Match patterns like "TMKOC - Ep 124 - Title" or "Show.S01E05" in title or filename
    ep_match = re.search(
        r"(?:ep|episode|e)\s*[#\-\._:]?\s*(\d+)",
        f"{episode_title or ''} {stem}",
        re.IGNORECASE,
    )
    if not episode_number and ep_match:
        inferred_ep = ep_match.group(1).zfill(4)

    if not show_name and " - " in stem:
        inferred_show = stem.split(" - ")[0].strip()

    fps, frame_count, duration_sec, width, height = probe_video_stream(path)
    ep_slug = slugify(f"{inferred_show}_ep{inferred_ep}_{stem[:24]}")

    return VideoMetadata(
        source_path=str(path),
        show_name=inferred_show,
        episode_number=inferred_ep,
        episode_title=inferred_title,
        episode_slug=ep_slug,
        fps=fps,
        frame_count=frame_count,
        duration_sec=duration_sec,
        width=width,
        height=height,
    )
