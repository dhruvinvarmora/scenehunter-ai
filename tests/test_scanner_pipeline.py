"""End-to-end tests for enroll -> frame-by-frame scan -> clip & frame extraction."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import cv2
import numpy as np

from src.ai.embedder import DetectedFace
from src.pipeline import enroll_character, scan_and_extract_video
from src.storage.database import Database
from src.video.metadata import probe_video_stream


class MockFaceEmbedder:
    """Deterministic embedder matching bright green patches as the target character."""

    def __init__(self) -> None:
        self.target_vec = np.zeros(512, dtype=np.float32)
        self.target_vec[0] = 1.0
        self.other_vec = np.zeros(512, dtype=np.float32)
        self.other_vec[1] = 1.0

    def extract_reference_embedding(self, image_path: Path | str) -> np.ndarray:
        return self.target_vec.copy()

    def detect_and_embed(self, image_bgr: np.ndarray) -> list[DetectedFace]:
        mean_green = float(image_bgr[:, :, 1].mean())
        mean_red = float(image_bgr[:, :, 2].mean())
        if mean_green > 150 and mean_red < 80:
            return [
                DetectedFace(
                    bbox=[100.0, 60.0, 260.0, 220.0],
                    det_score=0.99,
                    landmarks=np.zeros((5, 2), dtype=np.float32),
                    embedding=self.target_vec.copy(),
                )
            ]
        return []


def _create_synthetic_video(out_path: Path, fps: int = 10, seconds: int = 6) -> None:
    """Create a 6-second MP4 with silent audio where seconds 1 and 4 contain the target."""
    raw_avi = out_path.with_suffix(".avi")
    writer = cv2.VideoWriter(
        str(raw_avi), cv2.VideoWriter_fourcc(*"MJPG"), fps, (640, 360)
    )
    for sec in range(seconds):
        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        if sec in (1, 4):
            frame[:, :, 1] = 220  # Bright green = target character present
        else:
            frame[:, :, 0] = 30
        for _ in range(fps):
            writer.write(frame)
    writer.release()

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_avi),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-shortest",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(out_path),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    raw_avi.unlink(missing_ok=True)


def test_full_scan_and_extraction_pipeline(tmp_path) -> None:
    db = Database(tmp_path / "lib.db")
    ref_img = tmp_path / "jethalal_ref.jpg"
    cv2.imwrite(str(ref_img), np.zeros((120, 120, 3), dtype=np.uint8))

    embedder = MockFaceEmbedder()
    char = enroll_character(
        db=db,
        name="Jethalal",
        reference_image_path=ref_img,
        embedder=embedder,
        references_dir=tmp_path / "refs",
    )
    assert char["slug"] == "jethalal"

    video_path = tmp_path / "TMKOC - Ep 124 - Test.mp4"
    _create_synthetic_video(video_path, fps=10, seconds=6)

    result = scan_and_extract_video(
        db=db,
        character_slug="jethalal",
        video_path=video_path,
        embedder=embedder,
        library_dir=tmp_path / "library",
        frame_accurate=True,
        save_all_frames=True,
    )
    assert result["seconds_matched"] == 2

    rows = db.search_appearances(character_slug="jethalal")
    assert [r["second_offset"] for r in rows] == [1, 4]

    for row in rows:
        clip = Path(row["clip_path"])
        frame = Path(row["frame_path"])
        meta = Path(row["meta_path"])
        assert clip.exists()
        assert frame.exists()
        assert meta.exists()
        assert len(row["all_frames"]) == 10  # 10 fps, save_all_frames=True

        # Verify folder organization: library/show/character/Episode_NNNN/scene/HH-MM-SS/
        assert clip.parent.parent.name == row["scene_id"]
        assert clip.parent.parent.parent.name == f"Episode_{row['episode_number']}"
        assert clip.parent.parent.parent.parent.name == "jethalal"
        assert clip.parent.parent.parent.parent.parent.name == "tmkoc"

        _, _, dur, _, _ = probe_video_stream(clip)
        assert 0.8 <= dur <= 1.2

        meta_json = json.loads(meta.read_text(encoding="utf-8"))
        assert meta_json["second_offset"] == row["second_offset"]
        assert meta_json["episode_number"] == "0124"
