"""Shared subject projection and ASS placement for normal and fallback renders."""
import json
from pathlib import Path

from .caption_layout import place_ass
from .s9_render import context_scene_panel_height


def _face_to_output(face, crop, out_w, out_h, y_offset=0):
    """Map a source [x,y,w,h] face through the exact final crop."""
    if not face or not crop:
        return None
    if isinstance(face, dict):
        fx = float(face.get("x") or face.get("x1") or 0)
        fy = float(face.get("y") or face.get("y1") or 0)
        fw = float(face.get("w") or 0)
        fh = float(face.get("h") or 0)
    elif len(face) >= 4:
        fx, fy, fw, fh = map(float, face[:4])
    else:
        return None

    if isinstance(crop, dict):
        cx = float(crop.get("x1") or crop.get("x") or 0)
        cy = float(crop.get("y1") or crop.get("y") or 0)
        cw = float(crop.get("w") or 0)
        ch = float(crop.get("h") or 0)
    elif len(crop) >= 4:
        cx, cy, x2, y2 = map(float, crop[:4])
        cw, ch = x2 - cx, y2 - cy
    else:
        return None

    if cw <= 0 or ch <= 0:
        return None

    pad_x, pad_y = fw * 0.12, fh * 0.12
    x1 = (fx - pad_x - cx) * out_w / max(1.0, cw)
    y1 = (fy - pad_y - cy) * out_h / max(1.0, ch) + y_offset
    x2 = (fx + fw + pad_x - cx) * out_w / max(1.0, cw)
    y2 = (fy + fh + pad_y - cy) * out_h / max(1.0, ch) + y_offset
    return [round(max(0.0, x1), 1), round(max(y_offset, y1), 1), round(min(out_w, x2), 1), round(min(y_offset + out_h, y2), 1)]


def _caption_geometry(plan_frames, src_w, src_h, out_w, out_h):
    """Project each frame using the same panel dimensions as s9_render."""
    from .grid import panel_rects

    transitions, track = {}, []
    previous = None

    def project(t, face, crop, x, y, w, h):
        box = _face_to_output(face, crop, w, h, y)
        if box and box[0] < box[2] and box[1] < box[3]:
            box[0] += x
            box[2] += x
            track.append({"t": t, "face_box": box, "person_box": None})

    for frame in plan_frames:
        t = float(frame["t"])
        state = frame["state"]
        panels = frame.get("panels") or []
        faces = frame.get("faces") or []
        position = frame.get("context_position", "top")
        scene = frame.get("scene_height") or 0
        if state == "CONTEXT_STACK":
            _, _, sw, sh = frame.get("scene_crop") or (0, 0, src_w, src_h)
            scene = context_scene_panel_height(round(sw), round(sh), out_w, out_h)
        seam = None
        if frame.get("host_strip"):
            seam = out_h // 2
        elif scene:
            seam = out_h - scene if position == "bottom" else scene
        elif state == "STACK":
            seam = out_h // (3 if frame.get("balanced") else 2)
        elif state == "FIT_BLUR":
            # Keep captions clear of the lower inset and its baked-in text.
            _, _, sw, sh = frame.get("content_box") or (0, 0, src_w, src_h)
            if out_w * sh / max(1, sw) <= .40 * out_h:
                seam = round(.735 * out_h)
        key = (state, frame.get("layout_type"), len(panels), seam)
        if key != previous:
            transitions[round(t * 100)] = (key, seam)
            previous = key

        if state == "STACK":
            rects = panel_rects(len(panels), out_w, out_h, scene, position, balanced=frame.get("balanced", False),
                                host_rows=bool(frame.get("scene_crop")))
            scene_y = out_h-scene if position == "bottom" else 0
            if frame.get("host_strip"):
                from .grid import reaction_plan_rects
                rects = reaction_plan_rects(frame, out_w, out_h)
                _, scene_y, _, scene = rects.pop()
            if frame.get("scene_crop"):
                sx, sy, sw, sh = frame["scene_crop"]
                for face in frame.get("scene_faces", []):
                    project(t, face, [sx, sy, sx+sw, sy+sh], 0,
                            scene_y, out_w, scene)
            for panel, rect in zip(panels, rects):
                project(t, panel.get("face_box"), panel.get("crop"), *rect)
        elif state == "FIT_BLUR":
            x, y, w, h = frame.get("content_box") or (0, 0, src_w, src_h)
            scale = min(out_w / max(1, w), out_h / max(1, h))
            fw, fh = round(w * scale), round(h * scale)
            for face in faces:
                project(t, face, [x, y, x+w, y+h], (out_w-fw)//2, (out_h-fh)//2, fw, fh)
        else:
            for face in faces:
                project(t, face, frame.get("crop"), 0, scene if position == "top" else 0,
                        out_w, out_h - scene)
    return transitions, track


def _subject_safe_subtitle(subtitle_path, workdir, subject_track, transitions=None,
                           output_size=(1080, 1920)):
    if not subtitle_path or not Path(subtitle_path).exists():
        return subtitle_path, []
    (workdir / "subject_track.json").write_text(json.dumps(subject_track, indent=2), encoding="utf-8")
    return place_ass(subtitle_path, workdir / "captions_subject_safe.ass",
                     transitions or {}, subject_track, output_size)
