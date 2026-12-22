"""Bounded independent checks on decoded output pixels, separate from plan QA."""
from __future__ import annotations

from pathlib import Path
from itertools import combinations

import cv2
import numpy as np

from .grid import panel_rects
from .vision import DEFAULT_MODEL, YuNetFaceDetector


def _indices(frames, limit):
    # Include layout changes and shot cuts; spread any remaining budget uniformly.
    cuts = {0, len(frames)-1}
    switches = 0
    for i in range(1, len(frames)):
        prev, now = frames[i-1], frames[i]
        switched = (now["state"], now.get("balanced"), len(now.get("panels", []))) != (
            prev["state"], prev.get("balanced"), len(prev.get("panels", [])))
        if switched or now.get("shot_id") != prev.get("shot_id"):
            cuts.update((i-1, i))
            switches += int(switched and now.get("shot_id") == prev.get("shot_id"))
    if len(cuts) > limit:
        ordered = sorted(cuts)
        cuts = {ordered[i] for i in np.linspace(0, len(ordered)-1, limit, dtype=int)}
    else:
        cuts.update(np.linspace(0, len(frames)-1, limit-len(cuts)+2, dtype=int).tolist())
    return sorted(cuts), switches


def _regions(plan, w, h, scene_h):
    if plan.get("host_strip"):
        from .grid import reaction_plan_rects
        return reaction_plan_rects(plan, w, h)
    position = plan.get("context_position", "top")
    scene = scene_h if plan["state"] == "CONTEXT_STACK" else plan.get("scene_height", 0)
    rects = panel_rects(len(plan.get("panels", [])), w, h, scene, position, balanced=plan.get("balanced", False),
                        host_rows=bool(plan.get("scene_crop")))
    if not rects:
        rects = [(0, scene if position == "top" else 0, w, h-scene)]
    if scene:
        rects.append((0, 0 if position == "top" else h-scene, w, scene))
    return rects


def _same_face_pixels(one, two):
    """Allow for slight detector drift when the same pixels are enlarged in a second row."""
    if cv2.matchTemplate(one, two, cv2.TM_CCOEFF_NORMED)[0, 0] >= .94:
        return True
    # Search only a few pixels around the predicted center. Exclude the
    # edges where the larger crop often includes captions or background.
    for source, target in ((one, two), (two, one)):
        patch = source[7:-7, 7:-7]
        if patch.std() < 12:
            continue
        for size in (34, 32, 36, 30, 38):
            template = cv2.resize(patch, (size, size), interpolation=cv2.INTER_AREA)
            if cv2.matchTemplate(target, template, cv2.TM_CCOEFF_NORMED).max() >= .94:
                return True
    return False


def _inspect(image, faces, regions, captions):
    h, w = image.shape[:2]
    crops = []
    flags = set()
    for face in faces:
        x, y, fw, fh = face.x, face.y, face.w, face.h
        cx, cy = x + fw/2, y + fh/2
        panel = next((i for i, (l, t, pw, ph) in enumerate(regions)
                      if l <= cx < l+pw and t <= cy < t+ph), None)
        if panel is None:
            continue
        l, t, pw, ph = regions[panel]
        if y < t or y+fh > t+ph or x < l or x+fw > l+pw:
            flags.add("edge")
        if fh < .075*h:
            flags.add("small")
        for cue in captions:
            c = cue.get("output_box", cue)
            if (abs(c["x"]-cx) < .5*c["width"] + .4*fw and
                    abs(c["y"]-(y+.39*fh)) < .5*c["height"] + .10*fh):
                flags.add("caption_eye_risk")
        if len(regions) == 1 or min(fw, fh) < 32:
            continue
        roi = image[max(0, int(y)):min(h, int(y+fh)), max(0, int(x)):min(w, int(x+fw))]
        if roi.size:
            gray = cv2.resize(cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY), (48, 48), interpolation=cv2.INTER_AREA)
            if gray.std() > 12:
                crops.append((panel, gray))
    for (a, one), (b, two) in combinations(crops, 2):
        if a != b and _same_face_pixels(one, two):
            flags.add("duplicate")
            break
    return flags


def _quality_flags(image, faces, regions, plan):
    flags = set()
    panels = plan.get("panels") or []
    if len(panels) == 3 and not plan.get("balanced") and not plan.get("scene_height"):
        labels = [panel.get("label") for panel in panels]
        if plan.get("speaker") and plan.get("speaker") in labels[1:] and plan.get("speaker") != labels[0]:
            flags.add("speaker_mismatch")
    for i, (x, y, w, h) in enumerate(regions):
        sample = image[y:y+h:8, x:x+w:8]
        if sample.size and sample.std() < 2:
            flags.add("blank_panel")
        crop = panels[i].get("crop") if i < len(panels) else plan.get("crop") if i == 0 else None
        if plan.get("host_strip") and i == len(panels):
            _, _, cw, ch = plan["scene_crop"]
            if max(w / max(1, cw), h / max(1, ch)) > 2.5:
                flags.add("excessive_upscale")
        elif crop:
            cw, ch = (crop["w"], crop["h"]) if isinstance(crop, dict) else (
                crop[2] - crop[0], crop[3] - crop[1])
            if max(w / max(1, cw), h / max(1, ch)) > 2.5:
                flags.add("excessive_upscale")
        for face in faces:
            if not (x <= face.x + face.w/2 < x+w and y <= face.y + face.h/2 < y+h):
                continue
            if face.h > .65*h:
                flags.add("oversized_face")
            if min(face.w, face.h) < 96:
                continue
            roi = image[max(y, int(face.y)):min(y+h, int(face.y+face.h)),
                        max(x, int(face.x)):min(x+w, int(face.x+face.w))]
            if roi.size:
                gray = cv2.cvtColor(cv2.resize(roi, (96, 96), interpolation=cv2.INTER_AREA),
                                    cv2.COLOR_BGR2GRAY)
                if gray.std() > 12 and cv2.Laplacian(gray, cv2.CV_32F).var() < 18:
                    flags.add("soft_face")
    return flags


def _foreground_faces(faces, plan, w, h, scene_h):
    """Discard detections in the decorative blurred copy of a fitted scene."""
    if plan["state"] != "FIT_BLUR":
        return faces
    if plan.get("content_box"):
        _, _, sw, sh = plan["content_box"]
        scene_h = min(h, round(w * sh / max(1, sw)))
    return [face for face in faces if abs(face.y + face.h / 2 - h / 2) <= scene_h / 2]


def _blurred_solo(image, plan, scene_h, detector):
    """Require two matching horizontal seams, soft outer bands and one clear face."""
    h, w = image.shape[:2]
    if (not 0 < scene_h < h * .55 or plan.get("content_box")
            or plan.get("state") not in {"SINGLE", "FIT_BLUR"}
            or plan.get("fit_reason") not in {None, "", "no_face", "missing_track", "legacy"}):
        return False
    top = (h - scene_h) // 2
    end = top + scene_h
    if top < 12:
        return False
    # Sample columns but keep the real row coordinates of the edges.
    gray = cv2.cvtColor(image[:, ::6], cv2.COLOR_BGR2GRAY)
    edges = cv2.absdiff(gray[1:], gray[:-1]).mean(axis=1)
    for seam in (top, end):
        if edges[seam-4:seam+4].max() < 6:
            return False
    if max(np.median(edges[:top-5]), np.median(edges[end+5:])) > .7:
        return False
    people = detector.detect_scaled(image[top:end], w, scene_h, min(640, w))
    if len(people) != 1:
        return False
    face = people[0]
    return (.16 * scene_h <= face.h <= .62 * scene_h
            and .20 * w < face.x + face.w / 2 < .80 * w)


def _repeated_face(plan):
    """Two panel windows fully containing the same tracked face duplicate it."""
    if plan.get("state") != "STACK" or plan.get("scene_height") or plan.get("host_strip"):
        return False
    panels = plan.get("panels", ())
    for panel in panels:
        face = panel.get("face_box")
        if not face:
            continue
        x, y, w, h = face
        for other in panels:
            crop = other.get("crop")
            if other is panel or not isinstance(crop, dict):
                continue
            if (crop["x1"] <= x and crop["y1"] <= y and
                    x + w <= crop["x1"] + crop["w"] and y + h <= crop["y1"] + crop["h"]):
                return True
    return False


def shot_repairs(frames, audit):
    """Keep healthy cuts intact. A safety correction always wins over zoom."""
    repairs = {str(s): "portrait" for s in audit.get("solo_shots", [])}
    unsafe = set(audit.get("duplicate_shots", [])) if audit.get("persistent_duplicate") else set()
    for frame in frames:
        if (frame.get("twin_panel_detected") or
                (frame.get("face_present") and frame.get("contains_face") is False)):
            unsafe.add(frame.get("shot_id"))
    repairs.update({str(s): "fit" for s in unsafe if s is not None})
    return repairs


def audit_output(path, frames, fps, config, captions, scene_h):
    """Sample frames sequentially. Missing observations never count as clean."""
    limit = min(48, max(0, int(config.get("output_audit", {}).get("max_samples", 24))))
    if not frames or limit < 2:
        return {"status": "disabled" if limit < 2 else "unavailable"}
    model = Path(config.get("faces", {}).get("model_path") or "models/"+DEFAULT_MODEL)
    detector = YuNetFaceDetector(Path(__file__).parent / model, score_threshold=.78)
    if not detector.available():
        return {"status": "unavailable", "reason": "model"}
    sample, switches = _indices(frames, limit)
    cap = cv2.VideoCapture(str(path))
    read = expected = missing = detected = 0
    advisory = ("blank_panel", "soft_face", "oversized_face", "speaker_mismatch", "excessive_upscale")
    events = {k: [] for k in ("duplicate", "edge", "small", "caption_eye_risk", *advisory)}
    duplicate_counts = {}
    overlap_counts = {}
    for frame in frames:
        sid = frame.get("shot_id")
        if sid is not None and _repeated_face(frame):
            overlap_counts[sid] = overlap_counts.get(sid, 0) + 1
    overlap_shots = {sid for sid, count in overlap_counts.items() if count >= max(3, .5 * fps)}
    solo_hits = {}
    try:
        current = -1
        for i in sample:
            while current < i:
                if not cap.grab():
                    break
                current += 1
            if current != i:
                break
            ok, image = cap.retrieve()
            if not ok:
                continue
            read += 1
            plan = frames[i]
            h, w = image.shape[:2]
            faces = detector.detect_scaled(image, w, h, min(w, 640 if plan["state"] == "STACK" else 384))
            faces = _foreground_faces(faces, plan, w, h, scene_h)
            detected += bool(faces)
            if plan.get("face_present"):
                expected += 1
                missing += not faces
            active = [c for c in captions if c["start"] <= i/fps < c["end"]]
            regions = _regions(plan, w, h, scene_h)
            flags = _inspect(image, faces, regions, active)
            sid = plan.get("shot_id")
            if sid is not None and "duplicate" in flags:
                duplicate_counts[sid] = duplicate_counts.get(sid, 0) + 1
            if sid is not None and _blurred_solo(image, plan, scene_h, detector):
                solo_hits.setdefault(sid, []).append(i)
            for key in flags | _quality_flags(image, faces, regions, plan):
                events[key].append(round(i/fps, 3))
    except cv2.error:
        return {"status": "unavailable", "reason": "decode_or_detection"}
    finally:
        cap.release()
    # Edge detections can include source cuts. Only persistent near-identical
    # crops across panels are strong enough to trigger automatic correction.
    decoded_duplicate = len(events["duplicate"]) >= max(2, detected * .2)
    repeated = bool(overlap_shots) or decoded_duplicate
    duplicate_shots = overlap_shots | {sid for sid, n in duplicate_counts.items()
                                       if decoded_duplicate or n >= 2}
    risks = [k for k in ("edge", "caption_eye_risk", "duplicate") if events[k]]
    if repeated and "duplicate" not in risks:
        risks.append("duplicate")
    risks.extend(k for k in advisory if len(events[k]) >= max(2, .2 * read))
    solo_shots = sorted(sid for sid, hits in solo_hits.items()
                        if len(hits) >= 2 and hits[-1] - hits[0] >= .6 * fps)
    if solo_shots:
        risks.append("solo_in_blurred_frame")
    if expected and missing > .4 * expected:
        risks.append("low_coverage")
    if switches > max(2, len(frames)/fps/2):
        risks.append("frequent_switches")
    if detected and len(events["small"]) > .5 * detected:
        risks.append("small_faces")
    if read != len(sample):
        risks.append("incomplete_decode")
    return dict(status="unavailable" if not read else "review" if risks else "pass",
                samples=read, expected_face_samples=expected, detected_face_samples=detected,
                missing_face_samples=missing, within_shot_switches=switches,
                persistent_duplicate=repeated, duplicate_shots=sorted(duplicate_shots),
                solo_shots=solo_shots, risks=risks, events_s=events)


def audit_untracked(path, source, mode):
    """Inspect real pixels when the last-resort encoder has no framing plan."""
    cap = cv2.VideoCapture(str(path))
    original = cv2.VideoCapture(str(source))
    try:
        count, fps = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), cap.get(cv2.CAP_PROP_FPS)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        sw, sh = original.get(cv2.CAP_PROP_FRAME_WIDTH), original.get(cv2.CAP_PROP_FRAME_HEIGHT)
    finally:
        cap.release()
        original.release()
    if not fps or not 0 < count <= 36000 or not sw or not sh:
        return {"status": "unavailable"}
    plan = dict(state="FIT_BLUR", shot_id=0, fit_reason="legacy")
    audit = audit_output(path, [plan] * count, fps, {}, [], round(width * sh / sw))
    return dict(status="review", output_audit=audit,
                layout_decision=dict(mode="fit", requested_mode=mode, reason="legacy"))
