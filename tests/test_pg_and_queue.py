"""Tests for PGDatabase, sequential episode queue, YouTube Data API v3, and FastAPI endpoints."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
from fastapi.testclient import TestClient

from src.pipeline import enroll_character
from src.storage.pg_database import PGDatabase
from src.video.queue_worker import run_sequential_queue
from src.video.youtube_api import search_youtube_live
from src.web.app import app
from tests.test_scanner_pipeline import MockFaceEmbedder, _create_synthetic_video


def test_sequential_episode_queue_and_timeline(tmp_path) -> None:
    db = PGDatabase(tmp_path / "pg_test.db")
    ref_img = tmp_path / "jethalal.jpg"
    cv2.imwrite(str(ref_img), np.zeros((100, 100, 3), dtype=np.uint8))

    embedder = MockFaceEmbedder()
    char = enroll_character(
        db=db,
        name="Jethalal",
        reference_image_path=ref_img,
        embedder=embedder,
        references_dir=tmp_path / "refs",
    )

    ep1 = tmp_path / "Ep1.mp4"
    ep2 = tmp_path / "Ep2.mp4"
    _create_synthetic_video(ep1, fps=10, seconds=6)
    _create_synthetic_video(ep2, fps=10, seconds=6)

    # Deliberately pass Ep 2 before Ep 1 to verify strict sequential ordering (1 -> 2)
    job_id = db.create_episode_queue(
        show_name="TMKOC",
        character_id=char["id"],
        start_episode=1,
        end_episode=2,
        episodes=[
            {"episode_number": 2, "episode_title": "Episode 2", "source_path": str(ep2)},
            {"episode_number": 1, "episode_title": "Episode 1", "source_path": str(ep1)},
        ],
    )

    final_job = run_sequential_queue(
        db=db,
        job_id=job_id,
        embedder=embedder,
        library_dir=tmp_path / "library",
    )

    assert final_job["status"] == "completed"
    assert final_job["completed_episodes"] == 2
    assert final_job["failed_episodes"] == 0
    assert final_job["processing_percentage"] == 100
    assert [it["episode_number"] for it in final_job["items"]] == [1, 2]
    assert all(it["status"] == "completed" for it in final_job["items"])

    timeline = db.get_timeline(character_slug="jethalal")
    assert len(timeline) == 2
    assert timeline[0]["episode_number"] == "0001"
    assert timeline[1]["episode_number"] == "0002"

    stats = db.get_dashboard_stats()
    assert stats["total_episodes_scanned"] == 2
    assert stats["total_clips_extracted"] == 4


def test_youtube_data_api_v3_parsing() -> None:
    search_resp = MagicMock()
    search_resp.json.return_value = {"items": [{"id": {"videoId": "vid_01"}}]}

    videos_resp = MagicMock()
    videos_resp.json.return_value = {
        "items": [
            {
                "id": "vid_01",
                "snippet": {
                    "title": "Taarak Mehta Ka Ooltah Chashmah - Episode 1",
                    "channelTitle": "Sony SAB",
                    "publishedAt": "2020-05-01T10:00:00Z",
                    "thumbnails": {"high": {"url": "https://i.ytimg.com/vi/vid_01/hqdefault.jpg"}},
                },
                "contentDetails": {"duration": "PT21M15S"},
            }
        ]
    }

    with patch("src.video.youtube_api.requests.get", side_effect=[search_resp, videos_resp]):
        res = search_youtube_live("TMKOC", api_key="fake_key")

    assert res["source"] == "youtube_data_api_v3"
    assert len(res["results"]) == 1
    item = res["results"][0]
    assert item["episode_number"] == 1
    assert item["duration_text"] == "21:15"
    assert item["published_at"] == "2020-05-01"


def test_new_fastapi_endpoints() -> None:
    client = TestClient(app)
    assert client.get("/api/dashboard").status_code == 200
    assert client.get("/api/queues").status_code == 200
    assert client.get("/api/timeline").status_code == 200
    assert client.get("/api/settings").status_code == 200


def test_boundary_pause_resume_and_item_detail(tmp_path) -> None:
    db = PGDatabase(f"sqlite:///{(tmp_path / 'pause_test.db').as_posix()}")
    ref_img = tmp_path / "ref.jpg"
    cv2.imwrite(str(ref_img), np.zeros((100, 100, 3), dtype=np.uint8))

    embedder = MockFaceEmbedder()
    char = enroll_character(
        db=db,
        name="Jethalal",
        reference_image_path=ref_img,
        embedder=embedder,
        references_dir=tmp_path / "refs",
    )

    ep1 = tmp_path / "ep1.mp4"
    ep2 = tmp_path / "ep2.mp4"
    _create_synthetic_video(ep1, fps=10, seconds=4)
    _create_synthetic_video(ep2, fps=10, seconds=4)

    job_id = db.create_episode_queue(
        show_name="TMKOC",
        character_id=char["id"],
        start_episode=1,
        end_episode=2,
        episodes=[
            {"episode_number": 1, "episode_title": "Ep 1", "source_path": str(ep1)},
            {"episode_number": 2, "episode_title": "Ep 2", "source_path": str(ep2)},
        ],
    )

    # Simulate user clicking Pause After Current before ep 2 starts
    db.set_queue_control_state("pausing", reason="user_requested")
    paused_job = run_sequential_queue(
        db=db,
        job_id=job_id,
        embedder=embedder,
        library_dir=tmp_path / "library",
    )
    assert paused_job["status"] == "paused"
    assert db.get_queue_control_state()["state"] == "paused"
    assert paused_job["items"][0]["status"] == "pending"

    # Resume and run to completion
    db.set_queue_control_state("running")
    db.update_queue_job_progress(job_id, status="pending", current_episode=None, clear_paused_at=True)
    done_job = run_sequential_queue(
        db=db,
        job_id=job_id,
        embedder=embedder,
        library_dir=tmp_path / "library",
    )
    assert done_job["status"] == "completed"
    assert done_job["completed_episodes"] == 2
    assert done_job["items"][0]["video_id"] is not None

    detail = db.get_queue_item_detail(
        job_id,
        done_job["items"][0]["id"],
        library_dir=tmp_path / "library",
        references_dir=tmp_path / "refs",
    )
    assert detail is not None
    assert detail["summary"]["total_findings"] == detail["item"]["seconds_matched"]
    assert all(f["clip_exists"] for f in detail["findings"])

    # Skip/reorder/clear-finished checks
    job2_id = db.create_episode_queue(
        show_name="TMKOC",
        character_id=char["id"],
        start_episode=3,
        end_episode=4,
        episodes=[
            {"episode_number": 3, "episode_title": "Ep 3", "source_path": str(ep1)},
            {"episode_number": 4, "episode_title": "Ep 4", "source_path": str(ep2)},
        ],
    )
    j2 = db.get_episode_queue(job2_id)
    assert j2 is not None
    reordered = db.reorder_queue_items(job2_id, [j2["items"][1]["id"], j2["items"][0]["id"]])
    assert [it["episode_number"] for it in reordered["items"]] == [4, 3]
    _, j2_after_skip = db.skip_queue_item(job2_id, reordered["items"][0]["id"])
    assert j2_after_skip["skipped_episodes"] == 1
    removed = db.clear_finished_queue_jobs()
    assert removed == 1  # job_id (completed) removed, job2_id (pending) preserved
    assert db.get_episode_queue(job2_id) is not None


def test_processing_control_and_detail_routes() -> None:
    client = TestClient(app)
    r_pause = client.post("/api/processing/pause", json={"reason": "test"})
    assert r_pause.status_code == 200
    assert r_pause.json()["queue_state"] in ("paused", "pausing")

    r_resume = client.post("/api/processing/resume", json={})
    assert r_resume.status_code == 200
    assert r_resume.json()["queue_state"] == "running"

    r_clear = client.post("/api/queues/clear-finished")
    assert r_clear.status_code == 200
    assert "removed" in r_clear.json()

    r_404 = client.get("/api/queues/999999/items/999999/detail")
    assert r_404.status_code == 404
