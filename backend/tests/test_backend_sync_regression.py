from types import SimpleNamespace
from unittest.mock import AsyncMock
import sys

import pytest


@pytest.mark.asyncio
async def test_empty_moments_fail_instead_of_reporting_success(monkeypatch):
    from backend.pipeline import moment_detector
    from backend.routers.youtube_router import run_youtube_orchestrator

    monkeypatch.setattr(moment_detector, "detect_moments", lambda **_: ([], {}))
    with pytest.raises(RuntimeError, match="No usable speech"):
        await run_youtube_orchestrator("test", "https://youtu.be/test", lambda *a, **k: None)


@pytest.mark.asyncio
@pytest.mark.parametrize("stage,expected", [
    ("download", "couldn't download the audio"),
    ("transcription", "couldn't transcribe"),
    ("silence", "No usable speech"),
])
async def test_failed_youtube_task_reports_stage_without_traceback(monkeypatch, stage, expected):
    from backend.pipeline import moment_detector, transcript_fetcher
    from backend.routers import youtube_router

    monkeypatch.setattr(youtube_router, "PIPELINE_VERSION", 2)
    monkeypatch.setattr(moment_detector, "_try_ytdlp_transcript", lambda *args: None)
    monkeypatch.setattr(moment_detector, "_try_monid_transcript", lambda *args: None)
    audio = None if stage == "download" else "test.wav"
    transcript = None if stage == "transcription" else {"segments": []}
    monkeypatch.setattr(moment_detector, "_download_audio", lambda *args: audio)
    monkeypatch.setattr(transcript_fetcher, "_try_whisper_transcript", lambda *args: transcript)
    updates = {}
    monkeypatch.setattr(youtube_router.task_store, "update_task", lambda task_id, **values: updates.update(values))
    monkeypatch.setattr(youtube_router.task_store, "try_promote_queued", lambda: None)
    messages = []
    await youtube_router.run_youtube_pipeline_async(
        "test", "https://youtu.be/test", lambda message, **kwargs: messages.append(message), is_remake=True,
    )
    assert updates["status"] == youtube_router.TaskStatus.FAILED
    assert expected in updates["error"]
    assert "raise RuntimeError" not in updates["error"]
    assert "Source analyzed" not in messages


def test_legacy_task_error_hides_only_appended_raise_line():
    from backend.utils.task_store import public_task_error

    assert public_task_error("No usable speech |         raise RuntimeError(") == "No usable speech"
    assert public_task_error("Audio | timeout") == "Audio | timeout"
    assert public_task_error(None) is None


@pytest.mark.parametrize("lazy_failure", [False, True])
def test_whisper_retries_cpu_when_cuda_inference_fails(monkeypatch, lazy_failure):
    from backend.pipeline import transcript_fetcher
    from backend.utils import vram_manager

    devices = []

    class Model:
        def __init__(self, name, device, compute_type):
            self.device = device
            devices.append(device)

        def transcribe(self, *args, **kwargs):
            def segments():
                if self.device == "cuda":
                    raise RuntimeError("Library libcublas.so.12 cannot be loaded")
                yield SimpleNamespace(start=0, end=1, text="Hello", words=[])

            if self.device == "cuda" and not lazy_failure:
                raise RuntimeError("Library libcublas.so.12 cannot be loaded")
            return segments(), SimpleNamespace(language="en")

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=Model))
    monkeypatch.setattr(vram_manager, "get_vram_usage", lambda: {"cuda_available": True})
    monkeypatch.setattr(vram_manager, "clear_gpu", lambda: None)
    result = transcript_fetcher._try_whisper_transcript("audio.wav", "test", lambda _: None)
    assert devices == ["cuda", "cpu"]
    assert result["segments"][0]["text"] == "Hello"


@pytest.mark.asyncio
async def test_status_recovers_from_database_and_sanitizes_paths(monkeypatch):
    from backend.main import app, task_store
    from httpx import ASGITransport, AsyncClient

    monkeypatch.setattr("backend.routers.auth_router.get_current_user", AsyncMock(return_value=SimpleNamespace(id="owner")))
    monkeypatch.setattr(task_store, "get_task_status", lambda _: None)
    recover = AsyncMock(return_value={
        "task_id": "persisted", "status": "complete", "progress": 100,
        "clips": [{"clip_id": "clip", "file_path": "/private/video.mp4"}],
    })
    monkeypatch.setattr(task_store, "get_persisted_status", recover)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/status/persisted")
    assert response.status_code == 200
    recover.assert_awaited_once_with("persisted", user_id="owner")
    clip = response.json()["clips"][0]
    assert "file_path" not in clip
    assert clip["download_url"] == "/download/clip"


@pytest.mark.asyncio
@pytest.mark.parametrize("db_error,expected", [(False, 404), (True, 503)])
async def test_status_distinguishes_missing_task_from_database_outage(monkeypatch, db_error, expected):
    from backend.main import app, task_store
    from httpx import ASGITransport, AsyncClient

    monkeypatch.setattr("backend.routers.auth_router.get_current_user", AsyncMock(return_value=SimpleNamespace(id="owner")))
    monkeypatch.setattr(task_store, "get_task_status", lambda _: None)
    monkeypatch.setattr(task_store, "get_persisted_status", AsyncMock(
        return_value=None, side_effect=RuntimeError("database unavailable") if db_error else None,
    ))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/status/missing")
    assert response.status_code == expected
