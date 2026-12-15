"""Layout decision engine: shot-level state machine with hysteresis.

Outputs the edit.json §0.1 ``layout_segments`` (normalised crop keyframes) and a
legacy-shaped segment list so ``s10_qa``, ``backend/main.py`` and existing tests
keep working.

Rules (docs/AGENTIC_EDIT.md §2 STEP 5, §0.1 invariants 1-2):
- 1 face          -> ``single_face``
- 0 faces         -> ``blur_fit``
- 2 faces         -> ``stack_2`` (two co-occurring, disjoint, different people)
- 3+ faces        -> active speaker (mouth motion + audio) or ``blur_fit``
- corner facecam  -> ``facecam_stack`` (scene panel + fixed face panel)

Hysteresis: a layout change requires the new face configuration to be sustained
for ``layout.min_hold_s`` (default 1.5 s) and the current segment must have been
on screen that long too. Sub-dwell runs are absorbed into a neighbour, so
per-frame flipping is structurally impossible. Scene cuts may change layout
immediately (they are real cuts, not flips).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from . import vision
from .crop_planner import (
    ASPECT_SINGLE,
    ASPECT_STACK_PANEL,
    plan_segment_crop_path,
    simplify_keyframes,
)

DECISION_HZ = 10.0
STATE_FOR_TYPE = {
    "single_face": "SINGLE",
    "blur_fit": "FIT_BLUR",
    "stack_2": "STACK",
    "facecam_stack": "CONTEXT_STACK",
}


@dataclass
class Segment:
    t0: float
    t1: float
    type: str
    track_ids: List[int] = field(default_factory=list)
    shot_id: int = 0
    reason: str = ""
    scene_position: str = "top"

    def key(self) -> Tuple[str, Tuple[int, ...]]:
        return (self.type, tuple(sorted(self.track_ids)))


def _cfg(config: Dict[str, Any], section: str, key: str, default: Any) -> Any:
    value = (config.get(section) or {}).get(key, default)
    return default if value is None else value


def _sample_intervals(tracks: Sequence[Dict[str, Any]]) -> List[Tuple[float, float]]:
    return [(float(t["start_s"]), float(t["end_s"])) for t in tracks]


def _present(tracks: Sequence[Dict[str, Any]], t: float, tol: float) -> List[Dict[str, Any]]:
    return vision.current_tracks(tracks, t, tol)


def _mean_box(track: Dict[str, Any], t: float, half_window: float) -> Optional[List[float]]:
    boxes = []
    for s in track.get("samples", []):
        if s.get("bridge"):
            continue
        if abs(s["t"] - t) <= half_window:
            boxes.append(s["box"])
    if not boxes:
        box = vision.track_box_at(track, t)
        return box
    arr = np.asarray(boxes, dtype=np.float64)
    return [float(v) for v in arr.mean(axis=0)]


def _median_area(track: Dict[str, Any]) -> float:
    areas = [s["box"][2] * s["box"][3] for s in track.get("samples", []) if not s.get("bridge")]
    return float(np.median(areas)) if areas else 0.0


def _centre_speed(track: Dict[str, Any], t: float, half_window: float) -> float:
    """Median face-centre speed (source px/s) in a window around ``t``."""
    pts = [(s["t"], s["box"][0] + s["box"][2] / 2.0, s["box"][1] + s["box"][3] / 2.0)
           for s in track.get("samples", [])
           if not s.get("bridge") and abs(s["t"] - t) <= half_window]
    pts.sort()
    if len(pts) < 2:
        return 0.0
    speeds = []
    for (t0, x0, y0), (t1, x1, y1) in zip(pts, pts[1:]):
        dt = t1 - t0
        if dt > 1e-3:
            speeds.append(math.hypot(x1 - x0, y1 - y0) / dt)
    return float(np.median(speeds)) if speeds else 0.0


def _mouth_score(track: Dict[str, Any], t: float, half_window: float) -> float:
    vals = [s.get("mouth", 0.0) for s in track.get("samples", [])
            if not s.get("bridge") and abs(s["t"] - t) <= half_window]
    return float(np.mean(vals)) if vals else 0.0


def _audio_active(speech_frames: Sequence[Dict[str, Any]], t: float, tolerance: float = 0.15) -> bool:
    if not speech_frames:
        return True  # no VAD available: let mouth motion decide
    for f in speech_frames:
        ft = f.get("t")
        if ft is None:
            continue
        if abs(float(ft) - t) <= tolerance:
            speaker = str(f.get("speaker", "unknown"))
            return speaker not in {"silence", "unknown"}
    return True


def _disjoint(a: Sequence[float], b: Sequence[float]) -> bool:
    return vision.iou(a, b) < 0.2


def _corner_face(box: Sequence[float], src_w: int, src_h: int) -> bool:
    cx = box[0] + box[2] / 2.0
    cy = box[1] + box[3] / 2.0
    return (cx < 0.33 * src_w or cx > 0.67 * src_w) and (cy < 0.33 * src_h or cy > 0.67 * src_h)


def _classify(
    present: Sequence[Dict[str, Any]],
    t: float,
    src_w: int,
    src_h: int,
    config: Dict[str, Any],
    speech_frames: Sequence[Dict[str, Any]],
    previous_type: Optional[str],
    previous_tracks: Sequence[int],
) -> Tuple[str, List[int], str]:
    """Return (type, ordered track ids, reason) for one decision instant."""
    if not present:
        return "blur_fit", [], "no_face"

    # de-duplicate a face seen twice in one detection pass (IoU >= 0.2)
    distinct: List[Dict[str, Any]] = []
    for trk in sorted(present, key=lambda x: -_median_area(x)):
        box = _mean_box(trk, t, 0.12)
        if box is None:
            continue
        if any(not _disjoint(box, _mean_box(k, t, 0.12) or [0, 0, 0, 0]) for k in distinct):
            continue
        distinct.append(trk)

    if not distinct:
        return "blur_fit", [], "no_distinct_face"

    if len(distinct) == 1:
        trk = distinct[0]
        box = _mean_box(trk, t, 0.12) or [0, 0, 0, 0]
        area_frac = (box[2] * box[3]) / max(1.0, src_w * src_h)
        facecam_area = float(_cfg(config, "layout", "facecam_max_area_frac", 0.08))
        facecam_speed_frac = float(_cfg(config, "layout", "facecam_max_speed_frac", 0.05))
        landscape = src_w > src_h * 1.15
        # A streamer facecam is a *static* overlay. A small moving face in a
        # music video / wide shot is not a facecam, however cornered it is.
        speed = _centre_speed(trk, t, 0.6)
        stable = speed <= facecam_speed_frac * src_w
        if (
            bool(_cfg(config, "layout", "facecam_stack_enabled", False))
            and landscape
            and area_frac <= facecam_area
            and _corner_face(box, src_w, src_h)
            and stable
        ):
            return "facecam_stack", [int(trk["track_id"])], "corner_facecam"
        return "single_face", [int(trk["track_id"])], "one_face"

    if len(distinct) == 2:
        a, b = distinct[0], distinct[1]
        if _audio_active(speech_frames, t):
            # top-to-bottom panel order follows left-to-right identity order
            ba, bb = _mean_box(a, t, 0.12) or [0, 0, 0, 0], _mean_box(b, t, 0.12) or [0, 0, 0, 0]
            left, right = (a, b) if ba[0] <= bb[0] else (b, a)
            reason = "two_faces"
            if previous_type == "stack_2" and set(previous_tracks) != {int(a["track_id"]), int(b["track_id"])}:
                # prefer continuity of the shown pair
                prev = [x for x in distinct if int(x["track_id"]) in set(previous_tracks)]
                if len(prev) == 2:
                    left, right = sorted(prev, key=lambda x: (_mean_box(x, t, 0.12) or [0])[0])
                    reason = "two_faces_hold"
            return "stack_2", [int(left["track_id"]), int(right["track_id"])], reason
        return "stack_2", [int(distinct[0]["track_id"]), int(distinct[1]["track_id"])], "two_faces"

    # 3+ faces: active speaker via mouth motion (+ audio when available)
    min_area_frac = float(_cfg(config, "layout", "active_speaker_min_area_frac", 0.015))
    scored = []
    for trk in distinct:
        area = _median_area(trk)
        if area / max(1.0, src_w * src_h) < min_area_frac:
            continue
        mouth = _mouth_score(trk, t, 0.4)
        scored.append((mouth, area, trk))
    if not scored:
        return "blur_fit", [], "crowd_no_clear_speaker"
    scored.sort(key=lambda x: (-x[0], -x[1]))
    top_mouth = scored[0][0]
    second_mouth = scored[1][0] if len(scored) > 1 else 0.0
    margin = float(_cfg(config, "layout", "active_speaker_margin", 1.25))
    if top_mouth > 1e-4 and top_mouth >= margin * max(second_mouth, 1e-5):
        return "single_face", [int(scored[0][2]["track_id"])], "active_speaker"
    return "blur_fit", [], "crowd_no_clear_speaker"


def _runs(times: Sequence[float], labels: Sequence[Tuple[str, List[int], str]]) -> List[Tuple[float, float, str, List[int], str]]:
    """Compress decision labels into [t0, t1) runs."""
    if not times:
        return []
    out: List[List[Any]] = []
    step = (times[1] - times[0]) if len(times) > 1 else 1.0
    for i, (t, lab) in enumerate(zip(times, labels)):
        kind, ids, reason = lab
        if out and out[-1][2] == kind and sorted(out[-1][3]) == sorted(ids):
            out[-1][1] = t + step
        else:
            out.append([t, t + step, kind, list(ids), reason])
    return [(round(a, 4), round(b, 4), c, d, e) for a, b, c, d, e in out]


def _absorb_short_runs(
    runs: List[Tuple[float, float, str, List[int], str]],
    min_dwell: float,
    shot_end: float,
) -> List[Tuple[float, float, str, List[int], str]]:
    """Absorb runs shorter than ``min_dwell`` into a neighbour, repeatedly."""
    runs = list(runs)
    for _ in range(4 * len(runs) + 8):
        if len(runs) <= 1:
            break
        changed = False
        for i, (t0, t1, kind, ids, reason) in enumerate(runs):
            if (t1 - t0) >= min_dwell - 1e-6:
                continue
            # absorb into the longer neighbour, preferring the previous segment
            prev_run = runs[i - 1] if i > 0 else None
            next_run = runs[i + 1] if i + 1 < len(runs) else None
            target = prev_run
            if target is None:
                target = next_run
            elif next_run is not None and (t0 - runs[i - 1][0]) < min_dwell:
                target = next_run
            if target is None:
                continue
            # merge: extend the neighbour by the absorbed run and drop the short
            # run. Indices are known (i-1 or i+1), never searched by value.
            j = i - 1 if target is prev_run else i + 1
            if j < i:
                runs[j] = (target[0], t1, target[2], target[3], target[4])
            else:
                runs[j] = (t0, target[1], target[2], target[3], target[4])
            runs.pop(i)
            changed = True
            break
        if not changed:
            break
    # final pass: merge adjacent identical runs
    merged: List[Tuple[float, float, str, List[int], str]] = []
    for run in runs:
        if merged and merged[-1][2] == run[2] and sorted(merged[-1][3]) == sorted(run[3]):
            merged[-1] = (merged[-1][0], run[1], run[2], run[3], merged[-1][4])
        else:
            merged.append(run)
    if merged:
        merged[-1] = (merged[-1][0], max(merged[-1][1], shot_end), merged[-1][2], merged[-1][3], merged[-1][4])
    return merged


def _merge_adjacent_segments(segments: List[Segment]) -> List[Segment]:
    """Merge touching segments with the same layout and the same panel tracks."""
    out: List[Segment] = []
    for seg in segments:
        if (out and out[-1].type == seg.type
                and sorted(out[-1].track_ids) == sorted(seg.track_ids)):
            out[-1].t1 = seg.t1
            continue
        out.append(seg)
    return out


def _absorb_subdwell_segments(segments: List[Segment], min_dwell: float) -> List[Segment]:
    """Global pass: no internal segment may be shorter than the dwell.

    Scene detection can produce very short shots (flashing lights, rapid cuts).
    Without this pass each such shot becomes its own layout segment and the clip
    visibly flashes between layouts. A sub-dwell segment is folded into a
    neighbour: a blur_fit edge is folded into a face layout when possible, a face
    segment is folded into the same layout type, otherwise into the longer
    neighbour. The trailing segment may stay short (the clip simply ends).
    """
    segs = list(segments)

    def short(seg: Segment) -> bool:
        return (seg.t1 - seg.t0) < min_dwell - 1e-6

    for _ in range(4 * len(segs) + 8):
        if len(segs) <= 1:
            break
        changed = False
        for i, seg in enumerate(segs):
            if not short(seg):
                continue
            if i == len(segs) - 1 and seg.type != "blur_fit":
                continue  # keep a short trailing face segment
            cands = [j for j in (i - 1, i + 1) if 0 <= j < len(segs)]
            if not cands:
                break
            same_type = [j for j in cands if segs[j].type == seg.type]
            non_blur = [j for j in cands if segs[j].type != "blur_fit"]
            if seg.type == "blur_fit" and non_blur:
                cands = non_blur
            elif same_type:
                cands = same_type
            j = max(cands, key=lambda k: (segs[k].type == seg.type, segs[k].t1 - segs[k].t0))
            target = segs[j]
            if j < i:
                target.t1 = seg.t1
            else:
                target.t0 = seg.t0
            segs.pop(i)
            changed = True
            break
        if not changed:
            break
    return segs


def _absorb_edge_segments(segments: List[Segment], min_dwell: float) -> List[Segment]:
    """Absorb a too-short *leading* or *trailing* segment.

    A fade-in can give a 0.8 s blur_fit before the subject is confirmed; a fade
    out can leave a short tail. Neither is a layout "flip", but both look like
    one, so extend the neighbour over them when the neighbour is long enough to
    be a stable layout.
    """
    segs = list(segments)

    def short(seg: Segment) -> bool:
        return (seg.t1 - seg.t0) < min_dwell - 1e-6

    def absorbable(edge: Segment, neighbour: Segment) -> bool:
        # Never swallow a face layout into another layout unless it is the same
        # panel: absorbing a short face tail into a *different* face track (or
        # into blur) loses the face and can make the merged crop infeasible.
        if edge.type == "blur_fit":
            return True
        return edge.type == neighbour.type and sorted(edge.track_ids) == sorted(neighbour.track_ids)

    if len(segs) >= 2 and short(segs[0]) and absorbable(segs[0], segs[1]) and not short(segs[1]):
        segs[1].t0 = segs[0].t0
        segs.pop(0)
    if len(segs) >= 2 and short(segs[-1]) and absorbable(segs[-1], segs[-2]) and not short(segs[-2]):
        segs[-2].t1 = segs[-1].t1
        segs.pop()
    return segs


def _coverage_boxes(
    primary: Dict[str, Any],
    same_identity: Sequence[Dict[str, Any]],
    times: Sequence[float],
) -> List[Optional[List[float]]]:
    """Per-frame boxes from the primary tracklet, filled by same-identity tracklets.

    A person is often re-detected as several tracklets inside one shot (profile
    turn, brief occlusion). Using the siblings of the same identity keeps the
    face evidence continuous instead of holding a crop on a stale box.
    """
    boxes = [vision.track_box_at(primary, t) for t in times]
    primary_area = _median_area(primary)
    for i, box in enumerate(boxes):
        if box is not None:
            continue
        for sibling in same_identity:
            if sibling is primary:
                continue
            # A same-identity tracklet must not be a co-occurring face (a
            # different person) and must be a plausible size variation.
            if min(sibling["end_s"], primary["end_s"]) > max(sibling["start_s"], primary["start_s"]):
                continue
            sibling_area = _median_area(sibling)
            if primary_area > 0 and sibling_area > 0:
                ratio = sibling_area / primary_area
                if ratio > 4.0 or ratio < 0.25:
                    continue
            candidate = vision.track_box_at(sibling, times[i])
            if candidate is not None:
                boxes[i] = candidate
                break
    return boxes


def _snap_segments_to_frames(segments: List[Segment], fps: float) -> List[Segment]:
    """Round every boundary to the nearest frame; drop segments that collapse."""
    if not segments:
        return segments
    step = 1.0 / max(1e-6, fps)
    snapped: List[Segment] = []
    for seg in segments:
        t0 = round(round(seg.t0 / step) * step, 6)
        t1 = round(round(seg.t1 / step) * step, 6)
        if t1 - t0 < step - 1e-9:
            # A sub-frame segment: attach it to the previous one.
            if snapped:
                snapped[-1].t1 = max(snapped[-1].t1, t1)
                continue
            t1 = t0 + step
        seg.t0, seg.t1 = t0, t1
        snapped.append(seg)
    # keep coverage gap-free and monotonic
    snapped[0].t0 = 0.0
    for i in range(1, len(snapped)):
        if snapped[i].t0 < snapped[i - 1].t1 - 1e-9:
            snapped[i].t0 = snapped[i - 1].t1
        if snapped[i].t1 <= snapped[i].t0:
            snapped[i].t1 = snapped[i].t0 + step
    for i in range(len(snapped) - 1):
        snapped[i].t1 = snapped[i + 1].t0
    return [s for s in snapped if s.t1 - s.t0 >= step - 1e-9]


def _plan_covered(
    primary: Dict[str, Any],
    siblings: Sequence[Dict[str, Any]],
    times: Sequence[float],
    src_w: int,
    src_h: int,
    aspect: float,
    config: Dict[str, Any],
    **plan_kwargs: Any,
) -> Dict[str, Any]:
    """Plan a crop from same-identity sibling coverage, degrading safely.

    If a sibling box makes the window infeasible (e.g. a large close-up grouped
    with a wide shot), retry with the primary tracklet alone before giving up and
    letting the caller fall back to blur_fit.
    """
    boxes = _coverage_boxes(primary, siblings, times)
    plan = plan_segment_crop_path(boxes, times, src_w, src_h, aspect, config, **plan_kwargs)
    if not plan["feasible"]:
        primary_only = _track_box_series(primary, times)
        retry = plan_segment_crop_path(primary_only, times, src_w, src_h, aspect, config, **plan_kwargs)
        if retry["feasible"]:
            return retry
    return plan


def _median_panel_overlap_ratio(
    frames_a: Sequence[Tuple[float, float, float, float, float]],
    frames_b: Sequence[Tuple[float, float, float, float, float]],
) -> float:
    """Return median intersection / min(area_a, area_b) across two crop frame series."""
    if not frames_a or not frames_b:
        return 0.0
    n = min(len(frames_a), len(frames_b))
    ratios: List[float] = []
    for i in range(n):
        _, ax, ay, aw, ah = frames_a[i]
        _, bx, by, bw, bh = frames_b[i]
        ix = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
        iy = max(0.0, min(ay + ah, by + bh) - max(ay, by))
        inter = ix * iy
        min_area = min(max(1.0, aw * ah), max(1.0, bw * bh))
        ratios.append(inter / min_area)
    if not ratios:
        return 0.0
    ratios.sort()
    return ratios[len(ratios) // 2]


def _track_box_series(
    track: Dict[str, Any],
    times: Sequence[float],
) -> List[Optional[List[float]]]:
    """Per-frame face boxes for a track, or None when it is not detected.

    Never extrapolates: outside the tracked range the box is None, so the crop
    holds instead of chasing a stale detection (the old (d) bug). The crop
    planner pads these boxes internally for interpolation safety.
    """
    return [vision.track_box_at(track, t) for t in times]


def build_edit_segments(
    tracks: Sequence[Dict[str, Any]],
    shots: Sequence[Dict[str, Any]],
    src_w: int,
    src_h: int,
    fps: float,
    config: Dict[str, Any],
    speech_frames: Sequence[Dict[str, Any]] = (),
    scene_position: str = "top",
) -> Dict[str, Any]:
    """Plan layout segments and their crop paths.

    Returns ``{"segments": [Segment], "legacy": [...], "diagnostics": {...}}``
    where each ``Segment`` carries planner detail through ``extra`` keys.
    """
    layout_cfg = config.get("layout", {})
    min_dwell = float(layout_cfg.get("min_hold_s", 1.5))
    detect_fps = float((config.get("faces") or {}).get("detect_fps", 8.0))
    tol = 0.5 / max(1.0, detect_fps) + 1e-3
    cam_cfg = config.get("camera", {})
    safe_margin = float(cam_cfg.get("safe_margin_frac", 0.05))
    single_min_h = float(cam_cfg.get("min_source_height_frac", 0.90))
    panel_min_h = float(cam_cfg.get("min_stack_source_height_frac", 0.55))

    if not shots:
        shots = [{"shot_id": 0, "start_s": 0.0, "end_s": 0.0}]

    raw_segments: List[Segment] = []
    reasons: List[str] = []

    for shot in shots:
        shot_id = int(shot.get("shot_id", 0))
        shot_t0 = float(shot.get("start_s", 0.0))
        shot_t1 = float(shot.get("end_s", 0.0))
        duration = shot_t1 - shot_t0
        if duration <= 1e-4:
            continue
        n_decisions = max(1, int(round(duration * DECISION_HZ)))
        times = [shot_t0 + (i + 0.5) * duration / n_decisions for i in range(n_decisions)]

        labels: List[Tuple[str, List[int], str]] = []
        prev_type: Optional[str] = None
        prev_tracks: List[int] = []
        for t in times:
            present = _present(tracks, t, tol)
            kind, ids, reason = _classify(present, t, src_w, src_h, config, speech_frames,
                                          prev_type, prev_tracks)
            labels.append((kind, ids, reason))
            prev_type, prev_tracks = kind, ids

        runs = _runs(times, labels)
        if not runs:
            continue
        # pin run bounds to the shot
        runs[0] = (shot_t0, runs[0][1], runs[0][2], runs[0][3], runs[0][4])
        runs[-1] = (runs[-1][0], shot_t1, runs[-1][2], runs[-1][3], runs[-1][4])
        runs = _absorb_short_runs(runs, min_dwell, shot_t1)

        for t0, t1, kind, ids, reason in runs:
            if t1 - t0 <= 1e-4:
                continue
            raw_segments.append(Segment(
                t0=round(t0, 6), t1=round(t1, 6), type=kind,
                track_ids=list(ids), shot_id=shot_id, reason=reason,
                scene_position=scene_position,
            ))
            reasons.append(reason)

    if not raw_segments:
        # No face anywhere: one blur_fit for the whole clip.
        end = float(shots[-1].get("end_s", 0.0)) if shots else 0.0
        raw_segments = [Segment(t0=0.0, t1=end, type="blur_fit", track_ids=[], reason="no_shots")]

    # enforce non-overlap and gap-free coverage
    raw_segments.sort(key=lambda s: s.t0)
    fixed: List[Segment] = []
    for seg in raw_segments:
        if fixed and seg.t0 < fixed[-1].t1 - 1e-4:
            seg.t0 = fixed[-1].t1
        if seg.t1 - seg.t0 <= 1e-4:
            continue
        fixed.append(seg)
    for i in range(len(fixed)):
        if i + 1 < len(fixed):
            fixed[i].t1 = fixed[i + 1].t0
    fixed[0].t0 = 0.0
    if shots:
        fixed[-1].t1 = float(shots[-1].get("end_s", fixed[-1].t1))
    if not fixed:
        fixed = [Segment(t0=0.0, t1=float(shots[-1].get("end_s", 0.0)) if shots else 0.0,
                         type="blur_fit", track_ids=[], reason="empty")]

    # ---- snap boundaries to the frame grid --------------------------------
    # edit.json keyframes must reconstruct exactly the crop the renderer uses.
    # A segment that starts between frames is sampled at a different instant by
    # the renderer (local index rounding), so snap every boundary first.
    fixed = _absorb_subdwell_segments(fixed, min_dwell)
    fixed = _merge_adjacent_segments(fixed)
    fixed = _snap_segments_to_frames(fixed, fps)
    fixed = _absorb_edge_segments(fixed, min_dwell)
    fixed = _merge_adjacent_segments(fixed)

    # ---- crop planning per segment ---------------------------------------
    tracks_by_id = {int(t["track_id"]): t for t in tracks}
    planned: List[Dict[str, Any]] = []
    diagnostics = {
        "min_dwell_s": min_dwell,
        "decision_hz": DECISION_HZ,
        "segments_dropped_infeasible": 0,
        "segments_dropped_overlap": 0,
        "reasons": sorted(set(reasons)),
    }

    for seg in fixed:
        n_frames = max(1, int(round((seg.t1 - seg.t0) * fps)))
        frame_times = [seg.t0 + i / fps for i in range(n_frames)]
        # never overshoot the segment end
        frame_times = [t for t in frame_times if t < seg.t1 - 1e-6] or [seg.t0]

        if seg.type == "single_face":
            trk = tracks_by_id.get(seg.track_ids[0]) if seg.track_ids else None
            if trk is None:
                seg.type, seg.track_ids, seg.reason = "blur_fit", [], "missing_track"
                planned.append({"segment": seg, "panels": [], "feasible": False, "reason": "missing_track"})
                continue
            siblings = [t for t in tracks
                        if t.get("identity_id") == trk.get("identity_id")
                        and t.get("shot_id") == trk.get("shot_id")]
            plan = _plan_covered(
                trk, siblings, frame_times, src_w, src_h, ASPECT_SINGLE, config,
                face_height_frac=float(cam_cfg.get("single_face_height_frac", 0.30)),
                eye_line_frac=float(cam_cfg.get("eye_line_frac", 0.38)),
                min_height_frac=single_min_h,
                safe_margin_frac=safe_margin,
                fps=fps,
            )
            if not plan["feasible"]:
                seg.type, seg.track_ids, seg.reason = "blur_fit", [], plan["reason"]
                diagnostics["segments_dropped_infeasible"] += 1
                planned.append({"segment": seg, "panels": [], "feasible": False, "reason": plan["reason"]})
                continue
            planned.append({"segment": seg, "panels": [{
                "track_id": int(trk["track_id"]),
                "identity_id": trk.get("identity_id"),
                "keyframes": simplify_keyframes(plan["frames"], src_w, src_h),
                "frames": plan["frames"],
                "window": plan["window"],
            }], "feasible": True, "reason": "ok"})

        elif seg.type == "stack_2":
            id_a, id_b = seg.track_ids[0], seg.track_ids[1]
            trk_a, trk_b = tracks_by_id.get(id_a), tracks_by_id.get(id_b)
            if trk_a is None or trk_b is None:
                seg.type, seg.track_ids, seg.reason = "blur_fit", [], "missing_track"
                planned.append({"segment": seg, "panels": [], "feasible": False, "reason": "missing_track"})
                continue
            panels = []
            ok = True
            for trk in (trk_a, trk_b):
                siblings = [t for t in tracks
                            if t.get("identity_id") == trk.get("identity_id")
                            and t.get("shot_id") == trk.get("shot_id")]
                plan = _plan_covered(
                    trk, siblings, frame_times, src_w, src_h, ASPECT_STACK_PANEL, config,
                    face_height_frac=float(cam_cfg.get("stack_face_height_frac", 0.35)),
                    eye_line_frac=float(cam_cfg.get("eye_line_frac", 0.38)),
                    min_height_frac=panel_min_h,
                    safe_margin_frac=safe_margin,
                    fps=fps,
                )
                if not plan["feasible"]:
                    ok = False
                    seg.reason = plan["reason"]
                    break
                panels.append({
                    "track_id": int(trk["track_id"]),
                    "identity_id": trk.get("identity_id"),
                    "keyframes": simplify_keyframes(plan["frames"], src_w, src_h),
                    "frames": plan["frames"],
                    "window": plan["window"],
                })
            if not ok:
                seg.type, seg.track_ids = "blur_fit", []
                diagnostics["segments_dropped_infeasible"] += 1
                planned.append({"segment": seg, "panels": [], "feasible": False, "reason": seg.reason})
                continue
            if _median_panel_overlap_ratio(panels[0]["frames"], panels[1]["frames"]) > 0.25:
                diagnostics["segments_dropped_overlap"] += 1
                siblings_a = [t for t in tracks
                              if t.get("identity_id") == trk_a.get("identity_id")
                              and t.get("shot_id") == trk_a.get("shot_id")]
                single_plan = _plan_covered(
                    trk_a, siblings_a, frame_times, src_w, src_h, ASPECT_SINGLE, config,
                    face_height_frac=float(cam_cfg.get("single_face_height_frac", 0.30)),
                    eye_line_frac=float(cam_cfg.get("eye_line_frac", 0.38)),
                    min_height_frac=single_min_h,
                    safe_margin_frac=safe_margin,
                    fps=fps,
                )
                if single_plan["feasible"]:
                    seg.type = "one_face"
                    seg.track_ids = [int(trk_a["track_id"])]
                    seg.reason = "overlap_guard_solo"
                    planned.append({"segment": seg, "panels": [{
                        "track_id": int(trk_a["track_id"]),
                        "identity_id": trk_a.get("identity_id"),
                        "keyframes": simplify_keyframes(single_plan["frames"], src_w, src_h),
                        "frames": single_plan["frames"],
                        "window": single_plan["window"],
                    }], "feasible": True, "reason": "overlap_guard_solo"})
                else:
                    seg.type, seg.track_ids = "blur_fit", []
                    seg.reason = "overlapping_split_panels"
                    planned.append({"segment": seg, "panels": [], "feasible": False, "reason": "overlapping_split_panels"})
                continue
            planned.append({"segment": seg, "panels": panels, "feasible": True, "reason": "ok"})

        elif seg.type == "facecam_stack":
            trk = tracks_by_id.get(seg.track_ids[0]) if seg.track_ids else None
            if trk is None:
                seg.type, seg.track_ids, seg.reason = "blur_fit", [], "missing_track"
                planned.append({"segment": seg, "panels": [], "feasible": False, "reason": "missing_track"})
                continue
            # face panel height depends on the scene panel height (see s9_render)
            from .s9_render import context_scene_panel_height
            out_cfg = config.get("output", {})
            out_w = int(out_cfg.get("width", 1080))
            out_h = int(out_cfg.get("height", 1920))
            scene_h = context_scene_panel_height(src_w, src_h, out_w, out_h)
            tracked_h = max(1, out_h - scene_h)
            facecam_aspect = out_w / float(tracked_h)
            siblings = [t for t in tracks
                        if t.get("identity_id") == trk.get("identity_id")
                        and t.get("shot_id") == trk.get("shot_id")]
            plan = _plan_covered(
                trk, siblings, frame_times, src_w, src_h, facecam_aspect, config,
                face_height_frac=float(cam_cfg.get("context_face_height_frac", 0.34)),
                eye_line_frac=float(cam_cfg.get("context_eye_line_frac", 0.35)),
                min_height_frac=panel_min_h,
                safe_margin_frac=safe_margin,
                fps=fps,
            )
            if not plan["feasible"]:
                seg.type, seg.track_ids, seg.reason = "blur_fit", [], plan["reason"]
                diagnostics["segments_dropped_infeasible"] += 1
                planned.append({"segment": seg, "panels": [], "feasible": False, "reason": plan["reason"]})
                continue
            planned.append({"segment": seg, "panels": [{
                "track_id": int(trk["track_id"]),
                "identity_id": trk.get("identity_id"),
                "keyframes": simplify_keyframes(plan["frames"], src_w, src_h),
                "frames": plan["frames"],
                "window": plan["window"],
            }], "feasible": True, "reason": "ok", "scene_position": seg.scene_position})

        else:  # blur_fit
            planned.append({"segment": seg, "panels": [], "feasible": True, "reason": "blur_fit"})

    # merge adjacent blur_fit segments that touch
    merged_planned: List[Dict[str, Any]] = []
    for item in planned:
        if (merged_planned and item["segment"].type == "blur_fit"
                and merged_planned[-1]["segment"].type == "blur_fit"):
            merged_planned[-1]["segment"].t1 = item["segment"].t1
            continue
        merged_planned.append(item)

    legacy = []
    for item in merged_planned:
        seg: Segment = item["segment"]
        legacy.append({
            "t_start": round(seg.t0, 6),
            "t_end": round(seg.t1, 6),
            "state": STATE_FOR_TYPE[seg.type],
            "track": f"T{seg.track_ids[0]}" if seg.type == "single_face" and seg.track_ids else None,
            "tracks": [f"T{i}" for i in seg.track_ids],
            "layout_type": seg.type,
            "reason": seg.reason,
            "shot_id": seg.shot_id,
        })

    return {"planned": merged_planned, "legacy": legacy, "diagnostics": diagnostics}


def edit_json_segments(planned: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert planner output to the frozen §0.1 ``layout_segments`` shape."""
    segments: List[Dict[str, Any]] = []
    for item in planned:
        seg: Segment = item["segment"]
        entry: Dict[str, Any] = {
            "t0": round(seg.t0, 6),
            "t1": round(seg.t1, 6),
            "type": seg.type,
            "crops": [
                {
                    "track_id": int(p["track_id"]),
                    "keyframes": p["keyframes"],
                }
                for p in item.get("panels") or []
            ],
        }
        if seg.type == "facecam_stack":
            # Additive optional field (announced in the Agent 1 report): the
            # facecam composition needs the scene panel placement, which §0.1
            # has no field for. Default when absent: scene panel on top.
            entry["scene"] = {"panel": "fit", "position": seg.scene_position or "top"}
        if seg.type == "blur_fit":
            entry["crops"] = []
        segments.append(entry)
    return segments


def build_edit_document(
    *,
    clip_id: str,
    fps: float,
    duration_s: float,
    source: Dict[str, Any],
    planned: Sequence[Dict[str, Any]],
    src_w: int,
    src_h: int,
    out_size: Tuple[int, int] = (1080, 1920),
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Assemble the parts of edit.json this agent owns (§0.1 fields)."""
    doc: Dict[str, Any] = {
        "clip_id": clip_id,
        "fps": int(round(fps)),
        "size": [int(out_size[0]), int(out_size[1])],
        "duration": round(float(duration_s), 4),
        "source": {
            "path": str(source.get("path", "")),
            "sha256": str(source.get("sha256", "")),
        },
        "layout_segments": edit_json_segments(planned),
        "captions": [],
        "fx": [],
        "sfx": [],
        "meta": {
            "schema_version": "1.0.0",
            "hashes": dict(source.get("hashes") or {}),
            "producer": "agent1-vision-layout",
            "source_size": [int(src_w), int(src_h)],
        },
    }
    if extra:
        doc.update(extra)
    return doc
