"""
RelatiV Dynamic Framing: Stage S3 - Face Detection, Tracking & Landmarks.
Uses YuNet (cv2.FaceDetectorYN) for face detection, Kalman/IoU tracker for association,
and MediaPipe FaceMesh for Mouth Aspect Ratio (MAR) extraction.
Outputs tracks.json to workdir.
"""

from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional
import math
import json
import cv2
import numpy as np

try:
    import mediapipe as mp
    MEDIAPIPE_AVAILABLE = True
except ImportError:
    mp = None
    MEDIAPIPE_AVAILABLE = False

from .config import compute_config_hash, get_library_versions


class Track:
    def __init__(self, track_id: int, init_box: List[float], init_t: float, init_score: float, init_mar: float, init_hist: Optional[np.ndarray] = None):
        self.track_id = track_id
        self.box = list(init_box)  # [x, y, w, h]
        self.cx = init_box[0] + init_box[2] / 2.0
        self.cy = init_box[1] + init_box[3] / 2.0
        self.w = init_box[2]
        self.h = init_box[3]
        self.vx = 0.0
        self.vy = 0.0
        self.last_seen_t = init_t
        self.start_t = init_t
        self.hist = init_hist
        self.samples: List[Dict[str, Any]] = [
            {"t": round(init_t, 4), "box": [round(v, 2) for v in init_box], "score": round(init_score, 3), "mar": round(init_mar, 4)}
        ]

    def predict(self, dt: float):
        self.cx += self.vx * dt
        self.cy += self.vy * dt
        self.box = [self.cx - self.w / 2.0, self.cy - self.h / 2.0, self.w, self.h]

    def update(self, det_box: List[float], t: float, score: float, mar: float, dt: float, hist: Optional[np.ndarray] = None):
        det_cx = det_box[0] + det_box[2] / 2.0
        det_cy = det_box[1] + det_box[3] / 2.0

        if dt > 0:
            inst_vx = (det_cx - self.cx) / dt
            inst_vy = (det_cy - self.cy) / dt
            self.vx = 0.7 * self.vx + 0.3 * inst_vx
            self.vy = 0.7 * self.vy + 0.3 * inst_vy

        self.cx = det_cx
        self.cy = det_cy
        self.w = det_box[2]
        self.h = det_box[3]
        self.box = list(det_box)
        self.last_seen_t = t
        if hist is not None:
            if self.hist is None:
                self.hist = hist
            else:
                self.hist = 0.8 * self.hist + 0.2 * hist
        self.samples.append({
            "t": round(t, 4),
            "box": [round(v, 2) for v in det_box],
            "score": round(score, 3),
            "mar": round(mar, 4)
        })

    def hold(self, t: float):
        # Sample held position during gap
        self.samples.append({
            "t": round(t, 4),
            "box": [round(v, 2) for v in self.box],
            "score": 0.0,
            "mar": 0.0
        })


def optical_flow_delta(points, moved, status):
    """Median motion for OpenCV's (N, 1, 2) point arrays."""
    valid = (moved - points).reshape(-1, 2)[status.ravel() == 1]
    return np.median(valid, axis=0)


def compute_hsv_hist(face_crop: np.ndarray) -> Optional[np.ndarray]:
    """Computes a normalized 2D HSV (H-S) histogram for appearance similarity."""
    if face_crop is None or face_crop.shape[0] < 8 or face_crop.shape[1] < 8:
        return None
    try:
        hsv = cv2.cvtColor(face_crop, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
        cv2.normalize(hist, hist, alpha=0, beta=1, norm_type=cv2.NORM_MINMAX)
        return hist
    except Exception:
        return None


def compare_hsv_hist(hist1: Optional[np.ndarray], hist2: Optional[np.ndarray]) -> float:
    """Returns histogram correlation [0, 1]. Returns 0.0 if either is None."""
    if hist1 is None or hist2 is None:
        return 0.0
    try:
        sim = cv2.compareHist(hist1, hist2, cv2.HISTCMP_CORREL)
        return float(max(0.0, sim))
    except Exception:
        return 0.0


def compute_iou(boxA: List[float], boxB: List[float]) -> float:
    xA = max(boxA[0], boxB[0])
    yA = max(boxA[1], boxB[1])
    xB = min(boxA[0] + boxA[2], boxB[0] + boxB[2])
    yB = min(boxA[1] + boxA[3], boxB[1] + boxB[3])

    inter_w = max(0.0, xB - xA)
    inter_h = max(0.0, yB - yA)
    inter_area = inter_w * inter_h

    areaA = boxA[2] * boxA[3]
    areaB = boxB[2] * boxB[3]
    union_area = areaA + areaB - inter_area
    if union_area <= 0:
        return 0.0
    return inter_area / union_area


def compute_mar_from_crop(face_crop: np.ndarray, face_mesh: Any) -> float:
    """Computes mouth aspect ratio (MAR) from inner lip landmarks (13, 14) and corners (78, 308)."""
    if face_mesh is None or face_crop is None or face_crop.shape[0] < 10 or face_crop.shape[1] < 10:
        return 0.0

    rgb = cv2.cvtColor(face_crop, cv2.COLOR_BGR2RGB)
    results = face_mesh.process(rgb)
    if not results.multi_face_landmarks:
        return 0.0

    landmarks = results.multi_face_landmarks[0].landmark
    h, w = face_crop.shape[:2]

    p13 = (landmarks[13].x * w, landmarks[13].y * h)
    p14 = (landmarks[14].x * w, landmarks[14].y * h)
    p78 = (landmarks[78].x * w, landmarks[78].y * h)
    p308 = (landmarks[308].x * w, landmarks[308].y * h)

    inner_lip_gap = math.hypot(p13[0] - p14[0], p13[1] - p14[1])
    mouth_width = math.hypot(p78[0] - p308[0], p78[1] - p308[1])

    if mouth_width < 1e-3:
        return 0.0
    return float(inner_lip_gap / mouth_width)


def detect_and_track_faces(
    norm_video_path: Path,
    shots: List[Dict[str, Any]],
    workdir: Path,
    config: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """
    Detects and tracks faces for the whole clip (one pass, shot-aware).

    Thin compatibility wrapper around :mod:`framing.vision`, which implements
    the detection -> temporal gate -> tracking pipeline. Results are cached by
    content hash (source bytes + detector params), so preview and final render
    reuse the same tracks instead of re-detecting.

    Returns the legacy track list shape (track_id, shot_id, identity_id,
    panel_label, start_s, end_s, samples) so s4/s6/s10 and the renderer keep
    working. Samples now carry ``bridge`` (interpolated, not a detection),
    ``score``, ``mouth`` and ``mar``.
    """
    from . import vision

    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    norm_video_path = Path(norm_video_path)

    face_cfg = config.get("faces", {})
    cache_params = {
        "detector": face_cfg.get("detector", "yunet"),
        "detect_fps": face_cfg.get("detect_fps", 8),
        "detect_width": face_cfg.get("detect_width", 640),
        "retry_detect_width": face_cfg.get("retry_detect_width", 960),
        "score_threshold": face_cfg.get("score_threshold", 0.62),
        "min_consecutive": face_cfg.get("min_consecutive", 3),
        "max_bridge_s": face_cfg.get("max_bridge_s", 0.2),
        "min_face_height_frac": face_cfg.get("min_face_height_frac", 0.055),
        "shots": [[int(s.get("start_frame", 0)), int(s.get("end_frame", 0))] for s in shots],
    }
    try:
        cache_key = vision.content_key(norm_video_path, cache_params)
    except OSError:
        cache_key = ""

    if cache_key:
        cached = vision.load_cached_tracks(workdir, cache_key)
        if cached is not None:
            return cached.get("tracks", [])

    payload = vision.detect_and_track(norm_video_path, shots, config)
    payload["_meta"] = dict(payload.get("_meta") or {})
    payload["_meta"]["cache_key"] = cache_key
    payload["_meta"]["config_hash"] = compute_config_hash(config)
    payload["_meta"]["versions"] = get_library_versions()
    vision.write_tracks(payload, workdir)
    return payload.get("tracks", [])
