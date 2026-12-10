"""YouTube Data API v3 live discovery search with yt-dlp metadata fallback."""

from __future__ import annotations

import re
from typing import Any, Optional

import requests
import yt_dlp

from src.config import settings

YT_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
YT_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"


def parse_iso8601_duration(duration: str) -> int:
    """Parse ISO-8601 duration like PT1H2M10S into total seconds."""
    match = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", duration or "")
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def format_duration(seconds: int | float | None) -> str:
    """Format duration seconds as HH:MM:SS or MM:SS."""
    if not seconds:
        return "0:00"
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h > 0 else f"{m}:{s:02d}"


def extract_episode_number(title: str) -> Optional[int]:
    """Extract episode number from a video title when identifiable."""
    match = re.search(r"(?:ep|episode|e)\s*[#\-\._:]?\s*(\d{1,5})", title, re.IGNORECASE)
    return int(match.group(1)) if match else None


def search_youtube_live(
    query: str,
    max_results: int = 12,
    duration_filter: str = "any",
    definition: str = "any",
    order: str = "relevance",
    published_after: Optional[str] = None,
    api_key: Optional[str] = None,
) -> dict[str, Any]:
    """Search YouTube via official Data API v3 (or yt-dlp metadata discovery fallback)."""
    key = (api_key or settings.youtube_api_key or "").strip()
    if key:
        return _search_via_data_api(
            query=query,
            max_results=max_results,
            duration_filter=duration_filter,
            definition=definition,
            order=order,
            published_after=published_after,
            api_key=key,
        )
    return _search_via_ytdlp(query=query, max_results=max_results)


def _search_via_data_api(
    query: str,
    max_results: int,
    duration_filter: str,
    definition: str,
    order: str,
    published_after: Optional[str],
    api_key: str,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "maxResults": min(max(1, max_results), 25),
        "order": order,
        "key": api_key,
    }
    if duration_filter in ("short", "medium", "long"):
        params["videoDuration"] = duration_filter
    if definition in ("high", "standard"):
        params["videoDefinition"] = definition
    if published_after:
        params["publishedAfter"] = published_after

    resp = requests.get(YT_SEARCH_URL, params=params, timeout=20)
    resp.raise_for_status()
    items = resp.json().get("items") or []
    video_ids = [it["id"]["videoId"] for it in items if it.get("id", {}).get("videoId")]
    if not video_ids:
        return {"source": "youtube_data_api_v3", "results": []}

    v_resp = requests.get(
        YT_VIDEOS_URL,
        params={
            "part": "snippet,contentDetails",
            "id": ",".join(video_ids),
            "key": api_key,
        },
        timeout=20,
    )
    v_resp.raise_for_status()
    details_by_id = {v["id"]: v for v in (v_resp.json().get("items") or [])}

    results: list[dict[str, Any]] = []
    for vid_id in video_ids:
        v = details_by_id.get(vid_id)
        if not v:
            continue
        snip = v.get("snippet", {})
        content_details = v.get("contentDetails", {})
        dur_sec = parse_iso8601_duration(content_details.get("duration", ""))
        definition_val = str(content_details.get("definition", "hd")).upper()
        title = snip.get("title", "Untitled")
        thumbs = snip.get("thumbnails", {})
        thumb_url = (
            thumbs.get("high", {}).get("url")
            or thumbs.get("medium", {}).get("url")
            or thumbs.get("default", {}).get("url")
            or f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg"
        )
        results.append(
            {
                "id": vid_id,
                "title": title,
                "channel": snip.get("channelTitle", "YouTube"),
                "thumbnail": thumb_url,
                "duration_sec": dur_sec,
                "duration_text": format_duration(dur_sec),
                "definition": definition_val,
                "published_at": snip.get("publishedAt", "")[:10],
                "episode_number": extract_episode_number(title),
                "url": f"https://www.youtube.com/watch?v={vid_id}",
            }
        )
    return {"source": "youtube_data_api_v3", "results": results}


def _search_via_ytdlp(query: str, max_results: int) -> dict[str, Any]:
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"ytsearch{max_results}:{query}", download=False)

    results: list[dict[str, Any]] = []
    for entry in info.get("entries") or []:
        vid_id = entry.get("id", "")
        title = entry.get("title") or "Untitled"
        dur_sec = int(entry.get("duration") or 0)
        thumbs = entry.get("thumbnails") or []
        thumb_url = (
            thumbs[-1].get("url")
            if thumbs
            else (f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg" if vid_id else "")
        )
        url = entry.get("url") or (f"https://www.youtube.com/watch?v={vid_id}" if vid_id else "")
        if url and not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={vid_id}"
        results.append(
            {
                "id": vid_id,
                "title": title,
                "channel": entry.get("channel") or entry.get("uploader") or "YouTube",
                "thumbnail": thumb_url,
                "duration_sec": dur_sec,
                "duration_text": format_duration(dur_sec),
                "published_at": entry.get("upload_date") or "",
                "episode_number": extract_episode_number(title),
                "url": url,
            }
        )
    return {"source": "ytdlp_discovery", "results": results}
