"""Deterministic final-frame, group-window and recovery regressions."""

import cv2
import numpy as np

from framing.layout_engine import Segment, _classify, _group_window, build_edit_segments
from framing.output_audit import _indices, _inspect, audit_output
from framing.vision import Detection
from backend.pipeline.critic import deterministic_qa


def _track(i, left, top=90, size=60):
    return dict(track_id=i, identity_id=i, shot_id=0, samples=[
        dict(t=f/8, box=[left, top, size, size], score=.95, mouth=.02) for f in range(17)
    ])


def test_new_shot_is_sampled_but_not_counted_as_camera_flicker():
    frames = [dict(state="SINGLE", shot_id=i//8) for i in range(16)]
    frames[-1]["state"] = "STACK"
    indices, switches = _indices(frames, 8)
    assert set([0, 7, 8, 14, 15]) <= set(indices)
    assert len(indices) <= 8 and switches == 1


def test_duplicate_requires_different_panels_and_nonflat_image():
    one = np.random.default_rng(10).integers(0, 256, size=(100, 100, 3), dtype=np.uint8)
    image = np.vstack([one, one])
    faces = [Detection(10, y, 70, 70, .99) for y in (10, 110)]
    regions = [(0, 0, 100, 100), (0, 100, 100, 100)]
    assert "duplicate" in _inspect(image, faces, regions, [])
    assert "duplicate" not in _inspect(image, faces, [(0, 0, 100, 200)], [])
    assert "duplicate" not in _inspect(image * 0, faces, regions, [])


def test_sampled_face_boxes_flag_caption_and_panel_edge():
    image = np.zeros((200, 100, 3), dtype=np.uint8)
    flags = _inspect(image, [Detection(10, 60, 70, 60, .9)],
                     [(0, 0, 100, 100), (0, 100, 100, 100)],
                     [dict(x=55, y=82, width=75, height=12)])
    assert flags == {"caption_eye_risk", "edge"}


def test_missing_and_disabled_audit_do_not_report_a_pass(tmp_path):
    frames = [dict(state="SINGLE")] * 3
    for config, status in [({"output_audit": {"max_samples": 0}}, "disabled"),
                           ({"faces": {"model_path": str(tmp_path / "absent")}}, "unavailable")]:
        assert audit_output(tmp_path/"none", frames, 30, config, [], 0)["status"] == status


def test_decoded_clip_detects_repeated_person_and_low_coverage(tmp_path, monkeypatch):
    from framing import output_audit
    movie = tmp_path / "stack.mp4"
    writer = cv2.VideoWriter(str(movie), cv2.VideoWriter_fourcc(*"mp4v"), 10, (100, 200))
    face = np.random.default_rng(4).integers(0, 256, size=(100, 100, 3), dtype=np.uint8)
    for i in range(12):
        writer.write(np.vstack([face, face]))
    writer.release()
    frames = [dict(state="STACK", panels=[{}, {}], face_present=True)] * 12
    faces = [Detection(10, y, 70, 70, .99) for y in (10, 110)]
    monkeypatch.setattr(output_audit.YuNetFaceDetector, "detect_scaled", lambda *a: faces)
    report = audit_output(movie, frames, 10, {}, [], 0)
    assert report["persistent_duplicate"] and report["samples"] == 12
    faces.clear()
    report = audit_output(movie, frames, 10, {}, [], 0)
    assert "low_coverage" in report["risks"] and report["status"] == "review"


def test_closer_group_crop_is_stable_and_includes_every_person():
    seg = Segment(0, 2, "blur_fit")
    tracks = [_track(1, 190), _track(2, 360)]
    left, top, width, height = _group_window(tracks, seg, 640, 360)
    assert 0 < left < 190/640 and (left+width)*640 > 420 and width < .9
    assert (top, height) == (0, 1)
    tracks.append(_track(3, 578))
    tracks.append(_track(4, 1))
    assert _group_window(tracks, seg, 640, 360) is None


def test_small_faces_in_family_scene_preserve_composition():
    group = [_track(i, i*115+15, size=35) for i in range(5)]
    result = _classify(group, 1., 640, 360, {}, [], None, [], {"analyze_hosts": True})
    assert result == ("blur_fit", [], "group_fit")
    assert _classify(group[:2], 1., 640, 360, {}, [], None, [],
                     {"preserve_scene": True})[2] == "preserve_scene"


def test_vertical_edge_is_not_an_inset_when_it_cuts_a_face():
    tr = _track(1, 265, size=100)
    tr["samples"][-1]["box"][0] = 345
    plan = build_edit_segments([tr], [dict(shot_id=0, start_s=0., end_s=2.)], 640, 360, 30, {},
        content_hints={"by_shot": {0: {"analyze_hosts": True, "has_embedded_portrait": True,
                                      "embedded_box_norm": [.34, 0, .32, 1]}}})
    assert plan["planned"][0]["segment"].reason == "one_face"
    assert any(f["face_present"] for f in plan["planned"][0]["panels"][0]["frames"])


def test_review_of_portrait_with_intentional_broll_does_not_force_full_fit():
    qa = dict(status="review", faces_detected=11, max_simultaneous_faces=1,
              fallback_pct=65, M10_unnecessary_fallback_pct=0,
              layout_decision=dict(mode="portrait", reason="one_face, no_face"))
    assert deterministic_qa({"framing_qa": qa}) is None
    qa["face_clipped_pct"] = 5.01
    assert deterministic_qa({"framing_qa": qa}).reframe_params["layout_mode"] == "fit"


def test_opening_grid_waits_for_participants():
    tracks = [_track(i, x, y, 42) for i, (x, y) in enumerate(
        [(80, 40), (450, 40), (80, 240), (450, 240)], 1)]
    for tr in tracks:
        tr["samples"] += [dict(tr["samples"][-1], t=i/8) for i in range(17, 25)]
        if tr["track_id"] != 1:
            tr["samples"] = tr["samples"][4:]
    plan = build_edit_segments(tracks, [dict(shot_id=0, start_s=0., end_s=3.)],
                               640, 360, 30, {}, content_hints={"by_shot": {0: {"analyze_hosts": True}}})
    first, second = plan["legacy"]
    assert first["state"] == "FIT_BLUR" and first["t_end"] == second["t_start"] == .5
    assert second["layout_type"] == "stack_n"


def test_repeated_panel_survives_scale_and_detector_offset():
    rng = np.random.default_rng(101)
    patch = rng.integers(0, 255, size=(48, 48, 3), dtype=np.uint8)
    image = np.zeros((240, 144, 3), dtype=np.uint8)
    image[20:68, 30:78] = patch
    image[130:226, 20:116] = np.repeat(np.repeat(patch, 2, axis=0), 2, axis=1)
    regions = [(0, 0, 144, 120), (0, 120, 144, 120)]
    faces = [Detection(30, 20, 48, 48, .99), Detection(26, 134, 96, 96, .99)]
    assert "duplicate" in _inspect(image, faces, regions, [])
    image[130:226] = rng.integers(0, 255, size=image[130:226].shape, dtype=np.uint8)
    assert "duplicate" not in _inspect(image, faces, regions, [])


def test_dominant_speaker_ignores_tiny_static_poster_faces():
    # Single talking head (~13% of 1920x1080) with two tiny static anime poster
    # faces behind their shoulder (<6% area, mouth < 0.015).
    def _mk(tid, x, y, w, h, mouth):
        return {
            "track_id": tid,
            "identity_id": tid,
            "shot_id": 0,
            "start_s": 0.0,
            "end_s": 2.5,
            "samples": [{"t": i * (4 / 30), "box": [x, y, w, h], "score": 0.9, "mouth": mouth} for i in range(19)],
        }

    tracks = [
        _mk(1, 740, 190, 427, 636, 0.08),
        _mk(2, 1260, 80, 92, 121, 0.005),
        _mk(3, 1480, 280, 108, 140, 0.005),
    ]
    kind, ids, reason = _classify(tracks, 1.0, 1920, 1080, {}, [], None, (), {"mode": "auto", "analyze_hosts": True})
    assert kind == "single_face"
    assert ids == [1]
    assert reason == "one_face"

    # When a tiny face is actively speaking, keep multi-subject layout.
    tracks[1]["samples"] = [dict(s, mouth=0.06) for s in tracks[1]["samples"]]
    kind2, ids2, _ = _classify(tracks, 1.0, 1920, 1080, {}, [], None, (), {"mode": "auto", "analyze_hosts": True})
    assert kind2 in {"stack_2", "stack_n"}
    assert 2 in ids2


def test_stack_n_blocks_crops_that_enclose_another_panels_face():
    # One huge central face plus two smaller active faces inside the wide
    # panel crop must fall back to blur_fit (overlapping_pair) instead of
    # emitting a duplicate stack_n grid.
    def _mk(tid, x, y, w, h):
        return {
            "track_id": tid,
            "identity_id": tid,
            "shot_id": 0,
            "start_s": 0.0,
            "end_s": 3.0,
            "samples": [{"t": i / 8, "box": [x, y, w, h], "score": 0.92, "mouth": 0.06} for i in range(25)],
        }

    tracks = [
        _mk(1, 740, 190, 427, 636),
        _mk(2, 1260, 80, 92, 121),
        _mk(3, 1480, 280, 108, 140),
    ]
    plan = build_edit_segments(
        tracks,
        [{"shot_id": 0, "start_s": 0.0, "end_s": 3.0}],
        1920,
        1080,
        30.0,
        {},
        content_hints={"by_shot": {0: {"mode": "auto", "analyze_hosts": True}}},
    )
    seg = plan["planned"][0]["segment"]
    assert seg.type == "blur_fit"
    assert seg.reason == "overlapping_pair"
    assert plan["diagnostics"]["stack_overlap_blocked"] >= 1


def test_build_edit_segments_handles_30fps_stride4_without_no_face_gaps():
    # At 30fps and detect_fps=8, vision.py samples every 4 frames (0.1333s).
    # Decision instants must never miss detections right between samples.
    tr = {
        "track_id": 1,
        "identity_id": 1,
        "shot_id": 0,
        "start_s": 0.0,
        "end_s": 4.4,
        "samples": [
            {"t": round(i * 4 / 30.0, 4), "box": [800, 300, 320, 450], "score": 0.94, "mouth": 0.05}
            for i in range(34)
        ],
    }
    plan = build_edit_segments(
        [tr],
        [{"shot_id": 0, "start_s": 0.0, "end_s": 4.4667}],
        1920,
        1080,
        30.0,
        {"faces": {"detect_fps": 8}},
        content_hints={"by_shot": {0: {"mode": "auto", "analyze_hosts": True}}},
    )
    assert len(plan["legacy"]) == 1
    assert plan["legacy"][0]["state"] == "SINGLE"
