"""Lightweight CV detector for baked-in subtitles and logos in caption zones.

Used by both the HyperFrames edit pipeline (``backend.pipeline.edit_stages`` +
``composer.edit_document``) and the ASS caption renderer so RelatiV avoids
drawing auto-captions on top of existing burned-in subtitles or logos.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import cv2
import numpy as np

#: Bottom ~35% caption collision zone in normalized portrait height.
BOTTOM_ZONE: Tuple[float, float] = (0.60, 0.94)

#: Candidate safe zones outside the bottom collision zone: (name, y_pct, (y0, y1)).
SAFE_ZONES: Tuple[Tuple[str, float, Tuple[float, float]], ...] = (
    ("upper_mid", 24.0, (0.16, 0.31)),
    ("mid_high", 36.0, (0.29, 0.43)),
    ("center_seam", 50.0, (0.43, 0.56)),
)


def _interpolate_kf(keyframes: Sequence[Mapping[str, Any]], t: float) -> Tuple[float, float, float, float]:
    if not keyframes:
        return (0.0, 0.0, 1.0, 1.0)
    ordered = sorted(keyframes, key=lambda k: float(k.get("t", 0.0)))
    if t <= float(ordered[0].get("t", 0.0)):
        k = ordered[0]
        return (float(k.get("x", 0.0)), float(k.get("y", 0.0)), float(k.get("w", 1.0)), float(k.get("h", 1.0)))
    if t >= float(ordered[-1].get("t", 0.0)):
        k = ordered[-1]
        return (float(k.get("x", 0.0)), float(k.get("y", 0.0)), float(k.get("w", 1.0)), float(k.get("h", 1.0)))
    for a, b in zip(ordered, ordered[1:]):
        ta, tb = float(a.get("t", 0.0)), float(b.get("t", 0.0))
        if ta <= t <= tb:
            alpha = (t - ta) / max(1e-6, tb - ta)
            return (
                float(a.get("x", 0.0)) + (float(b.get("x", 0.0)) - float(a.get("x", 0.0))) * alpha,
                float(a.get("y", 0.0)) + (float(b.get("y", 0.0)) - float(a.get("y", 0.0))) * alpha,
                float(a.get("w", 1.0)) + (float(b.get("w", 1.0)) - float(a.get("w", 1.0))) * alpha,
                float(a.get("h", 1.0)) + (float(b.get("h", 1.0)) - float(a.get("h", 1.0))) * alpha,
            )
    k = ordered[-1]
    return (float(k.get("x", 0.0)), float(k.get("y", 0.0)), float(k.get("w", 1.0)), float(k.get("h", 1.0)))


def _crop_patch(frame: np.ndarray, box_norm: Tuple[float, float, float, float], out_w: int, out_h: int) -> np.ndarray:
    h, w = frame.shape[:2]
    nx, ny, nw, nh = box_norm
    x1 = max(0, min(w - 1, int(round(nx * w))))
    y1 = max(0, min(h - 1, int(round(ny * h))))
    x2 = max(x1 + 1, min(w, int(round((nx + nw) * w))))
    y2 = max(y1 + 1, min(h, int(round((ny + nh) * h))))
    roi = frame[y1:y2, x1:x2]
    return cv2.resize(roi, (out_w, out_h), interpolation=cv2.INTER_AREA)


def render_viewport_preview(
    frame: np.ndarray,
    segment: Optional[Mapping[str, Any]],
    t: float,
    *,
    out_w: int = 270,
    out_h: int = 480,
) -> np.ndarray:
    """Project a source frame through ``segment`` geometry onto a 9:16 preview."""
    src_h, src_w = frame.shape[:2]
    if segment is None:
        if src_w <= src_h:
            return cv2.resize(frame, (out_w, out_h), interpolation=cv2.INTER_AREA)
        scale = min(out_w / float(src_w), out_h / float(src_h))
        fg_w, fg_h = max(1, int(round(src_w * scale))), max(1, int(round(src_h * scale)))
        canvas = np.zeros((out_h, out_w, 3), dtype=np.uint8)
        y0 = (out_h - fg_h) // 2
        x0 = (out_w - fg_w) // 2
        canvas[y0:y0 + fg_h, x0:x0 + fg_w] = cv2.resize(frame, (fg_w, fg_h), interpolation=cv2.INTER_AREA)
        return canvas

    kind = str(segment.get("type") or "single_face")
    crops = list(segment.get("crops") or [])
    if kind == "stack_2" and len(crops) >= 2:
        b0 = _interpolate_kf(crops[0].get("keyframes") or [], t)
        b1 = _interpolate_kf(crops[1].get("keyframes") or [], t)
        top = _crop_patch(frame, b0, out_w, out_h // 2)
        bot = _crop_patch(frame, b1, out_w, out_h - out_h // 2)
        return np.vstack([top, bot])

    if kind == "facecam_stack" and crops:
        scene = segment.get("scene") if isinstance(segment.get("scene"), Mapping) else {}
        sc_kf = (scene or {}).get("crop")
        sc_box = (
            (float(sc_kf.get("x", 0.0)), float(sc_kf.get("y", 0.0)), float(sc_kf.get("w", 1.0)), float(sc_kf.get("h", 1.0)))
            if isinstance(sc_kf, Mapping)
            else (0.0, 0.0, 1.0, 1.0)
        )
        fc_box = _interpolate_kf(crops[0].get("keyframes") or [], t)
        pos = str((scene or {}).get("position") or "top")
        p_scene = _crop_patch(frame, sc_box, out_w, out_h // 2)
        p_fc = _crop_patch(frame, fc_box, out_w, out_h - out_h // 2)
        return np.vstack([p_fc, p_scene] if pos == "bottom" else [p_scene, p_fc])

    if kind == "blur_fit":
        box = _interpolate_kf(crops[0].get("keyframes") or [], t) if crops else (0.0, 0.0, 1.0, 1.0)
        pix_w = max(1.0, box[2] * src_w)
        pix_h = max(1.0, box[3] * src_h)
        scale = min(out_w / pix_w, (out_h * 0.72) / pix_h)
        fg_w = max(1, min(out_w, int(round(pix_w * scale))))
        fg_h = max(1, min(out_h, int(round(pix_h * scale))))
        canvas = np.zeros((out_h, out_w, 3), dtype=np.uint8)
        x0 = (out_w - fg_w) // 2
        y0 = (out_h - fg_h) // 2
        canvas[y0:y0 + fg_h, x0:x0 + fg_w] = _crop_patch(frame, box, fg_w, fg_h)
        return canvas

    # single_face or default crop
    if crops:
        box = _interpolate_kf(crops[0].get("keyframes") or [], t)
        return _crop_patch(frame, box, out_w, out_h)
    return cv2.resize(frame, (out_w, out_h), interpolation=cv2.INTER_AREA)


def band_has_baked_text(
    preview_bgr: np.ndarray,
    y_norm_range: Tuple[float, float],
) -> Tuple[bool, float]:
    """Detect burned-in captions/logos in a normalized vertical slice of a 9:16 preview.

    Returns ``(has_text, score)``. Designed for speed and deterministic behavior
    without external OCR binaries.
    """
    h, w = preview_bgr.shape[:2]
    y0 = max(0, min(h - 4, int(round(y_norm_range[0] * h))))
    y1 = max(y0 + 4, min(h, int(round(y_norm_range[1] * h))))
    x0 = max(0, int(round(0.05 * w)))
    x1 = min(w, int(round(0.95 * w)))
    roi = preview_bgr[y0:y1, x0:x1]
    if roi.size == 0:
        return False, 0.0

    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    rh, rw = gray.shape[:2]
    # Isolate bright strokes on dark backing AND dark strokes on bright pills/banners
    k_morph = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
    tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, k_morph)
    blackhat = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, k_morph)
    char_map = np.maximum(tophat, blackhat)

    sobel_x = np.abs(cv2.Sobel(gray.astype(np.float32), cv2.CV_32F, 1, 0, ksize=3))
    binary = (char_map > 28).astype(np.uint8) * 255
    k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 3))
    merged = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, k_close)

    contours, _ = cv2.findContours(merged, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    roi_area = float(max(1, rh * rw))
    text_blobs = 0
    wide_bars = 0
    blob_area = 0.0
    max_glyph_h = max(18, int(round(h * 0.14)))
    for cnt in contours:
        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bh < 5 or bh > max_glyph_h or bw < 10:
            continue
        if (bw / max(1.0, float(bh))) < 1.2:
            continue
        sub_edge = float(sobel_x[by:by + bh, bx:bx + bw].mean())
        sub_char = float(char_map[by:by + bh, bx:bx + bw].mean())
        if sub_edge < 16.0 or sub_char < 16.0:
            continue
        fill = float((binary[by:by + bh, bx:bx + bw] > 0).mean())
        if fill < 0.08:
            continue
        text_blobs += 1
        blob_area += float(bw * bh)
        if bw >= int(rw * 0.16):
            wide_bars += 1

    coverage = blob_area / roi_area
    score = min(1.0, (text_blobs / 3.0) * 0.5 + (wide_bars * 0.35) + min(0.35, coverage * 4.0))
    # Require either multiple word-like blobs OR one wide subtitle/banner bar, and
    # reject full-roi uniform texture (> 55% coverage).
    has_text = (text_blobs >= 2 or wide_bars >= 1) and (0.008 <= coverage <= 0.55)
    return bool(has_text), round(float(score), 4)


def _projected_face_bands(
    detections: Sequence[Mapping[str, Any]],
    segment: Optional[Mapping[str, Any]],
    t: float,
    src_w: int,
    src_h: int,
) -> List[Tuple[float, float]]:
    """Return normalized [y0, y1] intervals on the 9:16 preview occupied by faces."""
    if not detections or src_w <= 0 or src_h <= 0:
        return []
    crops = list((segment or {}).get("crops") or [])
    kind = str((segment or {}).get("type") or "single_face")
    crop_box = _interpolate_kf(crops[0].get("keyframes") or [], t) if crops else (0.0, 0.0, 1.0, 1.0)
    cx, cy, cw, ch = crop_box
    if cw <= 1e-4 or ch <= 1e-4:
        return []

    bands: List[Tuple[float, float]] = []
    for det in detections:
        if not isinstance(det, Mapping):
            continue
        # Handle both track-style {"samples": [...]} and direct box dicts
        box = None
        if "samples" in det:
            for s in det.get("samples") or []:
                if abs(float(s.get("t", -1.0)) - t) <= 0.35 and s.get("box"):
                    box = s["box"]
                    break
        elif "box" in det:
            box = det.get("box")
        elif "face_box" in det:
            box = det.get("face_box")
        if not box or len(box) < 4:
            continue
        bx, by, bw, bh = (float(v) for v in box[:4])
        # If coordinates appear pixel-based, normalise by source dimensions
        if max(bx, by, bw, bh) > 1.5:
            ny0 = by / float(src_h)
            ny1 = (by + bh) / float(src_h)
            nx0 = bx / float(src_w)
            nx1 = (bx + bw) / float(src_w)
        else:
            nx0, ny0, nx1, ny1 = bx, by, bx + bw, by + bh
        if kind == "single_face" and crops:
            if nx1 < cx or nx0 > cx + cw:
                continue
            py0 = (ny0 - cy) / ch
            py1 = (ny1 - cy) / ch
            if py1 > 0.0 and py0 < 1.0:
                bands.append((max(0.0, py0), min(1.0, py1)))
        else:
            bands.append((max(0.0, ny0), min(1.0, ny1)))
    return bands


def _zone_overlaps_faces(zone_range: Tuple[float, float], face_bands: Sequence[Tuple[float, float]]) -> bool:
    z0, z1 = zone_range
    for f0, f1 in face_bands:
        inter = min(z1, f1) - max(z0, f0)
        if inter > 0.03:
            return True
    return False


def analyze_baked_text_zones(
    video_path: str | Path,
    *,
    t_start: float = 0.0,
    t_end: Optional[float] = None,
    layout_segments: Sequence[Mapping[str, Any]] = (),
    detections: Sequence[Mapping[str, Any]] = (),
    max_samples: int = 8,
) -> Dict[str, Any]:
    """Sample frames across ``[t_start, t_end]`` and locate baked-in text/logo collisions.

    Returns per-segment decisions matching ``layout_segments`` (or a single
    window entry when ``layout_segments`` is empty): each has ``action`` in
    ``{"keep_default", "relocate", "suppress"}``, optional ``safe_y_pct``, and
    detected ``bottom_text_ratio``.
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {"has_collision": False, "segments": [], "default_action": "keep_default"}

    try:
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if src_w <= 0 or src_h <= 0 or total_frames <= 0:
            return {"has_collision": False, "segments": [], "default_action": "keep_default"}

        file_dur = total_frames / max(1.0, fps)
        start_s = max(0.0, float(t_start))
        end_s = file_dur if t_end is None else min(file_dur, max(start_s + 0.1, float(t_end)))
        clip_dur = max(0.1, end_s - start_s)

        segs = list(layout_segments) if layout_segments else [{"t0": 0.0, "t1": clip_dur, "type": "single_face", "crops": []}]
        seg_results: List[Dict[str, Any]] = []
        any_collision = False

        # Distribute ~max_samples across the clip windows proportionally
        samples_per_seg = max(2, min(4, max(2, max_samples // max(1, len(segs)))))
        for seg in segs:
            s0 = float(seg.get("t0", 0.0))
            s1 = max(s0 + 0.05, float(seg.get("t1", clip_dur)))
            times = np.linspace(
                s0 + 0.15 * (s1 - s0),
                max(s0, s1 - 0.15 * (s1 - s0)),
                num=samples_per_seg,
            )
            bottom_hits = 0
            zone_busy: Dict[str, int] = {name: 0 for name, _, _ in SAFE_ZONES}
            sampled = 0
            for rel_t in times:
                abs_t = min(file_dur - 1.0 / max(1.0, fps), max(0.0, start_s + float(rel_t)))
                f_idx = max(0, min(total_frames - 1, int(round(abs_t * fps))))
                cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
                ok, frame = cap.read()
                if not ok or frame is None:
                    continue
                sampled += 1
                preview = render_viewport_preview(frame, seg if layout_segments else None, float(rel_t))
                has_bot, _ = band_has_baked_text(preview, BOTTOM_ZONE)
                if has_bot:
                    bottom_hits += 1
                face_bands = _projected_face_bands(detections, seg if layout_segments else None, float(rel_t), src_w, src_h)
                for name, _, z_range in SAFE_ZONES:
                    z_text, _ = band_has_baked_text(preview, z_range)
                    if z_text or _zone_overlaps_faces(z_range, face_bands):
                        zone_busy[name] += 1

            if sampled == 0:
                seg_results.append({"t0": s0, "t1": s1, "action": "keep_default", "safe_y_pct": None, "bottom_ratio": 0.0})
                continue

            bot_ratio = bottom_hits / float(sampled)
            if bot_ratio < 0.35:
                seg_results.append({"t0": s0, "t1": s1, "action": "keep_default", "safe_y_pct": None, "bottom_ratio": round(bot_ratio, 3)})
                continue

            any_collision = True
            # Bottom ~35% collides: pick the first clear safe zone (< 35% busy).
            chosen_y: Optional[float] = None
            chosen_name: Optional[str] = None
            for name, y_pct, _ in SAFE_ZONES:
                if (zone_busy[name] / float(sampled)) < 0.35:
                    chosen_y = y_pct
                    chosen_name = name
                    break

            if chosen_y is not None:
                seg_results.append({
                    "t0": s0,
                    "t1": s1,
                    "action": "relocate",
                    "safe_y_pct": chosen_y,
                    "safe_zone": chosen_name,
                    "bottom_ratio": round(bot_ratio, 3),
                })
            else:
                seg_results.append({
                    "t0": s0,
                    "t1": s1,
                    "action": "suppress",
                    "safe_y_pct": None,
                    "bottom_ratio": round(bot_ratio, 3),
                })

        default_action = "keep_default"
        if any_collision:
            actions = [r["action"] for r in seg_results if r["action"] != "keep_default"]
            default_action = actions[0] if actions else "keep_default"

        return {
            "has_collision": any_collision,
            "segments": seg_results,
            "default_action": default_action,
        }
    finally:
        cap.release()


def resolve_edit_captions_for_baked_text(
    captions: Sequence[Mapping[str, Any]],
    collision_report: Optional[Mapping[str, Any]],
    *,
    allow_suppress: bool = True,
) -> List[Dict[str, Any]]:
    """Apply collision decisions to HyperFrames ``edit.json`` captions.

    ``allow_suppress=False`` is used by the motion-template edit pipeline: a
    false-positive detection (e.g. printed text on clothing) must never delete
    spoken captions. Those captions stay in place and the renderer/template owns
    the caption lane and styling.
    """
    if not collision_report or not collision_report.get("has_collision"):
        return [dict(c) for c in captions]
    seg_rules = list(collision_report.get("segments") or [])
    if not seg_rules:
        return [dict(c) for c in captions]

    resolved: List[Dict[str, Any]] = []
    for raw in captions:
        cap_item = dict(raw)
        t_mid = 0.5 * (float(cap_item.get("t0", 0.0)) + float(cap_item.get("t1", 0.0)))
        rule = next(
            (r for r in seg_rules if float(r.get("t0", 0.0)) - 1e-4 <= t_mid <= float(r.get("t1", 0.0)) + 1e-4),
            seg_rules[0],
        )
        action = rule.get("action", "keep_default")
        if action == "suppress":
            if allow_suppress:
                continue
            resolved.append(cap_item)
            continue
        if action == "relocate" and rule.get("safe_y_pct") is not None:
            cap_item["y_pct"] = float(rule["safe_y_pct"])
            cap_item["pill_bg"] = True
        resolved.append(cap_item)
    return resolved


__all__ = [
    "BOTTOM_ZONE",
    "SAFE_ZONES",
    "analyze_baked_text_zones",
    "band_has_baked_text",
    "render_viewport_preview",
    "resolve_edit_captions_for_baked_text",
]
