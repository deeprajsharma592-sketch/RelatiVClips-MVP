import cv2
import numpy as np
from typing import List, Tuple, Optional
from pathlib import Path
from ..utils.config import CROP_WIDTH, CROP_HEIGHT

try:
    from ultralytics import YOLO
    YOLO_AVAILABLE = True
    _face_model = None
except ImportError:
    YOLO_AVAILABLE = False
    _face_model = None


def _get_face_model():
    global _face_model
    if _face_model is None and YOLO_AVAILABLE:
        try:
            model_path = Path(__file__).parent.parent / "models" / "yolov10n-face.pt"
            try:
                _face_model = YOLO(str(model_path))
            except Exception:
                try:
                    from ultralytics.utils import downloads
                    model_path = downloads.attempt_download_asset("yolov10n-face.pt")
                    _face_model = YOLO(str(model_path))
                except Exception:
                    _face_model = YOLO("yolov10n.pt")
        except Exception as e:
            import logging
            logging.getLogger("face_detection").warning(f"YOLO face detection unavailable, falling back to center-crop: {e}")
            _face_model = None
    return _face_model


def detect_face_bbox(
    frame: np.ndarray,
    min_confidence: float = 0.3
) -> Optional[Tuple[float, float, float, float]]:
    """Detects most confident face in frame, returning [x1, y1, x2, y2]."""
    model = _get_face_model()
    if model is None:
        return None

    results = model(frame, conf=min_confidence, verbose=False)
    if not results or len(results) == 0:
        return None

    boxes = results[0].boxes
    if boxes is None or len(boxes) == 0:
        return None

    best_box = None
    best_conf = 0
    for i, box in enumerate(boxes):
        conf = float(box.conf[0])
        if conf > best_conf:
            best_box = tuple(box.xyxy[0].tolist())
            best_conf = conf

    return best_box


def detect_face_x_coordinate(
    frame: np.ndarray,
    min_confidence: float = 0.3
) -> Optional[float]:
    bbox = detect_face_bbox(frame, min_confidence=min_confidence)
    if bbox is None:
        return None
    return (bbox[0] + bbox[2]) / 2.0


def calculate_crop_offset(
    face_x: Optional[float],
    video_width: int,
    face_w: Optional[float] = None,
    crop_width: int = CROP_WIDTH,
) -> int:
    """Calculates horizontal crop offset.

    - Clamp to [0, width - CROP_WIDTH]
    - Center when no face detected (face_x is None)
    - Never cut a detected face in half: if face box is wider than crop, center on face.
    """
    max_offset = max(0, video_width - crop_width)
    if face_x is None:
        return max_offset // 2

    # If face is wider than crop, centering on face naturally keeps face center in crop
    crop_center = float(face_x)
    crop_x = int(round(crop_center - (crop_width / 2.0)))
    crop_x = max(0, min(crop_x, max_offset))

    # If face box width is provided and face box fits within crop width,
    # ensure neither edge of the face is cut in half if possible
    if face_w is not None and face_w > 0:
        face_x1 = crop_center - (face_w / 2.0)
        face_x2 = crop_center + (face_w / 2.0)
        if face_w <= crop_width:
            if crop_x > face_x1:
                crop_x = max(0, int(round(face_x1)))
            elif (crop_x + crop_width) < face_x2:
                crop_x = min(max_offset, int(round(face_x2 - crop_width)))

    return max(0, min(crop_x, max_offset))


def detect_face_adaptive(
    frame: np.ndarray,
    video_width: int,
    attempt_multi_pass: bool = True
) -> Tuple[Optional[float], dict]:
    detection_stats = {"attempts": [], "model_used": None, "confidence_used": None}

    strategies = [
        {"confidence": 0.35},
        {"confidence": 0.25},
        {"confidence": 0.15},
    ]

    for strategy in strategies:
        face_x = detect_face_x_coordinate(
            frame,
            min_confidence=strategy["confidence"]
        )

        detection_stats["attempts"].append({
            "confidence": strategy["confidence"],
            "found": face_x is not None
        })

        if face_x is not None:
            detection_stats["confidence_used"] = strategy["confidence"]
            return face_x, detection_stats

    return None, detection_stats


def extract_frame_at_timestamp(video_path: str, timestamp: float) -> Optional[np.ndarray]:
    cap = cv2.VideoCapture(video_path)
    cap.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000)
    ret, frame = cap.read()
    cap.release()
    if ret:
        return frame
    return None


def apply_ema_smoothing(current_value: float, previous_value: Optional[float], alpha: float = 0.3) -> float:
    if previous_value is None:
        return current_value
    return alpha * current_value + (1 - alpha) * previous_value


def track_face_smooth(
    video_path: str,
    start_time: float,
    end_time: float,
    num_samples: int = 5,
    alpha: float = 0.3
) -> dict:
    """Sample 5 frames across clip, median x of confident detections, EMA smoothing alpha=0.3,

    clamp to [0, width - CROP_WIDTH], center when no face, never cut detected face in half.
    """
    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS)
    video_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    video_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()

    if video_width <= 0:
        return {"x_offset": 0, "face_detected": False, "smoothing_enabled": False, "frame_positions": []}

    # Sample exactly num_samples frames evenly spaced across the clip interval
    num_samples = max(1, num_samples)
    clip_dur = max(0.001, end_time - start_time)
    sample_times = np.linspace(start_time, end_time, num_samples)

    frame_positions = []
    face_detected_count = 0
    detected_boxes = []

    for t_sec in sample_times:
        frame = extract_frame_at_timestamp(video_path, t_sec)
        if frame is None:
            continue

        bbox = detect_face_bbox(frame, min_confidence=0.3)
        if bbox is not None:
            cx = (bbox[0] + bbox[2]) / 2.0
            bw = bbox[2] - bbox[0]
            frame_positions.append({"time": float(t_sec), "x": float(cx), "w": float(bw)})
            detected_boxes.append(bbox)
            face_detected_count += 1

    if not frame_positions:
        x_offset = calculate_crop_offset(None, video_width)
        return {"x_offset": x_offset, "face_detected": False, "smoothing_enabled": False, "frame_positions": []}

    # Median x of confident detections
    raw_xs = [p["x"] for p in frame_positions]
    median_x = float(np.median(raw_xs))
    median_w = float(np.median([p["w"] for p in frame_positions]))

    # Apply EMA smoothing across chronological samples
    smoothed_positions = []
    prev_smoothed = None
    for pos in frame_positions:
        smoothed_x = apply_ema_smoothing(pos["x"], prev_smoothed, alpha=alpha)
        smoothed_positions.append({"time": pos["time"], "raw_x": pos["x"], "smoothed_x": smoothed_x})
        prev_smoothed = smoothed_x

    # Combine median and smoothed value
    final_x = smoothed_positions[-1]["smoothed_x"] if smoothed_positions else median_x
    x_offset = calculate_crop_offset(final_x, video_width, face_w=median_w)

    return {
        "x_offset": x_offset,
        "face_detected": True,
        "smoothing_enabled": True,
        "alpha": alpha,
        "frame_positions": smoothed_positions,
        "video_width": video_width,
    }


def get_face_detection_for_clip(video_path: str, start_time: float, end_time: float, progress_callback=None) -> dict:
    if progress_callback:
        progress_callback("Detecting faces with YOLO...")

    # Content-hash cache: the same clip window is reused by preview and final
    # render, and by re-runs. A raised detection is never cached.
    cache = key = None
    try:
        from .edit_cache import edit_cache

        cache = edit_cache()
        key = cache.key(
            "detections",
            source=video_path,
            start=start_time,
            end=end_time,
            params={
                "detector": "yolov10n-face",
                "available": YOLO_AVAILABLE,
                "num_samples": 5,
                "alpha": 0.3,
                "min_confidence": 0.3,
            },
        )
        cached, hit = cache.get_json("detections", key)
        if hit:
            if progress_callback:
                progress_callback("Face detection cache hit (content hash)")
            return cached
    except Exception:
        cache = key = None

    try:
        cap = cv2.VideoCapture(video_path)
        video_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        video_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        fps = cap.get(cv2.CAP_PROP_FPS)
        video_duration = frame_count / fps if fps > 0 else 0
        cap.release()

        if start_time > video_duration and video_duration > 0:
            start_time = 0
            end_time = min(video_duration, end_time - start_time)

        clip_duration = end_time - start_time
        if clip_duration <= 0:
            start_time = 0
            end_time = video_duration

        result = track_face_smooth(video_path, start_time, end_time, num_samples=5, alpha=0.3)
        if cache is not None and key is not None:
            try:
                cache.put_json(
                    "detections",
                    key,
                    result,
                    meta={"extra": {"video_path": video_path}},
                )
            except Exception:
                pass
        return result
    except Exception as e:
        return {"x_offset": 0, "face_detected": False, "smoothing_enabled": False, "frame_positions": []}


def get_batch_face_data(video_path: str, clips: List[dict], progress_callback=None) -> List[dict]:
    results = []
    for i, clip in enumerate(clips):
        if progress_callback:
            progress_callback(f"Detecting face for clip {i+1}/{len(clips)}...")
        try:
            face_data = get_face_detection_for_clip(video_path, clip["start"], clip["end"], progress_callback)
            clip["x_offset"] = face_data.get("x_offset", 0)
            clip["face_detected"] = face_data.get("face_detected", False)
        except Exception:
            clip["x_offset"] = 0
            clip["face_detected"] = False
        results.append(clip)
    return results
