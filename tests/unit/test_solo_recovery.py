"""Mixed solo/group renders should never require a clip-wide portrait override."""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from backend.pipeline.critic import deterministic_qa, run_critic_loop
from framing import output_audit, solo_recovery
from framing.vision import Detection


def _movie(path, frames):
    h, w = frames[0].shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (w, h))
    assert writer.isOpened()
    for frame in frames:
        writer.write(frame)
    writer.release()
    return path


def test_decoded_blur_requires_sustained_solo_and_not_intentional_fit(tmp_path, monkeypatch):
    frame = np.zeros((320, 180, 3), np.uint8)
    frame[110:210] = 150
    normal = np.full_like(frame, 120)
    path = _movie(tmp_path/"clip.mp4", [frame]*10 + [normal]*10 + [frame]*10 + [frame]*3)
    faces = [Detection(65, 20, 40, 45, .95)]
    monkeypatch.setattr(output_audit.YuNetFaceDetector, "detect_scaled", lambda *args: faces)
    monkeypatch.setattr(output_audit.YuNetFaceDetector, "available", lambda *_: True)
    frames = [dict(state="FIT_BLUR", shot_id=i//10, fit_reason="explicit_fit" if i//10 == 2 else "no_face")
              for i in range(33)]
    result = output_audit.audit_output(path, frames, 10, {}, [], 100)
    assert result["solo_shots"] == [0]
    assert output_audit.shot_repairs(frames, result) == {"0": "portrait"}
    faces.append(Detection(5, 10, 20, 30, .94))
    assert not output_audit.audit_output(path, frames, 10, {}, [], 100)["solo_shots"]


def test_panel_overlap_is_scoped_and_safety_wins():
    frame = dict(state="STACK", shot_id=2, panels=[
        dict(face_box=[50, 40, 50, 60], crop=dict(x1=0, y1=0, w=110, h=120)),
        dict(face_box=[140, 40, 50, 60], crop=dict(x1=40, y1=0, w=180, h=120))])
    assert output_audit._repeated_face(frame)
    assert not output_audit._repeated_face(dict(frame, host_strip=True))
    frame["panels"][1]["crop"]["x1"] = 90
    assert not output_audit._repeated_face(frame)
    audit = dict(solo_shots=[1, 2, 3], persistent_duplicate=True, duplicate_shots=[2])
    assert output_audit.shot_repairs([dict(shot_id=3, face_present=True, contains_face=False)], audit) == {
        "1": "portrait", "2": "fit", "3": "fit"}


def test_retry_preserves_requested_auto_and_never_drops_secondary():
    attempts = []

    def render(clip, **kwargs):
        attempts.append(clip.copy())
        qa = dict(status="review", layout_decision=dict(mode="conversation", requested_mode="auto"))
        if len(attempts) == 1:
            qa.update(twin_panel_detected=True, shot_repairs={"1": "fit", "3": "portrait"},
                      output_audit=dict(solo_shots=[3]))
        return dict(file_path="dummy", layout_mode="conversation", framing_qa=qa)

    assert run_critic_loop("source", dict(start=0, end=12), 1, "local", "unit",
                           enabled=False, render_fn=render, integrity_fn=lambda _: None, max_loops=2)
    assert len(attempts) == 2
    assert attempts[1]["layout_mode"] == "auto"
    assert attempts[1]["repair_shots"] == {"1": "fit", "3": "portrait"}
    assert not attempts[1].get("drop_secondary_track")


def test_legacy_audit_retries_independent_scan_without_changing_layout():
    qa = dict(status="review", layout_decision=dict(mode="fit", requested_mode="auto"),
              output_audit=dict(solo_shots=[0]))
    params = deterministic_qa({"framing_qa": qa}).reframe_params
    assert params == dict(force_reframe=True, recover_solo=True, layout_mode="auto")
    for mode in ("fit", "context"):
        qa["layout_decision"]["requested_mode"] = mode
        assert deterministic_qa({"framing_qa": qa}) is None


@pytest.mark.parametrize("mode,content", [("fit", None), ("context", None), ("auto", "reaction"),
                                         ("auto", "gameplay"), ("auto", "screen share")])
def test_recovery_respects_context(mode, content):
    with pytest.raises(ValueError, match="context"):
        solo_recovery.recover("unused", "unused", "unused", layout_mode=mode, content_hint=content)


def test_uncertain_faces_and_midshot_dropouts_stay_wide():
    box = [200, 90, 100, 110]
    samples = [(i, [box]) for i in range(0, 60, 5)]
    def stable(samples):
        return solo_recovery._solo_boxes(samples, 0, 60, 30, 640, 360)
    assert len(stable(samples)) == 60
    assert not stable(samples[2:])
    assert not stable(samples[:4] + samples[6:])
    assert not stable(samples[:3] + [(15, [box, box])] + samples[4:])
    assert not stable([(i, [[5, 5, 10, 10]]) for i, _ in samples])


def test_missing_face_can_be_recovered_without_touching_neighbouring_tracks(tmp_path, monkeypatch):
    movie = _movie(tmp_path/"source.mp4", [np.zeros((180, 320, 3), np.uint8)] * 40)
    detector = SimpleNamespace(detect_scaled=lambda *_: [Detection(135, 50, 40, 50, .95)])
    monkeypatch.setattr(solo_recovery, "_detector", lambda: detector)
    shots = [dict(shot_id=i, start_frame=10*i, end_frame=10*(i+1)) for i in range(4)]
    tracks = [dict(shot_id=0, track_id=1), dict(shot_id=0, track_id=2)]
    hints = {i: dict(mode="auto", preserve_collage=i == 2) for i in range(4)}
    fixed = solo_recovery.repair_tracks(movie, shots, tracks, hints,
                                        {"0": "portrait", "1": "portrait", "2": "portrait", "3": "fit"})
    assert fixed[:2] == tracks and len(fixed) == 3
    assert fixed[2]["shot_id"] == 1 and fixed[2]["samples"][0]["t"] == 1.0
    assert hints[3]["mode"] == "fit" and hints[2]["mode"] == "auto"


def test_primary_failure_uses_original_trim_for_recovery(tmp_path, monkeypatch):
    from backend.pipeline.renderer import _frame_trimmed_clip
    from framing import run

    def fail(**kwargs):
        raise RuntimeError("tracker unavailable")

    def alternate(**kwargs):
        assert kwargs["clip_path"] == tmp_path/"trim.mp4"
        assert kwargs["subtitles_path"] == tmp_path/"text.ass"
        return {"status": "review"}

    monkeypatch.setattr(run, "run_pipeline", fail)
    monkeypatch.setattr(solo_recovery, "recover", alternate)
    clip = {}
    result = _frame_trimmed_clip(clip, 1, 0, 5, clip_path=tmp_path/"trim.mp4",
                                 output_path=tmp_path/"out.mp4", subtitles_path=tmp_path/"text.ass")
    assert result == {"status": "review"}
    assert clip["fallback_reason"] == "solo_recovery"


def test_fallback_resets_at_cut_between_face_samples(tmp_path):
    dark = np.zeros((180, 320, 3), np.uint8)
    path = _movie(tmp_path/"cut.mp4", [dark]*11 + [dark+240]*12)
    face = Detection(135, 50, 40, 50, .95)
    detector = SimpleNamespace(detect_scaled=lambda f, *_: [face] if f.mean() < 100 else [face, face])
    scenes, w, h, fps = solo_recovery._scan(path, detector)
    assert [(a,b) for a,b,_ in scenes] == [(0, 11), (11, 23)]
    assert solo_recovery._solo_boxes(scenes[0][2], 0, 11, fps, w, h)
    assert not solo_recovery._solo_boxes(scenes[1][2], 11, 23, fps, w, h)
