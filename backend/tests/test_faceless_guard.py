"""No provider, queue or production account is needed for these checks."""
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import wave

from fastapi import HTTPException
import pytest

from backend.routers import faceless_router as api
from backend import worker


def test_private_gate_does_not_grant_admin_override(monkeypatch):
    monkeypatch.setenv("FACELESS_BETA_GATE", "1")
    with pytest.raises(HTTPException) as error:
        api._require_faceless_access(SimpleNamespace(email="other@example.org", is_admin=True))
    assert error.value.status_code == 403


def test_preview_batch_commits_before_provider_and_denies_overflow(monkeypatch):
    from backend.database import session as db
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.scalar.side_effect = [36, None]
    monkeypatch.setattr(db, "async_session", lambda: session)
    user = SimpleNamespace(auth_user_id="fixture")
    asyncio.run(api._claim_preview(user, 6))
    assert session.scalar.await_args.args[1] == {"owner": "fixture", "units": 6}
    with pytest.raises(HTTPException) as denied:
        asyncio.run(api._claim_preview(user, 1))
    assert denied.value.status_code == 429
    session.commit.assert_awaited_once()


def test_cloud_cards_encode_video_and_thumbnail(tmp_path: Path):
    import shutil
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg unavailable")
    audio = tmp_path / "test.wav"
    with wave.open(str(audio), "wb") as stream:
        stream.setparams((1, 2, 44100, 0, "NONE", ""))
        stream.writeframes(bytes(44100 * 2 * 2))
    video, thumbnail = worker._render_faceless_2d_video(
        {"beats": [{"text": "Lights go out"}, {"text": "The boat arrives"}]},
        [], audio, 2, tmp_path,
    )
    assert b"ftyp" in video.read_bytes()[:20]
    assert thumbnail.read_bytes().startswith(b"\xff\xd8")
