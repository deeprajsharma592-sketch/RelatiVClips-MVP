"""Local fixtures only. No renderer, network, or installed media tools required."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from backend.pipeline.render_qc import (
    caption_safe_area_violations,
    decision,
    document_checks,
    expected_media_properties,
    eye_line_crop_violations,
    ffmpeg_checks,
    matte_without_qc,
    mouth_box_overlaps,
    probe_checks,
)
from scripts import edit_qc


def document():
    return {
        "clip_id": "fixture",
        "duration": 2,
        "source": {"path": "fixture.mp4", "sha256": "0" * 64},
        "layout_segments": [{"type": "blur_fit", "t0": 0, "t1": 2}],
    }


def caption():
    return {"t0": 0, "t1": 1, "words": [{"w": "Yes", "t0": 0, "t1": 1}], "anim": "pop"}


def test_safe_caption_passes_without_mutating_contract():
    doc = dict(document(), captions=[caption()])
    evidence = {"overlay_boxes": {"captions[0]": [.2, .6, .6, .08]}, "face_boxes": []}
    assert decision(document_checks(doc, evidence))["passed"]
    assert doc == dict(document(), captions=[caption()])


@pytest.mark.parametrize("rect", [[.2, .74, .6, .06], [.01, .4, .5, .1], [.2, .02, .3, .2]])
def test_whole_caption_must_fit(rect):
    assert caption_safe_area_violations({"captions": [dict(caption(), rect=rect)]}) == [
        {"caption_index": 0, "t0": 0, "t1": 1, "reason": "caption_outside_safe_area"}
    ]


def test_missing_measurements_cannot_pass():
    doc = dict(document(), captions=[dict(caption(), y_pct=65)])
    assert {c["reason"] for c in document_checks(doc) if not c["passed"]} == {
        "caption_box_missing", "measurements_missing",
    }


def test_only_simultaneous_positive_area_mouth_overlap_fails():
    doc = {"captions": [dict(caption(), rect=[.2, .55, .6, .1])]}
    face = {"track_id": 4, "mouth_box": [.45, .6, .1, .05], "t": .5}
    assert mouth_box_overlaps(doc, [face]) == [
        {"overlay_id": "captions[0]", "face_id": 4, "t": .5, "reason": "mouth_overlap"}
    ]
    assert not mouth_box_overlaps(doc, [dict(face, t=1)])
    assert not mouth_box_overlaps(doc, [dict(face, mouth_box=[.4, .65, .1, .1])])


def test_unsorted_face_samples_with_a_long_held_detection():
    doc = {"graphics": [{"id": "badge", "rect": [.4, .4, .2, .2], "t0": 2, "t1": 3}]}
    mouth = [.45, .45, .1, .1]
    faces = [
        {"t": 3, "mouth_box": mouth},
        {"t": 1, "mouth_box": mouth},
        {"t0": 0, "t1": 4, "track_id": 7, "mouth_box": mouth},
    ]
    assert mouth_box_overlaps(doc, faces) == [
        {"overlay_id": "badge", "face_id": 7, "t": 2, "reason": "mouth_overlap"}
    ]


def test_v2_graphic_respects_group_clip_and_track_visibility():
    doc = dict(
        document(), meta={"schema_version": "2.0.0"},
        scene=[{"id": "group", "kind": "group", "t0": 0, "t1": 2,
                "transform": {"x": .5, "w": .5},
                "children": [{"id": "label", "kind": "text", "text": "sale", "t0": 0, "t1": 2,
                              "transform": {"x": .2, "y": .5, "w": .4, "h": .2}}]}],
        tracks=[{"id": "overlay", "kind": "overlay",
                 "clips": [{"id": "a", "t0": 1, "t1": 2, "node_ids": ["group"]}]}],
    )
    face = {"t": 1, "mouth_box": [.65, .55, .1, .05]}
    checks = document_checks(doc, {"face_boxes": [face]})
    assert [c["ids"] for c in checks if not c["passed"]] == [["label"]]
    assert not mouth_box_overlaps(doc, [dict(face, t=.9)])
    doc["scene"][0]["children"][0]["transform"]["opacity"] = 0
    assert not mouth_box_overlaps(doc, [face])
    doc["scene"][0]["children"][0]["transform"]["opacity"] = 1
    doc["tracks"][0]["hidden"] = True
    assert decision(document_checks(doc, {"face_boxes": [face]}))["passed"]


def test_interpolated_crop_through_upper_third_of_matching_face():
    crop = {"track_id": 7, "keyframes": [
        {"t": 0, "x": 0, "y": 0, "w": 1, "h": .5},
        {"t": 2, "x": 0, "y": .5, "w": 1, "h": .5},
    ]}
    doc = {"layout_segments": [{"type": "single_face", "t0": 0, "t1": 2, "crops": [crop]}]}
    face = {"track_id": 7, "t": 1, "face_box": [.4, .2, .2, .3]}
    assert eye_line_crop_violations(doc, [face])[0]["reason"] == "eye_line_cut"
    assert not eye_line_crop_violations(doc, [dict(face, t=0), dict(face, track_id=8)])
    held = {"track_id": 7, "t0": 0, "t1": 2, "face_box": face["face_box"]}
    assert eye_line_crop_violations(doc, [held])[0]["t"] == 25 / 30


def test_matte_requires_explicit_acceptance_even_if_enabled_by_default():
    m = {"t0": 0, "t1": 1}
    doc = {"matte_ranges": [m, dict(m, enabled=True, qc={"accepted": False}),
                            dict(m, enabled=False), dict(m, qc={"accepted": True})]}
    assert [v["matte_index"] for v in matte_without_qc(doc)] == [0, 1]
    checks = document_checks(dict(document(), matte_ranges=[m]))
    assert any(c["reason"] == "matte_qc_missing" and c["ids"] == ["matte_ranges[0]"] for c in checks)


def test_schema_boolean_coercion_cannot_approve_a_matte():
    crop = {"track_id": 1, "keyframes": [{"t": 0, "x": 0, "y": 0, "w": 1, "h": 1}]}
    doc = dict(document(), layout_segments=[{"type": "single_face", "crops": [crop], "t0": 0, "t1": 2}],
               matte_ranges=[{"t0": 0, "t1": 1, "cutout_path": "x", "qc": {"accepted": "true"}}])
    assert not decision(document_checks(doc, {"face_boxes": []}))["passed"]
    doc["matte_ranges"][0]["qc"]["accepted"] = True
    assert decision(document_checks(doc, {"face_boxes": []}))["passed"]


def test_ffprobe_missing_and_ffmpeg_missing_fail_closed(monkeypatch):
    expected = expected_media_properties(document())
    assert probe_checks(expected, None)[0]["reason"] == "ffprobe_missing"

    def missing(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", missing)
    checks = edit_qc.media_checks(Path("fixture.mp4"), expected)
    assert {c["reason"] for c in checks} == {"ffprobe_missing", "ffmpeg_missing"}
    assert all(c["skipped"] for c in checks)
    assert not decision(checks)["passed"]


def test_media_match_uses_stream_ticks_and_rational_fps():
    expected = expected_media_properties(document())
    assert expected == {"duration": 2, "fps": 30, "w": 1080, "h": 1920}
    video = {"codec_type": "video", "width": 1080, "height": 1920, "duration_ts": 60,
             "time_base": "1/30", "avg_frame_rate": "30/1"}
    assert decision(probe_checks(expected, {"streams": [video]}))["passed"]
    bad = dict(video, duration_ts=61, avg_frame_rate="30000/1001", width=720, height=1280)
    assert [c["reason"] for c in probe_checks(expected, {"streams": [bad]})] == [
        "duration_mismatch", "fps_mismatch", "w_mismatch", "h_mismatch",
    ]


@pytest.mark.parametrize("lufs", [-18, -14])
def test_black_and_loudness_boundaries(lufs):
    log = f"black_start:1 black_end:1.5 black_duration:0.5\nSummary:\n I: {lufs} LUFS\n Peak: 0.0 dBFS"
    assert decision(ffmpeg_checks(log))["passed"]
    bad = "black_start:0 black_end:0.51 black_duration:0.51\nSummary:\n I: -13.9 LUFS\n Peak: 0.1 dBFS"
    assert [c["reason"] for c in ffmpeg_checks(bad)] == [
        "black_too_long", "loudness_out_of_range", "true_peak_out_of_range",
    ]
    assert not decision(ffmpeg_checks(""))["passed"]


@pytest.mark.parametrize("version,code", [("1.0.0", 0), ("9.0.0", 1)])
def test_cli_json_and_exit_code(monkeypatch, capsys, version, code):
    doc = dict(document(), meta={"schema_version": version})
    monkeypatch.setattr(sys, "argv", ["edit_qc", "--doc", "edit.json", "--video", "out.mp4"])
    monkeypatch.setattr(Path, "read_text", lambda *a, **kw: json.dumps(doc))
    video = {"codec_type": "video", "width": 1080, "height": 1920,
             "duration": "2.000000", "avg_frame_rate": "30/1"}

    def run(args, **kwargs):
        assert code == 0  # Bad schema short-circuits before invoking binaries.
        return subprocess.CompletedProcess(
            args, 0, json.dumps({"streams": [video]}), "Summary:\n I: -16 LUFS\n Peak: -1.0 dBFS",
        )

    monkeypatch.setattr(subprocess, "run", run)
    assert edit_qc.main() == code
    assert json.loads(capsys.readouterr().out)["passed"] is (code == 0)
