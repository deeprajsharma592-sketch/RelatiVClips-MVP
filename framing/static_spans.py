"""Validate and group per-frame render plans into static FFmpeg spans.

The static-crop fast path only handles plans made of safe, static ``SINGLE``
crops (a tracked face or an explicit content crop) optionally mixed with full
frame ``FIT_BLUR`` spans.  Anything else returns ``None`` so the caller falls
back to the existing frame-by-frame renderer.  The helper is intentionally
strict: a plan either maps exactly onto bounded FFmpeg trim/crop ranges or it
does not use the fast path at all.

Real crop plans carry sub-pixel tracking jitter, so geometry is snapped to
even integers and span signatures are bucketed to ``JITTER_TOLERANCE`` pixels.
That keeps a moving crop inside one span instead of rejecting the whole clip,
while a genuine geometry change (a new shot) still ends the span.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

MIN_SPAN_FRAMES = 8
# Every extra branch costs a frame copy in the ffmpeg split graph; measured
# peak is ~480 MB at 8 spans (1080p) and ~306 MB at 1, so cap at 8.
MAX_SPANS = 8
# Tracking wobble below this many pixels keeps the same span signature.
JITTER_TOLERANCE = 16
# A short span may only be absorbed when its geometry is this close to the
# neighbour that absorbs it; anything larger would flash the wrong crop.
ABSORB_TOLERANCE = 16

_ALLOWED_STATES = {"SINGLE", "FIT_BLUR"}


def _as_finite(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _snap_even(value: float, *, round_up: bool) -> int:
    scaled = value / 2.0
    snapped = math.ceil(scaled) if round_up else math.floor(scaled)
    return int(snapped * 2)


def _parse_crop(frame: Dict[str, Any], src_w: int, src_h: int) -> Optional[Tuple[int, int, int, int]]:
    """Return an even, in-bounds ``(x1, y1, w, h)`` crop or ``None``.

    Sub-pixel and odd geometry from the tracker is snapped outward to even
    integers so the FFmpeg crop/scale graph stays exact; the caller's span
    bucket absorbs the resulting sub-pixel shift.
    """
    crop = frame.get("crop")
    if isinstance(crop, dict):
        values = [crop.get(key) for key in ("x1", "y1", "w", "h")]
        if any(value is None for value in values):
            return None
        parsed = [_as_finite(value) for value in values]
        if any(value is None for value in parsed):
            return None
        x1f, y1f, wf, hf = parsed  # type: ignore[misc]
        x2f, y2f = x1f + wf, y1f + hf
    elif isinstance(crop, (list, tuple)) and len(crop) == 4:
        parsed = [_as_finite(value) for value in crop]
        if any(value is None for value in parsed):
            return None
        x1f, y1f, x2f, y2f = parsed  # type: ignore[misc]
    else:
        return None

    if x2f <= x1f or y2f <= y1f:
        return None

    x1 = _snap_even(x1f, round_up=False)
    y1 = _snap_even(y1f, round_up=False)
    x2 = _snap_even(x2f, round_up=True)
    y2 = _snap_even(y2f, round_up=True)
    x1 = max(0, min(x1, src_w - 2))
    y1 = max(0, min(y1, src_h - 2))
    x2 = max(x1 + 2, min(x2, src_w))
    y2 = max(y1 + 2, min(y2, src_h))
    w = x2 - x1
    h = y2 - y1
    if w <= 0 or h <= 0:
        return None
    return int(x1), int(y1), int(w), int(h)


def _bucket(crop: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    x1, y1, w, h = crop
    tol = float(JITTER_TOLERANCE)
    return (
        int(round(x1 / tol)),
        int(round(y1 / tol)),
        int(round(w / tol)),
        int(round(h / tol)),
    )


def _crop_distance(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> int:
    return max(abs(a[i] - b[i]) for i in range(4))


def _has_face(frame: Dict[str, Any]) -> bool:
    faces = frame.get("faces")
    if not isinstance(faces, (list, tuple)) or not faces:
        return False
    return any(bool(face) for face in faces)


def _shot_key(frame: Dict[str, Any]) -> Any:
    shot_id = frame.get("shot_id")
    try:
        hash(shot_id)
    except TypeError:
        return repr(shot_id)
    return shot_id


def plan_spans(
    frames: Sequence[Dict[str, Any]],
    src_w: int,
    src_h: int,
) -> Optional[List[Dict[str, Any]]]:
    """Return static render spans for ``frames`` or ``None`` when unsafe.

    Each returned span contains ``start_frame`` (inclusive), ``end_frame``
    (exclusive), ``frames``, ``state`` and, for ``SINGLE`` spans, the exact
    even ``crop`` / ``x1, y1, w, h`` geometry.  Spans are consecutive and must
    each cover at least ``MIN_SPAN_FRAMES`` frames.  At least one ``SINGLE``
    span is required because the pure-blur path already exists upstream.

    A crop may change between shots but never inside one, except for
    ``JITTER_TOLERANCE``-pixel tracking wobble, which keeps the shot's first
    geometry.  Short boundary spans are absorbed into a close neighbour.
    """
    if not isinstance(frames, (list, tuple)) or not frames:
        return None
    width = _as_finite(src_w)
    height = _as_finite(src_h)
    if width is None or height is None or width <= 0 or height <= 0:
        return None
    width, height = int(width), int(height)

    any_frame_idx = any(isinstance(frame, dict) and "frame_idx" in frame for frame in frames)
    spans: List[Dict[str, Any]] = []
    shot_crops: Dict[Any, Tuple[int, int, int, int]] = {}

    for index, frame in enumerate(frames):
        if not isinstance(frame, dict):
            return None

        if any_frame_idx:
            frame_idx = _as_finite(frame.get("frame_idx"))
            if frame_idx is None or frame_idx != index:
                return None

        state = frame.get("state")
        if state not in _ALLOWED_STATES:
            return None
        if frame.get("is_unsafe") or frame.get("is_offscreen"):
            return None
        if frame.get("panels") or frame.get("scene_crop") or frame.get("scene_height"):
            return None
        if frame.get("content_box"):
            return None

        zoom_scale = frame.get("zoom_scale", 1.0)
        zoom = _as_finite(zoom_scale)
        if zoom is None or zoom < 1.0:
            return None

        if state == "SINGLE":
            if not _has_face(frame) and not bool(frame.get("is_content_crop")):
                return None
            crop = _parse_crop(frame, width, height)
            if crop is None:
                return None
            if zoom > 1.000001:
                # Real plans carry small zooms; apply them as a centred crop so
                # the span geometry matches what the OpenCV path would show.
                if zoom > 1.12:
                    return None
                x1, y1, w, h = crop
                zoom_w = max(2, int(round(w / zoom)))
                zoom_h = max(2, int(round(h / zoom)))
                zoom_w -= zoom_w % 2
                zoom_h -= zoom_h % 2
                x1 = x1 + (w - zoom_w) // 2
                y1 = y1 + (h - zoom_h) // 2
                crop = (x1, y1, zoom_w, zoom_h)
            key = _shot_key(frame)
            if key is not None:
                known = shot_crops.get(key)
                if known is not None:
                    if _crop_distance(known, crop) > JITTER_TOLERANCE:
                        # A crop may change between shots, never inside one shot.
                        return None
                    crop = known
                else:
                    shot_crops[key] = crop
            # Frames without a shot id may change crop freely; the bucketed
            # signature splits spans and MAX_SPANS bounds the result.
            signature: Tuple[Any, ...] = ("SINGLE", _bucket(crop))
            x1, y1, w, h = crop
        else:
            signature = ("FIT_BLUR", None)
            x1 = y1 = w = h = None

        if spans and spans[-1]["_signature"] == signature:
            spans[-1]["end_frame"] = index + 1
            spans[-1]["_crop"] = spans[-1].get("_crop") or (
                (x1, y1, w, h) if state == "SINGLE" else None
            )
        else:
            span: Dict[str, Any] = {
                "_signature": signature,
                "_crop": (x1, y1, w, h) if state == "SINGLE" else None,
                "start_frame": index,
                "end_frame": index + 1,
                "state": state,
                "crop": [x1, y1, x1 + w, y1 + h] if state == "SINGLE" else None,
            }
            if state == "SINGLE":
                span.update({"x1": x1, "y1": y1, "w": w, "h": h})
            spans.append(span)

    if not any(span["state"] == "SINGLE" for span in spans):
        return None

    # Absorb spans shorter than MIN_SPAN_FRAMES into a close, larger neighbour.
    changed = True
    while changed and len(spans) > 1:
        changed = False
        for i, span in enumerate(spans):
            if span["end_frame"] - span["start_frame"] >= MIN_SPAN_FRAMES:
                continue
            order = [j for j in (i - 1, i + 1) if 0 <= j < len(spans)]
            order.sort(key=lambda j: -(spans[j]["end_frame"] - spans[j]["start_frame"]))
            target_index = order[0]
            target = spans[target_index]
            if span["state"] == "SINGLE" and target["state"] == "SINGLE":
                if _crop_distance(span["_crop"], target["_crop"]) > ABSORB_TOLERANCE:
                    return None
                drift = max(
                    int(target.get("_drift", 0)),
                    _crop_distance(span["_crop"], target["_crop"]),
                )
                if drift > ABSORB_TOLERANCE:
                    return None
                target["_drift"] = drift
            elif span["state"] != target["state"]:
                # Never blend a crop span with a blur span; that would flash.
                return None
            target["start_frame"] = min(target["start_frame"], span["start_frame"])
            target["end_frame"] = max(target["end_frame"], span["end_frame"])
            spans.pop(i)
            changed = True
            break

    if len(spans) > MAX_SPANS:
        return None
    if not any(span["state"] == "SINGLE" for span in spans):
        return None

    for span in spans:
        span["frames"] = span["end_frame"] - span["start_frame"]
        span.pop("_signature", None)
        span.pop("_crop", None)
        span.pop("_drift", None)
        if span["frames"] < MIN_SPAN_FRAMES:
            return None

    return spans
