"""YouTube search and temporary video downloader using yt-dlp (for legally accessible videos)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import requests
import yt_dlp

from src.config import settings


def _detect_js_runtimes() -> dict[str, dict[str, str]]:
    """Return yt-dlp js_runtimes dict for any installed JS runtime (deno, node, bun)."""
    runtimes: dict[str, dict[str, str]] = {}
    for name in ("deno", "node", "bun"):
        path = shutil.which(name)
        if path:
            runtimes[name] = {"path": path}
    return runtimes


def _detect_ffmpeg_dir() -> Optional[str]:
    """Return directory containing ffmpeg binary, falling back to imageio_ffmpeg."""
    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path:
        return str(Path(ffmpeg_path).parent)
    try:
        from imageio_ffmpeg import get_ffmpeg_exe  # type: ignore

        exe = get_ffmpeg_exe()
        if exe:
            return str(Path(exe).parent)
    except Exception:
        pass
    return None


def search_youtube(query: str, max_results: int = 5) -> list[dict[str, Any]]:
    """Search YouTube and return metadata for matching videos without downloading."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"ytsearch{max_results}:{query}", download=False)

    entries = info.get("entries") or []
    results: list[dict[str, Any]] = []
    for entry in entries:
        vid_id = entry.get("id", "")
        url = entry.get("url") or (
            f"https://www.youtube.com/watch?v={vid_id}" if vid_id else ""
        )
        if url and not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={vid_id}"
        results.append(
            {
                "id": vid_id,
                "title": entry.get("title") or "Untitled",
                "channel": entry.get("channel") or entry.get("uploader") or "YouTube",
                "duration": entry.get("duration"),
                "url": url,
            }
        )
    return results


def download_direct_url(
    url: str,
    dest_dir: Optional[Path] = None,
) -> tuple[Path, dict[str, Any]]:
    """Download a direct licensed video URL (.mp4/.mkv/.mov) via streaming HTTP."""
    out_dir = dest_dir or (settings.data_dir / "downloads")
    out_dir.mkdir(parents=True, exist_ok=True)
    parsed = urlparse(url)
    filename = Path(parsed.path).name or "licensed_episode.mp4"
    dest_path = (out_dir / filename).resolve()

    with requests.get(url, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        with open(dest_path, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    fh.write(chunk)

    return dest_path, {
        "id": dest_path.stem,
        "title": dest_path.stem,
        "channel": "Licensed Library",
        "webpage_url": url,
    }


def download_video_url(
    url: str,
    dest_dir: Optional[Path] = None,
) -> tuple[Path, dict[str, Any]]:
    """Download an authorized video URL (direct licensed file or YouTube) for scanning."""
    parsed_path = urlparse(url).path.lower()
    if any(parsed_path.endswith(ext) for ext in (".mp4", ".mkv", ".mov", ".avi")):
        return download_direct_url(url=url, dest_dir=dest_dir)
    out_dir = dest_dir or (settings.data_dir / "downloads")
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_dir = _detect_ffmpeg_dir()

    js_runtimes = _detect_js_runtimes()

    probe_opts: dict[str, Any] = {"quiet": True, "no_warnings": True, "noplaylist": True}
    if ffmpeg_dir:
        probe_opts["ffmpeg_location"] = ffmpeg_dir
    if js_runtimes:
        probe_opts["js_runtimes"] = js_runtimes

    with yt_dlp.YoutubeDL(probe_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    vid_id = info.get("id") or "video"
    existing_mp4 = out_dir / f"{vid_id}.mp4"
    if existing_mp4.exists() and existing_mp4.stat().st_size > 1_000_000:
        final_path = existing_mp4
    else:
        ydl_opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "format": (
                "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[ext=m4a]/"
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                "bestvideo+bestaudio/best"
            ),
            "merge_output_format": "mp4",
            "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
            "writesubtitles": False,
            "writeautomaticsub": False,
        }
        if ffmpeg_dir:
            ydl_opts["ffmpeg_location"] = ffmpeg_dir
        if js_runtimes:
            ydl_opts["js_runtimes"] = js_runtimes

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = Path(ydl.prepare_filename(info))
            mp4_candidate = filename.with_suffix(".mp4")
            final_path = mp4_candidate if mp4_candidate.exists() else filename

    meta = {
        "id": vid_id,
        "title": info.get("title") or final_path.stem,
        "channel": info.get("channel") or info.get("uploader") or "YouTube",
        "webpage_url": info.get("webpage_url") or url,
    }
    return final_path.resolve(), meta


def search_and_download_text(
    query: str,
    dest_dir: Optional[Path] = None,
) -> tuple[Path, dict[str, Any]]:
    """Search YouTube by text query and download the top matching video as MP4."""
    cleaned = (query or "").strip()
    if not cleaned:
        raise ValueError("Search query cannot be empty.")

    results = search_youtube(cleaned, max_results=1)
    if not results:
        raise ValueError(f"No YouTube video found for: {cleaned}")

    top = results[0]
    url = top.get("url")
    if not url:
        raise ValueError(f"Top search result is missing a video URL for: {cleaned}")

    file_path, meta = download_video_url(url=url, dest_dir=dest_dir)
    if not meta.get("title") and top.get("title"):
        meta["title"] = top["title"]
    return file_path, meta
