"""Protect caption timing at the external GPU provider boundary (no API calls)."""

import pytest

from backend.services.transcription import RunPodWhisperProvider


def normalize(output):
    provider = RunPodWhisperProvider(api_key="test", endpoint_id="test")
    return provider._result_to_transcript({"output": output}, "job-test")


def test_preserves_word_timing_and_output_language():
    words = [{"word": " Hello", "start": 1.1, "end": 1.6}]
    result = normalize({"language": "hi", "segments": [
        {"start": 1, "end": 2, "text": " Hello ", "words": words},
    ]})
    assert result["segments"][0]["words"] == words
    assert result["segments"][0]["text"] == "Hello"
    assert result["language"] == "hi"
    assert result["duration_s"] == 2


@pytest.mark.parametrize("output", ["hello", {"text": "hello"}, {}, None, {"segments": []}])
def test_untimed_output_never_becomes_success(output):
    with pytest.raises(ValueError):
        normalize(output)


@pytest.mark.parametrize("start,end", [
    (0, 0), (2, 1), (-1, 1), (float("nan"), 2), (0, float("inf")),
    (None, 2), (True, 2), ("invalid", 2),
])
def test_rejects_invalid_intervals(start, end):
    with pytest.raises(ValueError):
        normalize({"segments": [{"start": start, "end": end, "text": "hello"}]})


def test_rejects_words_outside_segment():
    with pytest.raises(ValueError, match="outside"):
        normalize({"segments": [{"start": 0, "end": 1, "text": "hello", "words": [
            {"word": "hello", "start": 0, "end": 10},
        ]}]})


def test_rejects_unordered_segments():
    with pytest.raises(ValueError, match="unordered"):
        normalize({"segments": [
            {"start": 5, "end": 6, "text": "later"},
            {"start": 1, "end": 2, "text": "earlier"},
        ]})


def test_segment_timing_without_words_is_supported():
    result = normalize({"segments": [{"start": 0, "end": 2, "text": "hello"}]})
    assert result["segments"] == [{"start": 0.0, "end": 2.0, "text": "hello"}]
