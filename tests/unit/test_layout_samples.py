"""Tracking and layout must see the same frames as independent decoders."""

import cv2
import numpy as np
import pytest

from framing import vision
from framing.inset_detector import _sample_video_frames
from framing.layout_policy import LayoutSamples, analyze_visual_context


@pytest.mark.parametrize("budget", [0, 320 * 180 * 3, 16 * 1024 * 1024])
def test_shared_decode_preserves_samples_and_detector_cadence(tmp_path, monkeypatch, budget):
    path = tmp_path / "sample.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 24, (384, 216))
    assert writer.isOpened()
    for index in range(24):
        frame = np.full((216, 384, 3), index * 10, np.uint8)
        frame[:, 150:173] = 255
        writer.write(frame)
    writer.release()

    shots = [
        dict(shot_id=i, start_frame=a, end_frame=b, start_s=a / 24, end_s=b / 24)
        for i, (a, b) in enumerate(((0, 11), (11, 24)))
    ]
    samples = LayoutSamples(shots, 24, 24)
    samples.remaining = budget
    seen = []

    class Detector:
        def detect(self, frame, *args, **kwargs):
            seen.append(round(int(frame[0, 0, 0]) / 10))
            return []

    monkeypatch.setattr(vision, "YuNetFaceDetector", lambda *a, **kw: Detector())
    vision.detect_and_track(path, shots, {"faces": {"detect_fps": 8}}, samples)
    assert seen == [0, 3, 6, 9, 11, 14, 17, 20, 23]
    assert sum(f.nbytes for f in samples.frames.values()) == budget - samples.remaining
    assert len(samples.frames) == min(budget // (320 * 180 * 3), 9 + 8)
    assert analyze_visual_context(path, [], samples=samples) == analyze_visual_context(path, [])

    cap = cv2.VideoCapture(str(path))
    try:
        for shot in shots:
            args = dict(t0=shot["start_s"], t1=shot["end_s"], max_samples=4)
            expected = _sample_video_frames(cap, **args)[0]
            actual = _sample_video_frames(cap, **args, samples=samples)[0]
            assert len(actual) == len(expected) == 4
            for a, b in zip(actual, expected):
                np.testing.assert_array_equal(a, b)
    finally:
        cap.release()
