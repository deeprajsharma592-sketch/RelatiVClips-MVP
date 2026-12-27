"""Deterministic Edit checks. No media I/O, inference or repair.

Boxes are normalized (x, y, width, height), top-left origin. Face boxes
are in the source, mouth and overlay boxes on the final canvas. Never
compare coordinates across the crop. Times are edit-relative seconds.
See docs/edit-qc/RUBRIC.md for the measurement sidecar.
"""

from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from fractions import Fraction
from itertools import accumulate
from typing import Any, Mapping

from composer.presets import CANVAS_H, CANVAS_W, caption_safe_zone
from schemas.edit import DEFAULT_FPS, PRODUCT_SIZE, EditValidationError, parse_edit_document

Row = Mapping[str, Any]
Rect = tuple[float, float, float, float]
EPS = 1e-9


def expected_media_properties(doc: Row) -> dict:
    w, h = doc.get("size", PRODUCT_SIZE)
    return {"duration": doc["duration"], "fps": doc.get("fps", DEFAULT_FPS), "w": w, "h": h}


def _rect(value) -> Rect:
    if isinstance(value, Mapping):
        value = [value[k] for k in ("x", "y", "w", "h")]
    if not isinstance(value, (list, tuple)):
        raise ValueError("expected rectangle")
    x, y, w, h = map(float, value)
    if not all(map(math.isfinite, (x, y, w, h))) or min(w, h) <= 0:
        raise ValueError("invalid rectangle")
    return x, y, w, h


def _intersects(a: Rect, b: Rect) -> bool:
    x, y, w, h = a
    u, v, s, t = b
    return min(x + w, u + s) > max(x, u) + EPS and min(y + h, v + t) > max(y, v) + EPS


def _box(doc, item, key):
    return item.get("rect") or item.get("box") or (doc.get("overlay_boxes") or {}).get(key)


def caption_safe_area_violations(doc: Row) -> list[dict]:
    """Use the platform box from composer. A center alone cannot certify fit."""
    zone = caption_safe_zone()
    failures = []
    for i, cap in enumerate(doc.get("captions", [])):
        box = _box(doc, cap, f"captions[{i}]")
        reason = "caption_outside_safe_area"
        if box is None:
            center = cap.get("y_pct")
            if center is None or zone.top <= center * CANVAS_H / 100 <= zone.bottom:
                reason = "caption_box_missing"
        else:
            x, y, w, h = _rect(box)
            if (
                x * CANVAS_W >= zone.left - EPS and (x + w) * CANVAS_W <= zone.right + EPS
                and y * CANVAS_H >= zone.top - EPS and (y + h) * CANVAS_H <= zone.bottom + EPS
            ):
                continue
        failures.append({"caption_index": i, "t0": cap["t0"], "t1": cap["t1"], "reason": reason})
    return failures


def _scene_graphics(doc):
    """Resolve visible track references, parent transforms and clip lifetimes."""
    nodes = {}

    def visit(node, parent, start, end, rotated):
        t = node.get("transform", {})
        if not t.get("opacity", 1):
            return []
        x, y, w, h = parent
        box = (x + w * t.get("x", 0), y + h * t.get("y", 0), w * t.get("w", 1), h * t.get("h", 1))
        start, end = max(start, node["t0"]), min(end, node["t1"])
        rotated = rotated or bool(t.get("rotation"))
        items = []
        if node["kind"] in {"shape", "image", "text"}:
            measured = _box(doc, node, node["id"])
            items.append((node["id"], start, end, measured or (None if rotated else box)))
        for child in node.get("children", []):
            items.extend(visit(child, box, start, end, rotated))
        nodes[node["id"]] = items
        return items

    for node in doc.get("scene", []):
        visit(node, (0, 0, 1, 1), 0, doc["duration"], False)
    for track in doc.get("tracks", []):
        if track.get("hidden") or track["kind"] == "audio":
            continue
        for clip in track.get("clips", []):
            for ref in clip.get("node_ids", []):
                for key, start, end, box in nodes.get(ref, []):
                    a, b = max(start, clip["t0"]), min(end, clip["t1"])
                    if a < b:
                        yield key, a, b, box


def _overlays(doc):
    for field in ("captions", "graphics", "hero_text"):
        for i, item in enumerate(doc.get(field, [])):
            if item.get("enabled", True):
                key = item.get("id", f"{field}[{i}]")
                yield key, item["t0"], item["t1"], _box(doc, item, key)
    yield from _scene_graphics(doc)


def _times(face, doc):
    if "t" in face:
        t = face["t"]
        return t, math.nextafter(t, math.inf)
    return face.get("t0", 0), face.get("t1", doc.get("duration", math.inf))


def _face_lookup(doc, faces):
    """Index once so each caption need not scan an entire long upload."""
    samples = sorted((*_times(face, doc), i, face) for i, face in enumerate(faces))
    starts = [s[0] for s in samples]
    ends = list(accumulate((s[1] for s in samples), max))

    def overlapping(start, end):
        for j in range(bisect_right(ends, start), bisect_left(starts, end)):
            if samples[j][1] > start:
                yield samples[j]

    return overlapping


def mouth_box_overlaps(doc: Row, face_boxes: list[Row]) -> list[dict]:
    """Report positive-area intersections during overlapping half-open intervals."""
    failures = []
    overlapping = _face_lookup(doc, face_boxes)
    for key, start, end, box in _overlays(doc):
        if box is None:
            continue  # Missing evidence is a separate gate.
        rect = _rect(box)
        for a, _, i, face in overlapping(start, end):
            if _intersects(rect, _rect(face["mouth_box"])):
                failures.append({"overlay_id": key, "face_id": face.get("track_id", i),
                                 "t": max(a, start), "reason": "mouth_overlap"})
    return failures


def _crop_at(frames, t):
    i = bisect_right(frames, t, key=lambda frame: frame["t"])
    if i == 0 or i == len(frames):
        return _rect(frames[0 if i == 0 else -1])
    left, right = frames[i - 1], frames[i]
    f = (t - left["t"]) / (right["t"] - left["t"])
    return tuple(a + (b - a) * f for a, b in zip(_rect(left), _rect(right)))


def eye_line_crop_violations(doc: Row, face_boxes: list[Row]) -> list[dict]:
    """Check every rendered frame of a held detection, or its precise sample time."""
    failures = []
    fps = doc.get("fps", DEFAULT_FPS)
    overlapping = _face_lookup(doc, face_boxes)
    for j, seg in enumerate(doc.get("layout_segments", [])):
        if seg.get("type") == "blur_fit":
            continue
        for k, crop in enumerate(seg.get("crops", [])):
            for a, b, i, face in overlapping(seg["t0"], seg["t1"]):
                if face.get("track_id", crop["track_id"]) != crop["track_id"]:
                    continue
                start, end = max(a, seg["t0"]), min(b, seg["t1"])
                x, y, w, h = _rect(face.get("face_box", face))
                eyes = (x, y, w, h / 3)
                times = [start] if "t" in face else (
                    n / fps for n in range(math.ceil(start * fps - EPS), math.ceil(end * fps - EPS))
                )
                for t in times:
                    window = _crop_at(crop["keyframes"], t)
                    u, v, s, r = window
                    if _intersects(eyes, window) and (
                        u > x + EPS or v > y + EPS or u + s < x + w - EPS or v + r < y + h / 3 - EPS
                    ):
                        failures.append({"crop_id": f"layout_segments[{j}].crops[{k}]",
                                         "face_id": face.get("track_id", i), "t": t,
                                         "reason": "eye_line_cut"})
                        break
    return failures


def matte_without_qc(doc: Row) -> list[dict]:
    return [
        {"matte_index": i, "t0": m["t0"], "t1": m["t1"], "reason": "matte_qc_missing"}
        for i, m in enumerate(doc.get("matte_ranges", []))
        if m.get("enabled", True) and (m.get("qc") or {}).get("accepted") is not True
    ]


def check(name, reason=None, ids=(), **details):
    return {"check": name, "passed": reason is None, "reason": reason or "ok",
            "ids": list(dict.fromkeys(ids)), **details}


def decision(checks):
    return {"passed": bool(checks) and all(c["passed"] for c in checks), "checks": checks}


def _geometry_checks(doc, evidence):
    doc["overlay_boxes"] = evidence.get("overlay_boxes", {})
    faces = evidence.get("face_boxes", [])
    if not isinstance(faces, list):
        raise ValueError("expected face samples")
    overlays = list(_overlays(doc))
    crops = any(s.get("crops") and s["type"] != "blur_fit" for s in doc["layout_segments"])
    caps = caption_safe_area_violations(doc)
    yield check(
        "caption_safe_area", caps[0]["reason"] if caps else None,
        [f"captions[{c['caption_index']}]" for c in caps], violations=caps,
    )

    missing_mouth = [key for key, _, _, box in overlays if box is None]
    missing_face = []
    if "face_boxes" not in evidence:
        if overlays:
            missing_mouth.append("face_boxes")
        if crops:
            missing_face.append("face_boxes")
    for i, face in enumerate(faces):
        a, b = _times(face, doc)
        if not 0 <= a < b <= doc["duration"]:
            raise ValueError("invalid detection time")
        for field, required, missing in (
            ("mouth_box", overlays, missing_mouth), ("face_box", crops, missing_face)
        ):
            if field in face:
                x, y, w, h = _rect(face[field])
                if min(x, y) < 0 or max(x + w, y + h) > 1 + EPS:
                    raise ValueError("expected normalized detection")
            elif required:
                missing.append(f"face_boxes[{i}].{field}")

    mouths = mouth_box_overlaps(doc, [f for f in faces if "mouth_box" in f])
    eyes = eye_line_crop_violations(doc, [f for f in faces if "face_box" in f])
    for name, rows, key, missing in (
        ("mouth_overlap", mouths, "overlay_id", missing_mouth),
        ("eye_line_cut", eyes, "crop_id", missing_face),
    ):
        reason = name if rows else "measurements_missing" if missing else None
        yield check(name, reason, [r[key] for r in rows] + missing, violations=rows)


def document_checks(document: Row, evidence: Row | None = None) -> list[dict]:
    """Validate the original contract before attaching any external measurements."""
    try:
        doc = parse_edit_document(document).model_dump()
    except EditValidationError as exc:
        checks = [check("schema", "invalid_document",
                        [e.split(":")[0] for e in exc.errors], errors=exc.errors)]
        # The V1 semantic validator already rejects unaccepted mattes. Preserve
        # the dedicated gate code and offending indices on that path too.
        ids = [e.split(".qc.accepted")[0][2:] for e in exc.errors if ".qc.accepted:" in e]
        if ids:
            checks.append(check("matte", "matte_qc_missing", ids))
        return checks
    # Pydantic can coerce "true" or 1 to True. Require the recorded boolean.
    mattes = matte_without_qc(document)
    checks = [
        check("schema"),
        check("matte", "matte_qc_missing" if mattes else None,
              [f"matte_ranges[{m['matte_index']}]" for m in mattes], violations=mattes),
    ]
    if evidence is None:
        evidence = doc.get("layout_diagnostics") or {}
    try:
        checks.extend(_geometry_checks(doc, evidence))
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        checks.append(check("geometry", "invalid_measurements", ["evidence"]))
    return checks


def probe_checks(expected: Row, probe: Row | None) -> list[dict]:
    """Compare video stream ticks (avoids ffprobe's rounded decimal seconds)."""
    if probe is None:
        return [check("ffprobe", "ffprobe_missing", skipped=True)]
    try:
        video = next(s for s in probe["streams"] if s["codec_type"] == "video")
        if "duration_ts" in video and "time_base" in video:
            duration = int(video["duration_ts"]) * Fraction(video["time_base"])
        else:
            duration = Fraction(video.get("duration") or probe["format"]["duration"])
        fps = Fraction(video["avg_frame_rate"])
        actual = dict(duration=float(duration), fps=float(fps), w=video["width"], h=video["height"])
    except (KeyError, ValueError, TypeError, StopIteration, ZeroDivisionError, OverflowError):
        return [check("ffprobe", "invalid_video_stream", ["v:0"])]
    checks = []
    for k, value in actual.items():
        ok = (fps if k == "fps" else value) == expected[k]
        checks.append(check(k, None if ok else f"{k}_mismatch", [] if ok else ["v:0"],
                            expected=expected[k], actual=value))
    return checks


def ffmpeg_checks(log: str | None) -> list[dict]:
    """Parse final EBU summaries only. Silence/missing audio cannot pass."""
    if log is None:
        return [check(name, "ffmpeg_missing", skipped=True)
                for name in ("blackdetect", "loudness", "true_peak")]
    black = [(start, float(d)) for start, d in re.findall(
        r"black_start:(\S+)\s+black_end:\S+\s+black_duration:([\d.e+-]+)", log
    ) if float(d) > 0.5]
    checks = [check("blackdetect", "black_too_long" if black else None,
                    [f"v:0@{t}" for t, _ in black], durations=[d for _, d in black])]
    summary = log.rsplit("Summary:", 1)[-1]
    for name, pattern, low, high in (
        ("loudness", r"\bI:\s+(-?[\d.]+|-inf) LUFS", -18, -14),
        ("true_peak", r"\bPeak:\s+(-?[\d.]+|-inf) dBFS", -math.inf, 0),
    ):
        match = re.search(pattern, summary)
        if match is None:
            checks.append(check(name, "audio_measurement_missing", ["a:0"]))
            continue
        value = float(match[1])
        ok = low <= value <= high
        checks.append(check(name, None if ok else f"{name}_out_of_range", [] if ok else ["a:0"],
                            actual=value if math.isfinite(value) else "-inf"))
    return checks
