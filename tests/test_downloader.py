"""Tests for YouTube search and URL download -> extract -> auto-delete workflow."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from src.pipeline import enroll_character, scan_and_extract_from_url
from src.storage.database import Database
from src.video.downloader import search_and_download_text, search_youtube
from tests.test_scanner_pipeline import MockFaceEmbedder, _create_synthetic_video


def test_youtube_search_parses_results() -> None:
    fake_info = {
        "entries": [
            {
                "id": "abc123",
                "title": "TMKOC Ep 124 Jethalal",
                "channel": "Sony SAB",
                "duration": 1200,
                "url": "abc123",
            }
        ]
    }
    with patch("src.video.downloader.yt_dlp.YoutubeDL") as mock_ydl:
        instance = mock_ydl.return_value.__enter__.return_value
        instance.extract_info.return_value = fake_info
        results = search_youtube("TMKOC Jethalal", max_results=1)

    assert len(results) == 1
    assert results[0]["url"] == "https://www.youtube.com/watch?v=abc123"
    assert results[0]["title"] == "TMKOC Ep 124 Jethalal"


def test_scan_from_url_extracts_clips_and_deletes_source(tmp_path) -> None:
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

    downloads_dir = tmp_path / "downloads"
    downloads_dir.mkdir()
    downloaded_file = downloads_dir / "yt_sample.mp4"
    _create_synthetic_video(downloaded_file, fps=10, seconds=6)

    with patch(
        "src.pipeline.download_video_url",
        return_value=(
            downloaded_file,
            {
                "id": "yt_sample",
                "title": "TMKOC Ep 500",
                "channel": "Sony SAB",
                "webpage_url": "https://www.youtube.com/watch?v=yt_sample",
            },
        ),
    ):
        res = scan_and_extract_from_url(
            db=db,
            character_slug="jethalal",
            url="https://www.youtube.com/watch?v=yt_sample",
            delete_after_scan=True,
            embedder=embedder,
            library_dir=tmp_path / "library",
            downloads_dir=downloads_dir,
        )

    assert res["seconds_matched"] == 2
    assert res["deleted_source"] is True
    assert not downloaded_file.exists()

    rows = db.search_appearances(character_slug="jethalal")
    assert len(rows) == 2
    for r in rows:
        assert Path(r["clip_path"]).exists()
        assert Path(r["frame_path"]).exists()


def test_search_and_download_text_uses_top_match(tmp_path) -> None:
    downloaded_file = tmp_path / "downloads" / "vid1.mp4"
    downloaded_file.parent.mkdir(parents=True, exist_ok=True)
    _create_synthetic_video(downloaded_file, fps=10, seconds=2)

    with (
        patch(
            "src.video.downloader.search_youtube",
            return_value=[
                {
                    "id": "vid1",
                    "title": "Sample Episode 1",
                    "channel": "Official",
                    "duration": 120,
                    "url": "https://www.youtube.com/watch?v=vid1",
                }
            ],
        ) as mock_search,
        patch(
            "src.video.downloader.download_video_url",
            return_value=(
                downloaded_file,
                {
                    "id": "vid1",
                    "title": "Sample Episode 1",
                    "channel": "Official",
                    "webpage_url": "https://www.youtube.com/watch?v=vid1",
                },
            ),
        ) as mock_dl,
    ):
        path, meta = search_and_download_text("Sample Episode 1", dest_dir=tmp_path / "downloads")

    mock_search.assert_called_once_with("Sample Episode 1", max_results=1)
    mock_dl.assert_called_once_with(
        url="https://www.youtube.com/watch?v=vid1", dest_dir=tmp_path / "downloads"
    )
    assert path == downloaded_file
    assert meta["title"] == "Sample Episode 1"
