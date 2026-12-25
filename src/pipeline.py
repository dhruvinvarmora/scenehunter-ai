"""High-level pipeline orchestration shared by CLI, Web UI, and tests."""

from __future__ import annotations

import shutil
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Optional

from src.ai.embedder import FaceEmbedderProtocol, get_default_embedder
from src.config import settings, slugify
from src.media.composer import build_compilation
from src.media.extractor import extract_appearance_media
from src.storage.database import Database
from src.video.downloader import download_video_url
from src.video.metadata import parse_episode_metadata
from src.video.scanner import scan_video_frame_by_frame
from src.video.scene_detector import detect_scenes, find_scene_for_second


def enroll_character(
    db: Database,
    name: str,
    reference_image_path: Path | str,
    embedder: FaceEmbedderProtocol | None = None,
    references_dir: Path | None = None,
) -> dict[str, Any]:
    """Enroll a target character from a single reference image."""
    settings.ensure_dirs()
    src_img = Path(reference_image_path).resolve()
    if not src_img.exists():
        raise FileNotFoundError(f"Reference image not found: {src_img}")

    slug = slugify(name)
    ref_root = references_dir or settings.references_dir
    ref_root.mkdir(parents=True, exist_ok=True)
    stored_img = ref_root / f"{slug}{src_img.suffix.lower() or '.jpg'}"
    if src_img != stored_img:
        shutil.copy2(src_img, stored_img)

    ai = embedder or get_default_embedder()
    embedding = ai.extract_reference_embedding(stored_img)
    char_id = db.upsert_character(
        name=name,
        slug=slug,
        reference_image_path=str(stored_img),
        embedding=embedding,
    )
    return {"id": char_id, "name": name, "slug": slug, "reference_image_path": str(stored_img)}


def scan_and_extract_video(
    db: Database,
    character_slug: str,
    video_path: Path | str,
    show_name: Optional[str] = None,
    episode_number: Optional[str] = None,
    episode_title: Optional[str] = None,
    similarity_threshold: Optional[float] = None,
    frame_accurate: Optional[bool] = None,
    save_all_frames: Optional[bool] = None,
    embedder: FaceEmbedderProtocol | None = None,
    library_dir: Path | None = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    stage_cb: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    """Scan a source video frame-by-frame and extract clips + frames for every matching second."""
    settings.ensure_dirs()
    char = db.get_character(character_slug)
    if not char:
        raise ValueError(f"Character '{character_slug}' is not enrolled.")

    video_meta = parse_episode_metadata(
        video_path=video_path,
        show_name=show_name,
        episode_number=episode_number,
        episode_title=episode_title,
    )
    video_id = db.upsert_video(
        source_path=video_meta.source_path,
        show_name=video_meta.show_name,
        episode_number=video_meta.episode_number,
        episode_title=video_meta.episode_title,
        episode_slug=video_meta.episode_slug,
        fps=video_meta.fps,
        duration_sec=video_meta.duration_sec,
        width=video_meta.width,
        height=video_meta.height,
    )

    ai = embedder or get_default_embedder()
    if stage_cb:
        stage_cb("scanning")
    with ThreadPoolExecutor(max_workers=1) as scene_pool:
        scene_future = scene_pool.submit(detect_scenes, video_meta.source_path)
        appearances = scan_video_frame_by_frame(
            video_path=video_meta.source_path,
            target_embedding=char["embedding"],
            embedder=ai,
            scenes=[],
            similarity_threshold=similarity_threshold,
            frame_stride=1 if save_all_frames else None,
            progress_cb=progress_cb,
        )
        scenes = scene_future.result()

    for app in appearances:
        app.scene_id = find_scene_for_second(scenes, app.second_offset)

    def _extract_one(app):
        return app, extract_appearance_media(
            appearance=app,
            character_name=char["name"],
            character_slug=char["slug"],
            video_meta=video_meta,
            library_dir=library_dir,
            frame_accurate=frame_accurate,
            save_all_frames=save_all_frames,
        )

    extracted_count = 0
    images_count = 0
    if appearances:
        if stage_cb:
            stage_cb("extracting")
        extract_workers = max(2, min(os.cpu_count() or 4, 8))
        with ThreadPoolExecutor(max_workers=extract_workers) as pool:
            for app, paths in pool.map(_extract_one, appearances):
                db.upsert_appearance(
                    character_id=char["id"],
                    video_id=video_id,
                    scene_id=app.scene_id,
                    second_offset=app.second_offset,
                    timestamp_hms=app.timestamp_hms,
                    confidence=app.max_confidence,
                    clip_path=paths["clip_path"],
                    frame_path=paths["frame_path"],
                    all_frames=paths["all_frames"],
                    bbox=app.best_bbox,
                    meta_path=paths["meta_path"],
                )
                extracted_count += 1
                images_count += len(paths.get("all_frames") or [paths["frame_path"]])

    return {
        "character_slug": char["slug"],
        "video_id": video_id,
        "episode_slug": video_meta.episode_slug,
        "scenes_detected": len(scenes),
        "seconds_matched": extracted_count,
        "images_extracted": images_count,
    }


def scan_and_extract_from_url(
    db: Database,
    character_slug: str,
    url: str,
    show_name: Optional[str] = None,
    episode_number: Optional[str] = None,
    episode_title: Optional[str] = None,
    similarity_threshold: Optional[float] = None,
    frame_accurate: Optional[bool] = None,
    save_all_frames: Optional[bool] = None,
    delete_after_scan: bool = True,
    embedder: FaceEmbedderProtocol | None = None,
    library_dir: Path | None = None,
    downloads_dir: Path | None = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    stage_cb: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    """Download a video from a URL, scan/extract clips & frames, and optionally delete the temp source."""
    if stage_cb:
        stage_cb("acquiring")
    downloaded_path, info = download_video_url(url=url, dest_dir=downloads_dir)
    try:
        res = scan_and_extract_video(
            db=db,
            character_slug=character_slug,
            video_path=downloaded_path,
            show_name=show_name or info.get("channel"),
            episode_number=episode_number,
            episode_title=episode_title or info.get("title"),
            similarity_threshold=similarity_threshold,
            frame_accurate=frame_accurate,
            save_all_frames=save_all_frames,
            embedder=embedder,
            library_dir=library_dir,
            progress_cb=progress_cb,
            stage_cb=stage_cb,
        )
        res["source_url"] = info.get("webpage_url", url)
        res["deleted_source"] = False
        return res
    finally:
        if delete_after_scan and downloaded_path.exists():
            downloaded_path.unlink(missing_ok=True)
            if "res" in locals():
                res["deleted_source"] = True


def create_compilation_from_ids(
    db: Database,
    title: str,
    appearance_ids: list[int],
    fmt: str = "9:16",
    aspect_mode: str = "face_crop",
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Build a compilation or vertical Reel from selected appearance IDs."""
    items = db.get_appearances_by_ids(appearance_ids)
    if not items:
        raise ValueError("No valid appearance IDs provided.")

    output_path, duration_sec = build_compilation(
        appearances=items,
        title=title,
        fmt=fmt,
        aspect_mode=aspect_mode,
        output_dir=output_dir,
    )
    char_id = items[0]["character_id"]
    comp_id = db.create_compilation(
        title=title,
        character_id=char_id,
        fmt=fmt,
        aspect_mode=aspect_mode,
        clip_ids=[int(i["id"]) for i in items],
        output_path=output_path,
        duration_sec=duration_sec,
    )
    return {
        "id": comp_id,
        "title": title,
        "format": fmt,
        "aspect_mode": aspect_mode,
        "output_path": output_path,
        "duration_sec": duration_sec,
        "status": "draft",
    }
