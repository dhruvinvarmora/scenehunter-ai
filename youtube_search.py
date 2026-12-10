"""SceneHunter AI - YouTube Search Engine (Data API v3 + 5 Search Methods + Ranking).

Supports:
- Method A: Exact episode title search
- Method B: Show name + episode number
- Method C: Alternative keyword search
- Method D: Official channels and authorized sources
- Method E: Manual video URL input
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

import requests
import yt_dlp

from src.config import settings

YT_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
YT_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"

OFFICIAL_CHANNEL_HINTS = (
    "sony sab",
    "sab tv",
    "sonyliv",
    "sony liv",
    "set india",
    "official",
)


class YouTubeSearchError(Exception):
    """Structured error for YouTube search and metadata failures."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "status_code": self.status_code,
        }


@dataclass
class SearchMethodResult:
    """Result bundle for a single search method."""

    method: str
    label: str
    queries: list[str]
    source: str
    status: str
    total_results: int
    relevant_results: int
    duplicate_results: int
    results: list[dict[str, Any]]
    error: Optional[str] = None
    error_code: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "label": self.label,
            "queries": self.queries,
            "source": self.source,
            "status": self.status,
            "total_results": self.total_results,
            "relevant_results": self.relevant_results,
            "duplicate_results": self.duplicate_results,
            "results": self.results,
            "error": self.error,
            "error_code": self.error_code,
        }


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
    if match:
        return int(match.group(1))
    if re.search(r"\bfirst\s+episode\b", title, re.IGNORECASE):
        return 1
    return None


def parse_youtube_url(url: str) -> str:
    """Validate and extract the 11-character YouTube video ID from a URL."""
    raw = (url or "").strip()
    if not raw:
        raise YouTubeSearchError("invalid_url", "Video URL cannot be empty.", 400)

    # Allow bare 11-char ID if explicitly passed, otherwise validate URL
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", raw):
        return raw

    parsed = urlparse(raw)
    host = (parsed.netloc or "").lower()
    if not parsed.scheme or not host:
        raise YouTubeSearchError("invalid_url", f"Invalid video URL: {raw}", 400)

    if "youtu.be" in host:
        vid = parsed.path.strip("/").split("/")[0]
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
            return vid
    elif "youtube.com" in host or "youtube-nocookie.com" in host:
        qs = parse_qs(parsed.query)
        if "v" in qs and qs["v"]:
            vid = qs["v"][0]
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
                return vid
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v"):
            vid = parts[1]
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
                return vid

    raise YouTubeSearchError(
        "invalid_url",
        f"Could not extract a valid YouTube video ID from URL: {raw}",
        400,
    )


def _show_aliases(show_name: str) -> list[str]:
    """Generate lowercase aliases/acronyms for a show name."""
    clean = show_name.strip().lower()
    aliases = [clean]
    words = [w for w in re.split(r"\s+", clean) if w]
    if len(words) >= 2:
        acronym = "".join(w[0] for w in words)
        if len(acronym) >= 3:
            aliases.append(acronym)
        aliases.append(" ".join(words[:2]))
    return list(dict.fromkeys(aliases))


def score_relevance(
    title: str,
    show_name: str,
    episode_number: Optional[int] = None,
    channel: str = "",
    description: str = "",
    duration_sec: int = 0,
) -> float:
    """Score a video result from 0 to 100 based on title, channel, and episode match."""
    t_low = (title or "").lower()
    c_low = (channel or "").lower()
    d_low = (description or "").lower()

    score = 0.0
    aliases = _show_aliases(show_name) if show_name.strip() else []
    if aliases:
        if aliases[0] in t_low:
            score += 35.0
        elif any(a in t_low for a in aliases[1:]):
            score += 25.0
        elif any(a in d_low for a in aliases):
            score += 10.0

    if episode_number is not None:
        ep_patterns = [
            rf"\bepisode\s*[#:\-\.]?\s*0*{episode_number}\b",
            rf"\bep\s*[#:\-\.]?\s*0*{episode_number}\b",
            rf"#\s*0*{episode_number}\b",
        ]
        if episode_number == 1:
            ep_patterns.append(r"\bfirst\s+episode\b")
        if any(re.search(p, t_low) for p in ep_patterns):
            score += 35.0
        else:
            extracted = extract_episode_number(title)
            if extracted is not None and extracted != episode_number:
                score -= 20.0

    if "full episode" in t_low or "full ep" in t_low:
        score += 12.0
    if any(hint in c_low for hint in OFFICIAL_CHANNEL_HINTS):
        score += 12.0
    if duration_sec >= 600:
        score += 6.0

    for penalty_word in ("#shorts", "shorts", "teaser", "promo", "parody", "reaction"):
        if penalty_word in t_low:
            score -= 18.0

    return round(max(0.0, min(100.0, score)), 2)


def deduplicate_results(
    results: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Remove duplicate videos by ID, keeping the highest-scored entry."""
    by_id: dict[str, dict[str, Any]] = {}
    duplicates = 0
    for item in results:
        vid = item.get("id") or item.get("video_id")
        if not vid:
            continue
        if vid in by_id:
            duplicates += 1
            if float(item.get("relevance_score", 0.0)) > float(
                by_id[vid].get("relevance_score", 0.0)
            ):
                by_id[vid] = item
        else:
            by_id[vid] = item
    ranked = sorted(
        by_id.values(),
        key=lambda x: float(x.get("relevance_score", 0.0)),
        reverse=True,
    )
    return ranked, duplicates


def _handle_youtube_http_error(resp: requests.Response) -> None:
    """Translate YouTube Data API v3 HTTP errors into clear YouTubeSearchError."""
    if resp.ok:
        return
    reason = ""
    message = f"YouTube API error ({resp.status_code})"
    try:
        err_json = resp.json().get("error", {})
        message = err_json.get("message") or message
        errors = err_json.get("errors") or []
        if errors:
            reason = str(errors[0].get("reason", ""))
    except Exception:
        pass

    low_msg = message.lower()
    if reason in ("quotaExceeded", "dailyLimitExceeded") or "quota" in low_msg:
        raise YouTubeSearchError(
            "quota_exceeded",
            f"YouTube Data API quota exceeded: {message}",
            429,
        )
    if reason in ("keyInvalid", "forbidden") or "api key not valid" in low_msg:
        raise YouTubeSearchError(
            "invalid_api_key",
            f"Invalid YouTube Data API key: {message}",
            401,
        )
    raise YouTubeSearchError("api_error", message, resp.status_code)


def _fetch_videos_details_api(video_ids: list[str], api_key: str) -> dict[str, dict[str, Any]]:
    """Fetch snippet, contentDetails, and statistics from YouTube videos.list."""
    if not video_ids:
        return {}
    try:
        resp = requests.get(
            YT_VIDEOS_URL,
            params={
                "part": "snippet,contentDetails,statistics",
                "id": ",".join(video_ids[:50]),
                "key": api_key,
            },
            timeout=20,
        )
    except requests.RequestException as exc:
        raise YouTubeSearchError("network_error", f"Network error calling videos.list: {exc}", 503) from exc

    _handle_youtube_http_error(resp)
    return {v["id"]: v for v in (resp.json().get("items") or []) if v.get("id")}


def _normalize_api_video(
    v: dict[str, Any],
    show_name: str = "",
    episode_number: Optional[int] = None,
    query_used: str = "",
) -> dict[str, Any]:
    """Normalize a YouTube Data API v3 video resource."""
    vid_id = v["id"]
    snip = v.get("snippet", {})
    content_details = v.get("contentDetails", {})
    stats = v.get("statistics", {})

    dur_sec = parse_iso8601_duration(content_details.get("duration", ""))
    definition_val = str(content_details.get("definition", "unknown")).upper()
    dimension_val = str(content_details.get("dimension", "2d"))
    projection_val = str(content_details.get("projection", "rectangular"))
    title = snip.get("title", "Untitled")
    channel = snip.get("channelTitle", "YouTube")
    description = snip.get("description", "")
    thumbs = snip.get("thumbnails", {})
    thumb_url = (
        thumbs.get("high", {}).get("url")
        or thumbs.get("medium", {}).get("url")
        or thumbs.get("default", {}).get("url")
        or ""
    )
    thumbnail_missing = not bool(thumb_url)
    if thumbnail_missing:
        thumb_url = f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg"

    rel_score = score_relevance(
        title=title,
        show_name=show_name,
        episode_number=episode_number,
        channel=channel,
        description=description,
        duration_sec=dur_sec,
    )

    return {
        "id": vid_id,
        "video_id": vid_id,
        "title": title,
        "channel": channel,
        "channel_id": snip.get("channelId", ""),
        "description": description,
        "thumbnail": thumb_url,
        "thumbnails": thumbs,
        "thumbnail_missing": thumbnail_missing,
        "duration_sec": dur_sec,
        "duration_text": format_duration(dur_sec),
        "definition": definition_val,
        "quality_metadata": {
            "definition": definition_val,
            "dimension": dimension_val,
            "projection": projection_val,
            "caption": content_details.get("caption", "false"),
            "licensed_content": content_details.get("licensedContent"),
            "view_count": int(stats["viewCount"]) if "viewCount" in stats else None,
        },
        "published_at": snip.get("publishedAt", "")[:10],
        "episode_number": extract_episode_number(title),
        "relevance_score": rel_score,
        "query_used": query_used,
        "url": f"https://www.youtube.com/watch?v={vid_id}",
        "downloadable": False,
        "authorization_note": "Discovery result only. Use an authorized local file or licensed media source.",
    }


def _search_via_data_api(
    query: str,
    max_results: int = 12,
    duration_filter: str = "any",
    definition: str = "any",
    order: str = "relevance",
    published_after: Optional[str] = None,
    api_key: str = "",
    show_name: str = "",
    episode_number: Optional[int] = None,
) -> dict[str, Any]:
    """Execute search.list + videos.list against YouTube Data API v3."""
    if not api_key.strip():
        raise YouTubeSearchError(
            "missing_api_key",
            "YOUTUBE_API_KEY is not configured.",
            400,
        )

    params: dict[str, Any] = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "maxResults": min(max(1, max_results), 25),
        "order": order,
        "key": api_key.strip(),
    }
    if duration_filter in ("short", "medium", "long"):
        params["videoDuration"] = duration_filter
    if definition in ("high", "standard"):
        params["videoDefinition"] = definition
    if published_after:
        params["publishedAfter"] = published_after

    try:
        resp = requests.get(YT_SEARCH_URL, params=params, timeout=20)
    except requests.RequestException as exc:
        raise YouTubeSearchError("network_error", f"Network failure contacting YouTube API: {exc}", 503) from exc

    _handle_youtube_http_error(resp)
    items = resp.json().get("items") or []
    video_ids = [it["id"]["videoId"] for it in items if it.get("id", {}).get("videoId")]
    if not video_ids:
        return {"source": "youtube_data_api_v3", "results": []}

    details_by_id = _fetch_videos_details_api(video_ids, api_key.strip())
    results: list[dict[str, Any]] = []
    for vid_id in video_ids:
        v = details_by_id.get(vid_id)
        if not v:
            continue
        results.append(
            _normalize_api_video(
                v,
                show_name=show_name,
                episode_number=episode_number,
                query_used=query,
            )
        )
    return {"source": "youtube_data_api_v3", "results": results}


def _search_via_ytdlp(
    query: str,
    max_results: int = 12,
    show_name: str = "",
    episode_number: Optional[int] = None,
) -> dict[str, Any]:
    """Metadata-only discovery fallback via yt-dlp when Data API key is absent."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(f"ytsearch{max_results}:{query}", download=False)
    except Exception as exc:
        raise YouTubeSearchError(
            "network_error",
            f"YouTube discovery fallback failed: {exc}",
            503,
        ) from exc

    results: list[dict[str, Any]] = []
    for e in (info or {}).get("entries") or []:
        vid_id = e.get("id")
        if not vid_id:
            continue
        dur_sec = int(e.get("duration") or 0)
        title = e.get("title") or "Untitled"
        channel = e.get("channel") or e.get("uploader") or "YouTube"
        thumbs = e.get("thumbnails") or []
        thumb_url = e.get("thumbnail") or (thumbs[-1].get("url") if thumbs else "")
        thumbnail_missing = not bool(thumb_url)
        if thumbnail_missing:
            thumb_url = f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg"

        rel_score = score_relevance(
            title=title,
            show_name=show_name,
            episode_number=episode_number,
            channel=channel,
            description=e.get("description") or "",
            duration_sec=dur_sec,
        )
        results.append(
            {
                "id": vid_id,
                "video_id": vid_id,
                "title": title,
                "channel": channel,
                "channel_id": e.get("channel_id") or "",
                "description": e.get("description") or "",
                "thumbnail": thumb_url,
                "thumbnails": thumbs,
                "thumbnail_missing": thumbnail_missing,
                "duration_sec": dur_sec,
                "duration_text": format_duration(dur_sec),
                "definition": "UNKNOWN",
                "quality_metadata": {
                    "definition": "UNKNOWN",
                    "note": "Exposed via yt-dlp flat metadata; full quality requires Data API v3 or authorized import.",
                },
                "published_at": str(e.get("upload_date") or ""),
                "episode_number": extract_episode_number(title),
                "relevance_score": rel_score,
                "query_used": query,
                "url": e.get("url") or f"https://www.youtube.com/watch?v={vid_id}",
                "downloadable": False,
                "authorization_note": "Discovery result only. Use an authorized local file or licensed media source.",
            }
        )
    return {"source": "yt_dlp_discovery_fallback", "results": results}


def _fetch_single_video_ytdlp(
    video_id: str,
    show_name: str = "",
    episode_number: Optional[int] = None,
) -> dict[str, Any]:
    """Fetch single video metadata via yt-dlp without downloading media."""
    url = f"https://www.youtube.com/watch?v={video_id}"
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        raise YouTubeSearchError(
            "video_not_found",
            f"Unable to retrieve metadata for video '{video_id}': {exc}",
            404,
        ) from exc

    if not info:
        raise YouTubeSearchError("video_not_found", f"Video '{video_id}' not found.", 404)

    dur_sec = int(info.get("duration") or 0)
    title = info.get("title") or "Untitled"
    channel = info.get("channel") or info.get("uploader") or "YouTube"
    thumb = info.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    height = info.get("height") or 0
    definition = "HD" if height >= 720 else ("SD" if height > 0 else "UNKNOWN")

    return {
        "id": video_id,
        "video_id": video_id,
        "title": title,
        "channel": channel,
        "channel_id": info.get("channel_id") or "",
        "description": info.get("description") or "",
        "thumbnail": thumb,
        "thumbnails": info.get("thumbnails") or [],
        "thumbnail_missing": not bool(info.get("thumbnail")),
        "duration_sec": dur_sec,
        "duration_text": format_duration(dur_sec),
        "definition": definition,
        "quality_metadata": {
            "definition": definition,
            "max_height_listed": height or None,
            "fps": info.get("fps"),
            "view_count": info.get("view_count"),
        },
        "published_at": str(info.get("upload_date") or ""),
        "episode_number": extract_episode_number(title),
        "relevance_score": score_relevance(
            title=title,
            show_name=show_name,
            episode_number=episode_number,
            channel=channel,
            description=info.get("description") or "",
            duration_sec=dur_sec,
        ),
        "query_used": url,
        "url": url,
        "downloadable": False,
        "authorization_note": "Discovery result only. Use an authorized local file or licensed media source.",
    }


def search_youtube_live(
    query: str,
    max_results: int = 12,
    duration_filter: str = "any",
    definition: str = "any",
    order: str = "relevance",
    published_after: Optional[str] = None,
    api_key: Optional[str] = None,
    show_name: str = "",
    episode_number: Optional[int] = None,
    allow_ytdlp_fallback: bool = True,
) -> dict[str, Any]:
    """Search YouTube via Data API v3 (with optional yt-dlp discovery fallback)."""
    key = (api_key if api_key is not None else settings.youtube_api_key or "").strip()
    if key:
        return _search_via_data_api(
            query=query,
            max_results=max_results,
            duration_filter=duration_filter,
            definition=definition,
            order=order,
            published_after=published_after,
            api_key=key,
            show_name=show_name,
            episode_number=episode_number,
        )
    if not allow_ytdlp_fallback:
        raise YouTubeSearchError(
            "missing_api_key",
            "YOUTUBE_API_KEY is missing and fallback is disabled.",
            400,
        )
    return _search_via_ytdlp(
        query=query,
        max_results=max_results,
        show_name=show_name,
        episode_number=episode_number,
    )


def _run_queries_for_method(
    method: str,
    label: str,
    queries: list[str],
    show_name: str,
    episode_number: Optional[int],
    max_results_per_query: int = 8,
    api_key: Optional[str] = None,
    allow_ytdlp_fallback: bool = True,
) -> SearchMethodResult:
    """Execute one or more queries for a search method, deduplicate, and score."""
    raw_results: list[dict[str, Any]] = []
    source_used = "none"
    try:
        for q in queries:
            res = search_youtube_live(
                query=q,
                max_results=max_results_per_query,
                api_key=api_key,
                show_name=show_name,
                episode_number=episode_number,
                allow_ytdlp_fallback=allow_ytdlp_fallback,
            )
            source_used = res.get("source", source_used)
            raw_results.extend(res.get("results") or [])

        unique, dups = deduplicate_results(raw_results)
        relevant = [r for r in unique if float(r.get("relevance_score", 0.0)) >= 45.0]
        return SearchMethodResult(
            method=method,
            label=label,
            queries=queries,
            source=source_used,
            status="pass" if unique else "fail",
            total_results=len(unique),
            relevant_results=len(relevant),
            duplicate_results=dups,
            results=unique,
        )
    except YouTubeSearchError as exc:
        return SearchMethodResult(
            method=method,
            label=label,
            queries=queries,
            source=source_used,
            status="fail",
            total_results=0,
            relevant_results=0,
            duplicate_results=0,
            results=[],
            error=exc.message,
            error_code=exc.code,
        )
    except Exception as exc:
        return SearchMethodResult(
            method=method,
            label=label,
            queries=queries,
            source=source_used,
            status="fail",
            total_results=0,
            relevant_results=0,
            duplicate_results=0,
            results=[],
            error=str(exc),
            error_code="unexpected_error",
        )


def search_method_exact_title(
    show_name: str,
    episode_number: int,
    max_results: int = 8,
    api_key: Optional[str] = None,
    allow_ytdlp_fallback: bool = True,
) -> SearchMethodResult:
    """Method A: Exact episode title search."""
    queries = [f"{show_name} Episode {episode_number}"]
    return _run_queries_for_method(
        method="exact_title",
        label="Method A: Exact title",
        queries=queries,
        show_name=show_name,
        episode_number=episode_number,
        max_results_per_query=max_results,
        api_key=api_key,
        allow_ytdlp_fallback=allow_ytdlp_fallback,
    )


def search_method_episode_keywords(
    show_name: str,
    episode_number: int,
    max_results: int = 8,
    api_key: Optional[str] = None,
    allow_ytdlp_fallback: bool = True,
) -> SearchMethodResult:
    """Method B: Show name + episode number + full episode keywords."""
    aliases = _show_aliases(show_name)
    short_alias = aliases[1].upper() if len(aliases) > 1 and len(aliases[1]) <= 8 else show_name
    queries = [
        f"{show_name} Episode {episode_number}",
        f"{short_alias} Episode {episode_number} Full Episode",
    ]
    return _run_queries_for_method(
        method="episode_keywords",
        label="Method B: Episode keywords",
        queries=queries,
        show_name=show_name,
        episode_number=episode_number,
        max_results_per_query=max_results,
        api_key=api_key,
        allow_ytdlp_fallback=allow_ytdlp_fallback,
    )


def search_method_alternative_keywords(
    show_name: str,
    episode_number: int,
    custom_queries: Optional[list[str]] = None,
    max_results: int = 8,
    api_key: Optional[str] = None,
    allow_ytdlp_fallback: bool = True,
) -> SearchMethodResult:
    """Method C: Alternative keyword variations."""
    if custom_queries:
        queries = custom_queries
    else:
        aliases = _show_aliases(show_name)
        short_alias = aliases[1].upper() if len(aliases) > 1 and len(aliases[1]) <= 8 else show_name
        two_words = " ".join(show_name.split()[:2])
        queries = [
            f"{two_words} Episode {episode_number}",
            f"{show_name} Old Episode {episode_number}",
        ]
        if episode_number == 1:
            queries.append(f"{short_alias} First Episode")
    return _run_queries_for_method(
        method="alternative_keywords",
        label="Method C: Alternative keywords",
        queries=queries,
        show_name=show_name,
        episode_number=episode_number,
        max_results_per_query=max_results,
        api_key=api_key,
        allow_ytdlp_fallback=allow_ytdlp_fallback,
    )


def search_method_official_channels(
    show_name: str,
    episode_number: int,
    official_channel_hint: str = "Sony SAB",
    max_results: int = 8,
    api_key: Optional[str] = None,
    allow_ytdlp_fallback: bool = True,
) -> SearchMethodResult:
    """Method D: Search official channels and authorized sources."""
    queries = [f"{show_name} Episode {episode_number} {official_channel_hint}"]
    return _run_queries_for_method(
        method="official_channels",
        label="Method D: Official channels",
        queries=queries,
        show_name=show_name,
        episode_number=episode_number,
        max_results_per_query=max_results,
        api_key=api_key,
        allow_ytdlp_fallback=allow_ytdlp_fallback,
    )


def search_method_manual_url(
    manual_url: Optional[str],
    show_name: str = "",
    episode_number: Optional[int] = None,
    api_key: Optional[str] = None,
    allow_ytdlp_fallback: bool = True,
) -> SearchMethodResult:
    """Method E: Manual video URL input and metadata inspection."""
    if not manual_url or not manual_url.strip():
        return SearchMethodResult(
            method="manual_url",
            label="Method E: Manual URL",
            queries=[],
            source="none",
            status="fail",
            total_results=0,
            relevant_results=0,
            duplicate_results=0,
            results=[],
            error="No manual video URL provided.",
            error_code="missing_url",
        )
    try:
        vid_id = parse_youtube_url(manual_url)
        key = (api_key if api_key is not None else settings.youtube_api_key or "").strip()
        if key:
            details = _fetch_videos_details_api([vid_id], key)
            if vid_id not in details:
                raise YouTubeSearchError("video_not_found", f"Video '{vid_id}' not found via Data API.", 404)
            item = _normalize_api_video(
                details[vid_id],
                show_name=show_name,
                episode_number=episode_number,
                query_used=manual_url,
            )
            source = "youtube_data_api_v3"
        elif allow_ytdlp_fallback:
            item = _fetch_single_video_ytdlp(vid_id, show_name=show_name, episode_number=episode_number)
            source = "yt_dlp_discovery_fallback"
        else:
            raise YouTubeSearchError("missing_api_key", "YOUTUBE_API_KEY is missing.", 400)

        rel_count = 1 if float(item.get("relevance_score", 0.0)) >= 45.0 else 0
        return SearchMethodResult(
            method="manual_url",
            label="Method E: Manual URL",
            queries=[manual_url],
            source=source,
            status="pass",
            total_results=1,
            relevant_results=rel_count,
            duplicate_results=0,
            results=[item],
        )
    except YouTubeSearchError as exc:
        return SearchMethodResult(
            method="manual_url",
            label="Method E: Manual URL",
            queries=[manual_url],
            source="none",
            status="fail",
            total_results=0,
            relevant_results=0,
            duplicate_results=0,
            results=[],
            error=exc.message,
            error_code=exc.code,
        )


def compare_search_methods(
    show_name: str,
    episode_number: int,
    alternative_queries: Optional[list[str]] = None,
    manual_url: Optional[str] = None,
    official_channel_hint: str = "Sony SAB",
    max_results: int = 8,
    api_key: Optional[str] = None,
    allow_ytdlp_fallback: bool = True,
) -> dict[str, Any]:
    """Run all 5 search methods and return separate results + comparison table."""
    key = (api_key if api_key is not None else settings.youtube_api_key or "").strip()

    method_a = search_method_exact_title(
        show_name, episode_number, max_results, key, allow_ytdlp_fallback
    )
    method_b = search_method_episode_keywords(
        show_name, episode_number, max_results, key, allow_ytdlp_fallback
    )
    method_c = search_method_alternative_keywords(
        show_name, episode_number, alternative_queries, max_results, key, allow_ytdlp_fallback
    )
    method_d = search_method_official_channels(
        show_name, episode_number, official_channel_hint, max_results, key, allow_ytdlp_fallback
    )
    method_e = search_method_manual_url(
        manual_url, show_name, episode_number, key, allow_ytdlp_fallback
    )

    all_methods = [method_a, method_b, method_c, method_d, method_e]

    combined_raw: list[dict[str, Any]] = []
    for m in all_methods:
        combined_raw.extend(m.results)
    merged_ranked, total_dups = deduplicate_results(combined_raw)

    comparison_table = [
        {
            "method": m.method,
            "label": m.label,
            "results": m.total_results,
            "relevant_results": m.relevant_results,
            "duplicate_results": m.duplicate_results,
            "status": "Pass" if m.status == "pass" else "Fail",
            "source": m.source,
            "error": m.error,
        }
        for m in all_methods
    ]

    return {
        "show_name": show_name,
        "episode_number": episode_number,
        "api_key_configured": bool(key),
        "methods": {m.method: m.to_dict() for m in all_methods},
        "comparison_table": comparison_table,
        "merged_ranked_results": merged_ranked,
        "total_unique_results": len(merged_ranked),
        "total_duplicates_removed": total_dups,
    }
