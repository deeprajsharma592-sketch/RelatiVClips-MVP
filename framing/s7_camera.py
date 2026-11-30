"""
RelatiV Dynamic Framing: Stage S7 - Camera Path and Smoothing (legacy).

``run_pipeline`` now plans crops with :mod:`framing.crop_planner`, which adds
per-frame containment repair, a scene-cut reset and a lag-free EMA. The helpers
here are kept because tests and older callers import them; they still use the
non-causal Gaussian (``gaussian_sigma_s``) and the old clamp-then-flag logic, so
do not extend this module.

Supports SINGLE (9:16) and STACK (9:8 panels for P1 and P2).
"""

from typing import List, Dict, Any, Tuple, Optional
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import savgol_filter


def smooth_camera_path(
    raw_positions: np.ndarray,
    crop_w: float,
    fps: float,
    config: Dict[str, Any]
) -> np.ndarray:
    """
    Apply cinematic continuous dead-zone filtering, Gaussian / Savgol / One-Euro smoothing,
    and velocity limits to camera coordinates (spec-0.1 AB3).
    Ensures zero step discontinuities and buttery-smooth camera pans.
    """
    cam_cfg = config.get("camera", {})
    smoothing_method = cam_cfg.get("smoothing", "gaussian")
    sigma_s = float(cam_cfg.get("gaussian_sigma_s", 0.4))
    dead_zone_frac = float(cam_cfg.get("dead_zone_frac", 0.05))
    max_pan_speed = float(cam_cfg.get("max_pan_px_per_s", 900.0))

    n_samples = len(raw_positions)
    if n_samples <= 1:
        return np.array(raw_positions, dtype=np.float64)

    # 1. Soft continuous deadband filter (locks camera when motion is within deadband)
    dead_zone = dead_zone_frac * crop_w
    deadbanded = np.empty(n_samples, dtype=np.float64)
    anchor = float(raw_positions[0])
    deadbanded[0] = anchor

    for i in range(1, n_samples):
        diff = float(raw_positions[i]) - anchor
        if abs(diff) > dead_zone:
            excess = diff - np.sign(diff) * dead_zone
            # Continuous pull towards subject outside deadband
            anchor += excess * 0.15
        deadbanded[i] = anchor

    # 2. Smoothing filter selection (applied over deadbanded path for C^inf continuity)
    if smoothing_method == "savgol":
        win = max(3, int(round(sigma_s * fps * 2)) | 1)
        win = min(win, n_samples if n_samples % 2 == 1 else n_samples - 1)
        if win >= 3:
            smoothed = savgol_filter(deadbanded.astype(np.float64), window_length=win, polyorder=2)
        else:
            smoothed = deadbanded.astype(np.float64)
    elif smoothing_method == "one_euro":
        min_cutoff = 1.0
        beta = 0.007
        d_cutoff = 1.0
        dt = 1.0 / max(1.0, fps)
        smoothed = np.empty(n_samples, dtype=np.float64)
        smoothed[0] = deadbanded[0]
        dx = 0.0
        for i in range(1, n_samples):
            a_d = (2 * np.pi * d_cutoff * dt) / (1 + 2 * np.pi * d_cutoff * dt)
            dx = a_d * ((deadbanded[i] - smoothed[i-1]) / dt) + (1 - a_d) * dx
            cutoff = min_cutoff + beta * abs(dx)
            a = (2 * np.pi * cutoff * dt) / (1 + 2 * np.pi * cutoff * dt)
            smoothed[i] = a * deadbanded[i] + (1 - a) * smoothed[i-1]
    else:
        # Non-causal Gaussian smoothing
        sigma_frames = max(1.0, sigma_s * fps)
        smoothed = gaussian_filter1d(deadbanded.astype(np.float64), sigma=sigma_frames, mode="nearest")

    min_raw = np.min(raw_positions)
    max_raw = np.max(raw_positions)
    smoothed = np.clip(smoothed, min_raw, max_raw)

    # 3. Velocity limit
    max_step = max_pan_speed / fps
    limited = np.empty_like(smoothed)
    limited[0] = smoothed[0]
    for i in range(1, n_samples):
        delta = smoothed[i] - limited[i - 1]
        if delta > max_step:
            limited[i] = limited[i - 1] + max_step
        elif delta < -max_step:
            limited[i] = limited[i - 1] - max_step
        else:
            limited[i] = smoothed[i]

    return limited


def clamp_crop_to_frame(
    target_cx: float,
    target_cy: float,
    crop_w: float,
    crop_h: float,
    src_w: int,
    src_h: int,
    face_box: Optional[List[float]],
    config: Dict[str, Any]
) -> Tuple[float, float, List[float], bool]:
    """
    Clamps crop window [x1, y1, x2, y2] to stay inside [0, src_w, 0, src_h].
    Validates face box inside crop with safe margin.
    Returns: (clamped_cx, clamped_cy, [x1, y1, x2, y2], is_unsafe)
    """
    cam_cfg = config.get("camera", {})
    safe_margin_frac = cam_cfg.get("safe_margin_frac", 0.05)

    half_w = crop_w / 2.0
    half_h = crop_h / 2.0

    x1 = target_cx - half_w
    y1 = target_cy - half_h
    x2 = target_cx + half_w
    y2 = target_cy + half_h

    # Clamp X to frame bounds
    if x1 < 0.0:
        x1 = 0.0
        x2 = min(float(src_w), crop_w)
    elif x2 > src_w:
        x2 = float(src_w)
        x1 = max(0.0, float(src_w) - crop_w)

    # Clamp Y to frame bounds
    if y1 < 0.0:
        y1 = 0.0
        y2 = min(float(src_h), crop_h)
    elif y2 > src_h:
        y2 = float(src_h)
        y1 = max(0.0, float(src_h) - crop_h)

    clamped_cx = (x1 + x2) / 2.0
    clamped_cy = (y1 + y2) / 2.0
    crop_box = [float(x1), float(y1), float(x2), float(y2)]

    is_unsafe = False
    if face_box is not None:
        fx, fy, fw, fh = face_box
        safe_margin_x = safe_margin_frac * crop_w
        safe_margin_y = safe_margin_frac * crop_h

        if (fx < x1 + safe_margin_x or
            (fx + fw) > x2 - safe_margin_x or
            fy < y1 + safe_margin_y or
            (fy + fh) > y2 - safe_margin_y):
            is_unsafe = True

    return clamped_cx, clamped_cy, crop_box, is_unsafe


def plan_panel_camera_path(
    track_samples: List[Dict[str, Any]],
    start_frame: int,
    end_frame: int,
    fps: float,
    src_w: int,
    src_h: int,
    aspect_ratio: float,
    face_height_frac: float,
    eye_line_frac: float,
    config: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Generates smoothed and clamped camera path for an individual panel."""
    cam_cfg = config.get("camera", {})
    max_gap_s = float(cam_cfg.get("max_gap_s", 0.25))
    n_frames = end_frame - start_frame
    if n_frames <= 0:
        return []

    frame_times = np.array([(start_frame + i) / fps for i in range(n_frames)], dtype=np.float64)

    # If track samples exist, interpolate continuously across time to eliminate 4-frame stair steps
    if track_samples:
        sample_times = np.array([s["t"] for s in track_samples], dtype=np.float64)
        sample_boxes = [s["box"] for s in track_samples]
        sample_cx = np.array([b[0] + b[2] / 2.0 for b in sample_boxes], dtype=np.float64)
        sample_cy = np.array([b[1] + b[3] / 2.0 for b in sample_boxes], dtype=np.float64)
        sample_w = np.array([b[2] for b in sample_boxes], dtype=np.float64)
        sample_h = np.array([b[3] for b in sample_boxes], dtype=np.float64)

        interp_cx = np.interp(frame_times, sample_times, sample_cx)
        interp_cy = np.interp(frame_times, sample_times, sample_cy)
        interp_w = np.interp(frame_times, sample_times, sample_w)
        interp_h = np.interp(frame_times, sample_times, sample_h)

        # Stable nominal crop height for this entire shot (prevents vertical scale breathing)
        median_face_h = float(np.median(sample_h))
        target_crop_h = median_face_h / max(1e-3, face_height_frac)

        # Guard against extreme zoom-in and pixelation on landscape sources
        # Enforce minimum crop height (preserves source sensor vertical detail)
        if aspect_ratio < 1.0:  # 9:16 vertical crop
            min_src_frac = float(cam_cfg.get("min_source_height_frac", 0.90))
        else:  # STACK panels (9:8)
            min_src_frac = float(cam_cfg.get("min_stack_source_height_frac", 0.55))
        target_crop_h = max(target_crop_h, float(src_h) * min_src_frac)
        target_crop_h = min(target_crop_h, float(src_h))
        target_crop_w = target_crop_h * aspect_ratio
        if target_crop_w > src_w:
            target_crop_w = float(src_w)
            target_crop_h = target_crop_w / aspect_ratio

        # Eye-line framing target
        target_cy = interp_cy + (0.5 - eye_line_frac) * target_crop_h

        raw_cx = interp_cx
        raw_cy = target_cy
        nominal_w = target_crop_w
        nominal_h = target_crop_h

        face_boxes: List[Optional[List[float]]] = []
        is_offscreen_list: List[bool] = []
        for i in range(n_frames):
            t = frame_times[i]
            # Check if within track time range + max_gap
            if np.min(np.abs(sample_times - t)) <= max_gap_s:
                face_boxes.append([
                    round(float(interp_cx[i] - interp_w[i] / 2.0), 2),
                    round(float(interp_cy[i] - interp_h[i] / 2.0), 2),
                    round(float(interp_w[i]), 2),
                    round(float(interp_h[i]), 2),
                ])
                is_offscreen_list.append(False)
            else:
                face_boxes.append(None)
                is_offscreen_list.append(True)
    else:
        # Default center framing when no face samples exist
        def_h = float(src_h)
        def_w = def_h * aspect_ratio
        if def_w > src_w:
            def_w = float(src_w)
            def_h = def_w / aspect_ratio
        raw_cx = np.full(n_frames, src_w / 2.0, dtype=np.float64)
        raw_cy = np.full(n_frames, src_h / 2.0, dtype=np.float64)
        nominal_w = def_w
        nominal_h = def_h
        face_boxes = [None] * n_frames

    # Smooth camera coordinates with continuous deadband and gentle Gaussian ease
    smooth_cx = smooth_camera_path(raw_cx, nominal_w, fps, config)
    smooth_cy = smooth_camera_path(raw_cy, nominal_w, fps, config)

    panel_frames = []
    for i in range(n_frames):
        curr_frame = start_frame + i
        curr_t = frame_times[i]
        ch = float(nominal_h)
        cw = float(nominal_w)

        cx, cy, crop_box, is_unsafe = clamp_crop_to_frame(
            smooth_cx[i], smooth_cy[i], cw, ch, src_w, src_h, face_boxes[i], config
        )

        panel_frames.append({
            "frame_idx": curr_frame,
            "t": round(curr_t, 4),
            "crop": [round(v, 2) for v in crop_box],
            "crop_dict": {
                "x1": round(crop_box[0], 2),
                "y1": round(crop_box[1], 2),
                "w": round(crop_box[2] - crop_box[0], 2),
                "h": round(crop_box[3] - crop_box[1], 2),
            },
            "is_unsafe": is_unsafe,
            "is_offscreen": is_offscreen_list[i] if is_offscreen_list else False,
            "face_box": face_boxes[i]
        })

    return panel_frames


def plan_camera_single_shot(
    track_samples: List[Dict[str, Any]],
    start_frame: int,
    end_frame: int,
    fps: float,
    src_w: int,
    src_h: int,
    config: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Computes smooth camera path for SINGLE speaker (9:16) within a shot."""
    cam_cfg = config.get("camera", {})
    face_h_frac = float(cam_cfg.get("single_face_height_frac", 0.30))
    eye_line_frac = float(cam_cfg.get("eye_line_frac", 0.38))
    aspect_ratio = 9.0 / 16.0

    plans = plan_panel_camera_path(
        track_samples=track_samples,
        start_frame=start_frame,
        end_frame=end_frame,
        fps=fps,
        src_w=src_w,
        src_h=src_h,
        aspect_ratio=aspect_ratio,
        face_height_frac=face_h_frac,
        eye_line_frac=eye_line_frac,
        config=config,
    )
    for p in plans:
        p["state"] = "SINGLE"
    return plans


def plan_camera_context_shot(
    track_samples: List[Dict[str, Any]],
    start_frame: int,
    end_frame: int,
    fps: float,
    src_w: int,
    src_h: int,
    config: Dict[str, Any],
    tracked_aspect_ratio: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Track one subject paired with a full-scene panel without extreme zoom or distortion."""
    cam_cfg = config.get("camera", {})
    out_cfg = config.get("output", {})
    target_w = int(out_cfg.get("width", 1080))
    target_h = int(out_cfg.get("height", 1920))

    if tracked_aspect_ratio is None:
        if src_w > 0 and src_h > 0:
            scene_h = int(round(target_w * (src_h / src_w)))
            tracked_h = max(1, target_h - scene_h)
            tracked_aspect_ratio = target_w / tracked_h
        else:
            tracked_aspect_ratio = 1080.0 / 1312.0

    plans = plan_panel_camera_path(
        track_samples=track_samples,
        start_frame=start_frame,
        end_frame=end_frame,
        fps=fps,
        src_w=src_w,
        src_h=src_h,
        aspect_ratio=tracked_aspect_ratio,
        face_height_frac=float(cam_cfg.get("context_face_height_frac", 0.20)),
        eye_line_frac=float(cam_cfg.get("context_eye_line_frac", 0.35)),
        config=config,
    )
    for plan in plans:
        plan["state"] = "CONTEXT_STACK"
    return plans


def plan_camera_stack_shot(
    p1_samples: List[Dict[str, Any]],
    p2_samples: List[Dict[str, Any]],
    start_frame: int,
    end_frame: int,
    fps: float,
    src_w: int,
    src_h: int,
    config: Dict[str, Any],
    allow_single_fallback: bool = True,
) -> List[Dict[str, Any]]:
    """Computes smooth camera paths for STACK panels (9:8 aspect ratio each)."""
    cam_cfg = config.get("camera", {})
    face_h_frac = float(cam_cfg.get("stack_face_height_frac", 0.35))
    eye_line_frac = float(cam_cfg.get("eye_line_frac", 0.38))
    # Each panel is 1080x960 -> 9:8
    aspect_ratio = 9.0 / 8.0

    p1_plans = plan_panel_camera_path(
        track_samples=p1_samples,
        start_frame=start_frame,
        end_frame=end_frame,
        fps=fps,
        src_w=src_w,
        src_h=src_h,
        aspect_ratio=aspect_ratio,
        face_height_frac=face_h_frac,
        eye_line_frac=eye_line_frac,
        config=config,
    )

    p2_plans = plan_panel_camera_path(
        track_samples=p2_samples,
        start_frame=start_frame,
        end_frame=end_frame,
        fps=fps,
        src_w=src_w,
        src_h=src_h,
        aspect_ratio=aspect_ratio,
        face_height_frac=face_h_frac,
        eye_line_frac=eye_line_frac,
        config=config,
    )

    stack_plans = []
    n_frames = min(len(p1_plans), len(p2_plans))
    for i in range(n_frames):
        p1 = p1_plans[i]
        p2 = p2_plans[i]
        p1_off = p1.get("is_offscreen", False)
        p2_off = p2.get("is_offscreen", False)
        single_fallback = None
        if allow_single_fallback:
            if p1_off and not p2_off:
                single_fallback = "P2"
            elif p2_off and not p1_off:
                single_fallback = "P1"
            elif p1_off and p2_off:
                single_fallback = "none"

        stack_plans.append({
            "frame_idx": p1["frame_idx"],
            "t": p1["t"],
            "state": "STACK",
            "single_fallback": single_fallback,
            "panels": [
                {
                    "panel": "top",
                    "track": "P1",
                    "crop": p1["crop_dict"],
                    "face_box": p1["face_box"],
                    "is_unsafe": p1["is_unsafe"] or p1_off,
                },
                {
                    "panel": "bottom",
                    "track": "P2",
                    "crop": p2["crop_dict"],
                    "face_box": p2["face_box"],
                    "is_unsafe": p2["is_unsafe"] or p2_off,
                }
            ],
            "is_unsafe": p1["is_unsafe"] or p2["is_unsafe"],
        })

    return stack_plans
