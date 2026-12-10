"""SceneHunter AI - Full-Episode Character Recognition & Organized Export.

Analyzes an entire authorized episode from beginning to end (no skipped sections),
compares detected faces against a single character reference image, tracks
appearances to avoid duplicate detections, preserves timestamps, and exports
clips, frames, metadata, and reports into:

SceneHunter/Shows/<Show_Name>/Characters/<Character_Name>/Episode_<NNN>/
  ├── Original/
  ├── Video_Clips/
  ├── Images/
  ├── Metadata/
  └── Reports/
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import cv2
import numpy as np

from media_import import MediaImportError, inspect_media, preserve_original_file
from src.ai.embedder import FaceEmbedderProtocol, SCRFDArcFaceEmbedder
from src.config import format_hms, settings
from src.video.scanner import SecondAppearance, scan_video_frame_by_frame
from src.video.scene_detector import detect_scenes


class CharacterDetectionError(Exception):
    """Structured error for character detection and export failures."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _safe_folder_name(value: str) -> str:
    """Convert show or character name into Title_Case_With_Underscores."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip()).strip("_")
    return cleaned or "Unknown"


def build_episode_folder_structure(
    base_root: Path | str,
    show_name: str,
    character_name: str,
    episode_number: int | str,
) -> dict[str, Path]:
    """Create and return the exact SceneHunter folder hierarchy for an episode."""
    ep_int = int(re.sub(r"\D", "", str(episode_number)) or "1")
    ep_dir_name = f"Episode_{ep_int:03d}"
    ep_root = (
        Path(base_root)
        / "Shows"
        / _safe_folder_name(show_name)
        / "Characters"
        / _safe_folder_name(character_name)
        / ep_dir_name
    )
    folders = {
        "root": ep_root,
        "original": ep_root / "Original",
        "video_clips": ep_root / "Video_Clips",
        "images": ep_root / "Images",
        "metadata": ep_root / "Metadata",
        "reports": ep_root / "Reports",
    }
    for p in folders.values():
        p.mkdir(parents=True, exist_ok=True)
    return folders


def _extract_clip_ffmpeg(
    source_video: str,
    second_offset: int,
    clip_path: Path,
    duration_sec: int = 1,
) -> None:
    """Extract a 1-second clip around the matching timestamp using FFmpeg."""
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        str(second_offset),
        "-i",
        source_video,
        "-t",
        str(duration_sec),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        str(clip_path),
    ]
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise CharacterDetectionError(
            "ffmpeg_error",
            f"FFmpeg clip extraction failed ({proc.returncode}): {proc.stderr[-300:]}",
        )


def load_character_reference(
    reference_image_path: Path | str,
    embedder: Optional[FaceEmbedderProtocol] = None,
) -> tuple[np.ndarray, FaceEmbedderProtocol]:
    """Load a character reference image and extract its 512-d face embedding."""
    ref_path = Path(reference_image_path)
    if not ref_path.exists() or not ref_path.is_file():
        raise CharacterDetectionError(
            "missing_reference_image",
            f"Reference image not found: {ref_path}",
        )
    active_embedder = embedder or SCRFDArcFaceEmbedder()
    try:
        embedding = active_embedder.extract_reference_embedding(ref_path)
    except Exception as exc:
        raise CharacterDetectionError(
            "face_detection_failed",
            f"Failed to detect character face in reference image '{ref_path}': {exc}",
        ) from exc
    return embedding, active_embedder


@dataclass
class EpisodeAnalysisReport:
    """Summary of a full-episode character recognition run."""

    show_name: str
    character_name: str
    episode_number: int
    original_source_reference: str
    preserved_original_path: str
    video_duration_sec: float
    video_resolution: str
    video_fps: float
    confidence_threshold: float
    sections_skipped: bool
    matched_seconds_count: int
    clips_extracted: int
    images_extracted: int
    output_folders: dict[str, str]
    appearances: list[dict[str, Any]]
    report_json_path: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_episode_for_character(
    video_path: Path | str,
    reference_image_path: Path | str,
    show_name: str,
    character_name: str,
    episode_number: int,
    output_base_dir: Path | str | None = None,
    confidence_threshold: float = 0.42,
    original_source_reference: Optional[str] = None,
    preserve_original: bool = True,
    embedder: Optional[FaceEmbedderProtocol] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> EpisodeAnalysisReport:
    """Analyze an entire episode from start to finish and export organized media."""
    base_root = Path(output_base_dir) if output_base_dir else (settings.base_dir / "SceneHunter")
    folders = build_episode_folder_structure(
        base_root=base_root,
        show_name=show_name,
        character_name=character_name,
        episode_number=episode_number,
    )

    try:
        quality = inspect_media(video_path)
    except MediaImportError as exc:
        raise CharacterDetectionError(exc.code, exc.message) from exc

    source_ref = original_source_reference or str(Path(video_path).resolve())
    if preserve_original:
        try:
            preserved = preserve_original_file(video_path, folders["original"])
            scan_source = preserved["preserved_path"]
        except MediaImportError as exc:
            raise CharacterDetectionError(exc.code, exc.message) from exc
    else:
        scan_source = str(Path(video_path).resolve())

    target_emb, active_embedder = load_character_reference(reference_image_path, embedder=embedder)

    # Detect scenes across the full episode (no skipping)
    scenes = detect_scenes(scan_source)

    # Scan every frame from frame 0 to EOF
    appearances: list[SecondAppearance] = scan_video_frame_by_frame(
        video_path=scan_source,
        target_embedding=target_emb,
        embedder=active_embedder,
        scenes=scenes,
        similarity_threshold=confidence_threshold,
        frame_stride=1,
        progress_cb=progress_cb,
    )

    exported_records: list[dict[str, Any]] = []
    for app in appearances:
        ts_file = format_hms(app.second_offset, for_filename=True)
        clip_path = folders["video_clips"] / f"ep{episode_number:03d}_{ts_file}_clip.mp4"
        img_path = folders["images"] / f"ep{episode_number:03d}_{ts_file}_frame.jpg"
        meta_path = folders["metadata"] / f"ep{episode_number:03d}_{ts_file}_meta.json"

        _extract_clip_ffmpeg(scan_source, app.second_offset, clip_path, duration_sec=1)
        if not cv2.imwrite(str(img_path), app.best_frame_bgr):
            raise CharacterDetectionError("io_error", f"Failed to write image frame: {img_path}")

        record = {
            "show_name": show_name,
            "character_name": character_name,
            "episode_number": episode_number,
            "scene_id": app.scene_id,
            "second_offset": app.second_offset,
            "timestamp": app.timestamp_hms,
            "detection_confidence": round(float(app.max_confidence), 4),
            "original_source_reference": source_ref,
            "clip_path": str(clip_path.resolve()),
            "image_path": str(img_path.resolve()),
            "best_frame_index": app.best_frame_idx,
            "bbox": [round(float(v), 2) for v in app.best_bbox],
        }
        meta_path.write_text(json.dumps(record, indent=2), encoding="utf-8")
        exported_records.append(record)

    report_path = folders["reports"] / f"episode_{episode_number:03d}_report.json"
    summary_payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "show_name": show_name,
        "character_name": character_name,
        "episode_number": episode_number,
        "original_source_reference": source_ref,
        "preserved_original_path": scan_source,
        "video_duration_sec": quality.duration_sec,
        "video_resolution": quality.resolution,
        "video_fps": quality.fps,
        "confidence_threshold": confidence_threshold,
        "sections_skipped": False,
        "matched_seconds_count": len(exported_records),
        "clips_extracted": len(exported_records),
        "images_extracted": len(exported_records),
        "appearances": exported_records,
    }
    report_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")

    return EpisodeAnalysisReport(
        show_name=show_name,
        character_name=character_name,
        episode_number=episode_number,
        original_source_reference=source_ref,
        preserved_original_path=scan_source,
        video_duration_sec=quality.duration_sec,
        video_resolution=quality.resolution,
        video_fps=quality.fps,
        confidence_threshold=confidence_threshold,
        sections_skipped=False,
        matched_seconds_count=len(exported_records),
        clips_extracted=len(exported_records),
        images_extracted=len(exported_records),
        output_folders={k: str(v.resolve()) for k, v in folders.items()},
        appearances=exported_records,
        report_json_path=str(report_path.resolve()),
    )
