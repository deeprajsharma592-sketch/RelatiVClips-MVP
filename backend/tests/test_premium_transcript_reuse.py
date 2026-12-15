"""Offline coverage for paid transcription reuse and same-job polling."""
import functools
import json
import os
import time
import wave
from unittest.mock import Mock

import httpx
import pytest

from backend.pipeline import transcript_fetcher as fetcher
from backend.services import transcription as service


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setenv("PIPELINE_ROLE", "premium")
    monkeypatch.setenv("RUNPOD_API_KEY", "private-key")
    monkeypatch.setenv("RUNPOD_WHISPER_ENDPOINT_ID", "test-endpoint")
    monkeypatch.setenv("PREMIUM_YOUTUBE_TRANSCRIPT_CACHE", "1")
    monkeypatch.setattr(service.config, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(fetcher, "TEMP_DIR", tmp_path)
    path = tmp_path / "source.wav"
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", ""))
        audio.writeframes(bytes(32000))
    monkeypatch.setattr(fetcher, "_residential_audio_fallback", lambda *_: str(path))
    kickoff = Mock(return_value="job")
    monkeypatch.setattr(service.RunPodWhisperProvider, "_kickoff", kickoff)
    monkeypatch.setattr(service.RunPodWhisperProvider, "_poll", Mock(return_value={
        "status": "COMPLETED", "output": {"segments": [
            {"start": 0, "end": 1, "text": "hello"},
        ]},
    }))
    return path, kickoff


def run_source(task="first-task", url="https://youtu.be/abcdefghijk"):
    path = fetcher._download_audio(url, task, print)
    return fetcher._try_whisper_transcript(path, task, print)


def test_reuse_only_for_verified_downloads(source, monkeypatch):
    path, kickoff = source
    first = run_source()
    entry = next(path.parent.glob("*/*.json"))
    assert entry.stat().st_mode & 0o077 == entry.parent.stat().st_mode & 0o077 == 0
    assert all(secret not in entry.read_text() for secret in ("first-task", "private-key", "audio_base64"))
    assert run_source("another") == {**first, "task_id": "another"}
    assert kickoff.call_count == 1
    assert fetcher._try_whisper_transcript(str(path), "upload", print)
    assert run_source(url="https://youtube.com.example.org/watch?v=abcdefghijk")
    monkeypatch.delenv("PREMIUM_YOUTUBE_TRANSCRIPT_CACHE")
    assert run_source()
    assert kickoff.call_count == 4


def test_replacement_worker_resumes_existing_runpod_job(source, monkeypatch):
    path, kickoff = source
    monkeypatch.delenv("PREMIUM_YOUTUBE_TRANSCRIPT_CACHE")
    checkpoint = Mock(return_value="previous-remote-id")
    monkeypatch.setattr(service, "_checkpoint", checkpoint)
    assert run_source()
    assert len(checkpoint.call_args.args[0]) == 64
    kickoff.assert_not_called()
    service.RunPodWhisperProvider._poll.assert_called_once_with("previous-remote-id")


def test_digest_settings_and_eviction(source, monkeypatch):
    path, kickoff = source
    monkeypatch.setattr(service, "_CACHE_ENTRIES", 2)
    monkeypatch.setenv("RUNPOD_WHISPER_MODEL", "turbo")
    assert run_source()
    path.write_bytes(path.read_bytes()[:-1] + b"x")
    assert run_source()
    monkeypatch.setenv("RUNPOD_WHISPER_MODEL", "large")
    assert run_source()
    assert kickoff.call_count == 3
    assert len(list(path.parent.glob("*/*.json"))) == 2


@pytest.mark.parametrize("damage", ["json", "duration", "order", "expired", "oversize", "symlink"])
def test_invalid_cache_is_a_miss(source, damage, monkeypatch):
    path, kickoff = source
    assert run_source()
    entry = next(path.parent.glob("*/*.json"))
    original = entry.read_bytes()
    if damage == "json":
        entry.write_text("{")
    elif damage == "expired":
        old = time.time() - service._CACHE_TTL - 1
        os.utime(entry, (old, old))
    elif damage == "oversize":
        monkeypatch.setattr(service, "_CACHE_BYTES", 10)
    elif damage == "symlink":
        target = path.parent / "target"
        entry.rename(target)
        entry.symlink_to(target)
    else:
        data = json.loads(original)
        data["output"]["segments"][0]["end"] = 20 if damage == "duration" else -1
        entry.write_text(json.dumps(data))
    assert run_source()["duration_s"] == 1
    assert kickoff.call_count == 2
    if damage == "symlink":
        assert target.read_bytes() == original


@pytest.mark.parametrize("exhaust", [False, True])
def test_transient_errors_retry_only_status(tmp_path, monkeypatch, exhaust):
    calls = []
    metrics = Mock()
    monkeypatch.setattr(service, "record_ms", metrics)
    monkeypatch.setenv("PIPELINE_ROLE", "premium")
    monkeypatch.setattr(service, "_audio_duration", lambda _: 2)
    monkeypatch.setattr(service.time, "sleep", lambda _: None)
    path = tmp_path / "test.wav"
    path.write_bytes(b"test")

    def handle(request):
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(200, json={"id": "job-123"})
        if len(calls) == 2:
            raise httpx.ReadTimeout("timeout")
        if exhaust or len(calls) == 3:
            return httpx.Response(503)
        return httpx.Response(200, json={
            "status": "COMPLETED", "delayTime": 0, "executionTime": 241,
            "output": {"segments": [{"start": 0, "end": 1, "text": "ok"}]},
        })

    monkeypatch.setattr(httpx, "Client", functools.partial(httpx.Client, transport=httpx.MockTransport(handle)))
    provider = service.RunPodWhisperProvider("key", "endpoint")
    if exhaust:
        with pytest.raises(RuntimeError, match="retries exhausted"):
            provider.transcribe(str(path), "task")
        metrics.assert_not_called()
    else:
        assert provider.transcribe(str(path), "task")["segments"]
        assert [call.args for call in metrics.call_args_list] == [
            ("runpod_queue", 0), ("runpod_execution", 241),
        ]
    assert calls == [("POST", "/v2/endpoint/run")] + [
        ("GET", "/v2/endpoint/status/job-123")
    ] * (4 if exhaust else 3)
