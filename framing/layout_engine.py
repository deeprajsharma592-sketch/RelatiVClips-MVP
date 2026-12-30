"""Layout decision engine: shot-level state machine with hysteresis.

Outputs the edit.json §0.1 ``layout_segments`` (normalised crop keyframes) and a
legacy-shaped segment list so ``s10_qa``, ``backend/main.py`` and existing tests
keep working.

Rules (docs/AGENTIC_EDIT.md §2 STEP 5, §0.1 invariants 1-2):
- 1 face          -> ``single_face``
- 0 faces         -> ``blur_fit``
- 2 faces         -> ``stack_2`` (two co-occurring, disjoint, different people)
- 3+ faces        -> adaptive grid or full scene for crowds
- corner facecam  -> ``facecam_stack`` (scene panel + fixed face panel)

Hysteresis: a layout change requires the new face configuration to be sustained
for ``layout.min_hold_s`` (default 2 s) and the current segment must have been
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
    quality_floor,
    clip_to_frame,
    box_inside,
    ASPECT_STACK_PANEL,
    plan_segment_crop_path,
    simplify_keyframes,
)
from .inset_detector import panel_crops_overlap
from .speaker_layout import SpeakerFocus

DECISION_HZ = 10.0
STATE_FOR_TYPE = {
    "single_face": "SINGLE",
    "blur_fit": "FIT_BLUR",
    "stack_2": "STACK",
    "stack_n": "STACK",
    "facecam_stack": "CONTEXT_STACK",
}


def _layout_key(kind, ids, reason):
    # Only featured layouts give the first slot a specific identity. Ignore
    # incidental left/right crossings among the other participants.
    lead = ids[0] if ids and (kind == "stack_2" or reason == "speaker_group") else None
    return kind, tuple(sorted(ids)), lead, reason == "screen_and_hosts"


@dataclass
class Segment:
    t0: float
    t1: float
    type: str
    track_ids: List[int] = field(default_factory=list)
    shot_id: int = 0
    reason: str = ""
    scene_position: str = "top"
    content_box_norm: Optional[List[float]] = None
    scene_crop_norm: Optional[List[float]] = None

    def key(self):
        return _layout_key(self.type, self.track_ids, self.reason)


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


def _disjoint(a: Sequence[float], b: Sequence[float]) -> bool:
    return vision.iou(a, b) < 0.2


def _corner_face(box: Sequence[float], src_w: int, src_h: int) -> bool:
    """True only for faces tucked into a genuine corner facecam zone.

    Rule-of-thirds studio/interview head positions sit around x=0.25..0.33 or
    0.67..0.75 and y=0.26..0.33, so require tighter corner bounds to avoid
    misclassifying seated talk-show/podcast guests as corner facecams.
    """
    cx = box[0] + box[2] / 2.0
    cy = box[1] + box[3] / 2.0
    return (cx < 0.22 * src_w or cx > 0.78 * src_w) and (cy < 0.26 * src_h or cy > 0.74 * src_h)


def _is_static_corner_facecam(
    trk: Dict[str, Any],
    t: float,
    src_w: int,
    src_h: int,
    config: Dict[str, Any],
) -> bool:
    """True when ``trk`` looks like a small static streamer/reaction corner facecam."""
    box = _mean_box(trk, t, 0.12)
    if box is None:
        return False
    area_frac = (box[2] * box[3]) / max(1.0, src_w * src_h)
    facecam_area = float(_cfg(config, "layout", "facecam_max_area_frac", 0.08))
    facecam_speed_frac = float(_cfg(config, "layout", "facecam_max_speed_frac", 0.05))
    landscape = src_w > src_h * 1.15
    speed = _centre_speed(trk, t, 0.6)
    return bool(
        landscape
        and area_frac <= facecam_area
        and _corner_face(box, src_w, src_h)
        and speed <= facecam_speed_frac * src_w
    )


def _hint_for_shot(content_hints: Optional[Dict[str, Any]], shot_id: int) -> Dict[str, Any]:
    if not content_hints:
        return {}
    by_shot = content_hints.get("by_shot")
    if isinstance(by_shot, dict):
        if shot_id in by_shot and isinstance(by_shot[shot_id], dict):
            return by_shot[shot_id]
        if str(shot_id) in by_shot and isinstance(by_shot[str(shot_id)], dict):
            return by_shot[str(shot_id)]
    if any(k in content_hints for k in ("has_embedded_portrait", "center_content_box_norm",
                                        "preserve_collage", "preserve_scene")):
        return content_hints
    return {}


def _classify(
    present: Sequence[Dict[str, Any]],
    t: float,
    src_w: int,
    src_h: int,
    config: Dict[str, Any],
    speech_frames: Sequence[Dict[str, Any]],
    previous_type: Optional[str],
    previous_tracks: Sequence[int],
    content_hint: Optional[Dict[str, Any]] = None,
    focus: Optional[SpeakerFocus] = None,
) -> Tuple[str, List[int], str]:
    """Return (type, ordered track ids, reason) for one decision instant."""
    hint = content_hint or {}
    embedded_enabled = bool(_cfg(config, "layout", "embedded_portrait_enabled", True))
    has_embedded_portrait = bool(
        embedded_enabled
        and hint.get("has_embedded_portrait")
        and isinstance(hint.get("embedded_box_norm"), (list, tuple))
        and len(hint["embedded_box_norm"]) == 4
    )
    center_box = hint.get("center_content_box_norm")
    has_center_box = bool(isinstance(center_box, (list, tuple)) and len(center_box) == 4)

    # de-duplicate a face seen twice in one detection pass (IoU >= 0.2)
    distinct: List[Dict[str, Any]] = []
    for trk in sorted(present, key=lambda x: -_median_area(x)):
        box = _mean_box(trk, t, 0.12)
        if box is None:
            continue
        if any(not _disjoint(box, _mean_box(k, t, 0.12) or [0, 0, 0, 0]) for k in distinct):
            continue
        distinct.append(trk)

    requested_mode = str(hint.get("mode") or "auto").strip().lower()
    if (
        len(distinct) >= 2
        and src_w > 1.15 * src_h
        and requested_mode != "fit"
        and not hint.get("context")
        and not hint.get("has_embedded_portrait")
        and not (requested_mode == "auto" and hint.get("preserve_collage"))
    ):
        primary = max(distinct, key=_median_area)
        primary_area = _median_area(primary)
        # Ignore tiny static background/poster faces behind a dominant speaker
        # (e.g. framed wall art) so they never trigger stack_n/group grids.
        if primary_area >= 0.05 * src_w * src_h and not _is_static_corner_facecam(primary, t, src_w, src_h, config):
            kept = [primary]
            for tr in distinct:
                if tr is primary:
                    continue
                is_tiny_bg = (
                    _median_area(tr) < 0.12 * primary_area
                    and _mouth_score(tr, t, 0.5) < 0.015
                    and _centre_speed(tr, t, 0.6) <= 0.04 * src_w
                )
                if not is_tiny_bg:
                    kept.append(tr)
            distinct = kept

    if requested_mode == "auto" and hint.get("preserve_collage"):
        return "blur_fit", [], "preserve_scene"
    if requested_mode == "fit":
        return "blur_fit", [], "explicit_fit"
    if hint.get("preserve_scene") and not hint.get("context") and requested_mode == "auto":
        # A wide establishing shot or product demonstration should not become
        # a grid of isolated faces. Keep the source composition.
        if len(distinct) > 1 or hint.get("product_demo"):
            return "blur_fit", [], "preserve_scene"
        if distinct:
            return "single_face", [int(distinct[0]["track_id"])], "one_face"
    if focus is None:
        focus = SpeakerFocus(speech_frames, 0.0, float("inf"))
    active = focus.update(distinct, t)

    def pair_order(pair):
        ids = [int(tr["track_id"]) for tr in pair]
        if active in ids:
            ids.sort(key=lambda tid: tid != active)
        elif previous_type == "stack_2" and set(previous_tracks) == set(ids):
            ids = list(previous_tracks)
        return ids

    if requested_mode in {"portrait", "single", "single_subject", "single-subject"}:
        if not distinct:
            return "blur_fit", [], "no_face"
        if len(distinct) == 1:
            return "single_face", [int(distinct[0]["track_id"])], "explicit_portrait"
        # Prefer active speaker; keep continuity with previous single track when tied.
        prev_tid = previous_tracks[0] if (previous_type == "single_face" and previous_tracks) else None
        primary = max(
            distinct,
            key=lambda tr: (
                int(tr["track_id"]) == active,
                round(_mouth_score(tr, t, 0.4), 4),
                1 if prev_tid is not None and int(tr["track_id"]) == int(prev_tid) else 0,
                _median_area(tr),
            ),
        )
        return "single_face", [int(primary["track_id"])], "explicit_portrait"
    if requested_mode == "conversation":
        if not distinct:
            return "blur_fit", [], "no_face"
        if len(distinct) == 1:
            return "single_face", [int(distinct[0]["track_id"])], "one_face"
        ranked = sorted(
            distinct,
            key=lambda tr: (int(tr["track_id"]) == active, _mouth_score(tr, t, 0.4), _median_area(tr)),
            reverse=True,
        )[:2]
        ranked.sort(key=lambda tr: (_mean_box(tr, t, 0.12) or [0.0])[0])
        return "stack_2", pair_order(ranked), "explicit_conversation"
    limit = min(9, int(_cfg(config, "layout", "max_grid_faces", 9)))
    distinct.sort(key=lambda tr: _mean_box(tr, t, 0.12)[0])
    if (hint.get("analyze_hosts") and requested_mode in {"context", "auto"}
            and src_w > 1.15 * src_h and _cfg(config, "layout", "facecam_stack_enabled", True)):
        # Detect the host(s) before counting faces in a meme, guest video or game.
        # A real screen or an explicit hint takes priority over host count.
        # Edge position alone is common in films and interviews.
        hosts = []
        for tr in distinct:
            x, y, w, h = _mean_box(tr, t, 0.12)
            edge = abs((x + w / 2) / src_w - 0.5) > 0.28
            small = w * h < 0.08 * src_w * src_h
            corner = _is_static_corner_facecam(tr, t, src_w, src_h, config)
            explicit_screen = bool(hint.get("context") or has_embedded_portrait)
            # Narrow side overlays on a detailed UI may lack a detected inset.
            side_camera = (
                len(distinct) == 1 and hint.get("screen_detail") and not hint.get("preserve_scene")
                and abs((x + w / 2) / src_w - 0.5) >= 0.38 and w * h <= 0.025 * src_w * src_h
                and _centre_speed(tr, t, 0.6) <= 0.05 * src_w
            )
            if side_camera or (corner and (explicit_screen or has_center_box)) or (explicit_screen and edge and small):
                hosts.append(int(tr["track_id"]))
        if not hosts and hint.get("context") and len(distinct) == 1:
            if _median_area(distinct[0]) < 0.10 * src_w * src_h or hint.get("mode") == "context":
                hosts = [int(distinct[0]["track_id"])]
        if hosts and len(hosts) <= limit:
            return ("facecam_stack" if len(hosts) == 1 else "stack_n"), hosts, "screen_and_hosts"
        if hint.get("context") and len(distinct) >= 2:
            if len(distinct) <= limit:
                return "stack_n", [int(tr["track_id"]) for tr in distinct], "screen_and_hosts"
            return "blur_fit", [], "crowd"

    if has_embedded_portrait:
        ex, _, ew, _ = (float(v) for v in hint["embedded_box_norm"])
        external_non_corner = 0
        inside_tracks: List[Dict[str, Any]] = []
        for trk in distinct:
            box = _mean_box(trk, t, 0.12) or [0, 0, 0, 0]
            cx_norm = (box[0] + box[2] / 2.0) / max(1.0, float(src_w))
            if (ex - 0.04) <= cx_norm <= (ex + ew + 0.04):
                inside_tracks.append(trk)
            elif not _is_static_corner_facecam(trk, t, src_w, src_h, config):
                external_non_corner += 1
        if external_non_corner == 0:
            tid = int(inside_tracks[0]["track_id"]) if inside_tracks else 0
            return "single_face", [tid], "embedded_portrait"

    if not distinct:
        return "blur_fit", [], "no_face"

    if len(distinct) == 1:
        trk = distinct[0]
        if (
            not hint.get("analyze_hosts")
            and bool(_cfg(config, "layout", "facecam_stack_enabled", False))
            and _is_static_corner_facecam(trk, t, src_w, src_h, config)
        ):
            return "facecam_stack", [int(trk["track_id"])], "corner_facecam"
        return "single_face", [int(trk["track_id"])], "one_face"

    if len(distinct) == 2:
        a, b = distinct[0], distinct[1]
        a_corner = _is_static_corner_facecam(a, t, src_w, src_h, config)
        b_corner = _is_static_corner_facecam(b, t, src_w, src_h, config)
        if a_corner and b_corner and has_center_box:
            ma = _mouth_score(a, t, 0.4)
            mb = _mouth_score(b, t, 0.4)
            top = a if ma >= mb else b
            m_top, m_sec = max(ma, mb), min(ma, mb)
            if m_top > 1e-4 and m_top >= 1.4 * max(m_sec, 1e-5):
                return "facecam_stack", [int(top["track_id"])], "reaction_facecam_stack"
            return "blur_fit", [], "corner_reaction_center"
        return "stack_2", pair_order(distinct), "two_faces"

    # Older callers may supply a preselected central inset with no host analysis.
    if has_center_box and not hint.get("analyze_hosts"):
        corners = [tr for tr in distinct if _is_static_corner_facecam(tr, t, src_w, src_h, config)]
        if len(corners) == len(distinct):
            ranked = sorted(corners, key=lambda tr: -_mouth_score(tr, t, 0.4))
            if _mouth_score(ranked[0], t, 0.4) > 1.8 * _mouth_score(ranked[1], t, 0.4):
                return "facecam_stack", [int(ranked[0]["track_id"])], "reaction_facecam_stack"
            return "blur_fit", [], "corner_reaction_center"
    if len(distinct) >= 3 and len(distinct) <= limit:
        # Preserve participants in a call grid, a crowded scene, or a group
        # with no clear leading pair. Require evidence to omit anyone.
        boxes = [_mean_box(tr, t, 0.12) for tr in distinct]
        centers = [(x + w/2, y + h/2) for x, y, w, h in boxes]
        quadrants = {(x >= src_w/2, y >= src_h/2) for x, y in centers}
        grid = (len(quadrants) == 4 and
                max(y for _, y in centers) - min(y for _, y in centers) > 0.35 * src_h)
        scores = sorted((_mouth_score(tr, t, 0.5) for tr in distinct), reverse=True)
        clear_pair = scores[1] > max(0.02, 1.5 * scores[2])
        # Tiny faces in a landscape crowd are easily confused with separate
        # webcams. Avoid enlarging a five-person scene into isolated headshots.
        if (hint.get("analyze_hosts") and len(distinct) >= 5 and
                np.median([box[3] for box in boxes]) < .14 * src_h):
            return "blur_fit", [], "group_fit"
        if len(distinct) == 3 and active is not None:
            ids = [int(tr["track_id"]) for tr in distinct]
            ids.sort(key=lambda tid: tid != active)
            return "stack_n", ids, "speaker_group"
        if (grid or len(distinct) >= 5 or not hint.get("analyze_hosts") or not clear_pair
                or (len(distinct) == 3 and speech_frames)):
            return "stack_n", [int(tr["track_id"]) for tr in distinct], "group"
        # Prefer a clean full-width top/bottom stack_2 of the two most active
        # speakers instead of a cramped side-by-side grid that slices faces.
        if previous_type == "stack_2" and previous_tracks:
            prev_pair = [tr for tr in distinct if int(tr["track_id"]) in set(previous_tracks)]
            if len(prev_pair) == 2 and (active is None or active in previous_tracks):
                prev_pair.sort(key=lambda tr: (_mean_box(tr, t, 0.12) or [0])[0])
                return "stack_2", pair_order(prev_pair), "two_faces_hold"
        ranked = sorted(
            distinct,
            key=lambda tr: (int(tr["track_id"]) == active, _mouth_score(tr, t, 0.5), _median_area(tr)),
            reverse=True,
        )[:2]
        ranked.sort(key=lambda tr: (_mean_box(tr, t, 0.12) or [0])[0])
        return "stack_2", pair_order(ranked), "group_top_two"
    return "blur_fit", [], "crowd"


def _runs(times: Sequence[float], labels: Sequence[Tuple[str, List[int], str]]) -> List[Tuple[float, float, str, List[int], str]]:
    """Compress decision labels into [t0, t1) runs."""
    if not times:
        return []
    out: List[List[Any]] = []
    step = (times[1] - times[0]) if len(times) > 1 else 1.0
    for i, (t, lab) in enumerate(zip(times, labels)):
        kind, ids, reason = lab
        if out and _layout_key(*out[-1][2:]) == _layout_key(*lab):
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
    # A shot cut can truncate a steady close-up before the normal hold.
    # Do not let a final detector gap replace the whole shot with blur.
    if len(runs) == 2:
        lead, tail = runs
        if (lead[2] == "single_face" and lead[4] in {"one_face", "explicit_portrait"}
                and tail[2] == "blur_fit" and tail[4] == "no_face"
                and .8 <= lead[1] - lead[0] < min_dwell
                and 0 < shot_end - tail[0] <= .15):
            return [(lead[0], shot_end, *lead[2:])]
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
        if merged and _layout_key(*merged[-1][2:]) == _layout_key(*run[2:]):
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
        if out and out[-1].shot_id == seg.shot_id and out[-1].key() == seg.key():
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
            cands = [j for j in cands if segs[j].shot_id == seg.shot_id]
            if not cands:
                continue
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
        if edge.shot_id != neighbour.shot_id:
            return False
        if edge.type == "blur_fit":
            return True
        return edge.key() == neighbour.key()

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


def _plan_static_box_panel(
    box_norm: Sequence[float],
    frame_times: Sequence[float],
    src_w: int,
    src_h: int,
    *,
    track_id: int = 0,
    is_content_crop: bool = True,
) -> Dict[str, Any]:
    nx, ny, nw, nh = (float(v) for v in box_norm[:4])
    cx = nx * src_w
    cy = ny * src_h
    cw = nw * src_w
    ch = nh * src_h
    crop_px = [cx, cy, cw, ch]
    frames = [
        {
            "t": round(float(t), 6),
            "crop": list(crop_px),
            "face_box": None,
            "contains_face": True,
            "contains_margin": True,
            "face_fully_visible": True,
            "face_present": False,
            "is_content_crop": is_content_crop,
        }
        for t in frame_times
    ]
    return {
        "track_id": int(track_id),
        "identity_id": None,
        "keyframes": simplify_keyframes(frames, src_w, src_h),
        "frames": frames,
        "window": (cw, ch),
        "is_content_crop": is_content_crop,
    }


def _pick_primary_track(
    trk_a: Dict[str, Any],
    trk_b: Dict[str, Any],
    frame_times: Sequence[float],
) -> Dict[str, Any]:
    mid_t = frame_times[len(frame_times) // 2] if frame_times else 0.0
    half_win = max(0.5, (frame_times[-1] - frame_times[0]) / 2.0) if len(frame_times) > 1 else 0.5
    score_a = (_mouth_score(trk_a, mid_t, half_win), _median_area(trk_a))
    score_b = (_mouth_score(trk_b, mid_t, half_win), _median_area(trk_b))
    return trk_a if score_a >= score_b else trk_b


def _group_window(tracks, seg, src_w, src_h):
    """Trim empty sides only when one stable window covers every tracked face.

    Keep full height and allow a shoulder on either side of each subject.
    Include boundary samples so interpolated positions cannot escape the box.
    """
    left, right, count = src_w, 0.0, 0
    for track in tracks:
        if track.get("shot_id", seg.shot_id) != seg.shot_id:
            continue
        boxes = [sample["box"] for sample in track.get("samples", [])
                 if seg.t0 <= sample["t"] <= seg.t1 and sample.get("box")]
        for t in (seg.t0, seg.t1):
            box = vision.track_box_at(track, t)
            if box is not None:
                boxes.append(box)
        if not boxes:
            continue
        count += 1
        for x, _, w, _ in boxes:
            pad = max(w, src_w * 0.06)
            left, right = min(left, x - pad), max(right, x + w + pad)
    if count < 2:
        return None
    left, right = max(0, left), min(src_w, right)
    width = max(right - left, src_h * ASPECT_SINGLE)
    if width >= 0.90 * src_w:
        return None
    x = max(0, min((left + right - width) / 2, src_w - width))
    return [x / src_w, 0.0, width / src_w, 1.0]


def _reaction_rows(seg, tracks, times, src_w, src_h, config, inset):
    """Keep the stage intact. Use fixed windows above it for two or three hosts."""
    width = int(_cfg(config, "output", "width", 1080))
    height = int(_cfg(config, "output", "height", 1920))
    scene = [v * scale for v, scale in zip(inset, (src_w, src_h, src_w, src_h))]
    start, seam, sw, sh = scene
    end = start + sw

    stage_faces = []
    hosts = []
    # Allow a chin below the seam at either side, never a second stage face.
    ceiling = seam + .085 * src_h
    for track in tracks:
        if track.get("shot_id") != seg.shot_id:
            continue
        samples = [s for s in track["samples"] if not s.get("bridge") and seg.t0 <= s["t"] < seg.t1]
        if len(samples) < 2:
            continue
        boxes = np.array([s["box"] for s in samples], dtype=float)
        cx, cy = np.median(boxes[:, :2] + boxes[:, 2:] / 2, axis=0)
        if cy >= seam:
            stage_faces.extend(boxes)
            # Detector boxes can extend a few pixels beyond the measured seam.
            start = min(start, max(0., boxes[:, 0].min() - .005 * src_w))
            end = max(end, min(src_w, (boxes[:, 0] + boxes[:, 2]).max() + .005 * src_w))
            ceiling = min(ceiling, boxes[:, 1].min() - 1)
            continue
        hosts.append((cx, track, boxes))

    if end - start > sw + .06 * src_w or ceiling < seam:
        return None
    # One horizontal stage window per shot. Keep all observed performers
    # and their margins, limit enlargement, and leave text at top/bottom intact.
    if stage_faces:
        pad = .07 * sw
        left = min(b[0] for b in stage_faces) - pad
        right = max(b[0]+b[2] for b in stage_faces) + pad
        # Keep the centre of the original stage, including baked-in text.
        middle = (start + end) / 2
        target = max(right-left, width/1.65, width*sh/(height*.41), sw*.62)
        if target < end-start:
            preferred = max(right-target, min(left, middle-target/2))
            start = max(start, min(end-target, preferred))
            end = start + target
    scene = [float(start), seam, float(end - start), sh]
    scene_h = round(width * sh / scene[2])
    if not .16 * height < scene_h <= round(.41 * height) or sw < width / 2.5:
        return None
    groups = []
    for cx, track, boxes in sorted(hosts, key=lambda item: item[0]):
        # Reacquisition in the same seat must not add another panel.
        if not groups or cx - groups[-1][0][0] > .16 * src_w:
            groups.append([])
        elif any(prev["samples"][0]["t"] <= track["samples"][-1]["t"]
                 and track["samples"][0]["t"] <= prev["samples"][-1]["t"]
                 for _, prev, _ in groups[-1]):
            return None
        groups[-1].append((cx, track, boxes))
    if len(groups) not in (2, 3):
        return None
    panels = []
    pw, ph = width / len(groups), round(height * .41)
    crops = []
    for group in groups:
        sources = [tr for _, tr, _ in group]
        boxes = np.concatenate([b for _, _, b in group])
        left, top = np.maximum(0, boxes[:, :2].min(axis=0))
        right, bottom = np.minimum((src_w, src_h), (boxes[:, :2] + boxes[:, 2:]).max(axis=0))
        # Keep resolution and headroom even when a host leans sideways.
        # If the visible source ends at the inset, fit instead of stretching.
        lower = min(ceiling, max(seam, bottom + .015 * src_h))
        ch = min(lower, max(ph/1.65, (bottom-top)/.56, .84*seam))
        cw = max(ch * pw/ph, (right-left)*1.10, pw/1.6)
        if bottom > lower or cw > src_w/len(groups) or ch < ph/2.0:
            return None
        crops.append((sources, left, top, right, bottom, lower, ch, cw))

    # All seats use the same aspect ratio, including when one host leans
    # across the frame. Widen the other seats instead of stretching pixels.
    aspect = max(cw/ch for *_, ch, cw in crops)
    for sources, left, top, right, bottom, lower, ch, _ in crops:
        cw = ch * aspect
        if cw > src_w / len(groups):
            return None
        x = max(0., min(src_w-cw, (left+right-cw)/2))
        y = max(0., min(lower-ch, (top+bottom-ch)/2))
        if top-y < .05*ch or bottom > y+ch:
            return None
        if panels:
            previous = panels[-1]["frames"][0]["crop"]
            if x < previous[0] + previous[2]:
                return None
        primary = max(sources, key=lambda tr: len(tr["samples"]))
        panel = _plan_static_box_panel([x/src_w, y/src_h, cw/src_w, ch/src_h], times,
                                       src_w, src_h, track_id=primary["track_id"], is_content_crop=False)
        seen = 0
        for frame in panel["frames"]:
            face = next((box for tr in sources if (box := vision.track_box_at(tr, frame["t"])) is not None), None)
            if face is None:
                continue
            seen += 1
            visible = clip_to_frame(face, src_w, src_h)
            if not box_inside(frame["crop"], visible, 0):
                return None
            frame.update(face_box=visible, face_present=True, face_fully_visible=box_inside([0, 0, src_w, src_h], face),
                         contains_margin=box_inside(frame["crop"], visible, .05))
        if seen < .6 * len(times):
            return None
        panels.append(panel)

    seg.type, seg.reason = "stack_n", "reaction_rows"
    seg.scene_crop_norm = [scene[0]/src_w, seam/src_h, scene[2]/src_w, sh/src_h]
    seg.track_ids = [p["track_id"] for p in panels]
    return dict(segment=seg, panels=panels, feasible=True, reason=seg.reason, host_strip=True,
                scene_height=scene_h, scene_fraction=scene_h/height, scene_crop=scene)


def _plan_single_segment(
    seg: Segment,
    tracks: Sequence[Dict[str, Any]],
    tracks_by_id: Dict[int, Dict[str, Any]],
    src_w: int,
    src_h: int,
    fps: float,
    config: Dict[str, Any],
    diagnostics: Dict[str, Any],
    content_hints: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    cam_cfg = config.get("camera", {})
    safe_margin = float(cam_cfg.get("safe_margin_frac", 0.05))
    single_min_h = float(cam_cfg.get("min_source_height_frac", 0.90))
    panel_min_h = float(cam_cfg.get("min_stack_source_height_frac", 0.55))
    output_height = int(_cfg(config, "output", "height", 1920))
    single_min_h = quality_floor(src_h, output_height, single_min_h)
    # Keep a multi-person window local to its subject even on low-res inputs.
    panel_min_h = max(panel_min_h, min(.65, quality_floor(src_h, output_height / 2, 0)))
    max_h_overlap = float(_cfg(config, "layout", "stack_max_horizontal_overlap", 0.15))
    max_iou = float(_cfg(config, "layout", "stack_max_iou", 0.15))
    tight_blur_enabled = bool(_cfg(config, "layout", "tight_blur_crop_enabled", True))
    hint = _hint_for_shot(content_hints, seg.shot_id)

    n_frames = max(1, int(round((seg.t1 - seg.t0) * fps)))
    frame_times = [seg.t0 + i / fps for i in range(n_frames)]
    frame_times = [t for t in frame_times if t < seg.t1 - 1e-6] or [seg.t0]

    if (seg.reason in {"preserve_scene", "reaction_rows"} and hint.get("preserve_collage")
            and not hint.get("corner_overlay") and hint.get("reaction_box")
            and not hint.get("preserve_scene") and hint.get("mode", "auto") == "auto"):
        rows = _reaction_rows(seg, tracks, frame_times, src_w, src_h, config, hint["reaction_box"])
        if rows:
            return rows
        seg.type, seg.reason, seg.track_ids, seg.scene_crop_norm = "blur_fit", "preserve_scene", [], None

    if seg.type == "single_face":
        if seg.reason == "embedded_portrait" and isinstance(hint.get("embedded_box_norm"), (list, tuple)):
            tid = seg.track_ids[0] if seg.track_ids else 0
            panel = _plan_static_box_panel(
                hint["embedded_box_norm"], frame_times, src_w, src_h, track_id=tid, is_content_crop=True
            )
            # A vertical door or curtain can look like an inset. Never lock
            # onto that rectangle when the speaker moves through its edge.
            subject = tracks_by_id.get(tid)
            for frame in panel["frames"]:
                face = vision.track_box_at(subject, frame["t"]) if subject else None
                if face is not None:
                    if not box_inside(frame["crop"], face, safe_margin):
                        seg.reason = "one_face"
                        break
                    frame.update(face_box=face, face_present=True)
            else:
                seg.content_box_norm = [float(v) for v in hint["embedded_box_norm"][:4]]
                return {"segment": seg, "panels": [panel], "feasible": True,
                        "reason": "embedded_portrait", "is_content_crop": True}

        trk = tracks_by_id.get(seg.track_ids[0]) if seg.track_ids else None
        if trk is None:
            seg.type, seg.track_ids, seg.reason = "blur_fit", [], "missing_track"
        else:
            siblings = [t for t in tracks if t.get("identity_id") == trk.get("identity_id") and t.get("shot_id") == trk.get("shot_id")]
            plan = _plan_covered(
                trk, siblings, frame_times, src_w, src_h, ASPECT_SINGLE, config,
                face_height_frac=float(cam_cfg.get("single_face_height_frac", 0.30)),
                eye_line_frac=float(cam_cfg.get("eye_line_frac", 0.38)),
                min_height_frac=single_min_h,
                safe_margin_frac=safe_margin,
                fps=fps,
            )
            if plan["feasible"] and any(
                f.get("face_box") and f["face_box"][3] > .65 * plan["window"][1]
                for f in plan["frames"]
            ):
                plan = {"feasible": False, "reason": "oversized_face"}
            if plan["feasible"]:
                return {
                    "segment": seg,
                    "panels": [{
                        "track_id": int(trk["track_id"]),
                        "identity_id": trk.get("identity_id"),
                        "keyframes": simplify_keyframes(plan["frames"], src_w, src_h),
                        "frames": plan["frames"],
                        "window": plan["window"],
                    }],
                    "feasible": True,
                    "reason": "ok",
                }
            seg.type, seg.track_ids, seg.reason = "blur_fit", [], plan["reason"]
            diagnostics["segments_dropped_infeasible"] += 1

    elif seg.type == "stack_n":
        from .grid import panel_rects
        from .s9_render import context_scene_panel_height

        out_w = int(_cfg(config, "output", "width", 1080))
        out_h = int(_cfg(config, "output", "height", 1920))
        scene_h = (context_scene_panel_height(src_w, src_h, out_w, out_h)
                   if seg.reason == "screen_and_hosts" else 0)
        balanced = len(seg.track_ids) == 3 and seg.reason == "group" and not scene_h
        rects = panel_rects(len(seg.track_ids), out_w, out_h, scene_h, seg.scene_position,
                            balanced=balanced)
        panels = []
        headroom_frac = float(cam_cfg.get("face_headroom_frac", 0.35))
        group_fit_min = int(_cfg(config, "layout", "group_fit_min_faces", 5))
        max_margin_miss_frac = float(_cfg(config, "layout", "group_max_margin_violation_pct", 5.0)) / 100.0
        for tid, (_, _, width, height) in zip(seg.track_ids, rects):
            trk = tracks_by_id[tid]
            plan = _plan_covered(
                trk, [trk], frame_times, src_w, src_h, width / height, config,
                face_height_frac=0.58 if scene_h else 0.47, eye_line_frac=0.38,
                headroom_frac=headroom_frac,
                min_height_frac=min(.32 if len(rects) >= 5 else .60,
                                    quality_floor(src_h, height, .16 if scene_h else .23)),
                side_margin_frac=0.10 if scene_h else 0.18,
                safe_margin_frac=safe_margin, fps=fps,
            )
            if not plan["feasible"]:
                break
            panels.append({"track_id": tid, "identity_id": trk.get("identity_id"),
                           "keyframes": simplify_keyframes(plan["frames"], src_w, src_h),
                           "frames": plan["frames"], "window": plan["window"]})
        grid_safe = len(panels) == len(rects)
        if grid_safe and panels:
            # Verify that the grid does not clip faces (or violate forehead/safe
            # margin on large group shots) across the segment. If it does, fall
            # back to group-safe full-frame fit rather than cropping heads.
            n_pf = max(len(p["frames"]) for p in panels)
            valid_f = 0
            clipped_f = 0
            margin_miss_f = 0
            for idx in range(n_pf):
                any_present = False
                all_visible = True
                all_contained = True
                all_margin = True
                for p in panels:
                    pframes = p["frames"]
                    if not pframes:
                        continue
                    pf = pframes[min(idx, len(pframes) - 1)]
                    if pf.get("face_present"):
                        any_present = True
                    if pf.get("face_fully_visible", True) is False:
                        all_visible = False
                    if not pf.get("contains_face", True):
                        all_contained = False
                    if not pf.get("contains_margin", True):
                        all_margin = False
                if not any_present or not all_visible:
                    continue
                valid_f += 1
                if not all_contained:
                    clipped_f += 1
                if not all_margin:
                    margin_miss_f += 1
            if valid_f > 0:
                if (clipped_f / valid_f) > 0.05:
                    grid_safe = False
                elif len(panels) >= group_fit_min and (margin_miss_f / valid_f) > max_margin_miss_frac:
                    grid_safe = False
        overlap_dup = False
        if grid_safe and panels and not scene_h:
            # Never emit a stack_n grid where a dominant speaker's wide crop
            # encloses a much smaller secondary/background face (which trips
            # output_audit._repeated_face() and triggers a full-clip fit retry).
            # Equal-size horizontal panels (e.g. 3-person call row) keep stack_n.
            n_pf = max(len(p["frames"]) for p in panels)
            dup_frames = 0
            for idx in range(n_pf):
                p_items = [p["frames"][min(idx, len(p["frames"]) - 1)] for p in panels if p["frames"]]
                found_dup = False
                for i_a, pf_a in enumerate(p_items):
                    face_a = pf_a.get("face_box")
                    if not face_a or len(face_a) < 4:
                        continue
                    fx, fy, fw, fh = face_a
                    area_a = max(1.0, float(fw) * float(fh))
                    for i_b, pf_b in enumerate(p_items):
                        if i_a == i_b:
                            continue
                        face_b = pf_b.get("face_box")
                        if not face_b or len(face_b) < 4:
                            continue
                        area_b = float(face_b[2]) * float(face_b[3])
                        if area_b < 4.0 * area_a:
                            continue
                        crop = pf_b.get("crop")
                        if crop and len(crop) >= 4:
                            cx, cy, cw, ch = crop
                            if cx <= fx and cy <= fy and fx + fw <= cx + cw and fy + fh <= cy + ch:
                                found_dup = True
                                break
                    if found_dup:
                        break
                if found_dup:
                    dup_frames += 1
            if dup_frames >= max(3, int(0.5 * fps)) or (n_pf > 0 and dup_frames > 0.25 * n_pf):
                grid_safe = False
                overlap_dup = True
                diagnostics["stack_overlap_blocked"] = int(diagnostics.get("stack_overlap_blocked", 0)) + 1
        if grid_safe:
            return {"segment": seg, "panels": panels, "feasible": True,
                    "reason": seg.reason, "scene_height": scene_h, "scene_fraction": scene_h / out_h}
        diagnostics["segments_dropped_infeasible"] += 1
        fallback_reason = (
            "overlapping_pair" if overlap_dup
            else ("group_fit" if len(rects) >= group_fit_min else "unsafe_grid")
        )
        seg.type, seg.track_ids, seg.reason = "blur_fit", [], fallback_reason

    elif seg.type == "stack_2":
        id_a, id_b = (seg.track_ids[0], seg.track_ids[1]) if len(seg.track_ids) >= 2 else (-1, -1)
        trk_a, trk_b = tracks_by_id.get(id_a), tracks_by_id.get(id_b)
        if trk_a is None or trk_b is None:
            seg.type, seg.track_ids, seg.reason = "blur_fit", [], "missing_track"
        else:
            panels = []
            ok = True
            for trk in (trk_a, trk_b):
                siblings = [t for t in tracks if t.get("identity_id") == trk.get("identity_id") and t.get("shot_id") == trk.get("shot_id")]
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
            if ok and panel_crops_overlap(
                panels[0]["frames"], panels[1]["frames"], max_h_overlap=max_h_overlap, max_iou=max_iou
            ):
                diagnostics["stack_overlap_blocked"] = int(diagnostics.get("stack_overlap_blocked", 0)) + 1
                if hint.get("analyze_hosts"):
                    seg.type, seg.track_ids, seg.reason = "blur_fit", [], "overlapping_pair"
                    return {"segment": seg, "panels": [], "feasible": True, "reason": seg.reason}
                best_trk = _pick_primary_track(trk_a, trk_b, frame_times)
                seg.type = "single_face"
                seg.track_ids = [int(best_trk["track_id"])]
                seg.reason = "stack_overlap_single"
                return _plan_single_segment(
                    seg, tracks, tracks_by_id, src_w, src_h, fps, config, diagnostics, content_hints=content_hints
                )
            if ok:
                return {"segment": seg, "panels": panels, "feasible": True, "reason": "ok"}
            seg.type, seg.track_ids = "blur_fit", []
            diagnostics["segments_dropped_infeasible"] += 1

    elif seg.type == "facecam_stack":
        trk = tracks_by_id.get(seg.track_ids[0]) if seg.track_ids else None
        if trk is None:
            seg.type, seg.track_ids, seg.reason = "blur_fit", [], "missing_track"
        else:
            from .s9_render import context_scene_panel_height
            out_cfg = config.get("output", {})
            out_w = int(out_cfg.get("width", 1080))
            out_h = int(out_cfg.get("height", 1920))
            scene_crop_norm = None if seg.reason == "screen_and_hosts" else hint.get("center_content_box_norm")
            if scene_crop_norm is None and seg.reason in {"corner_facecam", "reaction_facecam_stack"}:
                mean_box = _mean_box(trk, (seg.t0 + seg.t1) / 2.0, max(0.5, (seg.t1 - seg.t0) / 2.0))
                if mean_box and src_w > 0:
                    fc_cx = (mean_box[0] + mean_box[2] / 2.0) / float(src_w)
                    fc_w = mean_box[2] / float(src_w)
                    if fc_w < 0.16:
                        if fc_cx >= 0.72:
                            trim_right = max(0.72, min(0.84, fc_cx - fc_w * 0.9))
                            scene_crop_norm = [0.0, 0.0, trim_right, 1.0]
                        elif fc_cx <= 0.28:
                            trim_left = min(0.28, max(0.16, fc_cx + fc_w * 0.9))
                            scene_crop_norm = [trim_left, 0.0, 1.0 - trim_left, 1.0]
            eff_w = int(round(scene_crop_norm[2] * src_w)) if scene_crop_norm else src_w
            eff_h = int(round(scene_crop_norm[3] * src_h)) if scene_crop_norm else src_h
            scene_h = context_scene_panel_height(max(1, eff_w), max(1, eff_h), out_w, out_h)
            tracked_h = max(1, out_h - scene_h)
            facecam_aspect = out_w / float(tracked_h)
            siblings = [t for t in tracks if t.get("identity_id") == trk.get("identity_id") and t.get("shot_id") == trk.get("shot_id")]
            plan = _plan_covered(
                trk, siblings, frame_times, src_w, src_h, facecam_aspect, config,
                face_height_frac=0.58 if seg.reason == "screen_and_hosts" else float(cam_cfg.get("context_face_height_frac", 0.34)),
                eye_line_frac=float(cam_cfg.get("context_eye_line_frac", 0.35)),
                min_height_frac=quality_floor(src_h, tracked_h, 0.16 if seg.reason == "screen_and_hosts" else max(panel_min_h, 0.22)),
                safe_margin_frac=safe_margin,
                fps=fps,
            )
            if plan["feasible"]:
                if scene_crop_norm:
                    seg.scene_crop_norm = [float(v) for v in scene_crop_norm[:4]]
                return {
                    "segment": seg,
                    "panels": [{
                        "track_id": int(trk["track_id"]),
                        "identity_id": trk.get("identity_id"),
                        "keyframes": simplify_keyframes(plan["frames"], src_w, src_h),
                        "frames": plan["frames"],
                        "window": plan["window"],
                    }],
                    "feasible": True,
                    "reason": "ok",
                    "scene_position": seg.scene_position,
                    "scene_fraction": scene_h / out_h,
                    "scene_crop": ([scene_crop_norm[0] * src_w, scene_crop_norm[1] * src_h, scene_crop_norm[2] * src_w, scene_crop_norm[3] * src_h] if scene_crop_norm else None),
                }
            seg.type, seg.track_ids, seg.reason = "blur_fit", [], plan["reason"]
            diagnostics["segments_dropped_infeasible"] += 1

    # blur_fit fallback (with tighter center content crop when detected).
    # A detected inset must never override a group or explicit full-frame fit.
    preserve_full_frame = seg.reason in {
        "explicit_fit", "preserve_scene", "oversized_face", "group_fit", "crowd", "unsafe_grid", "overlapping_pair",
    }
    center_box_norm = None if preserve_full_frame else (
        hint.get("center_content_box_norm") if tight_blur_enabled else None
    )
    if hint.get("analyze_hosts"):
        center_box_norm = None
    if (tight_blur_enabled and seg.reason in {"group_fit", "unsafe_grid", "overlapping_pair"}
            and not hint.get("context") and not hint.get("preserve_scene")):
        center_box_norm = _group_window(tracks, seg, src_w, src_h)
    if isinstance(center_box_norm, (list, tuple)) and len(center_box_norm) == 4:
        seg.content_box_norm = [float(v) for v in center_box_norm[:4]]
        panel = _plan_static_box_panel(
            seg.content_box_norm, frame_times, src_w, src_h, track_id=0, is_content_crop=True
        )
        cx, cy, cw, ch = (
            seg.content_box_norm[0] * src_w,
            seg.content_box_norm[1] * src_h,
            seg.content_box_norm[2] * src_w,
            seg.content_box_norm[3] * src_h,
        )
        return {
            "segment": seg,
            "panels": [panel],
            "feasible": True,
            "reason": seg.reason or "blur_fit_tight",
            "content_box": [cx, cy, cw, ch],
        }
    return {"segment": seg, "panels": [], "feasible": seg.reason == "" or seg.reason == "blur_fit", "reason": seg.reason or "blur_fit"}


def build_edit_segments(
    tracks: Sequence[Dict[str, Any]],
    shots: Sequence[Dict[str, Any]],
    src_w: int,
    src_h: int,
    fps: float,
    config: Dict[str, Any],
    speech_frames: Sequence[Dict[str, Any]] = (),
    scene_position: str = "top",
    content_hints: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Plan layout segments and their crop paths.

    Returns ``{"segments": [Segment], "legacy": [...], "diagnostics": {...}}``
    where each ``Segment`` carries planner detail through ``extra`` keys.
    """
    layout_cfg = config.get("layout", {})
    min_dwell = float(layout_cfg.get("min_hold_s", 2.0))
    detect_fps = float((config.get("faces") or {}).get("detect_fps", 8.0))
    # Match vision.py's frame-stride sampling so decision instants never land
    # in a Nyquist blind spot between consecutive detections (e.g. stride=4 at
    # 30fps has 0.1333s spacing, whose half-step 0.0667s exceeds 0.5/8=0.0625s).
    stride = max(1, int(round(fps / max(1.0, detect_fps)))) if fps > 0 else 1
    tol = (
        max(0.5 / max(1.0, detect_fps), 0.5 * stride / max(1.0, fps)) + 0.005
        if fps > 0
        else 0.5 / max(1.0, detect_fps) + 1e-3
    )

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
        shot_hint = _hint_for_shot(content_hints, shot_id)
        n_decisions = max(1, int(round(duration * DECISION_HZ)))
        times = [shot_t0 + (i + 0.5) * duration / n_decisions for i in range(n_decisions)]

        labels: List[Tuple[str, List[int], str]] = []
        prev_type: Optional[str] = None
        prev_tracks: List[int] = []
        focus = SpeakerFocus(speech_frames, shot_t0, shot_t1)
        for t in times:
            present = [tr for tr in _present(tracks, t, tol) if tr.get("shot_id", shot_id) == shot_id]
            kind, ids, reason = _classify(
                present, t, src_w, src_h, config, speech_frames,
                prev_type, prev_tracks, content_hint=shot_hint, focus=focus,
            )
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
    diagnostics = {
        "min_dwell_s": min_dwell,
        "decision_hz": DECISION_HZ,
        "segments_dropped_infeasible": 0,
        "stack_overlap_blocked": 0,
        "reasons": sorted(set(reasons)),
    }

    planned: List[Dict[str, Any]] = [
        _plan_single_segment(seg, tracks, tracks_by_id, src_w, src_h, fps, config, diagnostics, content_hints=content_hints)
        for seg in fixed
    ]

    # Re-run stability pass in case overlap blocking or crop infeasibility mutated
    # layouts into adjacent duplicates or sub-dwell segments (e.g. stack_2 <-> blur_fit flicker).
    stable_segs = _merge_adjacent_segments([item["segment"] for item in planned])
    before_len = len(stable_segs)
    stable_segs = _absorb_subdwell_segments(stable_segs, min_dwell)
    stable_segs = _merge_adjacent_segments(stable_segs)
    if len(stable_segs) != len(planned) or len(stable_segs) != before_len:
        planned = [
            _plan_single_segment(seg, tracks, tracks_by_id, src_w, src_h, fps, config, diagnostics, content_hints=content_hints)
            for seg in stable_segs
        ]

    # A clip may open during the cut into a call. Do not apply the first
    # stable grid retroactively to a different scene before those faces exist.
    if planned and planned[0]["segment"].type == "stack_n":
        opening = planned[0]["segment"]
        starts = sorted(
            next((s["t"] for s in tracks_by_id[tid]["samples"] if not s.get("bridge")), opening.t1)
            for tid in opening.track_ids
        )
        first_grid = round(math.ceil(starts[len(starts)//2] * fps - 1e-5) / fps, 6)
        if first_grid - opening.t0 >= .25 and opening.t1 - first_grid >= min_dwell:
            lead = Segment(opening.t0, first_grid, "blur_fit", reason="preserve_scene",
                           shot_id=opening.shot_id)
            opening.t0 = first_grid
            planned[:1] = [_plan_single_segment(
                part, tracks, tracks_by_id, src_w, src_h, fps, config, diagnostics, content_hints
            ) for part in (lead, opening)]

    merged_planned = planned
    diagnostics["reasons"] = sorted({item["segment"].reason for item in merged_planned if item["segment"].reason} | set(reasons))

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
        if seg.type == "facecam_stack" or item.get("scene_height"):
            scene_payload: Dict[str, Any] = {"panel": "fit", "position": seg.scene_position or "top"}
            if item.get("host_strip"):
                scene_payload["host_strip"] = True
            if item.get("scene_fraction"):
                scene_payload["height_frac"] = item["scene_fraction"]
            if seg.scene_crop_norm:
                cx, cy, cw, ch = seg.scene_crop_norm
                scene_payload["crop"] = {
                    "t": round(seg.t0, 6),
                    "x": round(cx, 6),
                    "y": round(cy, 6),
                    "w": round(cw, 6),
                    "h": round(ch, 6),
                }
            entry["scene"] = scene_payload
        if seg.type == "blur_fit" and not seg.content_box_norm:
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
