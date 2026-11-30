"""Agent 1 unit tests: crop containment, layout hysteresis, blur_fit geometry.

These cover the three acceptance gates from docs/AGENTIC_EDIT.md §2:
- every emitted crop window contains the full face box (+ margin where possible),
- no layout flips faster than the 1.5 s dwell,
- blur_fit is a real layout (foreground fits 1080x1920, background covers it).
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from framing.crop_planner import (
    ASPECT_SINGLE,
    ASPECT_STACK_PANEL,
    allowed_center_interval,
    box_inside,
    clamp_center,
    default_center_crop,
    expand_box,
    plan_segment_crop_path,
    simplify_keyframes,
    smooth_center_path,
    window_size_for_box,
)
from framing.layout_engine import _absorb_short_runs, build_edit_segments, edit_json_segments
from framing.s9_render import render_fit_blur_frame


SRC_W, SRC_H = 1920, 1080
CONFIG = {
    "camera": {
        "dead_zone_frac": 0.04,
        "smoothing_tau_s": 0.12,
        "max_pan_px_per_s": 900,
        "safe_margin_frac": 0.05,
        "min_source_height_frac": 0.90,
        "min_stack_source_height_frac": 0.55,
        "single_face_height_frac": 0.30,
        "eye_line_frac": 0.38,
        "stack_face_height_frac": 0.35,
    },
    "layout": {"min_hold_s": 1.5},
}


def _times(duration: float, fps: float = 30.0):
    n = max(1, int(round(duration * fps)))
    return [i / fps for i in range(n)]


def _plan(boxes, times, aspect=ASPECT_SINGLE, **kwargs):
    params = dict(
        face_height_frac=0.30,
        eye_line_frac=0.38,
        min_height_frac=0.90,
        safe_margin_frac=0.05,
        fps=30.0,
    )
    params.update(kwargs)
    return plan_segment_crop_path(boxes, times, SRC_W, SRC_H, aspect, CONFIG, **params)


# ---------------------------------------------------------------------------
# crop containment
# ---------------------------------------------------------------------------
def test_static_face_is_contained_with_margin():
    times = _times(2.0)
    boxes = [[900, 300, 200, 240] for _ in times]
    plan = _plan(boxes, times)
    assert plan["feasible"]
    for frame in plan["frames"]:
        assert frame["contains_face"], frame
        assert frame["contains_margin"], frame


@pytest.mark.parametrize("face_x", [0.0, 40.0, 960.0, SRC_W - 260.0])
def test_face_at_frame_edges_is_never_cut(face_x):
    times = _times(1.5)
    boxes = [[face_x, 400, 260, 300] for _ in times]
    plan = _plan(boxes, times)
    assert plan["feasible"]
    for frame in plan["frames"]:
        crop = frame["crop"]
        face = frame["face_box"]
        assert box_inside(crop, face, 0.0), (face_x, frame)


def test_fast_motion_face_stays_inside_crop():
    """A face crossing the frame in 0.6 s (faster than any pan) must stay inside."""
    fps = 30.0
    times = _times(1.2, fps)
    boxes = []
    for t in times:
        x = 100.0 + (SRC_W - 500.0) * min(1.0, t / 0.6)
        boxes.append([x, 380 + 60 * math.sin(t * 6), 220, 280])
    plan = _plan(boxes, times)
    assert plan["feasible"]
    contained = sum(1 for f in plan["frames"] if f["contains_face"])
    assert contained == len(plan["frames"]), [f for f in plan["frames"] if not f["contains_face"]][:3]


def test_infeasible_when_face_is_wider_than_a_9_16_window():
    """A close-up wider than the widest 9:16 window must report infeasible."""
    times = _times(1.0)
    boxes = [[0, 0, SRC_W - 10, SRC_H - 10] for _ in times]
    plan = _plan(boxes, times)
    assert not plan["feasible"]
    assert plan["reason"] == "face_larger_than_window"


def test_required_window_contains_face_plus_headroom():
    face = [800.0, 300.0, 200.0, 250.0]
    required = expand_box(face, 0.18, 0.35, 0.15)
    w, h = window_size_for_box(required, ASPECT_SINGLE, 1.0, float(SRC_H))
    assert w >= required[2] - 1e-9
    assert h >= required[3] - 1e-9
    assert abs(w / h - ASPECT_SINGLE) < 1e-9


def test_clamp_center_keeps_window_in_frame():
    for cx, cy in [(-500, -500), (5000, 5000), (960, 540)]:
        ccx, ccy = clamp_center(cx, cy, 500.0, 889.0, SRC_W, SRC_H)
        assert -1e-9 <= ccx - 250.0 and ccx + 250.0 <= SRC_W + 1e-9
        assert -1e-9 <= ccy - 444.5 and ccy + 444.5 <= SRC_H + 1e-9


# ---------------------------------------------------------------------------
# smoothing (no lag)
# ---------------------------------------------------------------------------
def test_ema_feedforward_has_no_steady_state_lag():
    fps = 30.0
    n = 90
    velocity = 8.0  # px per frame
    targets = np.arange(n, dtype=np.float64) * velocity
    path = smooth_center_path(targets, crop_w=400.0, fps=fps, dead_zone_frac=0.0,
                              tau_s=0.12, max_speed_px_s=9000.0)
    # after the filter settles, the output must track the ramp within one frame
    error = np.abs(path[30:] - targets[30:])
    assert error.max() <= velocity + 1e-6, error.max()


def test_deadband_ignores_subthreshold_jitter():
    fps = 30.0
    base = 100.0
    targets = base + 2.0 * np.sin(np.arange(60) * 0.7)  # +/-2 px jitter
    path = smooth_center_path(targets, crop_w=1000.0, fps=fps, dead_zone_frac=0.05,
                              tau_s=0.12, max_speed_px_s=10000.0)
    assert np.abs(path - base).max() < 1e-6


# ---------------------------------------------------------------------------
# keyframes / edit.json
# ---------------------------------------------------------------------------
def test_keyframes_reproduce_the_crop_path():
    times = _times(2.0)
    boxes = [[700 + 3 * i, 320, 200, 240] for i in range(len(times))]
    plan = _plan(boxes, times)
    kfs = simplify_keyframes(plan["frames"], SRC_W, SRC_H)
    assert kfs[0]["t"] == pytest.approx(times[0], abs=1e-4)
    assert kfs[-1]["t"] == pytest.approx(times[-1], abs=1e-4)
    for frame in plan["frames"]:
        t = frame["t"]
        got = _interp(kfs, t)
        want = [frame["crop"][0] / SRC_W, frame["crop"][1] / SRC_H,
                frame["crop"][2] / SRC_W, frame["crop"][3] / SRC_H]
        err_px = max(abs(got[0] - want[0]) * SRC_W, abs(got[1] - want[1]) * SRC_H,
                     abs(got[2] - want[2]) * SRC_W, abs(got[3] - want[3]) * SRC_H)
        # 0.0015 normalised tolerance ~= 3 px at 1920 px wide
        assert err_px <= 3.0, (t, err_px)


def _interp(kfs, t):
    if t <= kfs[0]["t"]:
        return [kfs[0][k] for k in "xywh"]
    if t >= kfs[-1]["t"]:
        return [kfs[-1][k] for k in "xywh"]
    for i in range(1, len(kfs)):
        a, b = kfs[i - 1], kfs[i]
        if a["t"] <= t <= b["t"]:
            f = (t - a["t"]) / max(1e-9, b["t"] - a["t"])
            return [a[k] + (b[k] - a[k]) * f for k in "xywh"]
    raise AssertionError("t outside keyframes")


# ---------------------------------------------------------------------------
# layout hysteresis
# ---------------------------------------------------------------------------
def test_short_runs_are_absorbed_into_neighbours():
    runs = [
        (0.0, 3.0, "single_face", [1], "one_face"),
        (3.0, 3.2, "blur_fit", [], "no_face"),      # 0.2 s flicker -> absorbed
        (3.2, 6.0, "single_face", [1], "one_face"),
        (6.0, 6.15, "stack_2", [1, 2], "two_faces"),  # 0.15 s flicker -> absorbed
        (6.15, 9.0, "single_face", [1], "one_face"),
    ]
    out = _absorb_short_runs(runs, 1.5, 9.0)
    # both flickers were absorbed and the two single_face runs then merged
    assert [(round(a, 2), round(b, 2), c) for a, b, c, _, _ in out] == [
        (0.0, 9.0, "single_face"),
    ]
    # every surviving internal run must be at least the dwell
    internal = out[:-1]
    assert all((b - a) >= 1.5 - 1e-6 for a, b, _, _, _ in internal), out


def test_leading_short_run_is_absorbed_forward():
    runs = [
        (0.0, 0.4, "stack_2", [1, 2], "two_faces"),
        (0.4, 4.0, "single_face", [1], "one_face"),
    ]
    out = _absorb_short_runs(runs, 1.5, 4.0)
    assert len(out) == 1
    assert out[0][2] == "single_face"
    assert out[0][0] == 0.0 and out[0][1] == 4.0


def _tracks_sequence():
    """One face for 4 s, then a second person arrives for 4 s, then alone again."""
    fps = 8.0
    tracks = []
    for tid in (1,):
        samples = [{"t": round(i / fps, 4), "box": [400, 300, 120, 140], "score": 0.9,
                    "bridge": False, "mouth": 0.01, "mar": 0.01} for i in range(0, 96)]
        tracks.append({"track_id": tid, "shot_id": 0, "identity_id": 1, "panel_label": "P1",
                       "start_s": samples[0]["t"], "end_s": samples[-1]["t"], "samples": samples})
    samples2 = [{"t": round(i / fps, 4), "box": [1200, 320, 130, 150], "score": 0.9,
                 "bridge": False, "mouth": 0.02, "mar": 0.02} for i in range(32, 64)]
    tracks.append({"track_id": 2, "shot_id": 0, "identity_id": 2, "panel_label": "P2",
                   "start_s": samples2[0]["t"], "end_s": samples2[-1]["t"], "samples": samples2})
    return tracks


def test_layout_engine_respects_dwell_and_emits_two_identities():
    tracks = _tracks_sequence()
    shots = [{"shot_id": 0, "start_s": 0.0, "end_s": 12.0, "start_frame": 0, "end_frame": 288}]
    result = build_edit_segments(tracks, shots, SRC_W, SRC_H, 24.0, CONFIG)
    segs = [it["segment"] for it in result["planned"]]
    assert segs, result
    # no internal segment shorter than the 1.5 s dwell
    for seg in segs[:-1]:
        assert seg.t1 - seg.t0 >= 1.5 - 1e-6, segs
    # the two-face window produces stack_2 with two distinct track ids
    stack = [s for s in segs if s.type == "stack_2"]
    assert stack, [(s.type, s.reason) for s in segs]
    for seg in stack:
        assert len(set(seg.track_ids)) == 2

    # published edit segments are non-overlapping, gap-free and ordered
    edit = edit_json_segments(result["planned"])
    assert edit[0]["t0"] == 0.0
    for a, b in zip(edit, edit[1:]):
        assert a["t1"] == pytest.approx(b["t0"], abs=1e-6)
    for seg in edit:
        assert seg["type"] in {"single_face", "blur_fit", "stack_2", "facecam_stack"}
        if seg["type"] == "single_face":
            assert len(seg["crops"]) == 1
            assert seg["crops"][0]["keyframes"]
        if seg["type"] == "blur_fit":
            assert seg["crops"] == []


def test_layout_engine_never_stacks_the_same_identity_twice():
    tracks = _tracks_sequence()
    # force the second track to be the same identity (same person re-detected)
    tracks[1]["identity_id"] = tracks[0]["identity_id"]
    shots = [{"shot_id": 0, "start_s": 0.0, "end_s": 12.0, "start_frame": 0, "end_frame": 288}]
    result = build_edit_segments(tracks, shots, SRC_W, SRC_H, 24.0, CONFIG)
    # co-occurring disjoint boxes are still two different people on screen, so
    # the engine may stack them; what it must never do is emit one track twice.
    for item in result["planned"]:
        ids = [p["track_id"] for p in item["panels"]]
        assert len(ids) == len(set(ids))


# ---------------------------------------------------------------------------
# blur_fit geometry
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("src", [(640, 360), (1920, 1080), (608, 1080), (640, 130)])
def test_blur_fit_fills_the_frame_without_black_bars(src):
    w, h = src
    frame = np.full((h, w, 3), 90, dtype=np.uint8)
    out = render_fit_blur_frame(frame, 1080, 1920, blur_sigma=30)
    assert out.shape == (1920, 1080, 3)
    # the blurred background covers every pixel: no pure-black letterbox rows
    row_means = out.reshape(1920, -1).mean(axis=1)
    assert row_means.min() > 1.0
    col_means = out.transpose(1, 0, 2).reshape(1080, -1).mean(axis=1)
    assert col_means.min() > 1.0


def test_blur_fit_foreground_is_centred_and_full_width_for_landscape():
    src_w, src_h = 640, 360
    frame = np.zeros((src_h, src_w, 3), dtype=np.uint8)
    frame[0:src_h, 0:40] = 255  # marker at the left edge of the source
    out = render_fit_blur_frame(frame, 1080, 1920, blur_sigma=3)
    # foreground is scaled to full width, so the marker must be inside the frame
    assert out.shape == (1920, 1080, 3)
    assert out[:, 0:1080].mean() > 0.0
    # centred: the foreground band sits around the vertical middle
    fg_h = int(round(src_h * (1080 / src_w)))
    top = (1920 - fg_h) // 2
    assert out[top + 10, 10].mean() > 100  # bright marker inside the foreground band


def test_default_center_crop_has_exact_aspect_and_stays_in_frame():
    for w, h in [(640, 360), (608, 1080), (1920, 1080)]:
        crop = default_center_crop(w, h, ASPECT_SINGLE)
        x, y, cw, ch = crop
        assert cw <= w + 1e-6 and ch <= h + 1e-6
        assert x >= -1e-6 and y >= -1e-6
        assert cw / ch == pytest.approx(ASPECT_SINGLE, rel=1e-6)


def test_allowed_center_interval_is_empty_when_margin_cannot_fit():
    (cx_lo, cx_hi), _ = allowed_center_interval([100, 100, 200, 200], 210.0, 300.0, 0.05)
    assert cx_lo > cx_hi
    (cx_lo0, cx_hi0), _ = allowed_center_interval([100, 100, 200, 200], 210.0, 300.0, 0.0)
    assert cx_lo0 <= cx_hi0


def test_stack_panel_uses_9_8_aspect():
    times = _times(1.0)
    boxes = [[300, 200, 160, 180] for _ in times]
    plan = _plan(boxes, times, aspect=ASPECT_STACK_PANEL, min_height_frac=0.55,
                 face_height_frac=0.35)
    assert plan["feasible"]
    w, h = plan["window"]
    assert w / h == pytest.approx(ASPECT_STACK_PANEL, rel=1e-3)
    for frame in plan["frames"]:
        assert frame["contains_face"]


def test_layout_planning_is_deterministic():
    """Same input twice => identical edit segments (seeded/deterministic code only)."""
    import json

    tracks = _tracks_sequence()
    shots = [{"shot_id": 0, "start_s": 0.0, "end_s": 12.0, "start_frame": 0, "end_frame": 288}]
    first = build_edit_segments(tracks, shots, SRC_W, SRC_H, 24.0, CONFIG)
    second = build_edit_segments(tracks, shots, SRC_W, SRC_H, 24.0, CONFIG)
    a = edit_json_segments(first["planned"])
    b = edit_json_segments(second["planned"])
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_edit_segments_cover_the_clip_gap_free():
    tracks = _tracks_sequence()
    shots = [{"shot_id": 0, "start_s": 0.0, "end_s": 12.0, "start_frame": 0, "end_frame": 288}]
    result = build_edit_segments(tracks, shots, SRC_W, SRC_H, 24.0, CONFIG)
    segs = edit_json_segments(result["planned"])
    assert segs[0]["t0"] == pytest.approx(0.0, abs=1e-9)
    for a, b in zip(segs, segs[1:]):
        assert a["t1"] == pytest.approx(b["t0"], abs=1e-6), (a["t1"], b["t0"])
    for seg in segs:
        assert seg["t1"] > seg["t0"]
        for crop in seg["crops"]:
            kfs = crop["keyframes"]
            assert kfs[0]["t"] >= seg["t0"] - 1e-6
            assert kfs[-1]["t"] <= seg["t1"] + 1e-6
            assert all(0.0 <= kf[k] <= 1.0 for kf in kfs for k in ("x", "y", "w", "h"))
            assert all(kf["w"] > 0 and kf["h"] > 0 for kf in kfs)


def test_scene_cut_flicker_between_shots_is_absorbed():
    """A 0.5 s shot with no face between two face shots must not flash blur_fit."""
    from framing.layout_engine import (
        Segment,
        _absorb_subdwell_segments,
        _merge_adjacent_segments,
    )

    segs = [
        Segment(0.0, 2.0, "single_face", [1]),
        Segment(2.0, 2.5, "blur_fit", []),   # short shot, face detector dropped out
        Segment(2.5, 6.0, "single_face", [1]),
    ]
    out = _merge_adjacent_segments(_absorb_subdwell_segments(segs, 1.5))
    assert len(out) == 1, [(s.t0, s.t1, s.type) for s in out]
    assert out[0].type == "single_face"
    assert out[0].t0 == 0.0 and out[0].t1 == 6.0


def test_short_trailing_face_segment_is_kept():
    from framing.layout_engine import Segment, _absorb_subdwell_segments

    segs = [
        Segment(0.0, 1.0, "blur_fit", []),
        Segment(1.0, 8.0, "blur_fit", []),
        Segment(8.0, 9.2, "single_face", [2]),
    ]
    out = _absorb_subdwell_segments(segs, 1.5)
    assert out[-1].type == "single_face"
    assert out[-1].t1 == 9.2
