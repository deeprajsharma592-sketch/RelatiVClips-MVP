"""Regression coverage for a short talking-head hook followed by a slide."""
from fractions import Fraction
import json

import numpy as np
import pytest

from framing.layout_engine import _absorb_short_runs
from framing.s2_shots import _opening_wipe, _split_opening_wipe


def wipe():
    face = np.tile(np.arange(80, dtype=np.uint8) * 2, (48, 1))
    frames = [face.copy() for _ in range(30)]
    for depth in (4, 15, 26, 34, 39, 43, 48):
        frame = face.copy()
        frame[-depth:] = 219
        frame[-2, :3] = 40  # small moving graphic interrupts one flat row
        frames.append(frame)
    return frames + [np.full_like(face, 221) for _ in range(9)]


@pytest.mark.parametrize("reverse", [False, True])
def test_wipe_creates_contiguous_shots_without_dropping_slide(reverse):
    fps = Fraction(24000, 1001)
    samples = wipe()
    if reverse:
        samples = [frame[::-1] for frame in samples]
    shots = [dict(shot_id=i, start_frame=i*120, end_frame=(i+1)*120,
                  start_s=i*5.005, end_s=(i+1)*5.005) for i in range(2)]
    result = _split_opening_wipe(shots, samples, fps, 12)
    assert [s["shot_id"] for s in result] == [0, 1, 2]
    assert result[0]["end_frame"] == result[1]["start_frame"] == 35
    assert result[0]["end_s"] == result[1]["start_s"] == round(35 / float(fps), 4)
    assert result[1]["end_frame"] == result[2]["start_frame"] == 120
    json.dumps(result)


def test_no_split_on_flash_cut_fade_letterbox_or_short_tail():
    frames = wipe()
    face, slide = frames[0], frames[-1]
    bars = face.copy()
    bars[:5] = bars[-5:] = 0
    for samples in ([face]*30 + [slide]*16, [face]*30 + [slide] + [face]*15,
                    [bars]*46, frames[:36] + [face]*10,
                    [face]*30 + [(1-a)*face + a*slide for a in np.linspace(0, 1, 10)] + [slide]*6):
        assert _opening_wipe(samples, 24, 12) is None
    shots = [dict(shot_id=0, start_frame=0, end_frame=38, start_s=0, end_s=38/24)]
    assert _split_opening_wipe(shots, frames, 24, 12) == shots


def test_close_up_survives_short_detection_gap_at_cut_only():
    lead = (0, 1.2, "single_face", [7], "one_face")
    tail = (1.2, 1.3, "blur_fit", [], "no_face")
    assert _absorb_short_runs([lead, tail], 2, 1.3) == [(0, 1.3, "single_face", [7], "one_face")]
    for duration, reason in [(3, "no_face"), (1.3, "preserve_scene"), (1.3, "explicit_fit")]:
        tail = (1.2, duration, "blur_fit", [], reason)
        assert _absorb_short_runs([lead, tail], 2, duration)[0][2] == "blur_fit"


def test_slim_worker_finds_cut_without_full_decode(tmp_path, monkeypatch):
    import cv2
    from framing import s2_shots

    frames = wipe() + [wipe()[-1]] * 120

    class Capture:
        index = 0
        released = False

        def get(self, prop):
            return {cv2.CAP_PROP_FPS: 24, cv2.CAP_PROP_FRAME_COUNT: len(frames)}[prop]

        def read(self):
            self.index += 1
            return True, cv2.cvtColor(frames[self.index-1], cv2.COLOR_GRAY2BGR)

        def release(self):
            self.released = True

    cap = Capture()
    monkeypatch.setattr(cv2, "VideoCapture", lambda _: cap)
    monkeypatch.setattr(s2_shots, "SCENEDETECT_AVAILABLE", False)
    shots = s2_shots.detect_shots(tmp_path / "fixture.mp4", tmp_path, {})
    assert cap.released and cap.index == round(2.8 * 24)
    assert len(shots) == 2 and shots[-1]["end_frame"] == len(frames)
    assert json.loads((tmp_path / "shots.json").read_text())["shots"] == shots
