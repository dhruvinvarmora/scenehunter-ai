"""ONNX-based SCRFD face detector and ArcFace 512-d face embedder."""

from __future__ import annotations

import os
import site
import sys
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np


def _register_nvidia_dll_dirs() -> None:
    """Register pip-installed NVIDIA CUDA/cuDNN DLL folders on Windows."""
    if sys.platform != "win32":
        return
    roots: list[Path] = []
    for getter in (site.getusersitepackages, site.getsitepackages):
        try:
            res = getter()
            if isinstance(res, str):
                roots.append(Path(res))
            elif isinstance(res, list):
                roots.extend(Path(p) for p in res)
        except Exception:
            pass
    added: list[str] = []
    for root in roots:
        nvidia_dir = root / "nvidia"
        if not nvidia_dir.exists():
            continue
        for pattern in ("*/bin", "*/bin/x86_64"):
            for bin_dir in nvidia_dir.glob(pattern):
                if bin_dir.is_dir():
                    bstr = str(bin_dir)
                    if bstr in added:
                        continue
                    try:
                        os.add_dll_directory(bstr)
                    except Exception:
                        pass
                    added.append(bstr)
    if added:
        existing = os.environ.get("PATH", "")
        os.environ["PATH"] = os.pathsep.join(added + ([existing] if existing else []))


_register_nvidia_dll_dirs()

import onnxruntime as ort

if hasattr(ort, "preload_dlls"):
    try:
        ort.preload_dlls()
    except Exception:
        pass

from src.config import settings

BUFFALO_L_URL = (
    "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"
)

# Standard 112x112 ArcFace 5-point alignment reference coordinates
ARCFACE_DST = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=np.float32,
)


@dataclass
class DetectedFace:
    """A single detected face with bounding box, landmarks, score, and embedding."""

    bbox: list[float]  # [x1, y1, x2, y2] in original image pixels
    det_score: float
    landmarks: np.ndarray  # shape (5, 2)
    embedding: np.ndarray  # L2-normalized shape (512,)


class FaceEmbedderProtocol(Protocol):
    """Protocol for face detection + embedding backends (allows test doubles)."""

    def detect_and_embed(self, image_bgr: np.ndarray) -> list[DetectedFace]:
        ...

    def extract_reference_embedding(self, image_path: Path | str) -> np.ndarray:
        ...


def cosine_similarity(emb_a: np.ndarray, emb_b: np.ndarray) -> float:
    """Compute cosine similarity between two L2-normalized vectors."""
    a = np.asarray(emb_a, dtype=np.float32)
    b = np.asarray(emb_b, dtype=np.float32)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0.0:
        return 0.0
    return float(np.dot(a, b) / denom)


def _nms(boxes: np.ndarray, scores: np.ndarray, iou_thresh: float = 0.4) -> list[int]:
    """Greedy Non-Maximum Suppression."""
    if len(boxes) == 0:
        return []
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = (x2 - x1 + 1.0) * (y2 - y1 + 1.0)
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        w = np.maximum(0.0, xx2 - xx1 + 1.0)
        h = np.maximum(0.0, yy2 - yy1 + 1.0)
        inter = w * h
        ovr = inter / (areas[i] + areas[order[1:]] - inter + 1e-6)
        inds = np.where(ovr <= iou_thresh)[0]
        order = order[inds + 1]
    return keep


def ensure_buffalo_models(models_dir: Path | None = None) -> tuple[Path, Path]:
    """Ensure det_10g.onnx and w600k_r50.onnx exist locally, downloading if needed."""
    root = (models_dir or settings.models_dir) / "buffalo_l"
    det_path = root / "det_10g.onnx"
    rec_path = root / "w600k_r50.onnx"
    if det_path.exists() and rec_path.exists():
        return det_path, rec_path

    root.mkdir(parents=True, exist_ok=True)
    zip_path = root / "buffalo_l.zip"
    if not zip_path.exists():
        urllib.request.urlretrieve(BUFFALO_L_URL, str(zip_path))

    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.namelist():
            name = Path(member).name
            if name in ("det_10g.onnx", "w600k_r50.onnx"):
                with zf.open(member) as src, open(root / name, "wb") as dst:
                    dst.write(src.read())

    if not det_path.exists() or not rec_path.exists():
        raise FileNotFoundError("Failed to extract det_10g.onnx and w600k_r50.onnx")
    return det_path, rec_path


class SCRFDArcFaceEmbedder:
    """ONNX Runtime face detector (SCRFD 10G) + embedder (ArcFace R50)."""

    def __init__(
        self,
        models_dir: Path | None = None,
        det_thresh: float = 0.45,
        input_size: tuple[int, int] = (640, 640),
    ) -> None:
        ort.set_default_logger_severity(3)
        det_path, rec_path = ensure_buffalo_models(models_dir)
        providers = ["CPUExecutionProvider"]
        avail = ort.get_available_providers()
        if "CUDAExecutionProvider" in avail:
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]

        cpu_count = os.cpu_count() or 4
        sess_opts = ort.SessionOptions()
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        sess_opts.execution_mode = ort.ExecutionMode.ORT_PARALLEL
        sess_opts.intra_op_num_threads = max(2, cpu_count)
        sess_opts.inter_op_num_threads = max(1, min(4, cpu_count // 2))

        self.det_session = ort.InferenceSession(
            str(det_path), sess_options=sess_opts, providers=providers
        )
        self.rec_session = ort.InferenceSession(
            str(rec_path), sess_options=sess_opts, providers=providers
        )
        self.det_input_name = self.det_session.get_inputs()[0].name
        self.rec_input_name = self.rec_session.get_inputs()[0].name
        self.det_thresh = det_thresh
        self.input_size = input_size
        self._feat_strides = [8, 16, 32]
        self._num_anchors = 2
        self._anchor_cache: dict[tuple[int, int, int], np.ndarray] = {}

    def _get_anchors(self, height: int, width: int, stride: int) -> np.ndarray:
        key = (height, width, stride)
        if key not in self._anchor_cache:
            shift_x = np.arange(0, width) * stride
            shift_y = np.arange(0, height) * stride
            xv, yv = np.meshgrid(shift_x, shift_y)
            centers = np.stack([xv, yv], axis=-1).reshape(-1, 2)
            centers = np.stack([centers] * self._num_anchors, axis=1).reshape(-1, 2)
            self._anchor_cache[key] = centers.astype(np.float32)
        return self._anchor_cache[key]

    def _detect_faces_raw(
        self, image_bgr: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        orig_h, orig_w = image_bgr.shape[:2]
        in_w, in_h = self.input_size
        im_ratio = orig_h / orig_w
        model_ratio = in_h / in_w
        if im_ratio > model_ratio:
            new_h = in_h
            new_w = int(new_h / im_ratio)
        else:
            new_w = in_w
            new_h = int(new_w * im_ratio)
        det_scale = new_h / float(orig_h)
        resized = cv2.resize(image_bgr, (new_w, new_h))
        padded = np.zeros((in_h, in_w, 3), dtype=np.uint8)
        padded[:new_h, :new_w, :] = resized

        blob = cv2.dnn.blobFromImage(
            padded, 1.0 / 128.0, (in_w, in_h), (127.5, 127.5, 127.5), swapRB=True
        )
        outputs = self.det_session.run(None, {self.det_input_name: blob})

        fmc = len(self._feat_strides)
        scores_list, bboxes_list, kpss_list = [], [], []
        for idx, stride in enumerate(self._feat_strides):
            scores = outputs[idx].reshape(-1)
            bbox_preds = outputs[idx + fmc].reshape(-1, 4) * stride
            kps_preds = outputs[idx + fmc * 2].reshape(-1, 10) * stride

            feat_h = in_h // stride
            feat_w = in_w // stride
            anchors = self._get_anchors(feat_h, feat_w, stride)

            pos_inds = np.where(scores >= self.det_thresh)[0]
            if pos_inds.size == 0:
                continue

            pos_scores = scores[pos_inds]
            pos_anchors = anchors[pos_inds]
            pos_bbox = bbox_preds[pos_inds]
            pos_kps = kps_preds[pos_inds]

            x1 = pos_anchors[:, 0] - pos_bbox[:, 0]
            y1 = pos_anchors[:, 1] - pos_bbox[:, 1]
            x2 = pos_anchors[:, 0] + pos_bbox[:, 2]
            y2 = pos_anchors[:, 1] + pos_bbox[:, 3]
            boxes = np.stack([x1, y1, x2, y2], axis=-1) / det_scale

            kps = np.zeros((len(pos_inds), 5, 2), dtype=np.float32)
            for k in range(5):
                kps[:, k, 0] = (pos_anchors[:, 0] + pos_kps[:, k * 2]) / det_scale
                kps[:, k, 1] = (pos_anchors[:, 1] + pos_kps[:, k * 2 + 1]) / det_scale

            scores_list.append(pos_scores)
            bboxes_list.append(boxes)
            kpss_list.append(kps)

        if not scores_list:
            return (
                np.empty((0, 4), dtype=np.float32),
                np.empty((0,), dtype=np.float32),
                np.empty((0, 5, 2), dtype=np.float32),
            )

        all_boxes = np.vstack(bboxes_list)
        all_scores = np.concatenate(scores_list)
        all_kps = np.vstack(kpss_list)

        keep = _nms(all_boxes, all_scores, iou_thresh=0.4)
        return all_boxes[keep], all_scores[keep], all_kps[keep]

    def _align_and_embed(
        self, image_bgr: np.ndarray, landmarks: np.ndarray
    ) -> np.ndarray:
        tform, _ = cv2.estimateAffinePartial2D(
            landmarks.astype(np.float32), ARCFACE_DST, method=cv2.LMEDS
        )
        if tform is None:
            aligned = cv2.resize(image_bgr, (112, 112))
        else:
            aligned = cv2.warpAffine(image_bgr, tform, (112, 112), borderValue=0.0)

        blob = cv2.dnn.blobFromImage(
            aligned, 1.0 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True
        )
        feat = self.rec_session.run(None, {self.rec_input_name: blob})[0][0]
        norm = np.linalg.norm(feat)
        if norm > 0:
            feat = feat / norm
        return feat.astype(np.float32)

    def detect_and_embed(self, image_bgr: np.ndarray) -> list[DetectedFace]:
        """Detect all faces in a BGR image and compute their 512-d embeddings."""
        boxes, scores, kpss = self._detect_faces_raw(image_bgr)
        faces: list[DetectedFace] = []
        for box, score, kps in zip(boxes, scores, kpss):
            emb = self._align_and_embed(image_bgr, kps)
            faces.append(
                DetectedFace(
                    bbox=[float(v) for v in box],
                    det_score=float(score),
                    landmarks=kps,
                    embedding=emb,
                )
            )
        return faces

    def extract_reference_embedding(self, image_path: Path | str) -> np.ndarray:
        """Load a reference image and extract the primary (largest) face embedding."""
        img = cv2.imread(str(image_path))
        if img is None:
            raise ValueError(f"Could not read reference image: {image_path}")
        faces = self.detect_and_embed(img)
        if not faces:
            raise ValueError(f"No face detected in reference image: {image_path}")
        largest = max(
            faces,
            key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]),
        )
        return largest.embedding


_DEFAULT_EMBEDDER: SCRFDArcFaceEmbedder | None = None


def get_default_embedder() -> SCRFDArcFaceEmbedder:
    """Return a cached singleton SCRFDArcFaceEmbedder to avoid reloading ONNX models."""
    global _DEFAULT_EMBEDDER
    if _DEFAULT_EMBEDDER is None:
        _DEFAULT_EMBEDDER = SCRFDArcFaceEmbedder()
    return _DEFAULT_EMBEDDER
