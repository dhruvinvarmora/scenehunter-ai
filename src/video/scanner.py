"""Frame-by-frame character appearance scanner with short-term IoU tracking."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from src.ai.embedder import DetectedFace, FaceEmbedderProtocol, cosine_similarity
from src.config import format_hms, settings
from src.video.scene_detector import SceneSegment, find_scene_for_second


def _bbox_iou(box_a: list[float], box_b: list[float]) -> float:
    x1 = max(box_a[0], box_b[0])
    y1 = max(box_a[1], box_b[1])
    x2 = min(box_a[2], box_b[2])
    y2 = min(box_a[3], box_b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_a = max(0.0, box_a[2] - box_a[0]) * max(0.0, box_a[3] - box_a[1])
    area_b = max(0.0, box_b[2] - box_b[0]) * max(0.0, box_b[3] - box_b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


@dataclass
class FrameHit:
    """A single frame where the target character was detected."""

    frame_idx: int
    timestamp_sec: float
    confidence: float
    bbox: list[float]
    frame_bgr: np.ndarray


@dataclass
class SecondAppearance:
    """Aggregated character appearance for a single 1-second bucket."""

    second_offset: int
    timestamp_hms: str
    scene_id: str
    max_confidence: float
    best_frame_idx: int
    best_bbox: list[float]
    best_frame_bgr: np.ndarray
    hits: list[FrameHit] = field(default_factory=list)


def scan_video_frame_by_frame(
    video_path: Path | str,
    target_embedding: np.ndarray,
    embedder: FaceEmbedderProtocol,
    scenes: list[SceneSegment],
    similarity_threshold: float | None = None,
    tracker_max_gap: int | None = None,
    frame_stride: int | None = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> list[SecondAppearance]:
    """Scan a video end-to-end and group target character hits by second."""
    thresh = (
        similarity_threshold
        if similarity_threshold is not None
        else settings.similarity_threshold
    )
    max_gap = (
        tracker_max_gap
        if tracker_max_gap is not None
        else settings.tracker_max_gap_frames
    )
    stride = max(1, frame_stride if frame_stride is not None else settings.scan_frame_stride)

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Unable to open video: {video_path}")

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
    if fps <= 0:
        fps = 25.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    # Guarantee at least 1 sample per second so no 1-second appearance is skipped
    stride = min(stride, max(1, int(round(fps))))

    buckets: dict[int, list[FrameHit]] = {}
    last_track_bbox: Optional[list[float]] = None
    last_track_frame: int = -9999

    workers = max(2, min(os.cpu_count() or 4, 12))
    frame_idx = 0
    batch: list[tuple[int, np.ndarray]] = []
    batch_size = max(32, workers * 8)

    def _flush_batch(pool: ThreadPoolExecutor) -> None:
        nonlocal last_track_bbox, last_track_frame
        if not batch:
            return
        frames_only = [b[1] for b in batch]
        all_faces = list(pool.map(embedder.detect_and_embed, frames_only))
        for (b_idx, b_frame), faces in zip(batch, all_faces):
            best_hit: Optional[tuple[float, DetectedFace]] = None
            for face in faces:
                sim = cosine_similarity(target_embedding, face.embedding)
                effective_thresh = thresh
                # Allow slight similarity dip if tracking the same face across consecutive frames
                if (
                    last_track_bbox is not None
                    and (b_idx - last_track_frame) <= max_gap
                    and _bbox_iou(last_track_bbox, face.bbox) >= 0.35
                ):
                    effective_thresh = max(0.25, thresh - 0.08)

                if sim >= effective_thresh:
                    if best_hit is None or sim > best_hit[0]:
                        best_hit = (sim, face)

            if best_hit is not None:
                sim, face = best_hit
                last_track_bbox = face.bbox
                last_track_frame = b_idx
                ts_sec = b_idx / fps
                sec_bucket = int(ts_sec)
                buckets.setdefault(sec_bucket, []).append(
                    FrameHit(
                        frame_idx=b_idx,
                        timestamp_sec=ts_sec,
                        confidence=sim,
                        bbox=face.bbox,
                        frame_bgr=b_frame,
                    )
                )
        batch.clear()

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            while True:
                if frame_idx % stride != 0:
                    if not cap.grab():
                        break
                    frame_idx += 1
                    if progress_cb and total_frames > 0 and frame_idx % 25 == 0:
                        progress_cb(frame_idx, total_frames)
                    continue

                ok, frame_bgr = cap.read()
                if not ok:
                    break

                batch.append((frame_idx, frame_bgr))
                if len(batch) >= batch_size:
                    _flush_batch(pool)

                frame_idx += 1
                if progress_cb and total_frames > 0 and frame_idx % 25 == 0:
                    progress_cb(frame_idx, total_frames)
            _flush_batch(pool)
    finally:
        cap.release()

    if progress_cb and total_frames > 0:
        progress_cb(total_frames, total_frames)

    appearances: list[SecondAppearance] = []
    for sec in sorted(buckets.keys()):
        hits = buckets[sec]
        best = max(hits, key=lambda h: h.confidence)
        appearances.append(
            SecondAppearance(
                second_offset=sec,
                timestamp_hms=format_hms(sec, for_filename=False),
                scene_id=find_scene_for_second(scenes, sec),
                max_confidence=best.confidence,
                best_frame_idx=best.frame_idx,
                best_bbox=best.bbox,
                best_frame_bgr=best.frame_bgr,
                hits=hits,
            )
        )
    return appearances
