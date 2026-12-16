"""Tests for stack_2 overlap guard, embedded 9:16 detection, tighter blur_fit, and >=2s hold."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from composer.edit_document import build_edit_project
from framing.config import load_config
from framing.inset_detector import (
    analyze_embedded_layout,
    crop_iou,
    horizontal_overlap_ratio,
    panel_crops_overlap,
)
from framing.layout_engine import build_edit_segments, edit_json_segments
from framing.s9_render import render_fit_blur_frame
from schemas.edit import validate_edit_document


def _make_track(tid: int, box: list[float], t_start: float, t_end: float, *, mouth: float = 0.02, fps: float = 8.0):
    n = max(2, int(round((t_end - t_start) * fps)))
    samples = [
        {
            "t": round(t_start + i / fps, 4),
            "box": list(box),
            "score": 0.9,
            "bridge": False,
            "mouth": mouth,
            "mar": mouth,
        }
        for i in range(n)
    ]
    return {
        "track_id": tid,
        "shot_id": 0,
        "identity_id": tid,
        "panel_label": f"P{tid}",
        "start_s": samples[0]["t"],
        "end_s": samples[-1]["t"],
        "samples": samples,
    }


def _write_synthetic_video(path: Path, frames: list[np.ndarray], fps: float = 10.0) -> Path:
    h, w = frames[0].shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    assert writer.isOpened()
    try:
        for f in frames:
            writer.write(f)
    finally:
        writer.release()
    return path


def test_overlap_helpers_and_stack2_guard_blocks_overlapping_panels():
    assert horizontal_overlap_ratio([0, 0, 100, 100], [80, 0, 100, 100]) == pytest.approx(0.20)
    assert crop_iou([0, 0, 100, 100], [50, 0, 100, 100]) == pytest.approx(5000 / 15000, rel=1e-4)
    assert panel_crops_overlap([{"crop": [100, 0, 600, 500]}], [{"crop": [450, 0, 600, 500]}]) is True
    assert panel_crops_overlap([{"crop": [50, 0, 500, 500]}], [{"crop": [700, 0, 500, 500]}]) is False

    # Two distinct faces sitting near the center column whose 9:8 panel windows overlap > 15%
    cfg = load_config()
    src_w, src_h = 1920, 1080
    tracks = [
        _make_track(1, [760, 260, 150, 180], 0.0, 5.0, mouth=0.08),
        _make_track(2, [980, 280, 150, 180], 0.0, 5.0, mouth=0.01),
    ]
    shots = [{"shot_id": 0, "start_s": 0.0, "end_s": 5.0}]
    res = build_edit_segments(tracks, shots, src_w, src_h, 24.0, cfg)
    segs = [it["segment"] for it in res["planned"]]
    assert res["diagnostics"]["stack_overlap_blocked"] >= 1
    assert all(s.type == "single_face" for s in segs), [(s.type, s.reason) for s in segs]
    assert segs[0].track_ids == [1]


def test_detects_embedded_9_16_with_corner_facecams_and_crops_center_directly(tmp_path: Path):
    w, h = 640, 360
    center_w = int(round(h * 9.0 / 16.0))  # 202px
    x0 = (w - center_w) // 2
    x1 = x0 + center_w
    rng = np.random.default_rng(42)

    frames = []
    for idx in range(6):
        frame = np.full((h, w, 3), 18, dtype=np.uint8)
        # Sharp high-frequency content strictly inside the centered 9:16 column
        patch = rng.integers(30, 245, size=(h, center_w, 3), dtype=np.uint8)
        cv2.putText(patch, f"TIKTOK {idx}", (18, 180), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        frame[:, x0:x1] = patch
        # Subtle blurred gradient outside, plus 4 corner reaction boxes
        for cx, cy in ((20, 20), (w - 95, 20), (20, h - 95), (w - 95, h - 95)):
            cv2.rectangle(frame, (cx, cy), (cx + 75, cy + 75), (140, 110, 90), -1)
            cv2.circle(frame, (cx + 37, cy + 37), 22, (200, 175, 160), -1)
        frames.append(frame)

    vid = _write_synthetic_video(tmp_path / "embedded_react.mp4", frames)
    # Two corner reaction facecams tracked on opposite sides
    tracks = [
        _make_track(1, [28, 28, 56, 56], 0.0, 5.0),
        _make_track(2, [w - 88, 28, 56, 56], 0.0, 5.0),
    ]
    hint = analyze_embedded_layout(vid, tracks=tracks, max_samples=6)
    assert hint["has_embedded_portrait"] is True
    assert hint["embedded_box_norm"] is not None
    ex, ey, ew, eh = hint["embedded_box_norm"]
    assert 0.25 <= ex <= 0.42
    assert ew == pytest.approx(center_w / w, abs=0.04)

    cfg = load_config()
    res = build_edit_segments(
        tracks,
        [{"shot_id": 0, "start_s": 0.0, "end_s": 5.0}],
        w,
        h,
        24.0,
        cfg,
        content_hints=hint,
    )
    segs = [it["segment"] for it in res["planned"]]
    # Must NOT stack corner facecams or fall back to blur_fit
    assert all(s.type == "single_face" and s.reason == "embedded_portrait" for s in segs), [
        (s.type, s.reason) for s in segs
    ]


def test_four_corner_reaction_tightens_blur_fit_and_renders_tight_foreground(tmp_path: Path):
    w, h = 640, 360
    rng = np.random.default_rng(7)
    frames = []
    # Wider (non-9:16) center content box (~50% width x 78% height) surrounded by corner cams
    cx0, cy0, cx1, cy1 = 150, 40, 490, 320
    for idx in range(6):
        frame = np.full((h, w, 3), 12, dtype=np.uint8)
        frame[cy0:cy1, cx0:cx1] = rng.integers(40, 235, size=(cy1 - cy0, cx1 - cx0, 3), dtype=np.uint8)
        cv2.putText(frame, f"CENTER {idx}", (220, 180), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 240, 40), 2)
        frames.append(frame)

    vid = _write_synthetic_video(tmp_path / "four_corner_non_portrait.mp4", frames)
    tracks = [
        _make_track(1, [20, 20, 50, 55], 0.0, 5.0, mouth=0.02),
        _make_track(2, [w - 75, 20, 50, 55], 0.0, 5.0, mouth=0.02),
        _make_track(3, [20, h - 80, 50, 55], 0.0, 5.0, mouth=0.02),
        _make_track(4, [w - 75, h - 80, 50, 55], 0.0, 5.0, mouth=0.02),
    ]
    hint = analyze_embedded_layout(vid, tracks=tracks, max_samples=6)
    assert hint["has_embedded_portrait"] is False
    assert hint["center_content_box_norm"] is not None

    cfg = load_config()
    res = build_edit_segments(
        tracks,
        [{"shot_id": 0, "start_s": 0.0, "end_s": 5.0}],
        w,
        h,
        24.0,
        cfg,
        content_hints=hint,
    )
    edit_segs = edit_json_segments(res["planned"])
    assert edit_segs[0]["type"] == "blur_fit"
    assert len(edit_segs[0]["crops"]) == 1
    kf = edit_segs[0]["crops"][0]["keyframes"][0]
    assert kf["w"] < 0.85

    # Verify composer renders the tight crop instead of forcing "full": True on full-16:9
    doc = {
        "clip_id": "tight_blur_test",
        "fps": 24,
        "size": [1080, 1920],
        "duration": 5.0,
        "source": {"path": str(vid), "sha256": "a" * 64},
        "layout_segments": edit_segs,
        "captions": [],
        "fx": [],
        "sfx": [],
        "meta": {"schema_version": "1.0.0", "source_size": [w, h]},
    }
    assert validate_edit_document(doc) == []
    proj = build_edit_project(doc, out_dir=tmp_path / "hf_proj")
    assert proj.ok, proj.errors
    html = Path(proj.html_path).read_text(encoding="utf-8")
    assert "blur-fg" not in html or "left:" in html

    # Verify s9_render render_fit_blur_frame zooms tighter when content_box is passed
    frame = frames[0]
    out_tight = render_fit_blur_frame(frame, 1080, 1920, blur_sigma=16, content_box=[cx0, cy0, cx1 - cx0, cy1 - cy0])
    out_full = render_fit_blur_frame(frame, 1080, 1920, blur_sigma=16)
    # Tight foreground starts around y=515 (height ~889px), whereas full 16:9 starts at y=656:
    # row band [540:630] is sharp foreground in out_tight vs blurred background in out_full.
    sharp_tight = float(cv2.Laplacian(cv2.cvtColor(out_tight[540:630, 200:880], cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
    sharp_full = float(cv2.Laplacian(cv2.cvtColor(out_full[540:630, 200:880], cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
    assert sharp_tight > sharp_full * 4.0

    # With a clearly active corner speaker (~2% area) on 4-corner reaction + tight center video -> facecam_stack
    active_tracks = [
        _make_track(1, [28, 28, 65, 72], 0.0, 5.0, mouth=0.12),
        _make_track(2, [w - 95, 28, 65, 72], 0.0, 5.0, mouth=0.01),
        _make_track(3, [28, h - 100, 65, 72], 0.0, 5.0, mouth=0.01),
        _make_track(4, [w - 95, h - 100, 65, 72], 0.0, 5.0, mouth=0.01),
    ]
    react_res = build_edit_segments(
        active_tracks,
        [{"shot_id": 0, "start_s": 0.0, "end_s": 5.0}],
        w,
        h,
        24.0,
        cfg,
        content_hints=hint,
    )
    react_segs = edit_json_segments(react_res["planned"])
    assert react_segs[0]["type"] == "facecam_stack"
    assert react_segs[0]["scene"]["crop"]["w"] < 0.85


def test_minimum_hold_two_seconds_prevents_stack_blur_flicker():
    cfg = load_config()
    assert cfg["layout"]["min_hold_s"] >= 1.8
    # Alternating 2-face and 0-face bursts shorter than 2.0s must not flicker
    tracks = [
        _make_track(1, [300, 250, 140, 160], 0.0, 2.6),
        _make_track(2, [1300, 250, 140, 160], 0.0, 2.6),
        # 1.2s dropout gap (no faces at 2.6..3.8s)
        _make_track(1, [300, 250, 140, 160], 3.8, 7.5),
        _make_track(2, [1300, 250, 140, 160], 3.8, 7.5),
    ]
    res = build_edit_segments(tracks, [{"shot_id": 0, "start_s": 0.0, "end_s": 7.5}], 1920, 1080, 24.0, cfg)
    segs = [it["segment"] for it in res["planned"]]
    for seg in segs[:-1]:
        assert (seg.t1 - seg.t0) >= cfg["layout"]["min_hold_s"] - 1e-4, segs


def test_shot_sampling_reuses_one_decoder_with_matching_results(tmp_path, monkeypatch):
    from framing.inset_detector import analyze_shots
    rng = np.random.default_rng(24)
    frames = [rng.integers(0, 255, (180, 320, 3), dtype=np.uint8) for _ in range(40)]
    vid = _write_synthetic_video(tmp_path / "shots.mp4", frames)
    shots = [dict(shot_id=i, start_s=i, end_s=i + 1) for i in range(4)]
    tracks = [dict(shot_id=i, samples=[]) for i in (0, 1, 3)]
    expected = {}
    for track in tracks:
        i = track["shot_id"]
        expected[i] = analyze_embedded_layout(vid, t0=i, t1=i+1, tracks=[track], max_samples=4)
    opened = []
    capture = cv2.VideoCapture

    def counted(path):
        opened.append(path)
        return capture(path)

    monkeypatch.setattr(cv2, "VideoCapture", counted)
    assert analyze_shots(vid, shots, tracks) == expected
    assert len(opened) == 1
