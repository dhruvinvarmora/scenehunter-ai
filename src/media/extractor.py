"""FFmpeg-based 1-second clip and frame screenshot extraction."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import cv2

from src.config import format_hms, settings, slugify
from src.video.metadata import VideoMetadata
from src.video.scanner import SecondAppearance


_NVENC_AVAILABLE: bool | None = None


def _has_nvenc() -> bool:
    """Detect once whether FFmpeg supports NVIDIA h264_nvenc hardware encoding."""
    global _NVENC_AVAILABLE
    if _NVENC_AVAILABLE is not None:
        return _NVENC_AVAILABLE
    try:
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-encoders"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        _NVENC_AVAILABLE = proc.returncode == 0 and "h264_nvenc" in proc.stdout
    except Exception:
        _NVENC_AVAILABLE = False
    return _NVENC_AVAILABLE


def _run_ffmpeg(cmd: list[str]) -> None:
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({proc.returncode}): {proc.stderr[-500:]}")


def extract_appearance_media(
    appearance: SecondAppearance,
    character_name: str,
    character_slug: str,
    video_meta: VideoMetadata,
    library_dir: Path | None = None,
    frame_accurate: bool | None = None,
    save_all_frames: bool | None = None,
) -> dict[str, Any]:
    """Extract 1-second video clip, screenshot(s), and meta.json into organized folders."""
    lib_root = library_dir or settings.library_dir
    accurate = (
        frame_accurate
        if frame_accurate is not None
        else settings.frame_accurate_clips
    )
    all_frames_flag = (
        save_all_frames
        if save_all_frames is not None
        else settings.save_all_frames
    )

    ts_file = format_hms(appearance.second_offset, for_filename=True)
    show_slug = slugify(video_meta.show_name)
    ep_folder = f"Episode_{video_meta.episode_number}"
    out_dir = (
        lib_root
        / show_slug
        / character_slug
        / ep_folder
        / appearance.scene_id
        / ts_file
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    clip_path = out_dir / f"clip_{ts_file}.mp4"
    best_frame_path = out_dir / f"frame_{ts_file}_best.jpg"
    meta_path = out_dir / "meta.json"

    # 1. Extract 1-second clip preserving original timestamp offset
    if accurate:
        if _has_nvenc():
            cmd = [
                "ffmpeg",
                "-y",
                "-hwaccel",
                "cuda",
                "-ss",
                str(appearance.second_offset),
                "-i",
                video_meta.source_path,
                "-t",
                "1",
                "-c:v",
                "h264_nvenc",
                "-preset",
                "p1",
                "-cq",
                "23",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(clip_path),
            ]
        else:
            cmd = [
                "ffmpeg",
                "-y",
                "-ss",
                str(appearance.second_offset),
                "-i",
                video_meta.source_path,
                "-t",
                "1",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "20",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(clip_path),
            ]
    else:
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            str(appearance.second_offset),
            "-i",
            video_meta.source_path,
            "-t",
            "1",
            "-c",
            "copy",
            str(clip_path),
        ]
    try:
        _run_ffmpeg(cmd)
    except RuntimeError:
        if accurate and "-hwaccel" in cmd:
            # Safe fallback to CPU libx264 if NVENC fails on a specific clip/driver
            fallback_cmd = [
                "ffmpeg",
                "-y",
                "-ss",
                str(appearance.second_offset),
                "-i",
                video_meta.source_path,
                "-t",
                "1",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "20",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(clip_path),
            ]
            _run_ffmpeg(fallback_cmd)
        else:
            raise

    # 2. Save best frame screenshot
    cv2.imwrite(str(best_frame_path), appearance.best_frame_bgr)
    saved_frames = [str(best_frame_path)]

    if all_frames_flag:
        for hit in appearance.hits:
            if hit.frame_idx == appearance.best_frame_idx:
                continue
            fpath = out_dir / f"frame_{ts_file}_f{hit.frame_idx:06d}.jpg"
            cv2.imwrite(str(fpath), hit.frame_bgr)
            saved_frames.append(str(fpath))

    # 3. Write sidecar metadata JSON for full traceability
    meta_payload = {
        "character_name": character_name,
        "character_slug": character_slug,
        "source_video": video_meta.source_path,
        "show_name": video_meta.show_name,
        "episode_number": video_meta.episode_number,
        "episode_title": video_meta.episode_title,
        "episode_slug": video_meta.episode_slug,
        "scene_id": appearance.scene_id,
        "second_offset": appearance.second_offset,
        "timestamp_hms": appearance.timestamp_hms,
        "end_timestamp_hms": format_hms(appearance.second_offset + 1, for_filename=False),
        "confidence": round(float(appearance.max_confidence), 4),
        "best_frame_idx": appearance.best_frame_idx,
        "bbox": [round(float(v), 2) for v in appearance.best_bbox],
        "clip_path": str(clip_path),
        "frame_path": str(best_frame_path),
        "all_frames": saved_frames,
    }
    meta_path.write_text(json.dumps(meta_payload, indent=2), encoding="utf-8")

    return {
        "clip_path": str(clip_path),
        "frame_path": str(best_frame_path),
        "all_frames": saved_frames,
        "meta_path": str(meta_path),
    }
