"""Deterministic inset/video-in-video detector and panel overlap guards.

Detects:
1. Horizontal overlap & 2D IoU between split-screen (``stack_2``) crop windows.
2. Centered embedded 9:16 portrait videos inside 16:9 frames (with dark/blurred
   sidebars and/or corner reaction facecams).
3. Tighter active center content boxes when multi-cam/corner reaction shots
   would otherwise shrink the full 16:9 frame into a tiny ``blur_fit`` band.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import cv2
import numpy as np


def _as_xywh(box: Any) -> Optional[Tuple[float, float, float, float]]:
    if box is None:
        return None
    if isinstance(box, dict):
        if "crop" in box:
            return _as_xywh(box["crop"])
        if all(k in box for k in ("x", "y", "w", "h")):
            return (float(box["x"]), float(box["y"]), float(box["w"]), float(box["h"]))
        if all(k in box for k in ("x1", "y1", "w", "h")):
            return (float(box["x1"]), float(box["y1"]), float(box["w"]), float(box["h"]))
        return None
    if isinstance(box, (list, tuple)) and len(box) >= 4:
        return (float(box[0]), float(box[1]), float(box[2]), float(box[3]))
    return None


def crop_iou(box_a: Any, box_b: Any) -> float:
    """Return 2D Intersection-over-Union for two ``[x, y, w, h]`` boxes."""
    a = _as_xywh(box_a)
    b = _as_xywh(box_b)
    if a is None or b is None:
        return 0.0
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    if aw <= 0.0 or ah <= 0.0 or bw <= 0.0 or bh <= 0.0:
        return 0.0
    ix1, iy1 = max(ax, bx), max(ay, by)
    ix2, iy2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    union = aw * ah + bw * bh - inter
    return (inter / union) if union > 1e-6 else 0.0


def horizontal_overlap_ratio(box_a: Any, box_b: Any) -> float:
    """Return horizontal overlap divided by the narrower crop width."""
    a = _as_xywh(box_a)
    b = _as_xywh(box_b)
    if a is None or b is None:
        return 0.0
    ax, _, aw, _ = a
    bx, _, bw, _ = b
    denom = min(aw, bw)
    if denom <= 1e-6:
        return 0.0
    inter_w = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
    return inter_w / denom


def panel_crops_overlap(
    frames_a: Sequence[Any],
    frames_b: Sequence[Any],
    *,
    max_h_overlap: float = 0.15,
    max_iou: float = 0.15,
) -> bool:
    """True when median horizontal overlap or IoU across aligned panel frames exceeds limit."""
    n = min(len(frames_a), len(frames_b))
    if n == 0:
        return False
    h_vals: List[float] = []
    ious: List[float] = []
    step = max(1, n // 24)
    for idx in range(0, n, step):
        h_vals.append(horizontal_overlap_ratio(frames_a[idx], frames_b[idx]))
        ious.append(crop_iou(frames_a[idx], frames_b[idx]))
    if not h_vals:
        return False
    med_h = float(np.median(h_vals))
    med_iou = float(np.median(ious))
    return med_h > max_h_overlap or med_iou > max_iou


def sample_indices(total_frames, fps, t0, t1, max_samples):
    duration = total_frames / max(1.0, fps)
    start_s = max(0.0, min(duration, float(t0)))
    end_s = duration if t1 is None else max(start_s + 0.05, min(duration, float(t1)))
    n_samples = max(2, min(max_samples, total_frames))
    times = np.linspace(
        start_s + 0.12 * (end_s - start_s),
        max(start_s, end_s - 0.12 * (end_s - start_s)),
        num=n_samples,
    )
    return tuple(dict.fromkeys(max(0, min(total_frames - 1, int(round(float(ts) * fps)))) for ts in times))


def _sample_video_frames(
    cap: cv2.VideoCapture,
    *,
    t0: float = 0.0,
    t1: Optional[float] = None,
    max_samples: int = 6,
    grid_w: int = 320,
    samples=None,
) -> Tuple[List[np.ndarray], int, int]:
    """Decode evenly spaced frames on a capture shared across shots."""
    if not cap.isOpened():
        return [], 0, 0
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if src_w <= 0 or src_h <= 0 or total_frames <= 0:
        return [], src_w, src_h
    grid_h = max(64, int(round(grid_w * src_h / max(1, src_w))))
    frames: List[np.ndarray] = []
    for f_idx in sample_indices(total_frames, fps, t0, t1, max_samples):
        cached = samples.get(f_idx, "inset") if samples else None
        if cached is not None and cached.shape[:2] == (grid_h, grid_w):
            frames.append(cached)
            continue
        # On a sequence of short shots, seeking to every sample repeatedly
        # decodes the same GOP. Walk nearby frames without converting them to BGR.
        gap = f_idx - int(cap.get(cv2.CAP_PROP_POS_FRAMES))
        if gap < 0 or gap > 2 * fps or not all(cap.grab() for _ in range(gap)):
            cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        resized = cv2.resize(frame, (grid_w, grid_h), interpolation=cv2.INTER_AREA)
        frames.append(resized)
    return frames, src_w, src_h


def _corner_face_mask(
    tracks: Iterable[Dict[str, Any]],
    src_w: int,
    src_h: int,
    grid_w: int,
    grid_h: int,
) -> np.ndarray:
    """Boolean mask marking static/corner facecam boxes so they do not pollute sidebar scores."""
    mask = np.zeros((grid_h, grid_w), dtype=bool)
    if src_w <= 0 or src_h <= 0:
        return mask
    src_area = float(src_w * src_h)
    sx = grid_w / float(src_w)
    sy = grid_h / float(src_h)
    for trk in tracks:
        boxes = [s.get("box") for s in trk.get("samples", []) if not s.get("bridge") and s.get("box")]
        if not boxes:
            continue
        arr = np.asarray(boxes, dtype=np.float64)
        mx, my, mw, mh = arr.mean(axis=0)
        area_frac = (mw * mh) / max(1.0, src_area)
        cx_norm = (mx + mw / 2.0) / float(src_w)
        cy_norm = (my + mh / 2.0) / float(src_h)
        is_corner = (cx_norm < 0.34 or cx_norm > 0.66) and (cy_norm < 0.36 or cy_norm > 0.64)
        if not (is_corner and area_frac <= 0.14):
            continue
        pad_x = max(4.0, mw * 0.45)
        pad_y = max(4.0, mh * 0.45)
        x1 = max(0, int(math_floor((mx - pad_x) * sx)))
        y1 = max(0, int(math_floor((my - pad_y) * sy)))
        x2 = min(grid_w, int(math_ceil((mx + mw + pad_x) * sx)))
        y2 = min(grid_h, int(math_ceil((my + mh + pad_y) * sy)))
        if x2 > x1 and y2 > y1:
            mask[y1:y2, x1:x2] = True
    return mask


def math_floor(v: float) -> int:
    return int(np.floor(v))


def math_ceil(v: float) -> int:
    return int(np.ceil(v))


def _has_large_side_faces(tracks: Iterable[Dict[str, Any]], src_w: int, src_h: int) -> bool:
    """True when non-corner medium/large faces sit outside the center column (podcast/two-shot)."""
    if src_w <= 0 or src_h <= 0:
        return False
    src_area = float(src_w * src_h)
    side_faces = 0
    for trk in tracks:
        boxes = [s.get("box") for s in trk.get("samples", []) if not s.get("bridge") and s.get("box")]
        if not boxes:
            continue
        arr = np.asarray(boxes, dtype=np.float64)
        mx, my, mw, mh = arr.mean(axis=0)
        cx_norm = (mx + mw / 2.0) / float(src_w)
        cy_norm = (my + mh / 2.0) / float(src_h)
        area_frac = (mw * mh) / max(1.0, src_area)
        is_corner = (cx_norm < 0.33 or cx_norm > 0.67) and (cy_norm < 0.33 or cy_norm > 0.67)
        if not is_corner and area_frac > 0.03 and (cx_norm < 0.30 or cx_norm > 0.70):
            side_faces += 1
    return side_faces >= 1


def _edited_composition(grays, tracks, src_w, src_h, *, geometry=None) -> bool:
    """Look for a lower video panel between hosts or a document beside a camera."""
    if len(grays) < 2:
        return False
    faces = []
    for track in tracks:
        boxes = [s["box"] for s in track.get("samples", ())
                 if not s.get("bridge") and s.get("box")]
        if len(boxes) < 2:
            continue
        x, y, w, h = np.median(boxes, axis=0)
        if w > 0 and h > 0:
            faces.append(((x + w / 2) / src_w, (y + h / 2) / src_h,
                          w * h / (src_w * src_h)))
    if not faces:
        return False

    height, width = grays[0].shape
    g = np.stack(grays)
    # A slide or document has multiple separated rows of strokes on a
    # mostly flat surface. Ignore the camera column and require the rows
    # to recur across samples. A busy background alone is insufficient.
    if len(faces) == 1:
        cx, _, area = faces[0]
        if area <= 0.025 and (cx < 0.2 or cx > 0.8):
            page = g[:, :, width // 4:] if cx < 0.2 else g[:, :, :3 * width // 4]
            delta = np.abs(np.diff(page, axis=2))
            strokes = (delta > 24).mean(axis=2)
            blank = (delta <= 3).mean(axis=2) > 0.94
            lines = (strokes > 0.10) & ((delta <= 3).mean(axis=2) > 0.55)
            # Count text bands separated by blank rows, not individual scanlines.
            votes = 0
            for text, space in zip(lines, blank):
                bands = np.cumsum(space)[text]
                if len(np.unique(bands)) >= 5 and space.mean() >= 0.25:
                    votes += 1
            if votes >= 0.75 * len(grays):
                return True

    # A regular call grid has a full-width divider. A reaction insert has
    # a horizontal edge that stops inside the frame and two vertical sides
    # extending down from it. Require hosts above it on opposite sides.
    if len(faces) < 2:
        return False
    # Two-pixel differences tolerate resampling across a panel boundary.
    dx = np.abs(g[:, :, 2:] - g[:, :, :-2]) > 7
    dy = np.abs(g[:, 2:] - g[:, :-2]) > 12
    middle = dy[:, :, width // 3:2 * width // 3].mean(axis=2)
    margin = width // 10
    outside = (dy[:, :, :margin].mean(axis=2) + dy[:, :, -margin:].mean(axis=2)) / 2
    tops = (middle >= 0.72) & (middle - outside >= 0.30)
    for row in np.flatnonzero(tops.mean(axis=0) >= 0.75):
        if not 0.42 * height <= row <= 0.71 * height:
            continue
        upper = [x for x, y, _ in faces if y < (row + 1) / height - 0.08]
        if not upper or min(upper) > 0.30 or max(upper) < 0.70:
            continue
        sides = dx[:, row + 3:, :].mean(axis=1)
        # Texture can exceed the contrast threshold across a whole wall.
        # A seam should stand out against at least one adjacent strip.
        nearby = cv2.blur(sides, (5, 1))
        baseline = np.minimum(np.roll(nearby, 5, axis=1), np.roll(nearby, -5, axis=1))
        strong = (sides >= 0.60) & (sides - baseline >= 0.20) & tops[:, row, None]
        columns = np.flatnonzero(strong.mean(axis=0) >= 0.75) + 1
        left = columns[(columns >= margin) & (columns <= width * 0.32)]
        right = columns[(columns >= width * 0.68) & (columns <= width - margin)]
        for x in left:
            centered = abs(right + x - width) <= 0.06 * width
            aspect = (right - x) / (height - row - 1)
            matches = right[centered & (aspect >= 1.35) & (aspect <= 3.2)]
            if len(matches):
                if geometry is not None:
                    # Retain the full inset including graphics near its edges.
                    # Prefer the largest sustained step, not a prop or microphone.
                    edge = np.abs(np.diff(g[:, row + 3:, :], axis=2)).mean(axis=(0, 1))
                    end = int(matches[np.argmax(edge[matches - 1])])
                    geometry["reaction_box"] = [int(x) / width, int(row) / height,
                                                (end - int(x)) / width, (height - int(row)) / height]
                return True
    return False


def _detect_from_sampled_frames(
    frames: Sequence[np.ndarray],
    src_w: int,
    src_h: int,
    tracks: Iterable[Dict[str, Any]] = (),
) -> Dict[str, Any]:
    """Core visual analyzer operating on pre-sampled BGR frames."""
    empty = {
        "preserve_collage": False,
        "has_embedded_portrait": False,
        "embedded_box_norm": None,
        "center_content_box_norm": None,
        "sidebar_ratio": 1.0,
        "confidence": 0.0,
    }
    if len(frames) < 1 or src_w <= src_h * 1.15:
        return empty

    grid_h, grid_w = frames[0].shape[:2]
    grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32) for f in frames]

    # High-frequency edge energy + Laplacian detail catches both solid dark bars
    # and Gaussian-blurred background pillarboxes.
    grad_x_acc = np.zeros((grid_h, grid_w), dtype=np.float32)
    detail_acc = np.zeros((grid_h, grid_w), dtype=np.float32)
    motion_acc = np.zeros((grid_h, grid_w), dtype=np.float32)

    for idx, g in enumerate(grays):
        gx = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3))
        gy = np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3))
        lap = np.abs(cv2.Laplacian(g, cv2.CV_32F, ksize=3))
        grad_x_acc += gx
        detail_acc += 0.5 * (gx + gy) + 0.5 * lap
        if idx > 0:
            motion_acc += np.abs(g - grays[idx - 1])

    n = float(len(grays))
    grad_x = grad_x_acc / n
    detail = detail_acc / n
    motion = motion_acc / max(1.0, n - 1.0)
    energy = detail + 0.6 * motion

    tracks = list(tracks)
    corner_mask = _corner_face_mask(tracks, src_w, src_h, grid_w, grid_h)
    clean_energy = energy.copy()
    if corner_mask.any():
        clean_energy[corner_mask] = 0.0

    # Middle vertical band avoids top/bottom corner facecams cleanly even without tracks.
    mid_y0 = int(round(0.24 * grid_h))
    mid_y1 = int(round(0.76 * grid_h))
    mid_slice = clean_energy[mid_y0:mid_y1, :]
    mid_vx = grad_x[mid_y0:mid_y1, :].mean(axis=0)
    mid_col_e = mid_slice.mean(axis=0)

    # Also measure sharp vertical container seams across full height (middle excluded from corners).
    if corner_mask.any():
        vx_masked = grad_x.copy()
        vx_masked[corner_mask] = 0.0
        full_vx = vx_masked.mean(axis=0)
    else:
        full_vx = mid_vx

    best_score = 0.0
    best_pair: Optional[Tuple[int, int]] = None
    best_ratio = 1.0

    if not _has_large_side_faces(tracks, src_w, src_h):
        left_lo = max(1, int(round(0.20 * grid_w)))
        left_hi = int(round(0.42 * grid_w))
        right_lo = int(round(0.58 * grid_w))
        right_hi = min(grid_w - 2, int(round(0.80 * grid_w)))

        # Candidate portrait width in grid_w pixels is ~ 9/16 * grid_h.
        ideal_w_px = grid_h * (9.0 / 16.0)
        for lx in range(left_lo, left_hi + 1, 2):
            seam_l = float(full_vx[max(0, lx - 2):lx + 3].max())
            adj_l = float(mid_col_e[max(0, lx - 14):max(1, lx - 2)].mean()) if lx > 2 else 0.0
            if seam_l < max(12.0, adj_l * 1.3):
                continue
            for rx in range(right_lo, right_hi + 1, 2):
                span_w = rx - lx
                if span_w < 0.72 * ideal_w_px or span_w > 1.48 * ideal_w_px:
                    continue
                center_x = 0.5 * (lx + rx) / float(grid_w)
                if not (0.36 <= center_x <= 0.64):
                    continue
                seam_r = float(full_vx[max(0, rx - 2):rx + 3].max())
                adj_r = float(mid_col_e[min(grid_w - 1, rx + 2):min(grid_w, rx + 14)].mean()) if rx < grid_w - 2 else 0.0
                if seam_r < max(12.0, adj_r * 1.3):
                    continue
                in_band = mid_col_e[min(lx + 4, rx):max(lx + 5, rx - 4)]
                if in_band.size < 8:
                    continue
                center_e = float(in_band.mean())
                # Immediately flanking strips MUST be quiet sidebars (prevents
                # falsely slicing a narrower 9:16 window out of a wider 4:3/16:9 inset).
                if center_e / max(1.0, max(adj_l, adj_r)) < 1.85:
                    continue
                side_l = mid_col_e[:max(1, lx - 4)]
                side_r = mid_col_e[min(grid_w - 1, rx + 4):]
                side_e = float(np.concatenate([side_l, side_r]).mean()) if (side_l.size + side_r.size) > 0 else center_e
                ratio = center_e / max(1.0, side_e)
                if ratio < 1.9:
                    continue
                # Verify true vertical aspect of active region inside [lx, rx] is portrait.
                col_rows = clean_energy[:, lx + 2:rx - 1].mean(axis=1)
                act_rows = np.where(col_rows >= 0.16 * max(1.0, float(col_rows.max())))[0]
                act_h = float(act_rows[-1] - act_rows[0] + 1) if act_rows.size >= 4 else float(grid_h)
                box_aspect = span_w / max(1.0, act_h)
                if act_h < 0.62 * grid_h or not (0.42 <= box_aspect <= 0.80):
                    continue
                seam_strength = min(seam_l, seam_r)
                symmetry_pen = 1.0 - min(0.5, abs(center_x - 0.5) * 2.0)
                score = (ratio * min(4.0, seam_strength / 18.0)) * symmetry_pen
                if score > best_score:
                    best_score = score
                    best_pair = (lx, rx)
                    best_ratio = ratio

    has_embedded_portrait = False
    embedded_box_norm: Optional[List[float]] = None
    if best_pair is not None and best_score >= 2.2:
        lx, rx = best_pair
        has_embedded_portrait = True
        cx_norm = 0.5 * (lx + rx) / float(grid_w)
        target_w_norm = min(1.0, (src_h * (9.0 / 16.0)) / max(1.0, float(src_w)))
        ex = max(0.0, min(1.0 - target_w_norm, cx_norm - target_w_norm / 2.0))
        embedded_box_norm = [round(ex, 5), 0.0, round(target_w_norm, 5), 1.0]

    # Tighter center content box for corner-reaction / wide inset blur_fit fallback.
    center_box_norm: Optional[List[float]] = None
    col_profile = clean_energy.mean(axis=0)
    row_profile = clean_energy.mean(axis=1)
    peak_col = float(col_profile.max()) if col_profile.size else 0.0
    peak_row = float(row_profile.max()) if row_profile.size else 0.0
    if peak_col > 6.0 and peak_row > 6.0:
        active_cols = np.where(col_profile >= 0.18 * peak_col)[0]
        active_rows = np.where(row_profile >= 0.14 * peak_row)[0]
        if active_cols.size >= 10 and active_rows.size >= 10:
            x0 = max(0.0, (float(active_cols[0]) / grid_w) - 0.03)
            x1 = min(1.0, (float(active_cols[-1] + 1) / grid_w) + 0.03)
            y0 = max(0.0, (float(active_rows[0]) / grid_h) - 0.03)
            y1 = min(1.0, (float(active_rows[-1] + 1) / grid_h) + 0.03)
            bw = x1 - x0
            bh = y1 - y0
            if (bw <= 0.86 or bh <= 0.86) and bw >= 0.28 and bh >= 0.35:
                center_box_norm = [round(x0, 5), round(y0, 5), round(bw, 5), round(bh, 5)]

    geometry = {}
    preserve = _edited_composition(grays, tracks, src_w, src_h, geometry=geometry)
    return {
        **geometry,
        "preserve_collage": preserve,
        "has_embedded_portrait": has_embedded_portrait,
        "embedded_box_norm": embedded_box_norm,
        "center_content_box_norm": center_box_norm,
        "sidebar_ratio": round(float(best_ratio), 3),
        # Persistent vertical dividers or dense UI outside the facecam.
        "screen_detail": bool(np.max(np.mean(grad_x[:, grid_w//5:4*grid_w//5] > 100, axis=0)) > 0.72
                              or np.mean(clean_energy > 120) > 0.14),
        "confidence": round(min(1.0, best_score / 6.0), 3),
    }


def analyze_embedded_layout(
    video_path: str | Path,
    *,
    t0: float = 0.0,
    t1: Optional[float] = None,
    tracks: Iterable[Dict[str, Any]] = (),
    max_samples: int = 6,
) -> Dict[str, Any]:
    """Inspect a landscape video to detect embedded 9:16 boxes or tight center content."""
    cap = cv2.VideoCapture(str(video_path))
    try:
        frames, src_w, src_h = _sample_video_frames(cap, t0=t0, t1=t1, max_samples=max_samples)
        return _detect_from_sampled_frames(frames, src_w, src_h, tracks=tracks)
    finally:
        cap.release()


def _overlay_candidates(frames, tracks, width, height):
    """Find small lower-corner faces without assuming a rectangular webcam border."""
    if width <= height * 1.15 or len(frames) < 2:
        return []
    candidates = []
    for track in tracks:
        boxes = [s["box"] for s in track.get("samples", ())
                 if not s.get("bridge") and s.get("box")]
        if len(boxes) < 3:
            continue
        boxes = np.asarray(boxes, dtype=float) / [width, height, width, height]
        centers = boxes[:, :2] + boxes[:, 2:] / 2
        x, y = np.median(centers, axis=0)
        w, h = np.median(boxes[:, 2:], axis=0)
        if not (min(x, 1-x) < .34 and .66 < y < .94 and .055 <= h <= .25
                and 0 < w * h <= .032 and np.max(centers.std(axis=0)) < .035):
            continue
        # A face pasted over changing footage keeps its texture across cuts.
        # Compare the inner face so the changing show behind it is excluded.
        patches = []
        for frame in (frames[0], frames[-1]):
            fh, fw = frame.shape[:2]
            patch = cv2.getRectSubPix(frame, (max(4, round(.82*w*fw)), max(4, round(.82*h*fh))),
                                      (float(x*fw), float(y*fh)))
            patches.append(cv2.resize(cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY), (24, 24)))
        candidates.append((x, y, h, patches))
    return candidates


def _overlay_continues(previous, current):
    """Require a changing background and a matching lower face across the cut."""
    if not previous or not current:
        return False
    before, left = previous
    after, right = current
    if cv2.absdiff(before, after).mean() < 14:
        return False
    for x, y, h, patches in left:
        for nx, ny, nh, next_patches in right:
            if abs(x-nx) > .045 or abs(y-ny) > .05 or min(h, nh) < .75 * max(h, nh):
                continue
            a, b = patches[-1], next_patches[0]
            if min(a.std(), b.std()) >= 10 and cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0, 0] >= .55:
                return True
    return False


def analyze_shots(video_path, shots, tracks, samples=None):
    """Use one decoder and retain only the current shot's samples."""
    groups = {}
    for track in tracks:
        groups.setdefault(track.get("shot_id"), []).append(track)
    if not groups:
        return {}
    cap = cv2.VideoCapture(str(video_path))
    results = {}
    previous = previous_id = None
    try:
        for shot in shots:
            sid = shot.get("shot_id", 0)
            if sid not in groups:
                previous = None
                continue
            frames, w, h = _sample_video_frames(
                cap, t0=shot["start_s"], t1=shot["end_s"], max_samples=4, samples=samples,
            )
            results[sid] = _detect_from_sampled_frames(frames, w, h, tracks=groups[sid])
            candidates = _overlay_candidates(frames, groups[sid], w, h)
            if not candidates:
                previous = None
                continue
            # Reuse the small frames already decoded for layout analysis.
            current = (cv2.resize(frames[0], (64, 36)), candidates)
            if _overlay_continues(previous, current):
                for key in (previous_id, sid):
                    results[key]["corner_overlay"] = True
                    results[key]["preserve_collage"] = True
            previous = (cv2.resize(frames[-1], (64, 36)), candidates)
            previous_id = sid
    finally:
        cap.release()
    return results


__all__ = [
    "analyze_embedded_layout",
    "crop_iou",
    "horizontal_overlap_ratio",
    "panel_crops_overlap",
]
