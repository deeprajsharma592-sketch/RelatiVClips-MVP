"""Monid free-fallback client: mapping, gating, and failure modes."""
from __future__ import annotations

import json

import pytest

from backend.services import monid_client


class FakeResponse:
    def __init__(self, status_code: int, body: dict | None = None):
        self.status_code = status_code
        self._body = body or {}

    def json(self):
        return self._body


class FakeClient:
    calls: list[tuple[str, dict, dict]] = []
    response = FakeResponse(200, {})

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, json=None, headers=None):
        FakeClient.calls.append((url, json or {}, headers or {}))
        return FakeClient.response


@pytest.fixture(autouse=True)
def monid_env(monkeypatch):
    monkeypatch.setenv("MONID_ENABLED", "1")
    monkeypatch.setenv("MONID_API_KEY", "monid_test_key")
    FakeClient.calls = []
    FakeClient.response = FakeResponse(200, {})
    monkeypatch.setattr(monid_client.httpx, "Client", FakeClient)


def _completed(output: dict) -> FakeResponse:
    return FakeResponse(200, {"status": "COMPLETED", "output": output})


def test_disabled_makes_no_call(monkeypatch):
    monkeypatch.setenv("MONID_ENABLED", "0")
    assert monid_client.monid_enabled() is False
    assert monid_client.run_free("/free/youtube/video", {"video": "WJyEaIspWks"}) is None
    assert FakeClient.calls == []


def test_refuses_paid_endpoints():
    assert monid_client.run_free("/tiktok/search", {"query": "x"}) is None
    assert FakeClient.calls == []


def test_transcript_mapping_and_quality():
    FakeClient.response = _completed(
        {
            "language": "en",
            "segments": [
                {"startMs": 0, "durationMs": 2000, "text": "Hello   world"},
                {"startMs": 2000, "durationMs": 2500, "text": "This is a test"},
                {"startMs": 4500, "durationMs": 2000, "text": "of the fallback"},
            ],
        }
    )
    transcript = monid_client.youtube_transcript("https://youtu.be/WJyEaIspWks")
    assert transcript["source"] == "monid"
    assert transcript["language"] == "en"
    assert transcript["segments"][0] == {"start": 0.0, "end": 2.0, "text": "Hello world"}
    assert transcript["segments"][1]["start"] == 2.0
    # Only 9 words -> below the word floor, must be rejected.
    assert monid_client.transcript_quality(transcript) is False
    url, payload, headers = FakeClient.calls[0]
    assert payload["endpoint"] == "/free/youtube/transcript"
    assert payload["input"]["body"]["video"] == "WJyEaIspWks"
    assert headers["Authorization"].startswith("Bearer ")


def test_quality_accepts_realistic_transcript():
    segments = [
        {"start": i * 2.0, "end": i * 2.0 + 1.8, "text": f"word number {i} in a longer sentence here"}
        for i in range(40)
    ]
    transcript = {"segments": segments, "language": "en", "duration_s": 80.0}
    assert monid_client.transcript_quality(transcript) is True


def test_quality_rejects_non_monotonic():
    transcript = {
        "segments": [
            {"start": 5.0, "end": 4.0, "text": "a word " * 40},
            {"start": 1.0, "end": 2.0, "text": "backwards"},
        ],
        "language": "en",
    }
    assert monid_client.transcript_quality(transcript) is False


def test_metadata_mapping():
    FakeClient.response = _completed(
        {
            "title": "How I Got an Internship",
            "durationSeconds": 632,
            "channel": {"name": "Zack vlogs"},
        }
    )
    meta = monid_client.youtube_metadata("WJyEaIspWks")
    assert meta == {
        "title": "How I Got an Internship",
        "duration_s": 632.0,
        "channel": "Zack vlogs",
        "source": "monid",
    }


def test_http_failure_returns_none():
    FakeClient.response = FakeResponse(500, {"error": "boom"})
    assert monid_client.run_free("/free/youtube/video", {"video": "WJyEaIspWks"}) is None


def test_video_id_extraction():
    for value in (
        "WJyEaIspWks",
        "https://www.youtube.com/watch?v=WJyEaIspWks",
        "https://youtu.be/WJyEaIspWks",
        "https://youtube.com/shorts/WJyEaIspWks",
    ):
        assert monid_client._extract_video_id(value) == "WJyEaIspWks"
    assert monid_client._extract_video_id("not a video") is None
