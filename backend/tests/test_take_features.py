"""Deterministic text/audio feature tests for take selection v2."""

from __future__ import annotations

import math
import wave

import pytest

from backend.pipeline import take_features
from backend.pipeline.take_features import (
    audio_features_from_samples,
    extract_audio_features,
    extract_text_features,
    normalize_token,
    relative_rank_penalties,
)


def _w(word, start=0.0, end=0.25, **extra):
    return {"word": word, "start": start, "end": end, **extra}


def test_normalize_token_unicode_possessive_and_punctuation():
    assert normalize_token("Hello,") == "hello"
    assert normalize_token("Siddharth's") == "siddharth"
    assert normalize_token("Deepraj\u2019s") == "deepraj"
    assert normalize_token("Caf\u00e9!") == "caf\u00e9"
    assert normalize_token("\u4f60\u597d\u3002") == "\u4f60\u597d"
    assert normalize_token("...") == ""


def test_text_features_count_fillers_stutters_pauses_asr_and_clean_take():
    words = [
        _w("um", 0.0, 0.2, probability=0.99),
        _w("I", 0.3, 0.4, probability=0.98),
        _w("I", 0.4, 0.5, probability=0.15),  # repeated function word is a stutter
        _w("think", 0.6, 0.8, probability=0.97),
        _w("we", 1.6, 1.7, probability=0.96),  # 0.8s internal pause
        _w("should", 1.8, 2.0, probability=0.42),
        _w("finish.", 2.1, 2.4, probability=0.95),
    ]
    feat = extract_text_features(words)
    assert feat["word_count"] == 7
    assert feat["content_word_count"] == 6  # "um" removed; "I" is content here
    assert feat["distinct_content_word_count"] == 5
    assert feat["filler_count"] == 1
    assert feat["fillers"] == 1
    assert feat["stutter_count"] == 1
    assert feat["stutters"] == 1
    assert feat["internal_long_pauses"] == 1
    assert feat["internal_long_pause_s"] == pytest.approx(0.8, abs=0.03)
    assert feat["duration_s"] == pytest.approx(2.4)
    assert feat["speech_rate_wps"] == pytest.approx(7 / 2.4, abs=0.01)
    assert feat["asr_conf_mean"] == pytest.approx(5.42 / 7, abs=0.001)
    assert feat["asr_conf_low_ratio"] == pytest.approx(2 / 7, abs=0.01)
    assert feat["terminal_punctuation"] is True
    assert feat["ends_cleanly"] is True

    clean = extract_text_features([_w("one", 0, .2), _w("two", .2, .4), _w("three.", .4, .6)])
    assert clean["filler_count"] == 0
    assert clean["stutter_count"] == 0
    assert clean["asr_conf_mean"] is None
    assert clean["asr_conf_low_ratio"] is None
    assert clean["ends_cleanly"] is True


def test_text_features_abab_restart_incomplete_and_missing_confidence():
    words = [
        _w("we", 0.0, 0.2),
        _w("should", 0.2, 0.4),
        _w("we", 0.5, 0.7),
        _w("should", 0.7, 0.9),
        _w("finish", 0.9, 1.2),
    ]
    feat = extract_text_features(words, incomplete=True)
    assert feat["stutter_count"] >= 1
    assert feat["incomplete"] is True
    assert feat["terminal_punctuation"] is False
    assert feat["ends_cleanly"] is False
    # Confidence > 1 is treated as a percentage, malformed values ignored.
    pct = extract_text_features([
        _w("go", 0, .2, probability=90),
        _w("now", .2, .4, confidence="bad"),
    ])
    assert pct["asr_conf_mean"] == pytest.approx(0.9)
    assert pct["asr_conf_low_ratio"] == 0.0


def test_text_features_unicode_and_punctuation_only_tokens():
    words = [
        _w("\u4f60\u597d", 0, .2),
        _w("\u4e16\u754c", .2, .4),
        _w("\u3002", .4, .4),
    ]
    feat = extract_text_features(words)
    assert feat["word_count"] == 3
    assert feat["content_word_count"] == 2  # punctuation-only token has no norm
    assert feat["terminal_punctuation"] is True
    # Empty input is tolerated.
    empty = extract_text_features([])
    assert empty["word_count"] == 0
    assert empty["duration_s"] == 0.0


def _sine_wav(path, seconds=1.0, freq=440.0, rate=16000):
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        frames = bytearray()
        for i in range(int(seconds * rate)):
            sample = int(0.35 * 32767 * math.sin(2 * math.pi * freq * i / rate))
            frames += int(sample).to_bytes(2, "little", signed=True)
        handle.writeframes(bytes(frames))


@pytest.mark.parametrize("kind", ["sine", "noise", "silence", "clipped", "constant"])
def test_audio_features_on_synthetic_samples(kind):
    np = pytest.importorskip("numpy")
    rate = 16000
    seconds = 1.0
    rng = np.random.default_rng(7)
    count = int(rate * seconds)
    if kind == "sine":
        # Silence followed by tone gives a real noise floor and active speech.
        samples = np.zeros(count, dtype=np.float32)
        tail = count - int(rate * 0.4)
        t = np.arange(tail) / rate
        samples[int(rate * 0.4):] = 0.3 * np.sin(2 * np.pi * 437 * t)
    elif kind == "noise":
        samples = 0.2 * rng.standard_normal(count)
    elif kind == "silence":
        samples = np.zeros(count, dtype=np.float32)
    elif kind == "clipped":
        samples = np.sign(np.sin(2 * np.pi * 220 * np.arange(count) / rate)) * 1.2
    else:
        samples = np.full(count, 0.25, dtype=np.float32)

    feat = audio_features_from_samples(samples, sample_rate=rate)
    assert feat is not None
    for key in (
        "clip_ratio",
        "rms_dbfs_median",
        "energy_cv",
        "noise_floor_dbfs",
        "snr_est_db",
        "speech_active_ratio",
    ):
        assert key in feat
        assert math.isfinite(feat[key])
    if kind == "clipped":
        assert feat["clip_ratio"] > 0.5
    else:
        assert feat["clip_ratio"] == 0.0
    if kind == "silence":
        assert feat["rms_dbfs_median"] < -100
        assert feat["energy_cv"] == 0.0
    if kind == "sine":
        assert feat["energy_cv"] > 0.0
        assert feat["speech_active_ratio"] > 0.0
        assert feat["snr_est_db"] > 0.0
        assert feat["rms_dbfs_median"] < 0


def test_audio_features_decode_wav_and_fail_open(tmp_path):
    pytest.importorskip("numpy")
    wav = tmp_path / "tone.wav"
    _sine_wav(wav, seconds=1.0)
    decoded = take_features._decode_audio_slice(wav, 0.0, 0.5)
    assert decoded is not None and len(decoded) > 1000
    feat = extract_audio_features(str(wav), 0.0, 0.5)
    assert feat is not None
    assert feat["rms_dbfs_median"] < 0
    # Slice decoding and invalid ranges fail open.
    assert extract_audio_features(str(wav), 0.2, 0.4) is not None
    assert extract_audio_features(str(tmp_path / "missing.wav")) is None
    assert extract_audio_features(str(wav), 0.5, 0.5) is None
    assert audio_features_from_samples([], sample_rate=16000) is None


def test_relative_rank_penalties_direction_ties_and_missing():
    assert relative_rank_penalties([10.0, 5.0, 0.0]) == [0.0, 0.5, 1.0]
    assert relative_rank_penalties([10.0, 5.0, 0.0], higher_is_better=False) == [1.0, 0.5, 0.0]
    assert relative_rank_penalties([4.0, 4.0, None, 4.0]) == [0.0, 0.0, 0.0, 0.0]
    assert relative_rank_penalties([2.0, 2.0, 4.0], higher_is_better=False) == [0.0, 0.0, 1.0]
    assert relative_rank_penalties([1.0]) == [0.0]
    assert relative_rank_penalties([None, None]) == [0.0, 0.0]
    assert relative_rank_penalties([25.0, 25.4], min_spread=1.0) == [0.0, 0.0]
    assert relative_rank_penalties([25.0, 27.0], min_spread=1.0) == [1.0, 0.0]
