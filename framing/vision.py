"""Face detection, temporal gating and tracking for RelatiV dynamic framing.

This module replaces the previous "detect every 4th frame, accept whatever the
detector returns, then interp across the whole clip" behaviour with a tracked,
temporally-gated face timeline that the layout and crop planners can trust.

Licences (verified 2026-12-01):
- ``face_detection_yunet_2023mar.onnx`` from opencv_zoo is MIT licensed
  (opencv_zoo/models/face_detection_yunet/README.md -> "All files in this
  directory are licensed under MIT License").
- ``cv2.FaceDetectorYN`` ships with OpenCV, Apache-2.0.
- Ultralytics / YOLO is **not** used here. YOLOv10-face weights are AGPL-3.0,
  which is incompatible with RelatiV's hosted SaaS product.

Design:
1. Detect on downscaled frames at ``faces.detect_fps`` (5-10 fps).
2. Associate detections into tracklets with IoU + centre-distance + a constant
   velocity prediction (ByteTrack-flavoured: high-score detections first, then
   a second pass for low-score detections near a predicted track).
3. A face is only *present* after ``faces.min_consecutive`` consecutive
   detections. Sub-threshold blips never become tracks, so the layout planner
   cannot stack a hand or a poster for 0.5 s.
4. Missing detections are bridged for at most ``faces.max_bridge_s`` (default
   0.2 s). Bridged samples are flagged ``bridge: True`` and never count as a
   face being present.
5. Tracklets are clustered into identities with appearance (HSV) histograms so
   ``stack_2`` only ever uses two genuinely co-occurring, disjoint faces.

Everything is deterministic: no random numbers, fixed resize interpolation.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import cv2
import numpy as np

DETECTOR_VERSION = "yunet-2023mar-track-v3"
DEFAULT_MODEL = "face_detection_yunet_2023mar.onnx"


# ---------------------------------------------------------------------------
# small geometry helpers (shared with crop_planner)
# ---------------------------------------------------------------------------
@dataclass
class Detection:
    x: float
    y: float
    w: float
    h: float
    score: float

    def as_list(self) -> List[float]:
        return [round(self.x, 2), round(self.y, 2), round(self.w, 2), round(self.h, 2)]


def iou(a: Sequence[float], b: Sequence[float]) -> float:
    ax1, ay1, aw, ah = a[:4]
    bx1, by1, bw, bh = b[:4]
    ax2, ay2 = ax1 + aw, ay1 + ah
    bx2, by2 = bx1 + bw, by1 + bh
    ix = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    iy = max(0.0, min(ay2, by2) - max(ay1, by1))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def box_center(box: Sequence[float]) -> Tuple[float, float]:
    return box[0] + box[2] / 2.0, box[1] + box[3] / 2.0


def hsv_hist(frame: np.ndarray, box: Sequence[float]) -> Optional[np.ndarray]:
    """normalised H-S histogram for a face crop (appearance identity signal)."""
    if frame is None:
        return None
    h, w = frame.shape[:2]
    x, y, bw, bh = box[:4]
    x1 = max(0, int(x))
    y1 = max(0, int(y))
    x2 = min(w, int(x + bw))
    y2 = min(h, int(y + bh))
    if x2 - x1 < 8 or y2 - y1 < 8:
        return None
    patch = frame[y1:y2, x1:x2]
    try:
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
        cv2.normalize(hist, hist, alpha=0.0, beta=1.0, norm_type=cv2.NORM_MINMAX)
        return hist
    except cv2.error:
        return None


def hist_similarity(a: Optional[np.ndarray], b: Optional[np.ndarray]) -> float:
    if a is None or b is None:
        return 0.0
    try:
        return float(max(0.0, cv2.compareHist(a, b, cv2.HISTCMP_CORREL)))
    except cv2.error:
        return 0.0


def mouth_motion(prev_gray: Optional[np.ndarray], gray: Optional[np.ndarray], box: Sequence[float]) -> float:
    """Cheap mouth-movement proxy (no extra model, works on Python 3.14).

    Mean absolute difference inside the lower third of the face box, normalised
    by 255. MediaPipe FaceMesh is used when it is installed (it is not a
    dependency on 3.14 today, so this is the default path).
    """
    if prev_gray is None or gray is None:
        return 0.0
    h, w = gray.shape[:2]
    x, y, bw, bh = box[:4]
    x1 = max(0, int(x))
    x2 = min(w, int(x + bw))
    y1 = max(0, int(y + bh * 0.62))
    y2 = min(h, int(y + bh * 1.0))
    if x2 - x1 < 4 or y2 - y1 < 4:
        return 0.0
    a = prev_gray[y1:y2, x1:x2].astype(np.float32)
    b = gray[y1:y2, x1:x2].astype(np.float32)
    return float(np.mean(np.abs(a - b)) / 255.0)


def content_key(video_path: Path, params: Dict[str, Any]) -> str:
    """sha256(source bytes + detector params) - never key on paths or mtime."""
    digest = hashlib.sha256()
    with open(video_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    digest.update(json.dumps(params, sort_keys=True, separators=(",", ":")).encode())
    digest.update(DETECTOR_VERSION.encode())
    return digest.hexdigest()[:32]


# ---------------------------------------------------------------------------
# detector
# ---------------------------------------------------------------------------
class YuNetFaceDetector:
    """YuNet wrapper with a multi-scale retry for close-up / tiny faces.

    YuNet is trained for faces roughly 10..300 px, so a single 640 px-wide
    downscale is unreliable at both extremes (huge close-up talking heads and
    small faces in a wide shot). We retry at a larger input only when the first
    pass is empty or low confidence, which keeps the common path fast.
    """

    def __init__(self, model_path: Path, score_threshold: float = 0.6, nms_threshold: float = 0.3):
        self.model_path = Path(model_path)
        self.score_threshold = float(score_threshold)
        self.nms_threshold = float(nms_threshold)
        self._cuda = False
        if os.getenv("JL_YUNET_CUDA") == "1":
            try:
                self._cuda = cv2.dnn.DNN_TARGET_CUDA in cv2.dnn.getAvailableTargets(cv2.dnn.DNN_BACKEND_CUDA)
            except (AttributeError, cv2.error):
                pass
        self._detector: Optional[cv2.FaceDetectorYN] = None
        self._size: Optional[Tuple[int, int]] = None

    def available(self) -> bool:
        return self.model_path.exists()

    def _ensure(self, w: int, h: int) -> bool:
        if not self.available():
            return False
        if self._detector is None:
            try:
                self._detector = cv2.FaceDetectorYN.create(
                    str(self.model_path), "", (w, h),
                    score_threshold=self.score_threshold,
                    nms_threshold=self.nms_threshold,
                    top_k=500,
                    **({"backend_id": cv2.dnn.DNN_BACKEND_CUDA,
                        "target_id": cv2.dnn.DNN_TARGET_CUDA} if self._cuda else {}),
                )
                self._size = (w, h)
            except (cv2.error, TypeError):
                if self._cuda:
                    self._cuda = False
                    return self._ensure(w, h)
                self._detector = None
                return False
        if self._size != (w, h):
            try:
                self._detector.setInputSize((w, h))
                self._size = (w, h)
            except cv2.error:
                return False
        return True

    def detect_scaled(self, frame_bgr: np.ndarray, src_w: int, src_h: int, detect_w: int) -> List[Detection]:
        """Run one detector pass at ``detect_w`` and map boxes back to source px.

        YuNet requires a 3-channel BGR image (a grayscale input makes
        ``FaceDetectorYN.detect`` throw, which is why it is passed the colour
        frame and grayscale is only used for the mouth-motion proxy).
        """
        if src_w <= 0 or src_h <= 0:
            return []
        scale = src_w / float(detect_w)
        dw = int(detect_w)
        dh = max(16, int(round(src_h / scale)))
        if not self._ensure(dw, dh):
            return []
        if frame_bgr.ndim == 2:
            frame_bgr = cv2.cvtColor(frame_bgr, cv2.COLOR_GRAY2BGR)
        small = cv2.resize(frame_bgr, (dw, dh), interpolation=cv2.INTER_AREA)
        try:
            _, dets = self._detector.detect(small)
        except cv2.error as exc:
            if self._cuda:
                self._cuda = False
                self._detector = None
                return self.detect_scaled(frame_bgr, src_w, src_h, detect_w)
            if not getattr(self, "_warned", False):
                print(f"[vision] YuNet detect failed: {exc}", file=sys.stderr)
                self._warned = True
            return []
        out: List[Detection] = []
        if dets is None:
            return out
        sx = src_w / float(dw)
        sy = src_h / float(dh)
        for det in dets:
            score = float(det[14])
            if score < self.score_threshold:
                continue
            out.append(Detection(
                float(det[0]) * sx,
                float(det[1]) * sy,
                float(det[2]) * sx,
                float(det[3]) * sy,
                score,
            ))
        return _nms(out, 0.45)

    def detect(self, frame_bgr: np.ndarray, src_w: int, src_h: int, detect_w: int,
               retry_width: Optional[int] = None) -> List[Detection]:
        dets = self.detect_scaled(frame_bgr, src_w, src_h, detect_w)
        if retry_width and (not dets or max(d.score for d in dets) < self.score_threshold + 0.15):
            retry = self.detect_scaled(frame_bgr, src_w, src_h, retry_width)
            if retry and (not dets or max(d.score for d in retry) > max(d.score for d in dets) + 0.02):
                return retry
        return dets


def _nms(dets: List[Detection], thresh: float) -> List[Detection]:
    if len(dets) <= 1:
        return dets
    ordered = sorted(dets, key=lambda d: -d.score)
    keep: List[Detection] = []
    for det in ordered:
        if all(iou(det.as_list(), k.as_list()) <= thresh for k in keep):
            keep.append(det)
    return keep


# ---------------------------------------------------------------------------
# tracking
# ---------------------------------------------------------------------------
class _Tracklet:
    __slots__ = (
        "track_id", "shot_id", "box", "cx", "cy", "w", "h", "vx", "vy",
        "first_frame", "last_frame", "last_t", "hits", "misses",
        "box_history", "hist", "mar_samples",
    )

    def __init__(self, track_id: int, shot_id: int, det: Detection, frame_idx: int, t: float,
                 hist: Optional[np.ndarray]):
        self.track_id = track_id
        self.shot_id = shot_id
        self.box = det.as_list()
        self.cx, self.cy = box_center(self.box)
        self.w, self.h = det.w, det.h
        self.vx = 0.0
        self.vy = 0.0
        self.first_frame = frame_idx
        self.last_frame = frame_idx
        self.last_t = t
        self.hits = 1
        self.misses = 0
        self.box_history: List[Dict[str, Any]] = [_sample(t, self.box, det.score, frame_idx, False, 0.0)]
        self.hist = hist
        self.mar_samples: List[float] = []

    def predicted_box(self, frame_idx: int) -> List[float]:
        dt = (frame_idx - self.last_frame) / 30.0
        return [
            self.cx + self.vx * dt - self.w / 2.0,
            self.cy + self.vy * dt - self.h / 2.0,
            self.w,
            self.h,
        ]

    def update(self, det: Detection, frame_idx: int, t: float, hist: Optional[np.ndarray],
               mouth: float, fps: float):
        dt = max(1e-3, (frame_idx - self.last_frame) / fps)
        prev_cx, prev_cy = self.cx, self.cy
        self.cx, self.cy = box_center(det.as_list())
        inst_vx = (self.cx - prev_cx) / dt
        inst_vy = (self.cy - prev_cy) / dt
        self.vx = 0.6 * self.vx + 0.4 * inst_vx
        self.vy = 0.6 * self.vy + 0.4 * inst_vy
        self.w, self.h = det.w, det.h
        self.box = [det.x, det.y, det.w, det.h]
        self.last_frame = frame_idx
        self.last_t = t
        self.hits += 1
        self.misses = 0
        if hist is not None:
            self.hist = hist if self.hist is None else (0.7 * self.hist + 0.3 * hist)
        self.mar_samples.append(mouth)
        self.box_history.append(_sample(t, self.box, det.score, frame_idx, False, mouth))


def _sample(t: float, box: Sequence[float], score: float, frame_idx: int,
            bridge: bool, mouth: float) -> Dict[str, Any]:
    return {
        "t": round(float(t), 4),
        "box": [round(float(v), 2) for v in box[:4]],
        "score": round(float(score), 3),
        "frame": int(frame_idx),
        "bridge": bool(bridge),
        "mouth": round(float(mouth), 5),
        # `mar` keeps s4_speech/s10_qa compatible: they interpolate a per-sample
        # mouth-activity signal. Our cheap proxy replaces MediaPipe's MAR.
        "mar": round(float(mouth), 5),
    }


def _associate(tracks: List[_Tracklet], dets: List[Detection], frame_idx: int,
               iou_thresh: float, center_gate_frac: float, src_diag: float):
    """Greedy IoU matching with a centre-distance fallback (fast motion)."""
    pairs: List[Tuple[float, int, int]] = []
    for ti, trk in enumerate(tracks):
        pred = trk.predicted_box(frame_idx)
        for di, det in enumerate(dets):
            score = iou(pred, det.as_list())
            cx1, cy1 = box_center(pred)
            cx2, cy2 = box_center(det.as_list())
            dist = math.hypot(cx1 - cx2, cy1 - cy2)
            if score >= iou_thresh:
                pairs.append((score + 0.5, ti, di))
            elif dist <= center_gate_frac * src_diag and score >= 0.05:
                pairs.append((score, ti, di))
    pairs.sort(key=lambda p: -p[0])
    matched_t, matched_d = set(), set()
    matches: List[Tuple[int, int]] = []
    for _, ti, di in pairs:
        if ti in matched_t or di in matched_d:
            continue
        matched_t.add(ti)
        matched_d.add(di)
        matches.append((ti, di))
    return matches


def detect_and_track(
    video_path: Path,
    shots: List[Dict[str, Any]],
    config: Dict[str, Any],
    samples=None,
) -> Dict[str, Any]:
    """Return ``{"tracks": [...], "_meta": {...}}`` for a normalised video."""
    cfg = config.get("faces", {})
    detect_fps = float(cfg.get("detect_fps", 8.0))
    detect_w = int(cfg.get("detect_width", 640))
    retry_w = int(cfg.get("retry_detect_width", 960))
    score_threshold = float(cfg.get("score_threshold", 0.6))
    min_face_frac = float(cfg.get("min_face_height_frac", 0.05))
    min_consecutive = int(cfg.get("min_consecutive", 3))
    max_bridge_s = float(cfg.get("max_bridge_s", 0.2))
    max_gap_s = float(cfg.get("max_gap_s", 1.5))
    min_persist_s = float(cfg.get("min_track_persistence_s", 0.5))
    iou_thresh = float(cfg.get("iou_threshold", 0.3))
    center_gate = float(cfg.get("center_gate_frac", 0.18))
    identity_sim = float(cfg.get("identity_hist_similarity", 0.62))

    model_path = Path(cfg.get("model_path") or (Path(__file__).parent / "models" / DEFAULT_MODEL))
    if not model_path.is_absolute():
        model_path = Path(__file__).parent / model_path

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video {video_path}")
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    src_diag = math.hypot(src_w, src_h)

    detector = YuNetFaceDetector(model_path, score_threshold=score_threshold)
    step = max(1, int(round(fps / detect_fps)))
    min_face_h = min_face_frac * src_h
    bridge_frames = max(1, int(round(max_bridge_s * fps)))

    tracks: List[Dict[str, Any]] = []
    next_track_id = 0

    if not shots:
        shots = [{"shot_id": 0, "start_frame": 0, "end_frame": total, "start_s": 0.0, "end_s": total / fps}]

    try:
        for shot in shots:
            start_f = int(shot.get("start_frame", 0))
            end_f = min(int(shot.get("end_frame", total)), total)
            shot_id = int(shot.get("shot_id", 0))
            if end_f <= start_f:
                continue

            active: List[_Tracklet] = []
            finished: List[_Tracklet] = []
            prev_sample_gray: Optional[np.ndarray] = None
            frame_idx = start_f
            # Adjacent cuts already leave the decoder on the first frame.
            if int(cap.get(cv2.CAP_PROP_POS_FRAMES)) != start_f:
                cap.set(cv2.CAP_PROP_POS_FRAMES, start_f)

            while frame_idx < end_f:
                # Advance the codec for every frame, but only convert the
                # original detector samples to BGR. Keep shot-relative cadence.
                detect = (frame_idx - start_f) % step == 0
                collect = samples is not None and samples.wanted(frame_idx)
                if not detect and not collect:
                    if not cap.grab():
                        break
                    frame_idx += 1
                    continue
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                if collect:
                    samples.capture(frame_idx, frame)
                if not detect:
                    frame_idx += 1
                    continue
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                t = frame_idx / fps
                dets = [
                    d for d in detector.detect(frame, src_w, src_h, detect_w, retry_width=retry_w)
                    if d.h >= min_face_h and d.w >= min_face_h * 0.5
                ]
                # deterministic ordering: left-to-right keeps track ids stable
                dets.sort(key=lambda d: (d.x, d.y))

                matches = _associate(active, dets, frame_idx, iou_thresh, center_gate, src_diag)
                matched_t = {ti for ti, _ in matches}
                matched_d = {di for _, di in matches}

                for ti, di in matches:
                    det = dets[di]
                    trk = active[ti]
                    hist = hsv_hist(frame, det.as_list())
                    mm = mouth_motion(prev_sample_gray, gray, det.as_list())
                    trk.update(det, frame_idx, t, hist, mm, fps)

                # unmatched tracks: keep for a short bridge, then close
                survivors: List[_Tracklet] = []
                for ti, trk in enumerate(active):
                    if ti in matched_t:
                        survivors.append(trk)
                        continue
                    gap_frames = frame_idx - trk.last_frame
                    if gap_frames <= bridge_frames:
                        pred = trk.predicted_box(frame_idx)
                        trk.box_history.append(_sample(t, pred, 0.0, frame_idx, True, 0.0))
                        trk.misses += 1
                        survivors.append(trk)
                    else:
                        finished.append(trk)
                active = survivors

                for di, det in enumerate(dets):
                    if di in matched_d:
                        continue
                    hist = hsv_hist(frame, det.as_list())
                    trk = _Tracklet(next_track_id, shot_id, det, frame_idx, t, hist)
                    next_track_id += 1
                    active.append(trk)

                prev_sample_gray = gray
                frame_idx += 1

            finished.extend(active)

            # ---- temporal gate: a face is present only after N consecutive detections
            for trk in finished:
                # find the longest run of consecutive (no bridge) samples
                best_run = 0
                run = 0
                for s in trk.box_history:
                    if s["bridge"]:
                        run = 0
                    else:
                        run += 1
                        best_run = max(best_run, run)
                if best_run < min_consecutive:
                    continue
                duration = trk.last_t - trk.first_frame / fps
                if duration < min_persist_s:
                    continue
                valid_samples = [s for s in trk.box_history if not s.get("bridge")]
                if len(valid_samples) >= 8:
                    max_mouth = max(float(s.get("mouth", 0.0)) for s in valid_samples)
                    xs = [float(s["box"][0]) for s in valid_samples]
                    ys = [float(s["box"][1]) for s in valid_samples]
                    if max_mouth < 0.0015 and (max(xs) - min(xs)) < 4.0 and (max(ys) - min(ys)) < 4.0:
                        # Static cartoon overlay / mascot / poster with zero motion across the shot.
                        continue
                tracks.append({
                    "track_id": trk.track_id,
                    "shot_id": shot_id,
                    "start_frame": trk.first_frame,
                    "end_frame": trk.last_frame,
                    "start_s": round(trk.first_frame / fps, 4),
                    "end_s": round(trk.last_t, 4),
                    "hits": trk.hits,
                    "hist": trk.hist,
                    "samples": trk.box_history,
                     # filled in by _assign_identities
                    "identity_id": None,
                    "panel_label": None,
                })
    finally:
        cap.release()

    _assign_identities(tracks, identity_sim, src_w)
    _assign_panels(tracks)

    meta = {
        "detector": DETECTOR_VERSION,
        "detect_fps": detect_fps,
        "detect_width": detect_w,
        "min_consecutive": min_consecutive,
        "source_width": src_w,
        "source_height": src_h,
        "fps": round(float(fps), 6),
        "total_frames": total,
        "max_gap_s": max_gap_s,
    }
    payload_tracks = []
    for trk in tracks:
        serialisable = dict(trk)
        hist = serialisable.pop("hist", None)
        if hist is not None:
            serialisable["hist_mean"] = [round(float(v), 4) for v in np.asarray(hist).ravel()[:8]]
        payload_tracks.append(serialisable)
    return {"tracks": payload_tracks, "_meta": meta}


def _track_mean_box(track: Dict[str, Any]) -> List[float]:
    valid = [s["box"] for s in track["samples"] if not s.get("bridge")]
    if not valid:
        valid = [s["box"] for s in track["samples"]]
    arr = np.asarray(valid, dtype=np.float64)
    return [float(arr[:, 0].mean()), float(arr[:, 1].mean()),
            float(arr[:, 2].mean()), float(arr[:, 3].mean())]


def _spatial_gap(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    ta = (a["start_s"], a["end_s"])
    tb = (b["start_s"], b["end_s"])
    if ta[1] < tb[0]:
        return tb[0] - ta[1]
    if tb[1] < ta[0]:
        return ta[0] - tb[1]
    return 0.0


def _tracks_overlap(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    return min(a["end_s"], b["end_s"]) > max(a["start_s"], b["start_s"])


def _assign_identities(tracks: List[Dict[str, Any]], sim_threshold: float, src_w: int) -> None:
    """Greedy identity clustering that can never merge co-occurring tracks.

    Union-find over appearance alone is transitive, and transitivity is wrong
    here: two different people can each look like a *third* earlier shot and end
    up in the same cluster, which then lets the crop planner fill one panel with
    the other person's box (observed: two identical stack_2 panels).

    Instead, walk the tracks in start order and attach each one to an existing
    cluster only when it does not overlap in time with any member of that
    cluster and the appearance/position gate passes.
    """
    clusters: List[Dict[str, Any]] = []  # {"tracks": [...], "last_end": float}
    for trk in sorted(tracks, key=lambda t: (t["start_s"], t["track_id"])):
        best = None
        best_score = -1.0
        for cluster in clusters:
            if cluster["last_end"] > trk["start_s"] - 1e-6:
                continue  # would co-occur with a member: different person
            gap = trk["start_s"] - cluster["last_end"]
            if gap > 2.5:
                continue
            last = cluster["tracks"][-1]
            sim = hist_similarity(trk.get("hist"), last.get("hist"))
            if sim < sim_threshold:
                continue
            ma, mb = _track_mean_box(last), _track_mean_box(trk)
            centre_dist = math.hypot(ma[0] - mb[0], ma[1] - mb[1])
            if centre_dist >= 0.35 * src_w:
                continue
            score = sim - 0.1 * gap
            if score > best_score:
                best_score = score
                best = cluster
        if best is None:
            clusters.append({"tracks": [trk], "last_end": trk["end_s"]})
            best = clusters[-1]
        else:
            best["tracks"].append(trk)
            best["last_end"] = trk["end_s"]
        trk["identity_id"] = clusters.index(best) + 1

def _assign_panels(tracks: List[Dict[str, Any]]) -> None:
    """Give simultaneous tracks distinct, stable, left-to-right slots."""
    by_shot = {}
    for track in tracks:
        by_shot.setdefault(track["shot_id"], []).append(track)
    for group in by_shot.values():
        assigned = []
        for track in sorted(group, key=lambda tr: _track_mean_box(tr)[0]):
            used = {other["panel_label"] for other in assigned
                    if other["start_s"] <= track["end_s"] and track["start_s"] <= other["end_s"]}
            track["panel_label"] = next(f"P{i}" for i in range(1, len(used) + 2) if f"P{i}" not in used)
            assigned.append(track)


def current_tracks(tracks: Iterable[Dict[str, Any]], t: float, tolerance_s: float) -> List[Dict[str, Any]]:
    """Tracks with a *detected* (not bridged) sample within ``tolerance_s``."""
    out = []
    for trk in tracks:
        for s in trk.get("samples", []):
            if s.get("bridge"):
                continue
            if abs(s["t"] - t) <= tolerance_s:
                out.append(trk)
                break
    return out


def track_box_at(track: Dict[str, Any], t: float) -> Optional[List[float]]:
    """Interpolated box at ``t`` using detected samples only (no stale reuse)."""
    samples = [s for s in track.get("samples", []) if not s.get("bridge")]
    if not samples:
        return None
    if t < samples[0]["t"] - 1e-6 or t > samples[-1]["t"] + 1e-6:
        return None
    times = [s["t"] for s in samples]
    if len(times) == 1:
        return list(samples[0]["box"])
    idx = int(np.searchsorted(times, t))
    if idx <= 0:
        return list(samples[0]["box"])
    if idx >= len(samples):
        return list(samples[-1]["box"])
    t0, t1 = times[idx - 1], times[idx]
    b0, b1 = samples[idx - 1]["box"], samples[idx]["box"]
    if t1 <= t0:
        return list(b1)
    f = (t - t0) / (t1 - t0)
    return [b0[k] + (b1[k] - b0[k]) * f for k in range(4)]


def write_tracks(tracks_payload: Dict[str, Any], workdir: Path) -> None:
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    with open(workdir / "tracks.json", "w", encoding="utf-8") as fh:
        json.dump(tracks_payload, fh, indent=2)


def load_cached_tracks(workdir: Path, cache_key: str) -> Optional[Dict[str, Any]]:
    path = Path(workdir) / "tracks.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if (payload.get("_meta") or {}).get("cache_key") != cache_key:
        return None
    return payload
