"""Offline integration fixtures for speaker, group and screen framing."""

import shutil

import cv2
import numpy as np
import pytest

from framing.config import load_config
from framing.diarization import apply_turns, speaker_turns
from framing.grid import panel_rects
from framing.layout_engine import build_edit_segments, edit_json_segments
from framing.vision import _assign_panels


def track(tid, x, y=145, size=48, shot=0):
    return dict(track_id=tid, identity_id=tid, shot_id=shot, start_s=0., end_s=2.,
                samples=[dict(t=i/8, box=[x, y, size, size], mar=0.01, mouth=0.01, bridge=False)
                         for i in range(17)])


def test_diarization_respects_word_changes_and_ambiguous_motion():
    tx = {"segments": [{"start": 9, "end": 12, "speaker": "SPEAKER_00",
                        "words": [{"start": 9, "end": 11},
                                  {"start": 11, "end": 13, "speaker": "SPEAKER_01"}]}]}
    turns = speaker_turns(tx, 10, 2)
    assert turns == [(0, 1, "SPEAKER_00"), (1, 2, "SPEAKER_01")]
    tracks = [track(1, 40), track(2, 280), track(3, 500)]
    _assign_panels(tracks)
    assert [t["panel_label"] for t in tracks] == ["P1", "P2", "P3"]
    frames = [dict(speaker="unknown") for _ in range(20)]
    acts = {"P1": [0]*10 + [1]*10, "P2": [0]*10 + [1]*10, "P3": [1]*10 + [0]*10}
    assert apply_turns(frames, tracks, turns, acts, 10, 0, 0.25, 1.3) == 10
    assert frames[0]["speaker"] == "P3"
    assert frames[12]["speaker"] == "unknown"


@pytest.mark.parametrize("count", range(3, 10))
def test_adaptive_grid(count):
    tracks = [track(i+1, 12 + i * (580 // (count-1)), size=36) for i in range(count)]
    plan = build_edit_segments(tracks, [dict(shot_id=0, start_s=0, end_s=2)], 640, 360, 24, load_config())
    seg = edit_json_segments(plan["planned"])[0]
    assert seg["type"] == "stack_n"
    assert [c["track_id"] for c in seg["crops"]] == list(range(1, count+1))
    for scene in (0, 609):
        rects = panel_rects(count, 1080, 1920, scene)
        assert sum(w*h for _, _, w, h in rects) == 1080*(1920-scene)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires local ffmpeg")
@pytest.mark.parametrize("kind", ["group", "reaction", "gaming"])
def test_render_grid_and_opening(tmp_path, monkeypatch, kind):
    from framing import run
    from schemas.edit import validate_edit_document
    from composer.edit_document import build_edit_project

    # The opening flash is opt-in. This fixture exercises its animation.
    monkeypatch.setenv("RELATIV_OPENING_IMPACT", "1")
    config = load_config()
    config["output"].update(preset="ultrafast")
    config["render"]["opening_impact"] = True
    monkeypatch.setattr(run, "load_config", lambda _: config)
    monkeypatch.setattr(run, "detect_shots", lambda *args: [dict(shot_id=0, start_s=0, end_s=2)])
    tracks = [track(1, 50), track(2, 285), track(3, 520)] if kind == "group" else [
        track(1, 25, 25), track(2, 280, 140, 80)]
    if kind == "reaction":
        tracks.append(track(3, 550, 25))
    _assign_panels(tracks)
    monkeypatch.setattr(run, "detect_and_track_faces", lambda *args: tracks)
    frame = np.full((360, 640, 3), 40, dtype=np.uint8)
    frame[:, :12] = frame[:, -12:] = 220
    for tr, color in zip(tracks, [(220, 45, 45), (45, 220, 45), (45, 45, 220)]):
        x, y, w, h = tr["samples"][0]["box"]
        frame[y:y+h, x:x+w] = color
    src = tmp_path / "source.mp4"
    writer = cv2.VideoWriter(str(src), cv2.VideoWriter_fourcc(*"mp4v"), 24., (640, 360))
    for _ in range(48):
        writer.write(frame)
    writer.release()
    out = tmp_path / "vertical.mp4"
    result = run.run_pipeline(src, out, tmp_path / "work", content_hint=kind)
    doc = result["edit_document"]
    seg = doc["layout_segments"][0]
    assert seg["type"] == ("facecam_stack" if kind == "gaming" else "stack_n")
    assert len(seg["crops"]) == {"group": 3, "gaming": 1, "reaction": 2}[kind]
    assert validate_edit_document(doc) == []
    project = build_edit_project(doc, out_dir=tmp_path / "project")
    assert project.ok, project.errors
    cap = cv2.VideoCapture(str(out))
    frames = {}
    for i in range(48):
        ok, image = cap.read()
        assert ok
        if i in (0, 6, 12, 24, 47):
            frames[i] = image
    cap.release()
    assert frames[47].shape == (1920, 1080, 3)
    assert frames[0].mean() > 245
    assert frames[0].mean() > frames[6].mean() > frames[12].mean() + 30
    assert abs(frames[12].mean() - frames[24].mean()) < 3
    if kind != "group":
        assert frames[24][100, [2, -3]].mean() > 180
        # The left HUD stripe translates during the shake, then returns.
        edges = [np.argmin(np.diff(frames[i][100, :50, 0].astype(float))) for i in (6, 12, 24)]
        assert abs(int(edges[0]) - int(edges[2])) >= 2
        assert abs(int(edges[1]) - int(edges[2])) <= 1
    for channel in range(len(tracks)):
        assert np.count_nonzero(frames[24][:, :, channel] > frames[24][:, :, (channel+1)%3].astype(float) + 80) > 400


def test_short_screen_cutaway_keeps_full_canvas():
    shots = [dict(shot_id=0, start_s=0, end_s=2), dict(shot_id=1, start_s=2, end_s=2.6)]
    result = build_edit_segments([track(1, 300)], shots, 640, 360, 30, load_config())
    assert [item["layout_type"] for item in result["legacy"]] == ["single_face", "blur_fit"]


def test_preserve_real_group_with_detailed_backdrop():
    tracks = [track(1, 42), track(2, 285), track(3, 515)]
    hint = dict(analyze_hosts=True, mode="auto", center_content_box_norm=[0.2, 0, 0.6, 1])
    result = build_edit_segments(tracks, [dict(shot_id=0, start_s=0, end_s=2)],
                                 640, 360, 30, load_config(), content_hints=hint)
    seg = edit_json_segments(result["planned"])[0]
    assert len(seg["crops"]) == 3 and not seg.get("scene")


def test_side_camera_without_metadata_keeps_ui():
    hint = dict(analyze_hosts=True, mode="auto", screen_detail=True)
    result = build_edit_segments([track(1, 26)], [dict(shot_id=0, start_s=0, end_s=2)],
                                 640, 360, 30, load_config(), content_hints={"by_shot": {0: hint}})
    assert result["legacy"][0]["layout_type"] == "facecam_stack"


def test_whisperx_speaker_payload_and_alignment_only_switch(monkeypatch):
    from backend.services.transcription import RunPodWhisperXProvider
    provider = RunPodWhisperXProvider("dummy", "test")
    monkeypatch.delenv("RUNPOD_WHISPERX_DIARIZATION", raising=False)
    assert provider._build_input()["input"]["diarization"] is True
    monkeypatch.setenv("RUNPOD_WHISPERX_DIARIZATION", "0")
    assert provider._build_input()["input"]["diarization"] is False
    result = provider._result_to_transcript({"output": {"segments": [
        {"text": "yes no", "speaker": "SPEAKER_02", "start": 1, "end": 2,
         "words": [{"word": "yes", "start": 1, "end": 1.5},
                   {"word": "no", "start": 1.5, "end": 2, "speaker": "SPEAKER_01"}]}
    ]}}, "demo")
    assert result["segments"][0]["speaker"] == "SPEAKER_02"
    assert speaker_turns(result, 1, 1) == [(0, .5, "SPEAKER_02"), (.5, 1, "SPEAKER_01")]


def test_preframed_edit_does_not_reanalyze_or_crop():
    from types import SimpleNamespace
    from backend.pipeline.framing_layout import framing_layout_provider
    clip = SimpleNamespace(clip_context={"preframed": True}, duration=4.5)
    layout = framing_layout_provider(clip, {}, None)
    assert layout["provenance"] == "preframed"
    segment, = layout["layout_segments"]
    assert segment["t1"] == 4.5
    assert segment["crops"][0]["keyframes"] == [{"t": 0, "x": 0, "y": 0, "w": 1, "h": 1}]


def test_grid_speaker_emphasis_follows_track_instead_of_slot():
    from framing.s9_render import render_grid
    panels = [{"label": label, "crop": [0, 0, 64, 64]} for label in ("P3", "P1", "P2")]
    plan = {"panels": panels, "speaker": "P3"}
    frame = np.full((64, 64, 3), 200, dtype=np.uint8)
    rendered = render_grid(frame, plan, 90, 160, load_config())
    assert rendered[40, 45, 0] == 200
    assert rendered[120, 22, 0] == rendered[120, 68, 0] == 170
