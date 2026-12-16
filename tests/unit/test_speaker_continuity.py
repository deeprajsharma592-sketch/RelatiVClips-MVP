import numpy as np
import pytest

from framing import s3_faces, s4_speech, vision


def track(values, first=0, shot=0):
    samples = [{"t": (first + i) / 10, "mar": value or 0, "bridge": value is None}
               for i, value in enumerate(values)]
    return {"panel_label": "P1", "shot_id": shot, "samples": samples,
            "start_s": samples[0]["t"], "end_s": samples[-1]["t"]}


def speakers(monkeypatch, tmp_path, tracks, lag=0, turns=()):
    monkeypatch.setattr(s4_speech, "run_silero_vad", lambda **args: np.ones(12))
    monkeypatch.setattr(s4_speech, "estimate_av_offset", lambda **args: lag)
    result = s4_speech.attribute_speech_pipeline(None, tracks, 12, 10, tmp_path, {}, turns)
    return [frame["speaker"] for frame in result["frames"]]


def test_no_interpolation_across_missing_detection(monkeypatch, tmp_path):
    face = track([0.01] * 5 + [None] + [0.2] * 6)
    assert speakers(monkeypatch, tmp_path, [face]) == ["offscreen"] * 12


def test_placeholder_motion_and_reacquisition_are_not_speech(monkeypatch, tmp_path):
    face = track([0, .05, .05, .05, None, .2] + [.05] * 6)
    for sample in face["samples"]:
        sample["mouth"] = sample["mar"]
    assert speakers(monkeypatch, tmp_path, [face]) == ["offscreen"] * 12


@pytest.mark.parametrize("turns", [(), [(0, 1.2, "speaker")]])
def test_bridge_breaks_hold_and_diarization(monkeypatch, tmp_path, turns):
    face = track([0, .2, 0, None] + [.2, 0] * 4)
    labels = speakers(monkeypatch, tmp_path, [face], turns=turns)
    assert labels[2:5] == ["P1", "offscreen", "P1"]


@pytest.mark.parametrize("lag", [-100, 0, 100])
def test_reused_panel_cannot_inherit_voice(monkeypatch, tmp_path, lag):
    moving = track([0, .2, 0])
    static = track([.05] * 9, first=3, shot=1)
    labels = speakers(monkeypatch, tmp_path, [moving, static], lag=lag)
    assert "P1" in labels[:3]
    assert labels[3:] == ["offscreen"] * 9


def test_cache_respects_tracker_and_shot_identity(monkeypatch, tmp_path):
    video = tmp_path / "fixture.mp4"
    video.write_bytes(b"fixture")
    calls = []

    def detect(*args):
        calls.append(True)
        return {"tracks": []}

    monkeypatch.setattr(vision, "detect_and_track", detect)
    for shot, gate in [(0, .1), (0, .1), (0, .2), (1, .2)]:
        s3_faces.detect_and_track_faces(video, [{"shot_id": shot}], tmp_path,
                                        {"faces": {"center_gate_frac": gate}})
    assert len(calls) == 3


def test_offline_rms_fallback_preserves_silence(monkeypatch, tmp_path):
    from scipy.io import wavfile

    monkeypatch.setattr(s4_speech, "torch", None)
    wav = tmp_path / "speech.wav"
    audio = np.zeros(16000, dtype=np.int16)
    audio[3200:9600] = 8000
    wavfile.write(wav, 16000, audio)
    mask = s4_speech.run_silero_vad(wav, 10, 10)
    assert mask.tolist() == [0, 0, 1, 1, 1, 1, 0, 0, 0, 0]
