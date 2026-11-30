"""
Debug Overlay mode for RelatiV Dynamic Framing (spec-0.1, Rule 10).
Draws face boxes, track IDs, speaker state, layout state, and crop rects on frames.

``draw_timeline_overlay`` is the debug-harness variant: it annotates the *source*
frame with every detection, its track id, the planned crop window and the layout
type for that frame.
"""

from __future__ import annotations

import cv2
import numpy as np
from typing import Any, Dict, List, Optional, Sequence, Tuple


def draw_debug_overlay(
    frame: np.ndarray,
    frame_idx: int,
    t_sec: float,
    layout_state: str,
    active_speaker: str,
    zoom_scale: float,
    face_boxes: Optional[List[Dict[str, Any]]] = None,
    crop_boxes: Optional[List[Tuple[float, float, float, float]]] = None,
) -> np.ndarray:
    """
    Draw informative HUD and bounding visualizers on video frame.
    All coordinates in frame's pixel dimensions.
    """
    out_frame = frame.copy()
    h, w = out_frame.shape[:2]

    # 1. Draw Crop Rectangles (Cyan for primary crops)
    if crop_boxes:
        for idx, (x1, y1, x2, y2) in enumerate(crop_boxes):
            color = (255, 200, 0) if idx == 0 else (0, 200, 255)  # BGR
            pt1 = (int(round(x1)), int(round(y1)))
            pt2 = (int(round(x2)), int(round(y2)))
            cv2.rectangle(out_frame, pt1, pt2, color, 3)
            label = f"CROP P{idx+1} (9:{16 if layout_state == 'SINGLE' else 8})"
            cv2.putText(
                out_frame, label,
                (pt1[0] + 10, pt1[1] + 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2, cv2.LINE_AA,
            )

    # 2. Draw Detected Face Boxes & Track IDs
    if face_boxes:
        for face in face_boxes:
            if face is None:
                continue
            if isinstance(face, dict):
                box = face.get("box", [0, 0, 0, 0])
                track_id = face.get("track_id", "?")
            elif isinstance(face, (list, tuple)) and len(face) >= 4:
                box = face[:4]
                track_id = "?"
            else:
                continue
            is_speaker = (str(track_id) == str(active_speaker))

            fx, fy, fw, fh = map(int, box)
            color = (0, 255, 0) if is_speaker else (0, 165, 255)  # Green for active speaker

            cv2.rectangle(out_frame, (fx, fy), (fx + fw, fy + fh), color, 2)
            face_label = f"ID: {track_id} {'[SPEAKER]' if is_speaker else ''}"
            cv2.putText(
                out_frame, face_label,
                (fx, max(20, fy - 10)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA,
            )

    # 3. Draw Global HUD Overlay (top-left)
    hud_lines = [
        f"TIME: {t_sec:05.2f}s (frame {frame_idx})",
        f"LAYOUT: {layout_state}",
        f"SPEAKER: {active_speaker}",
        f"ZOOM: {zoom_scale:.2f}x",
    ]

    hud_bg_w = 340
    hud_bg_h = 30 + len(hud_lines) * 26
    # Semitransparent dark HUD badge
    overlay = out_frame.copy()
    cv2.rectangle(overlay, (15, 15), (15 + hud_bg_w, 15 + hud_bg_h), (20, 20, 20), -1)
    cv2.addWeighted(overlay, 0.75, out_frame, 0.25, 0, out_frame)
    cv2.rectangle(out_frame, (15, 15), (15 + hud_bg_w, 15 + hud_bg_h), (80, 80, 80), 1)

    y_pos = 42
    for line in hud_lines:
        cv2.putText(
            out_frame, line,
            (28, y_pos),
            cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2, cv2.LINE_AA,
        )
        y_pos += 26

    return out_frame


def _draw_box(frame: np.ndarray, box: Sequence[float], color: Tuple[int, int, int],
              label: str, thickness: int = 2) -> None:
    x, y, w, h = (int(round(float(v))) for v in box[:4])
    cv2.rectangle(frame, (x, y), (x + w, y + h), color, thickness)
    if label:
        ty = max(16, y - 6)
        cv2.putText(frame, label, (x, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)


def draw_timeline_overlay(
    frame: np.ndarray,
    record: Dict[str, Any],
    detections: Optional[Sequence[Dict[str, Any]]] = None,
    time_scale: float = 1.0,
) -> np.ndarray:
    """Annotate a source frame with detections, track ids, crop windows and layout.

    ``record`` is one frame of the harness timeline JSON:
    ``{frame, t, layout_type, state, crops: [{track_id, crop_px, contains_face,
    is_panel}], contains_face, face_valid, segment}``.
    ``time_scale`` scales font/line thickness for small source frames.
    """
    out = frame.copy()
    h, w = out.shape[:2]
    scale = max(0.4, min(1.6, w / 640.0)) * time_scale

    # 1. every detection, with the track id that owns it
    for det in detections or []:
        box = det.get("box") or []
        if len(box) < 4:
            continue
        track_id = det.get("track_id", "?")
        panel = bool(det.get("is_panel"))
        color = (0, 220, 0) if panel else (0, 165, 255)
        label = f"T{track_id} {float(det.get('score', 0.0)):.2f}" if det.get("score") else f"T{track_id}"
        if det.get("bridge"):
            label += " (bridge)"
            color = (140, 140, 140)
        _draw_box(out, box, color, label, max(1, int(round(1.5 * scale))))

    # 2. planned crop window(s)
    for crop in record.get("crops") or []:
        box = crop.get("crop_px") or []
        if len(box) < 4:
            continue
        ok = bool(crop.get("contains_face", True))
        color = (255, 200, 0) if ok else (0, 0, 255)
        label = f"CROP T{crop.get('track_id', '?')}" + ("" if ok else " FACE OUT")
        _draw_box(out, box, color, label, max(2, int(round(2 * scale))))

    # 3. HUD
    seg = record.get("segment") or {}
    lines = [
        f"t={float(record.get('t', 0.0)):6.3f}s f={record.get('frame', 0)}",
        f"layout={record.get('layout_type', '?')} state={record.get('state', '?')}",
        f"segment={float(seg.get('t0', 0.0)):.2f}-{float(seg.get('t1', 0.0)):.2f}s",
        f"reason={str(seg.get('reason', ''))[:28]}",
        f"contain={record.get('contains_face')} visible={record.get('face_valid')}",
    ]
    pad = int(8 * scale)
    line_h = int(18 * scale)
    box_w = int(330 * scale)
    box_h = pad * 2 + line_h * len(lines)
    overlay = out.copy()
    cv2.rectangle(overlay, (pad, pad), (pad + box_w, pad + box_h), (16, 16, 16), -1)
    cv2.addWeighted(overlay, 0.72, out, 0.28, 0, out)
    cv2.rectangle(out, (pad, pad), (pad + box_w, pad + box_h), (90, 90, 90), 1)
    y = pad + line_h
    for line in lines:
        cv2.putText(out, line, (pad + int(6 * scale), y), cv2.FONT_HERSHEY_SIMPLEX,
                    0.45 * scale, (240, 240, 240), 1, cv2.LINE_AA)
        y += line_h
    return out
