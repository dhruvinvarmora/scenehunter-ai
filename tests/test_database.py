"""Tests for the SQLite media library database."""

from __future__ import annotations

import numpy as np

from src.storage.database import Database


def test_database_crud_and_search(tmp_path) -> None:
    db = Database(tmp_path / "test.db")
    emb = np.ones(512, dtype=np.float32)
    emb /= np.linalg.norm(emb)

    char_id = db.upsert_character("Jethalal", "jethalal", "/tmp/ref.jpg", emb)
    loaded = db.get_character("jethalal")
    assert loaded is not None
    assert loaded["id"] == char_id
    assert np.allclose(loaded["embedding"], emb)

    vid_id = db.upsert_video(
        source_path="/tmp/tmkoc_ep124.mp4",
        show_name="TMKOC",
        episode_number="0124",
        episode_title="Jethalal Comedy",
        episode_slug="tmkoc_ep0124",
        fps=25.0,
        duration_sec=120.0,
        width=1280,
        height=720,
    )

    app_id_1 = db.upsert_appearance(
        character_id=char_id,
        video_id=vid_id,
        scene_id="scene_001",
        second_offset=10,
        timestamp_hms="00:00:10",
        confidence=0.82,
        clip_path="/tmp/clip_10.mp4",
        frame_path="/tmp/frame_10.jpg",
        all_frames=["/tmp/frame_10.jpg"],
        bbox=[100.0, 50.0, 220.0, 180.0],
        meta_path="/tmp/meta_10.json",
    )
    db.upsert_appearance(
        character_id=char_id,
        video_id=vid_id,
        scene_id="scene_002",
        second_offset=45,
        timestamp_hms="00:00:45",
        confidence=0.55,
        clip_path="/tmp/clip_45.mp4",
        frame_path="/tmp/frame_45.jpg",
        all_frames=["/tmp/frame_45.jpg"],
        bbox=[120.0, 60.0, 240.0, 190.0],
        meta_path="/tmp/meta_45.json",
    )

    by_scene = db.search_appearances(character_slug="jethalal", scene_id="scene_001")
    assert len(by_scene) == 1
    assert by_scene[0]["id"] == app_id_1

    by_conf = db.search_appearances(min_confidence=0.7)
    assert len(by_conf) == 1
    assert by_conf[0]["second_offset"] == 10

    by_range = db.search_appearances(start_sec=40, end_sec=50)
    assert len(by_range) == 1
    assert by_range[0]["scene_id"] == "scene_002"
