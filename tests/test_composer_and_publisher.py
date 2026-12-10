"""Tests for compilation/reel builder, approval gate, Meta publisher, and Web API."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from src.pipeline import create_compilation_from_ids, enroll_character, scan_and_extract_video
from src.social.meta_publisher import MetaPublisher
from src.storage.database import Database
from src.video.metadata import probe_video_stream
from src.web.app import app
from tests.test_scanner_pipeline import MockFaceEmbedder, _create_synthetic_video


def test_build_reel_and_publish_workflow(tmp_path) -> None:
    db = Database(tmp_path / "lib.db")
    ref_img = tmp_path / "ref.jpg"
    cv2.imwrite(str(ref_img), np.zeros((100, 100, 3), dtype=np.uint8))

    embedder = MockFaceEmbedder()
    enroll_character(
        db=db,
        name="Jethalal",
        reference_image_path=ref_img,
        embedder=embedder,
        references_dir=tmp_path / "refs",
    )

    video_path = tmp_path / "TMKOC - Ep 10 - Sample.mp4"
    _create_synthetic_video(video_path, fps=10, seconds=6)
    scan_and_extract_video(
        db=db,
        character_slug="jethalal",
        video_path=video_path,
        embedder=embedder,
        library_dir=tmp_path / "library",
    )

    rows = db.search_appearances(character_slug="jethalal")
    ids = [r["id"] for r in rows]

    # Build 9:16 face-cropped Reel
    reel = create_compilation_from_ids(
        db=db,
        title="Jethalal Reel",
        appearance_ids=ids,
        fmt="9:16",
        aspect_mode="face_crop",
        output_dir=tmp_path / "compilations",
    )
    _, _, dur, w, h = probe_video_stream(reel["output_path"])
    assert (w, h) == (1080, 1920)
    assert 1.7 <= dur <= 2.3

    # Build 16:9 compilation
    comp = create_compilation_from_ids(
        db=db,
        title="Jethalal Compilation",
        appearance_ids=ids,
        fmt="16:9",
        aspect_mode="native",
        output_dir=tmp_path / "compilations",
    )
    _, _, _, cw, ch = probe_video_stream(comp["output_path"])
    assert (cw, ch) == (1280, 720)

    # Approval gate check
    pub = MetaPublisher(db, page_id="123", ig_user_id="456", access_token="")
    with pytest.raises(PermissionError):
        pub.publish(reel["id"], "instagram", caption="Test")

    assert db.approve_compilation(reel["id"])
    dry_res = pub.publish(reel["id"], "instagram", caption="Jethalal!", dry_run=True)
    assert dry_res["status"] == "dry_run"

    # Mocked live Instagram Graph API publish
    mock_session = MagicMock()
    init_resp = MagicMock()
    init_resp.json.return_value = {"id": "container_999", "uri": "https://rupload.facebook.com/ig-api-upload/v21.0/container_999"}
    up_resp = MagicMock()
    pub_resp = MagicMock()
    pub_resp.json.return_value = {"id": "ig_post_777"}
    mock_session.post.side_effect = [init_resp, up_resp, pub_resp]

    live_pub = MetaPublisher(
        db,
        page_id="123",
        ig_user_id="456",
        access_token="fake_token",
        session=mock_session,
    )
    live_res = live_pub.publish(reel["id"], "instagram", caption="Jethalal Reel!")
    assert live_res["status"] == "published"
    assert live_res["post_id"] == "ig_post_777"
    assert db.get_compilation(reel["id"])["status"] == "published"


def test_web_app_routes() -> None:
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Character Media Library" in resp.text
    assert client.get("/api/characters").status_code == 200
    assert client.get("/api/appearances").status_code == 200
    assert client.get("/api/compilations").status_code == 200
