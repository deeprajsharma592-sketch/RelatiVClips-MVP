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
    Performs face detection with YuNet and tracking with MAR computation per shot.
    Outputs tracks.json to workdir.
    """
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    # `faces` is the canonical config section. Keep the legacy key as a
    # fallback for older custom configs.
    face_cfg = config.get("faces", config.get("face_detection", {}))
    detect_fps = float(face_cfg.get("detect_fps", 8.0))
    detect_width = int(face_cfg.get("detect_width", 640))
    score_threshold = float(face_cfg.get("score_threshold", 0.7))
    min_face_height_frac = float(face_cfg.get("min_face_height_frac", 0.08))
    min_track_persistence_s = float(face_cfg.get("min_track_persistence_s", 0.5))
    max_gap_s = float(face_cfg.get("max_gap_s", 1.0))
    iou_threshold = float(face_cfg.get("iou_threshold", 0.3))

    cap = cv2.VideoCapture(str(norm_video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video {norm_video_path}")

    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    video_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0

    # Initialize YuNet detector
    model_path = Path(__file__).parent / "models" / "face_detection_yunet_2023mar.onnx"
    if not model_path.exists():
        try:
            model_path.parent.mkdir(parents=True, exist_ok=True)
            import urllib.request
            url = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
            urllib.request.urlretrieve(url, str(model_path))
        except Exception:
            pass
    scale_factor = src_w / float(detect_width)
    detect_h = int(round(src_h / scale_factor))

    detector = cv2.FaceDetectorYN.create(
        str(model_path), "", (detect_width, detect_h), score_threshold=score_threshold
    )

    # Initialize MediaPipe FaceMesh (optional)
    face_mesh = None
    if MEDIAPIPE_AVAILABLE and hasattr(mp, "solutions") and hasattr(mp.solutions, "face_mesh"):
        try:
            face_mesh = mp.solutions.face_mesh.FaceMesh(
                static_image_mode=True,
                max_num_faces=1,
                refine_landmarks=True,
                min_detection_confidence=0.5
            )
        except Exception:
            face_mesh = None

    step_frames = max(1, int(round(video_fps / detect_fps)))
    min_face_h_px = min_face_height_frac * src_h

    all_tracks_output: List[Dict[str, Any]] = []
    global_track_counter = 0
    panel_hists: Dict[str, np.ndarray] = {}

    try:
        # Process shot by shot (Never track across shot boundaries)
        for shot in shots:
            shot_id = shot["shot_id"]
            start_f = shot["start_frame"]
            end_f = shot["end_frame"]

            active_tracks: List[Track] = []
            completed_tracks: List[Track] = []

            cap.set(cv2.CAP_PROP_POS_FRAMES, start_f)
            curr_frame = start_f
            previous_gray = None

            while curr_frame < end_f:
                ret, frame = cap.read()
                if not ret:
                    break

                if (curr_frame - start_f) % step_frames == 0:
                    curr_t = curr_frame / video_fps
                    dt = step_frames / video_fps

                    # Resize for detector
                    small = cv2.resize(frame, (detect_width, detect_h))
                    detector.setInputSize((detect_width, detect_h))
                    _, detections = detector.detect(small)

                    cand_boxes = []
                    cand_scores = []
                    cand_mars = []
                    cand_hists = []

                    if detections is not None:
                        for det in detections:
                            score = float(det[14])
                            if score < score_threshold:
                                continue
                            # Scale coordinates back to original frame
                            bx = float(det[0] * scale_factor)
                            by = float(det[1] * scale_factor)
                            bw = float(det[2] * scale_factor)
                            bh = float(det[3] * scale_factor)

                            if bh < min_face_h_px:
                                continue

                            # Crop face for MAR computation
                            pad_x = 0.1 * bw
                            pad_y = 0.1 * bh
                            x1 = max(0, int(bx - pad_x))
                            y1 = max(0, int(by - pad_y))
                            x2 = min(src_w, int(bx + bw + pad_x))
                            y2 = min(src_h, int(by + bh + pad_y))

                            face_crop = frame[y1:y2, x1:x2]
                            mar = compute_mar_from_crop(face_crop, face_mesh)
                            hist = compute_hsv_hist(face_crop)

                            cand_boxes.append([bx, by, bw, bh])
                            cand_scores.append(score)
                            cand_mars.append(mar)
                            cand_hists.append(hist)

                    # Optical flow bridges detector dropouts on profile turns while
                    # last_seen_t still limits the bridge to max_gap_s.
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    for trk in active_tracks:
                        if previous_gray is not None:
                            x, y, w, h = trk.box
                            mask = np.zeros_like(previous_gray)
                            cv2.rectangle(mask, (max(0, int(x)), max(0, int(y))), (min(src_w - 1, int(x+w)), min(src_h - 1, int(y+h))), 255, -1)
                            pts = cv2.goodFeaturesToTrack(previous_gray, 40, 0.01, 4, mask=mask)
                            if pts is not None and len(pts) >= 4:
                                moved, status, _ = cv2.calcOpticalFlowPyrLK(previous_gray, gray, pts, None)
                                if moved is not None and status is not None and np.count_nonzero(status) >= 4:
                                    # OpenCV returns (N, 1, 2), not (N, 2).
                                    # Reduce valid points to one scalar dx/dy pair.
                                    delta = optical_flow_delta(pts, moved, status)
                                    if np.linalg.norm(delta) < max(w, h):
                                        trk.cx += float(delta[0]); trk.cy += float(delta[1])
                                        trk.box = [trk.cx - trk.w / 2, trk.cy - trk.h / 2, trk.w, trk.h]
                                        continue
                        trk.predict(dt)
                    previous_gray = gray

                    # Match detections to active tracks via IoU
                    matched_det_indices = set()
                    matched_trk_indices = set()

                    if active_tracks and cand_boxes:
                        iou_matrix = np.zeros((len(active_tracks), len(cand_boxes)))
                        for ti, trk in enumerate(active_tracks):
                            for di, box in enumerate(cand_boxes):
                                iou_matrix[ti, di] = compute_iou(trk.box, box)

                        # Greedy matching by highest IoU
                        while True:
                            ti, di = np.unravel_index(np.argmax(iou_matrix), iou_matrix.shape)
                            max_iou = iou_matrix[ti, di]
                            if max_iou < iou_threshold:
                                break
                            matched_trk_indices.add(ti)
                            matched_det_indices.add(di)
                            active_tracks[ti].update(cand_boxes[di], curr_t, cand_scores[di], cand_mars[di], dt, cand_hists[di])
                            iou_matrix[ti, :] = -1
                            iou_matrix[:, di] = -1

                    # Handle unmatched active tracks
                    surviving_tracks = []
                    for ti, trk in enumerate(active_tracks):
                        if ti not in matched_trk_indices:
                            gap = curr_t - trk.last_seen_t
                            if gap <= max_gap_s:
                                trk.hold(curr_t)
                                surviving_tracks.append(trk)
                            else:
                                completed_tracks.append(trk)
                        else:
                            surviving_tracks.append(trk)
                    active_tracks = surviving_tracks

                    # Handle unmatched detections (new tracks)
                    for di, box in enumerate(cand_boxes):
                        if di not in matched_det_indices:
                            new_trk = Track(global_track_counter, box, curr_t, cand_scores[di], cand_mars[di], cand_hists[di])
                            global_track_counter += 1
                            active_tracks.append(new_trk)

                curr_frame += 1

            completed_tracks.extend(active_tracks)

            # Filter out tracks with duration < min_track_persistence_s
            stable_tracks: List[Track] = []
            for trk in completed_tracks:
                duration = trk.last_seen_t - trk.start_t
                if duration >= min_track_persistence_s:
                    stable_tracks.append(trk)

            if not stable_tracks:
                continue

            # Merge track fragments into identity clusters.
            # Two tracks share the same identity if:
            # - They overlap in time and have high IoU (> 0.5), OR
            # - Their appearance (HSV histogram) is very close (> 0.70) and temporal gap is short (<= 3.0s)
            num_stable = len(stable_tracks)
            parent = list(range(num_stable))

            def find_p(i: int) -> int:
                if parent[i] == i:
                    return i
                parent[i] = find_p(parent[i])
                return parent[i]

            def union_p(i: int, j: int):
                pi, pj = find_p(i), find_p(j)
                if pi != pj:
                    parent[pi] = pj

            for i in range(num_stable):
                for j in range(i + 1, num_stable):
                    t1, t2 = stable_tracks[i], stable_tracks[j]
                    overlap = min(t1.last_seen_t, t2.last_seen_t) - max(t1.start_t, t2.start_t)
                    if overlap > 0:
                        # Overlap in time: check IoU
                        # Sample IoU at overlapping times
                        ious = []
                        for s1 in t1.samples:
                            for s2 in t2.samples:
                                if abs(s1["t"] - s2["t"]) < 0.15:
                                    ious.append(compute_iou(s1["box"], s2["box"]))
                        if ious and np.median(ious) > 0.5:
                            union_p(i, j)
                    else:
                        # Non-overlapping: check gap and appearance
                        gap = max(0.0, max(t1.start_t, t2.start_t) - min(t1.last_seen_t, t2.last_seen_t))
                        if gap <= 3.0:
                            hist_sim = compare_hsv_hist(t1.hist, t2.hist)
                            # Also check spatial distance so a stationary subject across a brief gap connects
                            mean_x1 = float(np.mean([s["box"][0] + s["box"][2] / 2.0 for s in t1.samples]))
                            mean_x2 = float(np.mean([s["box"][0] + s["box"][2] / 2.0 for s in t2.samples]))
                            spatial_dist = abs(mean_x1 - mean_x2)
                            if (hist_sim >= 0.70) or (hist_sim >= 0.40 and spatial_dist < 0.08 * src_w):
                                union_p(i, j)

            # Assign identity IDs
            track_identities = {}
            for i in range(num_stable):
                p = find_p(i)
                if p not in track_identities:
                    track_identities[p] = len(track_identities) + 1
            
            # Check if there are truly multiple distinct simultaneous subjects in this shot.
            # Two tracks represent distinct subjects ONLY IF:
            # 1. They have DIFFERENT identity_ids
            # 2. They co-occur simultaneously in time (overlap duration >= 0.5s)
            # 3. Their horizontal positions are significantly separated (delta_x >= 0.12 * src_w)
            distinct_pairs = []
            for i in range(num_stable):
                for j in range(i + 1, num_stable):
                    id_i = track_identities[find_p(i)]
                    id_j = track_identities[find_p(j)]
                    if id_i == id_j:
                        continue  # Same identity cannot be distinct panels!

                    t1, t2 = stable_tracks[i], stable_tracks[j]
                    overlap = min(t1.last_seen_t, t2.last_seen_t) - max(t1.start_t, t2.start_t)
                    if overlap >= min(1.5, 0.25 * ((end_f - start_f) / video_fps)):
                        mean_x1 = float(np.mean([s["box"][0] + s["box"][2] / 2.0 for s in t1.samples]))
                        mean_x2 = float(np.mean([s["box"][0] + s["box"][2] / 2.0 for s in t2.samples]))
                        paired_ious = [compute_iou(a["box"], b["box"]) for a in t1.samples for b in t2.samples if abs(a["t"] - b["t"]) < 0.06 and a["score"] > 0 and b["score"] > 0]
                        if paired_ious and np.median(paired_ious) < 0.35 and abs(mean_x1 - mean_x2) >= (0.22 * src_w):
                            distinct_pairs.append((t1, t2, mean_x1, mean_x2, overlap, id_i, id_j))

            if distinct_pairs:
                # We have at least 2 distinct simultaneous subjects with separate identities!
                distinct_pairs.sort(key=lambda p: -p[4])
                best_t1, best_t2, x1, x2, _, id_left_or_right1, id_left_or_right2 = distinct_pairs[0]
                left_x = min(x1, x2)
                right_x = max(x1, x2)

                left_track, right_track = (best_t1, best_t2) if x1 < x2 else (best_t2, best_t1)
                swap = (compare_hsv_hist(left_track.hist, panel_hists.get("P2")) + compare_hsv_hist(right_track.hist, panel_hists.get("P1")) > compare_hsv_hist(left_track.hist, panel_hists.get("P1")) + compare_hsv_hist(right_track.hist, panel_hists.get("P2")) + 0.25)
                if left_track.hist is not None: panel_hists["P2" if swap else "P1"] = left_track.hist
                if right_track.hist is not None: panel_hists["P1" if swap else "P2"] = right_track.hist
                for i, trk in enumerate(stable_tracks):
                    ident_id = track_identities[find_p(i)]
                    trk_mean_x = float(np.mean([s["box"][0] + s["box"][2] / 2.0 for s in trk.samples]))
                    dist_to_left = abs(trk_mean_x - left_x)
                    dist_to_right = abs(trk_mean_x - right_x)
                    panel_label = ("P2" if swap else "P1") if dist_to_left <= dist_to_right else ("P1" if swap else "P2")
                    all_tracks_output.append({
                        "track_id": trk.track_id,
                        "shot_id": shot_id,
                        "identity_id": ident_id,
                        "panel_label": panel_label,
                        "start_s": round(trk.start_t, 4),
                        "end_s": round(trk.last_seen_t, 4),
                        "samples": trk.samples
                    })
            else:
                # Shot has only ONE person or same identity! All tracks belong to P1
                for i, trk in enumerate(stable_tracks):
                    ident_id = track_identities[find_p(i)]
                    sim1 = compare_hsv_hist(trk.hist, panel_hists.get("P1"))
                    sim2 = compare_hsv_hist(trk.hist, panel_hists.get("P2"))
                    label = "P2" if sim2 >= 0.5 and sim2 > sim1 + 0.15 else "P1"
                    if label not in panel_hists and trk.hist is not None:
                        panel_hists[label] = trk.hist
                    all_tracks_output.append({
                        "track_id": trk.track_id,
                        "shot_id": shot_id,
                        "identity_id": ident_id,
                        "panel_label": label,
                        "start_s": round(trk.start_t, 4),
                        "end_s": round(trk.last_seen_t, 4),
                        "samples": trk.samples
                    })

    finally:
        cap.release()
        if face_mesh is not None and hasattr(face_mesh, "close"):
            face_mesh.close()

    output_payload = {
        "_meta": {
            "config_hash": compute_config_hash(config),
            "versions": get_library_versions(),
        },
        "tracks": all_tracks_output
    }

    out_file = workdir / "tracks.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(output_payload, f, indent=2)

    return all_tracks_output
