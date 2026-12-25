"""Smart checkpointed episode worker for Google Colab + Google Drive (5 TB).

Tracks completed/failed/pending episodes in ``drive_progress.json`` and ``library.db``
on Google Drive so interrupted Colab sessions resume cleanly from the next pending
episode without ever duplicating already-processed episodes, and deletes each source
video after saving its clips and screenshots to Drive.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.ai.embedder import FaceEmbedderProtocol, get_default_embedder  # noqa: E402
from src.config import settings, slugify  # noqa: E402
from src.pipeline import (  # noqa: E402
    enroll_character,
    scan_and_extract_from_url,
    scan_and_extract_video,
)
from src.storage.pg_database import PGDatabase  # noqa: E402
from src.video.youtube_api import search_youtube_live  # noqa: E402


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _progress_file(drive_root: Path, show_name: str, char_slug: str) -> Path:
    state_dir = drive_root / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    return state_dir / f"{slugify(show_name)}__{char_slug}__progress.json"


def load_progress(progress_path: Path, show_name: str, char_slug: str) -> dict[str, Any]:
    """Load or initialize the persistent episode progress checkpoint."""
    if progress_path.exists():
        try:
            data = json.loads(progress_path.read_text(encoding="utf-8"))
            data.setdefault("completed_episodes", [])
            data.setdefault("failed_episodes", {})
            return data
        except Exception:
            pass
    return {
        "show_name": show_name,
        "character_slug": char_slug,
        "last_completed_episode": None,
        "next_pending_episode": None,
        "completed_episodes": [],
        "failed_episodes": {},
        "updated_at": _utc_now(),
    }


def save_progress(progress_path: Path, data: dict[str, Any]) -> None:
    """Atomically write checkpoint JSON to Google Drive."""
    data["updated_at"] = _utc_now()
    tmp = progress_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(progress_path)


def _find_inbox_video(inbox_dir: Path, episode_number: int) -> Optional[Path]:
    """Find a local MP4/MKV/MOV/AVI in Drive inbox/ matching episode_number."""
    if not inbox_dir.exists():
        return None
    for path in sorted(inbox_dir.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {".mp4", ".mkv", ".mov", ".avi"}:
            continue
        m = re.search(r"(?:ep|episode|e)\s*[#\-\._:]?\s*(\d+)", path.stem, re.IGNORECASE)
        if not m:
            m = re.search(r"(?:^|\D)(\d{1,5})(?:\D|$)", path.stem)
        if m and int(m.group(1)) == episode_number:
            return path
    return None


def _is_episode_already_done(
    db: PGDatabase,
    progress: dict[str, Any],
    library_dir: Path,
    show_name: str,
    char_slug: str,
    episode_number: int,
) -> bool:
    """3-layer duplicate check: checkpoint JSON, DB videos/appearances, and Drive folder."""
    if episode_number in progress.get("completed_episodes", []):
        return True

    ep_padded = str(episode_number).zfill(4)
    ep_folder = library_dir / slugify(show_name) / char_slug / f"Episode_{ep_padded}"
    if ep_folder.exists() and any(ep_folder.rglob("meta.json")):
        return True

    with db._connect() as conn:  # noqa: SLF001
        row = conn.execute(
            db._ph(  # noqa: SLF001
                "SELECT id FROM videos WHERE show_name = ? AND episode_number = ? LIMIT 1"
            ),
            (show_name, ep_padded),
        ).fetchone()
        if row:
            char = db.get_character(char_slug)
            if char:
                app_row = conn.execute(
                    db._ph(  # noqa: SLF001
                        "SELECT id FROM appearances WHERE video_id = ? AND character_id = ? LIMIT 1"
                    ),
                    (row["id"], char["id"]),
                ).fetchone()
                if app_row:
                    return True
    return False


def compute_pending_episodes(
    db: PGDatabase,
    progress: dict[str, Any],
    library_dir: Path,
    show_name: str,
    char_slug: str,
    start_episode: int,
    end_episode: int,
    retry_failed: bool = False,
) -> list[int]:
    """Return ordered list of episodes in [start, end] not yet completed."""
    failed_keys = {int(k) for k in progress.get("failed_episodes", {}).keys()}
    pending: list[int] = []
    for ep in range(start_episode, end_episode + 1):
        if _is_episode_already_done(db, progress, library_dir, show_name, char_slug, ep):
            if ep not in progress["completed_episodes"]:
                progress["completed_episodes"].append(ep)
            continue
        if ep in failed_keys and not retry_failed:
            continue
        pending.append(ep)

    progress["completed_episodes"] = sorted(set(progress["completed_episodes"]))
    progress["last_completed_episode"] = (
        max(progress["completed_episodes"]) if progress["completed_episodes"] else None
    )
    progress["next_pending_episode"] = pending[0] if pending else None
    return pending


def _sync_staged_library_to_drive(
    db: PGDatabase,
    video_id: Optional[int],
    local_lib: Path,
    drive_lib: Path,
) -> None:
    """Copy staged local SSD outputs to Drive once per episode and rewrite DB paths."""
    if not local_lib.exists():
        return
    src_prefix = str(local_lib.resolve())
    dst_prefix = str(drive_lib.resolve())
    shutil.copytree(local_lib, drive_lib, dirs_exist_ok=True)
    if video_id is not None:
        with db._connect() as conn:
            rows = conn.execute(
                db._ph("SELECT id, clip_path, frame_path, all_frames_json, meta_path FROM appearances WHERE video_id = ?"),
                (video_id,),
            ).fetchall()
            for r in rows:
                conn.execute(
                    db._ph(
                        "UPDATE appearances SET clip_path = ?, frame_path = ?, all_frames_json = ?, meta_path = ? WHERE id = ?"
                    ),
                    (
                        (r["clip_path"] or "").replace(src_prefix, dst_prefix),
                        (r["frame_path"] or "").replace(src_prefix, dst_prefix),
                        (r["all_frames_json"] or "").replace(src_prefix, dst_prefix),
                        (r["meta_path"] or "").replace(src_prefix, dst_prefix),
                        r["id"],
                    ),
                )
    shutil.rmtree(local_lib, ignore_errors=True)


def run_drive_batch(
    drive_root: Path,
    show_name: str,
    character_name: str,
    reference_image: Optional[Path],
    start_episode: int,
    end_episode: int,
    youtube_api_key: str = "",
    save_all_frames: bool = True,
    scan_stride: int = 1,
    delete_inbox_after_scan: bool = True,
    retry_failed: bool = False,
    max_episodes_this_run: Optional[int] = None,
    embedder: Optional[FaceEmbedderProtocol] = None,
) -> dict[str, Any]:
    """Process pending episodes sequentially using Drive for persistence & output."""
    drive_root = drive_root.resolve()
    db_path = drive_root / "data" / "library.db"
    library_dir = drive_root / "library"
    refs_dir = drive_root / "data" / "references"
    inbox_dir = drive_root / "inbox"
    for d in (db_path.parent, library_dir, refs_dir, inbox_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Apply runtime settings
    settings.save_all_frames = save_all_frames
    settings.scan_frame_stride = scan_stride

    db = PGDatabase(f"sqlite:///{db_path.as_posix()}")
    ai = embedder or get_default_embedder()
    if hasattr(ai, "det_session"):
        print(f"[ColabWorker] ONNX Providers: {ai.det_session.get_providers()}", flush=True)

    char_slug = slugify(character_name)
    char = db.get_character(char_slug)
    if not char:
        if not reference_image or not reference_image.exists():
            raise FileNotFoundError(
                f"Character '{character_name}' is not enrolled and reference image not found: {reference_image}"
            )
        enroll_character(
            db=db,
            name=character_name,
            reference_image_path=reference_image,
            embedder=ai,
            references_dir=refs_dir,
        )
        char = db.get_character(char_slug)

    progress_path = _progress_file(drive_root, show_name, char_slug)
    progress = load_progress(progress_path, show_name, char_slug)

    pending = compute_pending_episodes(
        db=db,
        progress=progress,
        library_dir=library_dir,
        show_name=show_name,
        char_slug=char_slug,
        start_episode=start_episode,
        end_episode=end_episode,
        retry_failed=retry_failed,
    )
    save_progress(progress_path, progress)

    print(
        f"[ColabWorker] Show='{show_name}' Character='{char_slug}' | "
        f"Last completed: {progress['last_completed_episode']} | "
        f"Next pending: {progress['next_pending_episode']} | "
        f"Remaining in range: {len(pending)}"
    )

    all_pending = list(pending)
    to_run = (
        all_pending[:max_episodes_this_run]
        if max_episodes_this_run is not None
        else all_pending
    )

    processed_now: list[int] = []
    failed_now: dict[str, str] = {}

    with tempfile.TemporaryDirectory(prefix="scenehunter_colab_") as work_tmp:
        work_dir = Path(work_tmp)
        for idx, ep_num in enumerate(to_run):
            ep_padded = str(ep_num).zfill(4)
            print(f"\n[ColabWorker] Starting Episode {ep_num}...", flush=True)
            last_pct_printed = -2

            def _cb(done: int, total: int) -> None:
                nonlocal last_pct_printed
                pct = int(done * 100 / max(total, 1))
                if pct >= last_pct_printed + 2 or pct == 100:
                    last_pct_printed = pct
                    print(f"[Ep {ep_num}] Scan progress: {pct}% ({done}/{total} frames)", flush=True)

            def _st(stage_name: str) -> None:
                print(f"[Ep {ep_num}] Stage: {stage_name}", flush=True)

            inbox_file = _find_inbox_video(inbox_dir, ep_num)
            staged_lib = work_dir / f"lib_ep_{ep_num}"
            staged_lib.mkdir(parents=True, exist_ok=True)
            try:
                if inbox_file:
                    local_copy = work_dir / inbox_file.name
                    shutil.copy2(inbox_file, local_copy)
                    try:
                        res = scan_and_extract_video(
                            db=db,
                            character_slug=char_slug,
                            video_path=local_copy,
                            show_name=show_name,
                            episode_number=ep_padded,
                            episode_title=f"{show_name} - Episode {ep_num}",
                            save_all_frames=save_all_frames,
                            embedder=ai,
                            library_dir=staged_lib,
                            progress_cb=_cb,
                            stage_cb=_st,
                        )
                    finally:
                        local_copy.unlink(missing_ok=True)
                    if delete_inbox_after_scan and inbox_file.exists():
                        inbox_file.unlink(missing_ok=True)
                else:
                    query = f"{show_name} Episode {ep_num}"
                    search_data = search_youtube_live(
                        query=query, max_results=5, api_key=youtube_api_key
                    )
                    results = search_data.get("results") or []
                    if not results:
                        raise ValueError(f"No YouTube results found for '{query}'")
                    exact = next(
                        (r for r in results if r.get("episode_number") == ep_num),
                        results[0],
                    )
                    res = scan_and_extract_from_url(
                        db=db,
                        character_slug=char_slug,
                        url=str(exact["url"]),
                        show_name=show_name,
                        episode_number=ep_padded,
                        episode_title=str(exact.get("title") or query),
                        save_all_frames=save_all_frames,
                        delete_after_scan=True,
                        embedder=ai,
                        library_dir=staged_lib,
                        downloads_dir=work_dir,
                        progress_cb=_cb,
                        stage_cb=_st,
                    )

                _st("syncing_to_drive")
                _sync_staged_library_to_drive(db, res.get("video_id"), staged_lib, library_dir)

                progress["completed_episodes"] = sorted(
                    set(progress["completed_episodes"] + [ep_num])
                )
                progress["failed_episodes"].pop(str(ep_num), None)
                progress["last_completed_episode"] = ep_num
                remaining_after = all_pending[idx + 1 :]
                progress["next_pending_episode"] = (
                    remaining_after[0] if remaining_after else None
                )
                save_progress(progress_path, progress)
                processed_now.append(ep_num)
                print(
                    f"[ColabWorker] Completed Ep {ep_num}: "
                    f"{res['seconds_matched']}s matched, "
                    f"{res.get('images_extracted', 0)} screenshots saved."
                )
            except Exception as exc:
                err_msg = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).strip()
                progress["failed_episodes"][str(ep_num)] = err_msg
                remaining_after = all_pending[idx + 1 :]
                progress["next_pending_episode"] = (
                    remaining_after[0] if remaining_after else None
                )
                save_progress(progress_path, progress)
                failed_now[str(ep_num)] = err_msg
                print(f"[ColabWorker] Failed Ep {ep_num}: {err_msg}")

    return {
        "processed_now": processed_now,
        "failed_now": failed_now,
        "last_completed_episode": progress["last_completed_episode"],
        "next_pending_episode": progress["next_pending_episode"],
        "progress_file": str(progress_path),
    }


def resolve_default_drive_root() -> Path:
    """Resolve shared root from SCENEHUNTER_SHARED_ROOT, Google Drive Desktop, or repo root."""
    if settings.shared_root != REPO_ROOT:
        return settings.shared_root
    for letter in ("G", "H", "D", "E"):
        candidate = Path(f"{letter}:/My Drive/SceneHunter")
        if candidate.exists():
            return candidate
    return REPO_ROOT


def main() -> None:
    parser = argparse.ArgumentParser(description="Colab + Local shared Google Drive episode worker")
    parser.add_argument("--drive-root", type=Path, default=None)
    parser.add_argument("--show", required=True)
    parser.add_argument("--character", required=True)
    parser.add_argument("--ref-image", type=Path, default=None)
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int, default=4850)
    parser.add_argument("--youtube-api-key", default="")
    parser.add_argument("--stride", type=int, default=1)
    parser.add_argument("--best-frame-only", action="store_true")
    parser.add_argument("--keep-inbox", action="store_true")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--max-episodes", type=int, default=None)
    args = parser.parse_args()

    drive_root = args.drive_root or resolve_default_drive_root()
    print(f"[Worker] Using shared root: {drive_root}")

    summary = run_drive_batch(
        drive_root=drive_root,
        show_name=args.show,
        character_name=args.character,
        reference_image=args.ref_image,
        start_episode=args.start,
        end_episode=args.end,
        youtube_api_key=args.youtube_api_key,
        save_all_frames=not args.best_frame_only,
        scan_stride=args.stride,
        delete_inbox_after_scan=not args.keep_inbox,
        retry_failed=args.retry_failed,
        max_episodes_this_run=args.max_episodes,
    )
    print("\nSummary:", json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
