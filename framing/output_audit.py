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
        switched = (now["state"], len(now.get("panels", []))) != (
            prev["state"], len(prev.get("panels", [])))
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
    position = plan.get("context_position", "top")
    scene = scene_h if plan["state"] == "CONTEXT_STACK" else plan.get("scene_height", 0)
    rects = panel_rects(len(plan.get("panels", [])), w, h, scene, position)
    if not rects:
        rects = [(0, scene if position == "top" else 0, w, h-scene)]
    if scene:
        rects.append((0, 0 if position == "top" else h-scene, w, scene))
    return rects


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
            gray = cv2.cvtColor(cv2.resize(roi, (32, 32)), cv2.COLOR_BGR2GRAY)
            if gray.std() > 12:
                crops.append((panel, gray))
    for (a, one), (b, two) in combinations(crops, 2):
        if a != b and cv2.matchTemplate(one, two, cv2.TM_CCOEFF_NORMED)[0, 0] >= .94:
            flags.add("duplicate")
            break
    return flags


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
    events = {k: [] for k in ("duplicate", "edge", "small", "caption_eye_risk")}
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
            faces = detector.detect_scaled(image, w, h, min(w, 384))
            detected += bool(faces)
            if plan.get("face_present"):
                expected += 1
                missing += not faces
            active = [c for c in captions if c["start"] <= i/fps < c["end"]]
            for key in _inspect(image, faces, _regions(plan, w, h, scene_h), active):
                events[key].append(round(i/fps, 3))
    except cv2.error:
        return {"status": "unavailable", "reason": "decode_or_detection"}
    finally:
        cap.release()
    # Edge detections can include source cuts. Only persistent near-identical
    # crops across panels are strong enough to trigger automatic correction.
    repeated = len(events["duplicate"]) >= 2 and len(events["duplicate"]) >= detected * .2
    risks = [k for k in ("edge", "caption_eye_risk", "duplicate") if events[k]]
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
                persistent_duplicate=repeated, risks=risks, events_s=events)
