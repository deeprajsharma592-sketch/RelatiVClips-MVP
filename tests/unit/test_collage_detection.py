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
