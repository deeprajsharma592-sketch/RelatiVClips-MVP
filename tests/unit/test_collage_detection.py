"""Shot-level layout evidence, independent of the face detector and planner."""

import cv2
import numpy as np
import pytest

from framing.inset_detector import _detect_from_sampled_frames
from framing.layout_policy import shot_context


def face(x, y=38):
    return {"samples": [{"box": [x, y, 24, 30]} for _ in range(4)]}


HOSTS = [face(32), face(260)]


def detect(frames, tracks=HOSTS):
    return _detect_from_sampled_frames(frames, 320, 180, iter(tracks))["preserve_collage"]


def panel():
    image = np.full((180, 320, 3), 110, np.uint8)
    image[88:, 74:246] = 12
    return image


def test_reaction_panel_requires_persistent_geometry_and_flanking_hosts():
    frames = [panel() for _ in range(4)]
    for i, image in enumerate(frames):
        cv2.circle(image, (145 + i * 8, 135), 19, (130, 130, 130), -1)
    assert detect(frames)
    assert not detect(frames, [face(145)])
    assert not detect(frames, [face(32, 105), face(260, 105)])
    assert not detect(frames[:1])
    assert not detect(frames[:2] + [np.zeros_like(frames[0])] * 2)


def test_hosts_can_sit_lower_when_panel_starts_below_them():
    image = np.full((180, 320, 3), 110, np.uint8)
    image[109:, 45:258] = 12
    assert detect([image] * 4, [face(32, 68), face(260, 60), face(140, 125)])


@pytest.mark.parametrize("kind", ["two_callers", "grid", "studio", "desk", "texture"])
def test_call_and_studio_features_are_insufficient(kind):
    image = np.full((180, 320, 3), 120, np.uint8)
    if kind == "two_callers":
        image[:, 160:] = 60
    elif kind == "grid":
        image[:90, 160:] = 60
        image[90:, :160] = 60
        image[90:, 160:] = 180
        image[:, 74:76] = image[:, 244:246] = 10
    elif kind == "studio":
        image[:, 74:76] = image[:, 244:246] = 10
        image[90:] //= 3
    elif kind == "desk":
        image[92:98, 65:255] = 10
    else:
        image = np.random.default_rng(1).integers(0, 256, image.shape, dtype=np.uint8)
    assert not detect([image] * 4)
    assert not detect([image] * 4, [face(10)])


def test_screen_share_needs_text_bands_and_small_side_camera():
    image = np.full((180, 320, 3), 245, np.uint8)
    for y in range(20, 170, 20):
        cv2.putText(image, "A shared document", (88, y), cv2.FONT_HERSHEY_SIMPLEX,
                    0.48, (20, 20, 20), 1, cv2.LINE_AA)
    assert detect([image] * 4, [face(10)])
    assert detect([image[:, ::-1]] * 4, [face(280)])
    assert not detect([image] * 4, [face(140)])
    assert not detect([image] * 4, HOSTS)


def test_preservation_is_local_to_auto_shots(monkeypatch):
    monkeypatch.setattr("framing.inset_detector.analyze_shots",
                        lambda *args: {0: {"preserve_collage": True}, 1: {}})
    shots = [{"shot_id": sid} for sid in range(3)]
    hints = shot_context("", shots, [], hint="reaction")["by_shot"]
    assert [h["preserve_collage"] for h in hints.values()] == [True, False, False]
    assert not shot_context("", shots, [], mode="portrait")["by_shot"][0]["preserve_collage"]


@pytest.mark.parametrize("left", [True, False])
def test_borderless_reaction_overlay_across_cuts(monkeypatch, left):
    from framing import inset_detector
    from framing.layout_engine import build_edit_segments

    x = 85 if left else 211
    rng = np.random.default_rng(13)
    patch = rng.integers(0, 255, size=(30, 24, 3), dtype=np.uint8)
    frames = []
    shots, tracks = [], []
    for sid, background in enumerate((35, 195, 80, 80)):
        frame = np.full((180, 320, 3), background, np.uint8)
        frame[120:150, x:x+24] = patch if sid < 2 else 255 - patch
        frames.append(frame)
        shots.append(dict(shot_id=sid, start_s=sid*2, end_s=sid*2+2))
        tracks.append(dict(shot_id=sid, track_id=sid, identity_id=sid,
                           samples=[dict(t=sid*2+i/8, box=[x, 120, 24, 30], score=.99)
                                    for i in range(16)]))

    def sample(cap, *, t0, **kwargs):
        return [frames[int(t0/2)]] * 4, 320, 180

    monkeypatch.setattr(inset_detector, "_sample_video_frames", sample)
    hints = shot_context("unused.mp4", shots, tracks)
    assert [bool(h.get("corner_overlay")) for h in hints["by_shot"].values()] == [True, True, False, False]
    plan = build_edit_segments(tracks, shots, 320, 180, 30, {}, content_hints=hints)
    assert all(s["reason"] == "preserve_scene" for s in plan["legacy"] if s["shot_id"] < 2)
    explicit = shot_context("unused.mp4", shots, tracks, mode="portrait")
    assert not any(h["preserve_collage"] for h in explicit["by_shot"].values())


def test_normal_face_and_missing_detections_do_not_trigger_overlay():
    from framing.inset_detector import _overlay_candidates
    frames = [np.zeros((180, 320, 3), dtype=np.uint8)] * 2
    assert not _overlay_candidates(frames, [face(140, 120), face(85, 30)], 320, 180)
    bridged = face(85, 120)
    for sample in bridged["samples"]:
        sample["bridge"] = True
    assert not _overlay_candidates(frames, [bridged], 320, 180)
