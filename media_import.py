"""SceneHunter AI - Video Quality Inspection & Authorized Media Import System.

Uses FFmpeg and FFprobe to inspect video resolution, frame rate, duration, and
audio streams, select the highest-quality authorized source, and preserve
original files safely. Never claims YouTube search results are downloadable.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import requests

SUPPORTED_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".ts"}
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com"}


class MediaImportError(Exception):
    """Structured error for media inspection and import failures."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class MediaQualityInfo:
    """Technical metadata extracted via FFprobe."""

    file_path: str
    file_name: str
    file_size_bytes: int
    format_name: str
    duration_sec: float
    width: int
    height: int
    resolution: str
    fps: float
    video_codec: str
    video_bitrate: int
    audio_streams: list[dict[str, Any]]
    has_audio: bool

    def quality_score(self) -> tuple[int, float, int, int]:
        """Sortable tuple preferring higher resolution, fps, bitrate, and audio."""
        return (
            self.width * self.height,
            round(self.fps, 2),
            self.video_bitrate,
            1 if self.has_audio else 0,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parse_fps(rate_str: str) -> float:
    """Parse FFprobe rational frame rate like '25/1' or '30000/1001'."""
    if not rate_str or rate_str == "0/0":
        return 0.0
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        try:
            num, den = float(num_s), float(den_s)
            return round(num / den, 3) if den > 0 else 0.0
        except ValueError:
            return 0.0
    try:
        return round(float(rate_str), 3)
    except ValueError:
        return 0.0


def check_disk_space(target_dir: Path, required_bytes: int, safety_margin_bytes: int = 50 * 1024 * 1024) -> None:
    """Verify sufficient free disk space before copying or downloading media."""
    target_dir.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(target_dir)
    if usage.free < (required_bytes + safety_margin_bytes):
        raise MediaImportError(
            "insufficient_disk_space",
            f"Insufficient disk space in {target_dir}: {usage.free} bytes free, "
            f"need {required_bytes + safety_margin_bytes} bytes.",
        )


def inspect_media(file_path: Path | str) -> MediaQualityInfo:
    """Inspect a local video file with FFprobe to extract resolution, fps, duration, and audio."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise MediaImportError("file_not_found", f"Video file not found: {path}")

    if path.suffix.lower() not in SUPPORTED_VIDEO_EXTENSIONS:
        raise MediaImportError(
            "unsupported_format",
            f"Unsupported media format '{path.suffix}'. Supported: {sorted(SUPPORTED_VIDEO_EXTENSIONS)}",
        )

    file_size = path.stat().st_size
    if file_size == 0:
        raise MediaImportError("incomplete_import", f"Video file is empty (0 bytes): {path}")

    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise MediaImportError("ffmpeg_error", "ffprobe executable not found in PATH.") from exc

    if proc.returncode != 0:
        raise MediaImportError(
            "ffmpeg_error",
            f"FFprobe failed ({proc.returncode}) on {path}: {proc.stderr.strip()[-300:]}",
        )

    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise MediaImportError("ffmpeg_error", f"Invalid FFprobe JSON output for {path}") from exc

    streams = data.get("streams") or []
    fmt = data.get("format") or {}

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video_stream:
        raise MediaImportError("unsupported_format", f"No video stream found in {path}")

    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)
    fps = _parse_fps(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate") or "0/1")
    duration_sec = float(fmt.get("duration") or video_stream.get("duration") or 0.0)
    video_bitrate = int(video_stream.get("bit_rate") or fmt.get("bit_rate") or 0)

    audio_streams: list[dict[str, Any]] = []
    for idx, s in enumerate(streams):
        if s.get("codec_type") == "audio":
            audio_streams.append(
                {
                    "index": s.get("index", idx),
                    "codec": s.get("codec_name", "unknown"),
                    "channels": int(s.get("channels") or 0),
                    "sample_rate": int(s.get("sample_rate") or 0),
                    "language": (s.get("tags") or {}).get("language", "und"),
                }
            )

    return MediaQualityInfo(
        file_path=str(path.resolve()),
        file_name=path.name,
        file_size_bytes=file_size,
        format_name=str(fmt.get("format_name", path.suffix.lstrip("."))),
        duration_sec=round(duration_sec, 3),
        width=width,
        height=height,
        resolution=f"{width}x{height}" if width and height else "unknown",
        fps=fps,
        video_codec=str(video_stream.get("codec_name", "unknown")),
        video_bitrate=video_bitrate,
        audio_streams=audio_streams,
        has_audio=len(audio_streams) > 0,
    )


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def preserve_original_file(source_path: Path | str, original_dir: Path | str) -> dict[str, Any]:
    """Copy an authorized source file into Original/ and verify integrity."""
    src = Path(source_path)
    info = inspect_media(src)
    dest_dir = Path(original_dir)
    check_disk_space(dest_dir, info.file_size_bytes)
    dest_path = dest_dir / src.name

    if src.resolve() != dest_path.resolve():
        shutil.copy2(src, dest_path)

    if not dest_path.exists() or dest_path.stat().st_size != info.file_size_bytes:
        raise MediaImportError(
            "incomplete_import",
            f"Copied file size mismatch for {dest_path}",
        )

    src_hash = _sha256_file(src)
    dst_hash = _sha256_file(dest_path)
    if src_hash != dst_hash:
        raise MediaImportError(
            "incomplete_import",
            f"Checksum mismatch after preserving original file {dest_path}",
        )

    return {
        "preserved_path": str(dest_path.resolve()),
        "original_source_reference": str(src.resolve()),
        "sha256": dst_hash,
        "quality": info.to_dict(),
    }


def select_highest_quality_source(
    candidate_paths: list[Path | str],
) -> dict[str, Any]:
    """Inspect multiple authorized candidate files and select the highest-quality one."""
    if not candidate_paths:
        raise MediaImportError("file_not_found", "No candidate media sources provided.")

    inspected: list[MediaQualityInfo] = []
    errors: list[dict[str, str]] = []
    for cand in candidate_paths:
        try:
            inspected.append(inspect_media(cand))
        except MediaImportError as exc:
            errors.append({"path": str(cand), "code": exc.code, "error": exc.message})

    if not inspected:
        raise MediaImportError(
            "file_not_found",
            f"All candidate sources failed inspection: {errors}",
        )

    inspected.sort(key=lambda m: m.quality_score(), reverse=True)
    best = inspected[0]
    return {
        "selected": best.to_dict(),
        "all_inspected": [m.to_dict() for m in inspected],
        "rejected": errors,
    }


def import_local_file(
    source_path: Path | str,
    original_dir: Path | str,
) -> dict[str, Any]:
    """Import a user-owned local video file, inspect quality, and preserve original."""
    result = preserve_original_file(source_path, original_dir)
    result["import_mode"] = "user_owned_local_file"
    return result


def import_authorized_url(
    url: str,
    original_dir: Path | str,
    filename: Optional[str] = None,
    timeout_sec: int = 60,
) -> dict[str, Any]:
    """Import a video from a direct authorized/licensed HTTP(S) media URL.

    Explicitly blocks YouTube watch URLs to avoid bypassing YouTube download
    restrictions or claiming a YouTube search result is downloadable.
    """
    raw = (url or "").strip()
    parsed = urlparse(raw)
    host = (parsed.netloc or "").lower()
    if not parsed.scheme.startswith("http") or not host:
        raise MediaImportError("invalid_url", f"Invalid authorized media URL: {raw}")

    if any(yt == host or host.endswith(f".{yt}") for yt in YOUTUBE_HOSTS):
        raise MediaImportError(
            "unauthorized_source",
            "YouTube search results are discovery-only and are NOT directly downloadable. "
            "Supply a user-owned local file or a licensed/official direct media URL.",
        )

    dest_dir = Path(original_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = filename or Path(parsed.path).name or "authorized_media.mp4"
    if Path(name).suffix.lower() not in SUPPORTED_VIDEO_EXTENSIONS:
        name = f"{Path(name).stem}.mp4"
    temp_path = dest_dir / f".partial_{name}"
    final_path = dest_dir / name

    try:
        with requests.get(raw, stream=True, timeout=timeout_sec) as resp:
            resp.raise_for_status()
            content_len = int(resp.headers.get("Content-Length") or 0)
            if content_len > 0:
                check_disk_space(dest_dir, content_len)
            downloaded = 0
            with open(temp_path, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=1024 * 256):
                    if chunk:
                        fh.write(chunk)
                        downloaded += len(chunk)
            if content_len > 0 and downloaded != content_len:
                raise MediaImportError(
                    "incomplete_import",
                    f"Incomplete download: got {downloaded} of {content_len} bytes.",
                )
    except requests.RequestException as exc:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
        raise MediaImportError("network_error", f"Authorized download failed: {exc}") from exc

    temp_path.replace(final_path)
    info = inspect_media(final_path)
    return {
        "import_mode": "authorized_url",
        "preserved_path": str(final_path.resolve()),
        "original_source_reference": raw,
        "sha256": _sha256_file(final_path),
        "quality": info.to_dict(),
    }
