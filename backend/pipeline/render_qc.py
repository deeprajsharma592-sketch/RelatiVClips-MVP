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


# --------------------------------------------------------------------------- #
# Rendered-keyframe QA (Slice 3)
# --------------------------------------------------------------------------- #
#
# Document-only geometry checks cannot see what the final encoder actually
# painted. This validator inspects sampled frame evidence at catalog cue
# entrances, settles and exits: caption-vs-graphic collision, face occlusion
# during motion, contrast, and safe zones. Missing or malformed frame evidence
# fails closed.

from collections.abc import Sequence as _KeyframeSequence

KEYFRAME_PHASES: tuple[str, ...] = ("entrance", "settle", "exit")

#: Normalised top-left boxes from the 1080x1920 composer safe zone: 6% side
#: and top margins, 22% bottom reserved for platform UI.
DEFAULT_KEYFRAME_SAFE_AREA: Rect = (0.06, 0.06, 0.88, 0.72)

DEFAULT_KEYFRAME_THRESHOLDS: dict[str, Any] = {
    "collision_min_area": 0.0,
    "face_occlusion_ratio": 0.10,
    "min_contrast": 4.5,
    "min_large_text_contrast": 3.0,
    "safe_area": DEFAULT_KEYFRAME_SAFE_AREA,
    "time_tolerance": 0.12,
}

_CAPTION_KINDS = frozenset({"caption", "captions", "subtitle", "subtitles"})
_FACE_KINDS = frozenset({"face", "faces", "subject", "subjects"})
_GRAPHIC_KINDS = frozenset(
    {
        "graphic",
        "graphics",
        "overlay",
        "overlays",
        "hero",
        "hero_text",
        "text",
        "title",
        "card",
        "shape",
        "image",
    }
)


def _keyframe_thresholds(overrides: Mapping[str, Any] | None) -> dict[str, Any]:
    merged = dict(DEFAULT_KEYFRAME_THRESHOLDS)
    if isinstance(overrides, Mapping):
        for key, value in overrides.items():
            if key not in merged:
                continue
            if key == "safe_area":
                try:
                    merged[key] = _rect(value)
                except (ValueError, TypeError):
                    continue
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                if math.isfinite(float(value)):
                    merged[key] = float(value)
    return merged


def _graphics_cues(doc: Row) -> list[dict[str, Any]]:
    cues: list[dict[str, Any]] = []
    meta = doc.get("meta") if isinstance(doc.get("meta"), Mapping) else {}
    overrides = meta.get("style_overrides") if isinstance(meta.get("style_overrides"), Mapping) else {}
    seen: set[str] = set()
    for source in (overrides.get("graphics"), doc.get("graphics")):
        if not isinstance(source, list):
            continue
        for index, item in enumerate(source):
            if not isinstance(item, Mapping):
                continue
            cue = dict(item)
            cue_id = str(cue.get("id") or f"graphics[{index}]")
            if cue_id in seen:
                continue
            seen.add(cue_id)
            cues.append(cue)
    return cues


def keyframe_sample_plan(doc: Row) -> list[dict[str, Any]]:
    """Deterministic entrance / settle / exit sample points for catalog cues."""
    plan: list[dict[str, Any]] = []
    for cue in _graphics_cues(doc):
        try:
            t0 = float(cue.get("t0"))
            t1 = float(cue.get("t1"))
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(t0) and math.isfinite(t1)) or t1 <= t0 + EPS:
            continue
        duration = t1 - t0
        motion = cue.get("motion") if isinstance(cue.get("motion"), Mapping) else {}
        try:
            in_s = max(0.08, float(motion.get("in_ms", 240) or 240) / 1000.0)
        except (TypeError, ValueError):
            in_s = 0.24
        try:
            out_s = max(0.06, float(motion.get("out_ms", 180) or 180) / 1000.0)
        except (TypeError, ValueError):
            out_s = 0.18
        in_s = min(in_s, max(0.0, duration * 0.4))
        out_s = min(out_s, max(0.0, duration * 0.4))
        edge = min(0.05, duration * 0.15)
        entrance = t0 + edge
        exit_at = t1 - edge
        settle_hold = max(0.0, duration - in_s - out_s)
        try:
            declared_settle = motion.get("settle_s")
            declared = float(declared_settle) if declared_settle is not None else None
        except (TypeError, ValueError):
            declared = None
        if declared is not None and math.isfinite(declared) and declared > 0:
            # Sample in the middle of the static reading hold.
            settle = t0 + in_s + min(settle_hold, declared * 0.5)
        else:
            settle = t0 + in_s + settle_hold * 0.5
        settle = min(max(settle, t0 + EPS), t1 - EPS)
        cue_id = str(cue.get("id") or cue.get("spec_id") or "graphic")
        for phase, moment in (
            ("entrance", entrance),
            ("settle", settle),
            ("exit", exit_at),
        ):
            plan.append(
                {
                    "cue_id": cue_id,
                    "spec_id": str(cue.get("spec_id") or ""),
                    "phase": phase,
                    "t": round(min(max(moment, t0), t1 - EPS), 4),
                }
            )
    return plan


def _frame_phase(frame: Mapping[str, Any]) -> str | None:
    raw = frame.get("phase") or frame.get("keyframe_phase")
    if isinstance(raw, str) and raw.strip().lower() in KEYFRAME_PHASES:
        return raw.strip().lower()
    return None


def _hex_luminance(value: str) -> float | None:
    text = value.strip()
    if not text.startswith("#"):
        return None
    digits = text[1:]
    if len(digits) in (3, 4):
        digits = "".join(ch * 2 for ch in digits[:3])
    elif len(digits) in (6, 8):
        digits = digits[:6]
    else:
        return None
    try:
        channels = [int(digits[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    except ValueError:
        return None

    def linear(channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(channel) for channel in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _wcag_contrast(fg: Any, bg: Any) -> float | None:
    if not (isinstance(fg, str) and isinstance(bg, str)):
        return None
    first = _hex_luminance(fg)
    second = _hex_luminance(bg)
    if first is None or second is None:
        return None
    light, dark = max(first, second), min(first, second)
    return (light + 0.05) / (dark + 0.05)


def _box_rect(box: Mapping[str, Any]) -> Rect | None:
    for key in ("rect", "box", "face_box", "bounds"):
        if key in box and box[key] is not None:
            try:
                return _rect(box[key])
            except (ValueError, TypeError):
                return None
    if isinstance(box.get("x"), (int, float)):
        try:
            return _rect({"x": box["x"], "y": box["y"], "w": box["w"], "h": box["h"]})
        except (ValueError, TypeError, KeyError):
            return None
    return None


def _normalise_frame_boxes(frame: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw_boxes = None
    for key in ("boxes", "elements", "overlays", "objects"):
        if isinstance(frame.get(key), list):
            raw_boxes = frame[key]
            break
    boxes: list[dict[str, Any]] = []
    malformed: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_boxes or []):
        if not isinstance(raw, Mapping):
            malformed.append({"index": index, "reason": "invalid_keyframe_box"})
            continue
        kind_raw = str(raw.get("kind") or raw.get("type") or "").strip().lower()
        if kind_raw in _CAPTION_KINDS:
            category = "caption"
        elif kind_raw in _FACE_KINDS or "face_box" in raw or "mouth_box" in raw:
            category = "face"
        elif kind_raw in _GRAPHIC_KINDS or not kind_raw:
            category = "graphic"
        else:
            category = "graphic"
        rect = _box_rect(raw)
        if rect is None:
            malformed.append(
                {
                    "index": index,
                    "id": str(raw.get("id") or f"{category}[{index}]"),
                    "reason": "invalid_keyframe_box",
                }
            )
            continue
        box_id = str(raw.get("id") or f"{category}[{index}]")
        entry: dict[str, Any] = {
            "id": box_id,
            "kind": category,
            "rect": rect,
            "contrast": None,
            "large_text": bool(raw.get("large_text", False)),
        }
        for field in ("contrast_ratio", "contrast"):
            value = raw.get(field)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
                entry["contrast"] = float(value)
                break
        if entry["contrast"] is None and "fg" in raw and "bg" in raw:
            entry["contrast"] = _wcag_contrast(raw.get("fg"), raw.get("bg"))
        boxes.append(entry)
    return boxes, malformed


def _normalise_frame_contrast(frame: Mapping[str, Any]) -> list[dict[str, Any]]:
    probes: list[dict[str, Any]] = []
    raw = frame.get("contrast")
    if isinstance(raw, Mapping):
        raw = [raw]
    if not isinstance(raw, list):
        raw = []
    for index, item in enumerate(raw):
        if not isinstance(item, Mapping):
            continue
        ratio = None
        for field in ("ratio", "contrast_ratio", "contrast"):
            value = item.get(field)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
                ratio = float(value)
                break
        if ratio is None and "fg" in item and "bg" in item:
            ratio = _wcag_contrast(item.get("fg"), item.get("bg"))
        if ratio is None:
            continue
        probes.append(
            {
                "id": str(item.get("id") or f"contrast[{index}]"),
                "ratio": ratio,
                "large_text": bool(item.get("large_text", False)),
            }
        )
    return probes


def _match_plan_entry(
    frame: Mapping[str, Any],
    plan: Sequence[Mapping[str, Any]],
    tolerance: float,
) -> dict[str, Any] | None:
    cue_id = frame.get("cue_id")
    t = frame.get("t")
    best: tuple[float, Mapping[str, Any]] | None = None
    for entry in plan:
        if cue_id and str(cue_id) != str(entry.get("cue_id")):
            continue
        try:
            diff = abs(float(t) - float(entry["t"]))
        except (TypeError, ValueError):
            continue
        if diff <= tolerance and (best is None or diff < best[0]):
            best = (diff, entry)
    return dict(best[1]) if best is not None else None


def validate_rendered_keyframes(
    document: Row,
    keyframes: Sequence[Row] | None = None,
    *,
    thresholds: Mapping[str, Any] | None = None,
) -> dict:
    """Validate sampled rendered frames at cue entrances, settles and exits.

    Each keyframe row needs ``t`` and ``boxes`` (alias ``elements``), where a
    box is ``{"id", "kind", "rect": [x, y, w, h], ...}`` in normalized canvas
    coordinates with ``kind`` one of caption/graphic/face. Contrast metadata may
    live on a box (``contrast_ratio`` or ``fg`` + ``bg``) or in a frame-level
    ``contrast`` list of probes. Optional ``phase`` and ``cue_id`` tie the
    sample to a catalog cue; when omitted they are inferred from the document's
    cue timing plan. Returns :func:`decision` with one check per axis.
    """
    limits = _keyframe_thresholds(thresholds)
    if keyframes is None:
        diagnostics = document.get("layout_diagnostics") if isinstance(document.get("layout_diagnostics"), Mapping) else {}
        keyframes = diagnostics.get("rendered_keyframes")
    if not isinstance(keyframes, _KeyframeSequence) or isinstance(keyframes, (str, bytes)) or not keyframes:
        return decision(
            [
                check(
                    "keyframe_evidence",
                    "keyframe_evidence_missing",
                    ["keyframes"],
                    violations=[],
                )
            ]
        )

    plan = keyframe_sample_plan(document)
    tolerance = float(limits["time_tolerance"])
    safe_x, safe_y, safe_w, safe_h = limits["safe_area"]

    malformed_rows: list[dict[str, Any]] = []
    collision_rows: list[dict[str, Any]] = []
    occlusion_rows: list[dict[str, Any]] = []
    contrast_rows: list[dict[str, Any]] = []
    safe_rows: list[dict[str, Any]] = []
    covered: set[tuple[str, str]] = set()
    normalised: list[dict[str, Any]] = []

    for frame_index, raw_frame in enumerate(keyframes):
        if not isinstance(raw_frame, Mapping):
            malformed_rows.append({"frame": frame_index, "reason": "invalid_keyframe_metadata"})
            continue
        raw_t = raw_frame.get("t")
        if isinstance(raw_t, bool) or not isinstance(raw_t, (int, float)) or not math.isfinite(float(raw_t)):
            malformed_rows.append(
                {"frame": frame_index, "reason": "invalid_keyframe_metadata"}
            )
            continue
        t = float(raw_t)
        boxes, bad_boxes = _normalise_frame_boxes(raw_frame)
        for bad in bad_boxes:
            malformed_rows.append({"frame": frame_index, "t": t, **bad})
        explicit_phase = _frame_phase(raw_frame)
        matched = _match_plan_entry({"t": t, "cue_id": raw_frame.get("cue_id")}, plan, tolerance)
        phase = explicit_phase or (matched["phase"] if matched else "settle")
        if matched is not None:
            covered.add((str(matched["cue_id"]), phase))
        frame_name = str(raw_frame.get("id") or f"frame[{frame_index}]@t={t:.2f}")
        normalised.append(
            {
                "t": t,
                "phase": phase,
                "name": frame_name,
                "boxes": boxes,
                "probes": _normalise_frame_contrast(raw_frame),
                "raw": raw_frame,
            }
        )

    coverage_rows: list[dict[str, Any]] = []
    for entry in plan:
        for phase in KEYFRAME_PHASES:
            key = (str(entry["cue_id"]), phase)
            if key not in covered:
                coverage_rows.append(
                    {
                        "id": f"{entry['cue_id']}:{phase}",
                        "cue_id": entry["cue_id"],
                        "phase": phase,
                        "t": entry["t"],
                        "reason": "keyframe_coverage_missing",
                    }
                )

    min_collision_area = float(limits["collision_min_area"])
    face_ratio_limit = float(limits["face_occlusion_ratio"])
    min_contrast = float(limits["min_contrast"])
    min_large_contrast = float(limits["min_large_text_contrast"])

    for frame in normalised:
        t = frame["t"]
        phase = frame["phase"]
        boxes = frame["boxes"]
        captions = [box for box in boxes if box["kind"] == "caption"]
        graphics = [box for box in boxes if box["kind"] == "graphic"]
        faces = [box for box in boxes if box["kind"] == "face"]

        for box in boxes:
            if box["kind"] == "face":
                continue
            x, y, w, h = box["rect"]
            if (
                x < safe_x - EPS
                or y < safe_y - EPS
                or x + w > safe_x + safe_w + EPS
                or y + h > safe_y + safe_h + EPS
            ):
                safe_rows.append(
                    {
                        "frame": frame["name"],
                        "t": t,
                        "phase": phase,
                        "box_id": box["id"],
                        "kind": box["kind"],
                        "reason": "safe_zone_violation",
                        "rect": list(box["rect"]),
                    }
                )

        for caption in captions:
            cx, cy, cw, ch = caption["rect"]
            for graphic in graphics:
                gx, gy, gw, gh = graphic["rect"]
                overlap = max(0.0, min(cx + cw, gx + gw) - max(cx, gx)) * max(
                    0.0, min(cy + ch, gy + gh) - max(cy, gy)
                )
                if overlap > min_collision_area + EPS:
                    collision_rows.append(
                        {
                            "frame": frame["name"],
                            "t": t,
                            "phase": phase,
                            "caption_id": caption["id"],
                            "graphic_id": graphic["id"],
                            "overlap": round(overlap, 6),
                            "reason": "caption_graphic_collision",
                        }
                    )

        motion_frame = (
            phase in {"entrance", "exit"}
            or bool(frame["raw"].get("moving"))
            or bool(frame["raw"].get("motion"))
        )
        if motion_frame:
            for face in faces:
                fx, fy, fw, fh = face["rect"]
                face_area = fw * fh
                if face_area <= EPS:
                    continue
                for graphic in graphics:
                    gx, gy, gw, gh = graphic["rect"]
                    overlap = max(0.0, min(fx + fw, gx + gw) - max(fx, gx)) * max(
                        0.0, min(fy + fh, gy + gh) - max(fy, gy)
                    )
                    ratio = overlap / face_area
                    if ratio > face_ratio_limit + EPS:
                        occlusion_rows.append(
                            {
                                "frame": frame["name"],
                                "t": t,
                                "phase": phase,
                                "face_id": face["id"],
                                "graphic_id": graphic["id"],
                                "occlusion_ratio": round(ratio, 4),
                                "reason": "face_occlusion_during_motion",
                            }
                        )

        probes = list(frame["probes"])
        for box in boxes:
            if box["contrast"] is not None:
                probes.append(
                    {"id": box["id"], "ratio": box["contrast"], "large_text": box["large_text"]}
                )
        if (captions or graphics) and not probes:
            contrast_rows.append(
                {
                    "frame": frame["name"],
                    "t": t,
                    "phase": phase,
                    "id": frame["name"],
                    "reason": "contrast_measurement_missing",
                }
            )
        for probe in probes:
            required = min_large_contrast if probe.get("large_text") else min_contrast
            if float(probe["ratio"]) < required - EPS:
                contrast_rows.append(
                    {
                        "frame": frame["name"],
                        "t": t,
                        "phase": phase,
                        "id": probe["id"],
                        "ratio": round(float(probe["ratio"]), 3),
                        "required": required,
                        "reason": "contrast_below_threshold",
                    }
                )

    def rows_check(name: str, rows: list[dict[str, Any]], id_keys: Sequence[str]) -> dict:
        if not rows:
            return check(name, None, [], violations=[])
        ids = [
            str(row[key])
            for row in rows
            for key in id_keys
            if row.get(key) is not None
        ]
        return check(name, rows[0]["reason"], ids, violations=rows)

    checks = [
        rows_check("keyframe_metadata", malformed_rows, ("id", "frame")),
        rows_check("keyframe_coverage", coverage_rows, ("id",)),
        rows_check(
            "keyframe_caption_graphic_collision",
            collision_rows,
            ("caption_id", "graphic_id"),
        ),
        rows_check(
            "keyframe_face_occlusion",
            occlusion_rows,
            ("face_id", "graphic_id"),
        ),
        rows_check("keyframe_contrast", contrast_rows, ("id", "frame")),
        rows_check("keyframe_safe_zones", safe_rows, ("box_id",)),
    ]
    return decision(checks)
