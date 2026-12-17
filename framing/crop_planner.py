"""Crop planning for RelatiV dynamic framing.

The single job of this module: turn a tracked face timeline into a crop window
path that *always* contains the full face box plus margin, in normalised 0..1
source coordinates (edit.json §0.1).

Hard rules implemented here
---------------------------
1. **Containment first.** The crop is sized from every valid face sample in the
   segment (not the median of a whole clip), so a fast move or a close-up can
   never leave a frame with half a face. If containment is impossible for the
   whole segment the caller must emit ``blur_fit`` (see ``segment_is_feasible``).
2. **One crop size per segment.** Size is constant; only the centre moves. This
   removes the zoom breathing that made faces look like they were being pumped.
3. **No smoothing lag.** A causal EMA with velocity feed-forward plus a soft
   deadband. Steady-state lag on constant-velocity motion is ~0 frames instead
   of the ~7.5 frames the old ``gaussian_sigma_s=0.25`` produced.
4. **Repair, never fall back per frame.** After smoothing, the centre is
   projected back into the interval that contains the face. A single bad frame
   shifts the crop by a few pixels instead of flashing to blur_fit.
5. **Reset at scene cuts.** The caller plans one segment per shot, so smoothing
   state never crosses a cut.

Coordinates: every public function works in *source pixels*. ``normalise_*``
converts to edit.json units at the very end.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

# Panel aspects used by the renderer (see s9_render.py / run.py).
ASPECT_SINGLE = 9.0 / 16.0          # 1080x1920
ASPECT_STACK_PANEL = 9.0 / 8.0      # 1080x960


def expand_box(box: Sequence[float], side_frac: float, top_frac: float, bottom_frac: float) -> List[float]:
    """Face box -> required box: side margin (each side) + headroom + chin room."""
    x, y, w, h = (float(v) for v in box[:4])
    mx = side_frac * w
    return [x - mx, y - top_frac * h, w + 2.0 * mx, h + (top_frac + bottom_frac) * h]


def quality_floor(source_height, target_height, minimum):
    """Prefer <=2x enlargement, bounded by the actual available source."""
    return min(1.0, max(minimum, target_height / (2.0 * source_height)))


def window_size_for_box(
    required: Sequence[float],
    aspect: float,
    min_h: float,
    max_h: float,
) -> Tuple[float, float]:
    """Smallest ``aspect`` window (w/h = aspect) that contains ``required``."""
    rw, rh = float(required[2]), float(required[3])
    h_for_width = rw / aspect
    h = max(rh, h_for_width)
    h = min(max(h, min_h), max_h)
    w = h * aspect
    return w, h


def clip_to_frame(box: Sequence[float], src_w: float, src_h: float) -> List[float]:
    """Intersect a box with the source frame (detectors may report slightly outside)."""
    x, y, w, h = (float(v) for v in box[:4])
    x1, y1 = max(0.0, x), max(0.0, y)
    x2, y2 = min(float(src_w), x + w), min(float(src_h), y + h)
    return [x1, y1, max(0.0, x2 - x1), max(0.0, y2 - y1)]


def box_inside(crop_xywh: Sequence[float], face_xywh: Sequence[float], margin_frac: float = 0.0) -> bool:
    """True when ``face`` (optionally shrunk by ``margin_frac`` of the crop) is inside ``crop``."""
    cx, cy, cw, ch = (float(v) for v in crop_xywh[:4])
    fx, fy, fw, fh = (float(v) for v in face_xywh[:4])
    mx = margin_frac * cw
    my = margin_frac * ch
    eps = 1e-6
    return (
        fx >= cx + mx - eps
        and fy >= cy + my - eps
        and fx + fw <= cx + cw - mx + eps
        and fy + fh <= cy + ch - my + eps
    )


def clamp_center(cx: float, cy: float, cw: float, ch: float, src_w: float, src_h: float) -> Tuple[float, float]:
    """Keep a fixed-size window inside the source frame."""
    if cw >= src_w:
        cx = src_w / 2.0
    else:
        cx = min(max(cx, cw / 2.0), src_w - cw / 2.0)
    if ch >= src_h:
        cy = src_h / 2.0
    else:
        cy = min(max(cy, ch / 2.0), src_h - ch / 2.0)
    return cx, cy


def allowed_center_interval(
    face_box: Sequence[float], cw: float, ch: float, margin_frac: float
) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Centre interval that keeps ``face_box`` inside a cw x ch crop.

    Returns ((cx_min, cx_max), (cy_min, cy_max)). The interval is empty when the
    crop is smaller than the face plus margin; callers then retry with
    ``margin_frac=0`` (representing the hard face-box rule).
    """
    fx, fy, fw, fh = (float(v) for v in face_box[:4])
    mx = margin_frac * cw
    my = margin_frac * ch
    cx_min = fx + fw + mx - cw / 2.0
    cx_max = fx - mx + cw / 2.0
    cy_min = fy + fh + my - ch / 2.0
    cy_max = fy - my + ch / 2.0
    return (cx_min, cx_max), (cy_min, cy_max)


def _project(value: float, lo: float, hi: float) -> float:
    """Project into [lo, hi]; if the interval is inverted, use its midpoint."""
    if lo > hi:
        return (lo + hi) / 2.0
    return min(max(value, lo), hi)


def smooth_center_path(
    targets: np.ndarray,
    crop_w: float,
    fps: float,
    dead_zone_frac: float,
    tau_s: float,
    max_speed_px_s: float,
) -> np.ndarray:
    """Causal EMA with velocity feed-forward and a soft deadband.

    ``targets`` is the raw per-frame crop centre (N,). Returns the smoothed
    path with the same shape. Deterministic, O(N).
    """
    n = len(targets)
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    dt = 1.0 / max(1.0, fps)
    dead = max(0.0, dead_zone_frac) * crop_w
    tau = max(1e-3, tau_s)
    alpha = 1.0 - math.exp(-dt / tau)

    out = np.empty(n, dtype=np.float64)
    out[0] = float(targets[0])
    anchor = float(targets[0])
    previous_anchor = anchor
    velocity = 0.0
    max_step = max_speed_px_s * dt
    # For a first-order filter the steady-state lag on a constant-velocity ramp
    # is exactly ((1-a)/a) * dt * v; predict by that much to cancel it.
    lead_s = ((1.0 - alpha) / alpha) * dt

    for i in range(1, n):
        raw = float(targets[i])
        # Soft deadband: ignore motion inside the dead zone. Slow drift is
        # eventually followed because the anchor only moves on the excess, and
        # the velocity estimate is frozen while inside the dead zone (otherwise
        # sub-threshold jitter would leak through the feed-forward term).
        diff = raw - anchor
        if abs(diff) > dead:
            anchor += diff - math.copysign(dead, diff)
            velocity = 0.7 * velocity + 0.3 * ((anchor - previous_anchor) / dt)
        else:
            velocity = 0.0
        previous_anchor = anchor
        # Velocity feed-forward cancels the EMA's steady-state lag.
        predicted = anchor + velocity * lead_s
        step = alpha * (predicted - out[i - 1])
        step = max(-max_step, min(max_step, step))
        out[i] = out[i - 1] + step

    return out


def plan_segment_crop_path(
    face_boxes: Sequence[Optional[Sequence[float]]],
    frame_times: Sequence[float],
    src_w: int,
    src_h: int,
    aspect: float,
    config: Dict[str, Any],
    face_height_frac: float,
    eye_line_frac: float = 0.38,
    side_margin_frac: float = 0.18,
    headroom_frac: float = 0.35,
    chin_frac: float = 0.15,
    min_height_frac: float = 0.35,
    safe_margin_frac: float = 0.05,
    fps: float = 30.0,
    dilate: float = 0.04,
) -> Dict[str, Any]:
    """Plan a contained crop path for one segment/panel.

    ``face_boxes[i]`` is the source-pixel face box at ``frame_times[i]`` or
    ``None`` when the face is not present. Returns::

        {
          "feasible": bool,              # containment achievable for the segment
          "window": (w, h),
          "reason": str,                 # why infeasible, when it is
          "frames": [{"t","crop":[x1,y1,x2,y2],"contains_face":bool,
                      "contains_margin":bool,"face_fully_visible":bool,
                      "face_box":[...]|None}]
        }
    """
    cam = config.get("camera", {})
    dead_zone = float(cam.get("dead_zone_frac", 0.04))
    tau = float(cam.get("smoothing_tau_s", 0.12))
    max_speed = float(cam.get("max_pan_px_per_s", 900.0))

    n = len(frame_times)
    if n == 0:
        return {"feasible": False, "window": (0.0, 0.0), "reason": "empty", "frames": []}

    valid = [(i, [float(v) for v in box[:4]])
             for i, box in enumerate(face_boxes) if box is not None and box[2] > 1 and box[3] > 1]
    if not valid:
        return {"feasible": False, "window": (0.0, 0.0), "reason": "no_face", "frames": []}

    def _work(box: Sequence[float]) -> List[float]:
        """Face box padded by ``dilate`` (interpolation-error safety cushion).

        Only sizing and centring use the padded box; containment is always
        reported against the *real* face box so a full-width crop is not
        declared unsafe just because the cushion crosses the frame edge.
        """
        x, y, w, h = (float(v) for v in box[:4])
        return [x - dilate * w / 2.0, y - dilate * h / 2.0, w * (1 + dilate), h * (1 + dilate)]

    min_h = max(float(src_h) * min_height_frac, 16.0)
    max_h = float(src_h)

    # --- 1. Size the window from the union of per-sample requirements --------
    required_h: List[float] = []
    desired_h: List[float] = []
    for _, box in valid:
        work = _work(box)
        req = expand_box(work, side_margin_frac, headroom_frac, chin_frac)
        _, h_needed = window_size_for_box(req, aspect, 1.0, max_h)
        required_h.append(h_needed)
        desired_h.append(work[3] / max(1e-3, face_height_frac))

    h_req = float(np.max(required_h))
    h_des = float(np.median(desired_h))
    ch = min(max(h_req, h_des), max_h)
    ch = max(ch, min_h)
    cw = ch * aspect
    if cw > src_w:  # cannot fit the requested aspect at this height
        cw = float(src_w)
        ch = cw / aspect
    # Round down to whole pixels so the window never exceeds the frame.
    cw = max(16.0, math.floor(cw))
    ch = max(16.0, math.floor(ch))

    if cw < 16 or ch < 16:
        return {"feasible": False, "window": (cw, ch), "reason": "degenerate_window", "frames": []}

    # Feasibility: every valid sample must fit inside the window at *some*
    # position. If a face is wider than the window the hard rule cannot hold,
    # so the segment must become blur_fit.
    for _, box in valid:
        work = _work(box)
        if work[2] > cw + 0.5 or work[3] > ch + 0.5:
            return {
                "feasible": False,
                "window": (cw, ch),
                "reason": "face_larger_than_window",
                "frames": [],
            }

    # --- 2. Raw targets -----------------------------------------------------
    raw_cx = np.empty(n, dtype=np.float64)
    raw_cy = np.empty(n, dtype=np.float64)
    has_face = np.zeros(n, dtype=bool)
    last_cx = last_cy = None
    for i in range(n):
        box = face_boxes[i]
        if box is None or box[2] <= 1 or box[3] <= 1:
            raw_cx[i] = np.nan
            raw_cy[i] = np.nan
            continue
        fx, fy, fw, fh = (float(v) for v in box[:4])
        raw_cx[i] = fx + fw / 2.0
        raw_cy[i] = fy + fh / 2.0 + (0.5 - eye_line_frac) * ch
        has_face[i] = True
        last_cx, last_cy = raw_cx[i], raw_cy[i]

    # Fill gaps with the nearest valid target (hold, not extrapolate).
    if not has_face.any():
        return {"feasible": False, "window": (cw, ch), "reason": "no_face", "frames": []}
    idx = np.where(has_face)[0]
    for i in range(n):
        if has_face[i]:
            continue
        nearest = idx[np.argmin(np.abs(idx - i))]
        raw_cx[i] = raw_cx[nearest]
        raw_cy[i] = raw_cy[nearest]

    # --- 3. Smooth (with AutoFlip-style stationary tripod lock) -------------
    # If subject motion is modest and a single stationary median crop keeps
    # 100% of valid face frames contained with safe margin, lock the camera
    # like a tripod (zero micro-panning jitter, M6 = 0).
    stationary_frac = float(cam.get("stationary_lock_frac", 0.08))
    used_stationary = False
    if stationary_frac > 0.0 and len(valid) >= 2:
        valid_cxs = raw_cx[idx]
        valid_cys = raw_cy[idx]
        span_x = float(np.max(valid_cxs) - np.min(valid_cxs))
        span_y = float(np.max(valid_cys) - np.min(valid_cys))
        if span_x <= stationary_frac * cw and span_y <= stationary_frac * ch:
            med_cx, med_cy = clamp_center(
                float(np.median(valid_cxs)),
                float(np.median(valid_cys)),
                cw, ch, float(src_w), float(src_h),
            )
            static_crop = [med_cx - cw / 2.0, med_cy - ch / 2.0, cw, ch]
            if all(
                box_inside(static_crop, clip_to_frame(box, src_w, src_h), safe_margin_frac)
                for _, box in valid
            ):
                smooth_cx = np.full(n, med_cx, dtype=np.float64)
                smooth_cy = np.full(n, med_cy, dtype=np.float64)
                used_stationary = True
    if not used_stationary:
        smooth_cx = smooth_center_path(raw_cx, cw, fps, dead_zone, tau, max_speed)
        smooth_cy = smooth_center_path(raw_cy, ch, fps, dead_zone, tau, max_speed)

    # --- 4. Containment repair + clamping ----------------------------------
    frames: List[Dict[str, Any]] = []
    for i in range(n):
        box = face_boxes[i]
        cx, cy = float(smooth_cx[i]), float(smooth_cy[i])
        contains_face = True
        contains_margin = True
        face_present = box is not None and box[2] > 1 and box[3] > 1
        if face_present:
            # Only pixels that exist in the source can be required inside the
            # crop: YuNet occasionally reports a box a pixel or two past the
            # frame edge, which no crop can contain.
            visible = clip_to_frame(box, src_w, src_h)
            box_area = max(1e-6, float(box[2]) * float(box[3]))
            visible_area = visible[2] * visible[3]
            fully_visible = visible_area >= 0.95 * box_area
            work = _work(box)
            (cx_lo, cx_hi), (cy_lo, cy_hi) = allowed_center_interval(work, cw, ch, safe_margin_frac)
            # Prefer the margin-safe interval; fall back to the hard face rule.
            if cx_lo <= cx_hi and cy_lo <= cy_hi:
                cx = _project(cx, cx_lo, cx_hi)
                cy = _project(cy, cy_lo, cy_hi)
                contains_margin = box_inside([cx - cw / 2, cy - ch / 2, cw, ch], work, safe_margin_frac)
            else:
                (cx_lo, cx_hi), (cy_lo, cy_hi) = allowed_center_interval(work, cw, ch, 0.0)
                cx = _project(cx, cx_lo, cx_hi)
                cy = _project(cy, cy_lo, cy_hi)
                contains_margin = False
            contains_face = box_inside([cx - cw / 2, cy - ch / 2, cw, ch], visible, 0.0)

        cx, cy = clamp_center(cx, cy, cw, ch, float(src_w), float(src_h))
        crop = [cx - cw / 2.0, cy - ch / 2.0, cw, ch]
        if face_present:
            contains_face = box_inside(crop, visible, 0.0)
            contains_margin = contains_margin and box_inside(crop, visible, safe_margin_frac)
        else:
            fully_visible = True  # nothing detected here: nothing can be cut

        frames.append({
            "t": round(float(frame_times[i]), 6),
            "crop": [round(float(v), 3) for v in crop],
            "contains_face": bool(contains_face),
            "contains_margin": bool(contains_margin),
            "face_fully_visible": bool(fully_visible),
            "face_present": bool(face_present),
            "face_box": [round(float(v), 2) for v in box[:4]] if face_present else None,
        })

    return {"feasible": True, "window": (cw, ch), "reason": "ok", "frames": frames}


def simplify_keyframes(
    frames: Sequence[Dict[str, Any]],
    src_w: int,
    src_h: int,
    tolerance: float = 0.0015,
) -> List[Dict[str, float]]:
    """Reduce a per-frame crop path to edit.json keyframes (normalised 0..1).

    Keeps t0/t1 and any point that deviates more than ``tolerance`` in
    normalised space (Ramer-Douglas-Peucker on t and x/y/w/h jointly).
    """
    if not frames:
        return []
    pts = []
    for f in frames:
        x, y, w, h = f["crop"]
        pts.append((float(f["t"]),
                    x / src_w, y / src_h, w / src_w, h / src_h))
    if len(pts) <= 2:
        keep = list(range(len(pts)))
    else:
        keep = _rdp(pts, tolerance)
    out = []
    for i in keep:
        t, x, y, w, h = pts[i]
        out.append({
            "t": round(t, 6),
            "x": round(min(1.0, max(0.0, x)), 5),
            "y": round(min(1.0, max(0.0, y)), 5),
            "w": round(min(1.0, max(0.0, w)), 5),
            "h": round(min(1.0, max(0.0, h)), 5),
        })
    return out


def _rdp(points: Sequence[Tuple[float, ...]], tol: float) -> List[int]:
    """Iterative RDP over (t, x, y, w, h) tuples; returns kept indices."""
    n = len(points)
    keep = {0, n - 1}
    stack = [(0, n - 1)]
    while stack:
        lo, hi = stack.pop()
        if hi <= lo + 1:
            continue
        worst = -1.0
        worst_i = -1
        p0, p1 = points[lo], points[hi]
        span = p1[0] - p0[0]
        for i in range(lo + 1, hi):
            p = points[i]
            if span <= 1e-9:
                param = 0.0
            else:
                param = (p[0] - p0[0]) / span
            err = max(abs(p[k] - (p0[k] + (p1[k] - p0[k]) * param)) for k in range(1, 5))
            if err > worst:
                worst = err
                worst_i = i
        if worst > tol and worst_i > lo:
            keep.add(worst_i)
            stack.append((lo, worst_i))
            stack.append((worst_i, hi))
    return sorted(keep)


def default_center_crop(src_w: int, src_h: int, aspect: float) -> List[float]:
    """A safe centre crop with the requested aspect, never larger than the frame."""
    ch = float(src_h)
    cw = ch * aspect
    if cw > src_w:
        cw = float(src_w)
        ch = cw / aspect
    x = (src_w - cw) / 2.0
    y = (src_h - ch) / 2.0
    return [round(x, 3), round(y, 3), round(cw, 3), round(ch, 3)]
