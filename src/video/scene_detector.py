"""Scene boundary detection using PySceneDetect."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from scenedetect import ContentDetector, SceneManager, open_video


@dataclass
class SceneSegment:
    """A numbered scene interval within a source video."""

    scene_id: str
    start_sec: float
    end_sec: float


def detect_scenes(
    video_path: Path | str, threshold: float = 27.0, frame_skip: int = 12
) -> list[SceneSegment]:
    """Detect shot/scene boundaries in a video and return numbered scenes."""
    video = open_video(str(video_path))
    scene_manager = SceneManager()
    scene_manager.add_detector(ContentDetector(threshold=threshold))
    scene_manager.detect_scenes(video, frame_skip=frame_skip, show_progress=False)
    scene_list = scene_manager.get_scene_list()

    if not scene_list:
        duration = video.duration.get_seconds() if video.duration else 0.0
        return [SceneSegment(scene_id="scene_001", start_sec=0.0, end_sec=max(duration, 1.0))]

    segments: list[SceneSegment] = []
    for idx, (start_time, end_time) in enumerate(scene_list, start=1):
        segments.append(
            SceneSegment(
                scene_id=f"scene_{idx:03d}",
                start_sec=float(start_time.get_seconds()),
                end_sec=float(end_time.get_seconds()),
            )
        )
    return segments


def find_scene_for_second(scenes: list[SceneSegment], second_offset: int) -> str:
    """Resolve which scene_id contains the given second offset."""
    mid = second_offset + 0.5
    for seg in scenes:
        if seg.start_sec <= mid < seg.end_sec:
            return seg.scene_id
    return scenes[-1].scene_id if scenes else "scene_001"
