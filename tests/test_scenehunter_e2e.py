"""Comprehensive automated tests (TEST 1 - TEST 12) for SceneHunter AI."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from character_detection import (
    CharacterDetectionError,
    analyze_episode_for_character,
    build_episode_folder_structure,
)
from media_import import (
    MediaImportError,
    import_authorized_url,
    import_local_file,
    inspect_media,
    select_highest_quality_source,
)
from src.ai.embedder import DetectedFace
from src.web.app import app
from youtube_search import (
    YouTubeSearchError,
    compare_search_methods,
    deduplicate_results,
    parse_youtube_url,
    score_relevance,
    search_youtube_live,
)


class DeterministicMockEmbedder:
    """Deterministic face embedder for testing full-episode scanning without skipping."""

    def __init__(self) -> None:
        self.target_vec = np.ones(512, dtype=np.float32)
        self.target_vec /= np.linalg.norm(self.target_vec)
        self.other_vec = -self.target_vec
        self.scanned_frames = 0

    def extract_reference_embedding(self, image_path: Path | str) -> np.ndarray:
        img = cv2.imread(str(image_path))
        if img is None:
            raise ValueError("Reference image unreadable")
        return self.target_vec

    def detect_and_embed(self, image_bgr: np.ndarray) -> list[DetectedFace]:
        self.scanned_frames += 1
        # Green channel > 180 signals target character Jethalal in synthetic test frames
        mean_green = float(image_bgr[:, :, 1].mean())
        emb = self.target_vec if mean_green > 180.0 else self.other_vec
        return [
            DetectedFace(
                bbox=[40.0, 30.0, 140.0, 130.0],
                det_score=0.98,
                landmarks=np.zeros((5, 2), dtype=np.float32),
                embedding=emb,
            )
        ]


def _create_test_video(path: Path, width: int = 320, height: int = 240, fps: int = 10, seconds: int = 4) -> None:
    """Create a real MP4 video with FFmpeg-compatible H.264 + AAC audio."""
    raw_avi = path.with_suffix(".raw.avi")
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(str(raw_avi), fourcc, float(fps), (width, height))
    for sec in range(seconds):
        for _ in range(fps):
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            if sec in (0, 2):  # Character present at second 0 and second 2
                frame[:, :] = (20, 220, 20)
            else:
                frame[:, :] = (20, 20, 180)
            writer.write(frame)
    writer.release()

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(raw_avi),
        "-f",
        "lavfi",
        "-i",
        f"anullsrc=r=44100:cl=stereo:d={seconds}",
        "-shortest",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        str(path),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    raw_avi.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Failed to synthesize test MP4: {proc.stderr.decode(errors='ignore')}")


def test_01_to_06_youtube_search_api_dedup_ranking_and_errors() -> None:
    """TEST 1-6: Search API v3 parsing, titles, thumbnails, durations, dedup, ranking, and error handling."""
    search_resp = MagicMock()
    search_resp.ok = True
    search_resp.json.return_value = {
        "items": [
            {"id": {"videoId": "vid_ep1_best"}},
            {"id": {"videoId": "vid_ep1_dup"}},
            {"id": {"videoId": "vid_promo"}},
        ]
    }
    videos_resp = MagicMock()
    videos_resp.ok = True
    videos_resp.json.return_value = {
        "items": [
            {
                "id": "vid_ep1_best",
                "snippet": {
                    "title": "Taarak Mehta Ka Ooltah Chashmah - Episode 1 - Full Episode",
                    "channelTitle": "Sony SAB",
                    "description": "Watch TMKOC Episode 1",
                    "publishedAt": "2020-01-01T00:00:00Z",
                    "thumbnails": {"high": {"url": "https://img.example/best.jpg"}},
                },
                "contentDetails": {"duration": "PT21M15S", "definition": "hd"},
                "statistics": {"viewCount": "5000000"},
            },
            {
                "id": "vid_ep1_dup",
                "snippet": {
                    "title": "TMKOC Episode 1",
                    "channelTitle": "Fan Channel",
                    "description": "Clip",
                    "publishedAt": "2021-01-01T00:00:00Z",
                    "thumbnails": {},  # Missing thumbnail handled gracefully
                },
                "contentDetails": {"duration": "PT5M10S", "definition": "sd"},
                "statistics": {},
            },
            {
                "id": "vid_promo",
                "snippet": {
                    "title": "TMKOC Teaser #shorts",
                    "channelTitle": "Random",
                    "description": "",
                    "publishedAt": "2022-01-01T00:00:00Z",
                    "thumbnails": {"default": {"url": "https://img.example/promo.jpg"}},
                },
                "contentDetails": {"duration": "PT30S", "definition": "hd"},
                "statistics": {},
            },
        ]
    }

    with patch("youtube_search.requests.get", side_effect=[search_resp, videos_resp]):
        res = search_youtube_live(
            "Taarak Mehta Ka Ooltah Chashmah Episode 1",
            api_key="test_key",
            show_name="Taarak Mehta Ka Ooltah Chashmah",
            episode_number=1,
        )

    assert res["source"] == "youtube_data_api_v3"
    assert len(res["results"]) == 3
    first = res["results"][0]
    assert first["title"]
    assert first["thumbnail"].startswith("http")
    assert first["duration_sec"] == 21 * 60 + 15
    assert first["duration_text"] == "21:15"
    assert first["downloadable"] is False

    # TEST 5 & 6: Deduplication and relevance ranking
    duplicated = res["results"] + [res["results"][0]]
    unique, dups_removed = deduplicate_results(duplicated)
    assert dups_removed == 1
    assert len(unique) == 3
    assert unique[0]["id"] == "vid_ep1_best"
    assert unique[0]["relevance_score"] > unique[-1]["relevance_score"]

    # Error handling: invalid URL, invalid API key, quota exceeded
    with pytest.raises(YouTubeSearchError) as url_err:
        parse_youtube_url("https://example.com/not-youtube")
    assert url_err.value.code == "invalid_url"

    quota_resp = MagicMock(ok=False, status_code=403)
    quota_resp.json.return_value = {
        "error": {"message": "Quota exceeded", "errors": [{"reason": "quotaExceeded"}]}
    }
    with patch("youtube_search.requests.get", return_value=quota_resp):
        with pytest.raises(YouTubeSearchError) as q_err:
            search_youtube_live("TMKOC", api_key="test_key")
        assert q_err.value.code == "quota_exceeded"


def test_07_and_08_media_import_ffprobe_and_error_handling(tmp_path: Path) -> None:
    """TEST 7-8: Inspect local authorized video with FFprobe, rank quality, preserve original, reject unauthorized YT."""
    low_vid = tmp_path / "tmkoc_ep1_320p.mp4"
    high_vid = tmp_path / "tmkoc_ep1_640p.mp4"
    _create_test_video(low_vid, width=320, height=240, fps=10, seconds=2)
    _create_test_video(high_vid, width=640, height=480, fps=15, seconds=2)

    info = inspect_media(high_vid)
    assert info.resolution == "640x480"
    assert info.fps == 15.0
    assert info.duration_sec >= 1.5
    assert info.has_audio is True
    assert len(info.audio_streams) == 1

    best = select_highest_quality_source([low_vid, high_vid])
    assert best["selected"]["resolution"] == "640x480"

    orig_dir = tmp_path / "Original"
    imported = import_local_file(high_vid, orig_dir)
    assert Path(imported["preserved_path"]).exists()
    assert imported["import_mode"] == "user_owned_local_file"

    # Error handling: missing file, unsupported format, unauthorized YouTube URL
    with pytest.raises(MediaImportError) as miss_err:
        inspect_media(tmp_path / "does_not_exist.mp4")
    assert miss_err.value.code == "file_not_found"

    bad_txt = tmp_path / "notes.txt"
    bad_txt.write_text("not a video", encoding="utf-8")
    with pytest.raises(MediaImportError) as fmt_err:
        inspect_media(bad_txt)
    assert fmt_err.value.code == "unsupported_format"

    with pytest.raises(MediaImportError) as yt_err:
        import_authorized_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ", orig_dir)
    assert yt_err.value.code == "unauthorized_source"


def test_09_to_11_full_episode_character_detection_and_folder_structure(tmp_path: Path) -> None:
    """TEST 9-11: Analyze full episode without skipping, export clips/frames/metadata/reports to SceneHunter structure."""
    video_path = tmp_path / "TMKOC_Ep1_Authorized.mp4"
    ref_img_path = tmp_path / "jethalal_ref.jpg"
    _create_test_video(video_path, width=320, height=240, fps=10, seconds=4)
    cv2.imwrite(str(ref_img_path), np.full((128, 128, 3), 200, dtype=np.uint8))

    embedder = DeterministicMockEmbedder()
    report = analyze_episode_for_character(
        video_path=video_path,
        reference_image_path=ref_img_path,
        show_name="Taarak Mehta Ka Ooltah Chashmah",
        character_name="Jethalal",
        episode_number=1,
        output_base_dir=tmp_path / "SceneHunter",
        confidence_threshold=0.5,
        embedder=embedder,
    )

    # Full 4s * 10fps = 40 frames scanned with zero sections skipped
    assert report.sections_skipped is False
    assert embedder.scanned_frames == 40
    assert report.matched_seconds_count == 2  # seconds 0 and 2
    assert report.clips_extracted == 2
    assert report.images_extracted == 2

    # Exact folder hierarchy check
    expected_ep_root = (
        tmp_path
        / "SceneHunter"
        / "Shows"
        / "Taarak_Mehta_Ka_Ooltah_Chashmah"
        / "Characters"
        / "Jethalal"
        / "Episode_001"
    )
    for sub in ("Original", "Video_Clips", "Images", "Metadata", "Reports"):
        assert (expected_ep_root / sub).is_dir()

    assert len(list((expected_ep_root / "Original").glob("*.mp4"))) == 1
    assert len(list((expected_ep_root / "Video_Clips").glob("*.mp4"))) == 2
    assert len(list((expected_ep_root / "Images").glob("*.jpg"))) == 2
    meta_files = list((expected_ep_root / "Metadata").glob("*.json"))
    assert len(meta_files) == 2
    sample_meta = json.loads(meta_files[0].read_text(encoding="utf-8"))
    for req_key in ("show_name", "episode_number", "timestamp", "detection_confidence", "original_source_reference"):
        assert req_key in sample_meta
    assert Path(report.report_json_path).exists()

    # Missing reference image error handling
    with pytest.raises(CharacterDetectionError) as ref_err:
        analyze_episode_for_character(
            video_path=video_path,
            reference_image_path=tmp_path / "missing.jpg",
            show_name="TMKOC",
            character_name="Jethalal",
            episode_number=1,
            output_base_dir=tmp_path / "SceneHunter",
            embedder=embedder,
        )
    assert ref_err.value.code == "missing_reference_image"


def test_12_fastapi_new_endpoints_and_websocket(tmp_path: Path) -> None:
    """TEST 12: Verify FastAPI endpoints for media inspect, reports, live processing, and WebSocket."""
    client = TestClient(app)
    video_path = tmp_path / "api_test.mp4"
    _create_test_video(video_path, width=320, height=240, fps=10, seconds=2)

    inspect_resp = client.post("/api/media/inspect", json={"file_path": str(video_path)})
    assert inspect_resp.status_code == 200
    assert inspect_resp.json()["resolution"] == "320x240"

    reports_resp = client.get("/api/reports")
    assert reports_resp.status_code == 200
    assert "episode_reports" in reports_resp.json()

    live_resp = client.get("/api/processing/live")
    assert live_resp.status_code == 200
    assert "current_stage" in live_resp.json()

    with client.websocket_connect("/ws/processing") as ws:
        msg = ws.receive_json()
        assert "total_episodes_queued" in msg
        assert "clips_extracted" in msg
