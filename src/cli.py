"""Command-line interface for the Character Media Extraction & Reel System."""

from __future__ import annotations

import argparse
import json
import sys

import uvicorn

from src.config import settings
from src.pipeline import (
    create_compilation_from_ids,
    enroll_character,
    scan_and_extract_from_url,
    scan_and_extract_video,
)
from src.social.meta_publisher import MetaPublisher
from src.storage.pg_database import PGDatabase
from src.video.downloader import search_youtube


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="charlib",
        description="AI-Powered Character Detection, Extraction & Reel Publishing CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # enroll
    p_enroll = sub.add_parser("enroll", help="Enroll a character from 1 reference image")
    p_enroll.add_argument("--name", required=True, help="Character display name")
    p_enroll.add_argument("--image", required=True, help="Path to reference image")

    # scan
    p_scan = sub.add_parser("scan", help="Scan a local video or URL frame-by-frame")
    p_scan.add_argument("--character", required=True, help="Character slug or ID")
    src_grp = p_scan.add_mutually_exclusive_group(required=True)
    src_grp.add_argument("--video", default=None, help="Path to local source video")
    src_grp.add_argument("--url", default=None, help="YouTube/video URL to download, scan, and auto-delete")
    p_scan.add_argument("--show", default=None, help="Show name")
    p_scan.add_argument("--episode", default=None, help="Episode number")
    p_scan.add_argument("--title", default=None, help="Episode title")
    p_scan.add_argument("--threshold", type=float, default=None, help="Cosine similarity threshold")
    p_scan.add_argument("--all-frames", action="store_true", help="Save every matching frame per second")
    p_scan.add_argument("--keep-source", action="store_true", help="Keep downloaded URL video instead of deleting")

    # search-yt
    p_yt = sub.add_parser("search-yt", help="Search YouTube for source videos")
    p_yt.add_argument("--query", required=True, help="Search query")
    p_yt.add_argument("--max-results", type=int, default=5, help="Number of results")

    # search
    p_search = sub.add_parser("search", help="Search the extracted media library")
    p_search.add_argument("--character", default=None, help="Filter by character slug")
    p_search.add_argument("--episode", default=None, help="Filter by episode slug")
    p_search.add_argument("--scene", default=None, help="Filter by scene ID (e.g., scene_001)")
    p_search.add_argument("--query", default=None, help="Free-text search")
    p_search.add_argument("--limit", type=int, default=50, help="Max results")

    # build-reel
    p_build = sub.add_parser("build-reel", help="Build a compilation or 9:16 Reel")
    p_build.add_argument("--title", required=True, help="Compilation title")
    p_build.add_argument("--ids", required=True, help="Comma-separated appearance IDs")
    p_build.add_argument("--format", choices=["9:16", "16:9"], default="9:16")
    p_build.add_argument("--aspect-mode", choices=["face_crop", "blur_pad", "native"], default="face_crop")

    # approve
    p_app = sub.add_parser("approve", help="Approve a compilation for publishing")
    p_app.add_argument("--id", type=int, required=True, help="Compilation ID")

    # publish
    p_pub = sub.add_parser("publish", help="Publish an approved compilation to Instagram/Facebook")
    p_pub.add_argument("--id", type=int, required=True, help="Compilation ID")
    p_pub.add_argument("--platform", choices=["instagram", "facebook"], required=True)
    p_pub.add_argument("--caption", default="", help="Post caption")
    p_pub.add_argument("--dry-run", action="store_true", help="Simulate publishing without API calls")

    # serve
    p_serve = sub.add_parser("serve", help="Start the local Web Dashboard")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)

    args = parser.parse_args(argv)
    settings.ensure_dirs()
    db = PGDatabase()

    if args.command == "enroll":
        res = enroll_character(db, name=args.name, reference_image_path=args.image)
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "scan":
        def _progress(done: int, total: int) -> None:
            pct = int(done * 100 / max(total, 1))
            print(f"\rScanning frames: {done}/{total} ({pct}%)", end="", flush=True)

        if args.url:
            res = scan_and_extract_from_url(
                db=db,
                character_slug=args.character,
                url=args.url,
                show_name=args.show,
                episode_number=args.episode,
                episode_title=args.title,
                similarity_threshold=args.threshold,
                save_all_frames=args.all_frames,
                delete_after_scan=not args.keep_source,
                progress_cb=_progress,
            )
        else:
            res = scan_and_extract_video(
                db=db,
                character_slug=args.character,
                video_path=args.video,
                show_name=args.show,
                episode_number=args.episode,
                episode_title=args.title,
                similarity_threshold=args.threshold,
                save_all_frames=args.all_frames,
                progress_cb=_progress,
            )
        print()
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "search-yt":
        print(json.dumps(search_youtube(args.query, max_results=args.max_results), indent=2))
        return 0

    if args.command == "search":
        rows = db.search_appearances(
            character_slug=args.character,
            episode_slug=args.episode,
            scene_id=args.scene,
            query=args.query,
            limit=args.limit,
        )
        print(json.dumps(rows, indent=2))
        return 0

    if args.command == "build-reel":
        ids = [int(x.strip()) for x in args.ids.split(",") if x.strip()]
        res = create_compilation_from_ids(
            db=db,
            title=args.title,
            appearance_ids=ids,
            fmt=args.format,
            aspect_mode=args.aspect_mode,
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "approve":
        ok = db.approve_compilation(args.id)
        if not ok:
            print(f"Compilation {args.id} not found.", file=sys.stderr)
            return 1
        print(f"Compilation {args.id} approved.")
        return 0

    if args.command == "publish":
        pub = MetaPublisher(db)
        res = pub.publish(
            compilation_id=args.id,
            platform=args.platform,
            caption=args.caption,
            dry_run=args.dry_run,
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "serve":
        uvicorn.run("src.web.app:app", host=args.host, port=args.port, reload=False)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
