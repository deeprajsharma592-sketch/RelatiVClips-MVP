"""Guards that keep publishing and error responses from leaking internals."""

from __future__ import annotations

import pytest

from backend.services import social_publishing as sp
from backend.utils.public_errors import DEFAULT_MESSAGE, public_error


def test_public_error_keeps_actionable_message():
    assert public_error(ValueError("SOURCE_TOO_LONG: max 90 minutes")) == (
        "SOURCE_TOO_LONG: max 90 minutes"
    )


def test_public_error_drops_paths_and_sdk_internals():
    assert public_error(RuntimeError("/app/temp/x.mp4 missing")) == DEFAULT_MESSAGE
    assert public_error(RuntimeError("Traceback (most recent call last)")) == DEFAULT_MESSAGE
    assert public_error(RuntimeError("stripe.error.InvalidRequest")) == DEFAULT_MESSAGE


def test_publish_url_requires_https_and_allowlisted_host(monkeypatch):
    monkeypatch.setenv("R2_PUBLIC_URL", "https://pub-example.r2.dev")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("R2_ENDPOINT", raising=False)

    assert sp.is_allowed_publish_url("https://pub-example.r2.dev/clips/a.mp4")
    assert not sp.is_allowed_publish_url("http://pub-example.r2.dev/clips/a.mp4")
    assert not sp.is_allowed_publish_url("https://169.254.169.254/latest/meta-data")
    assert not sp.is_allowed_publish_url("https://evil.example/a.mp4")


@pytest.mark.asyncio
async def test_load_video_bytes_rejects_local_file_outside_outputs(monkeypatch, tmp_path):
    monkeypatch.setattr(sp, "OUTPUTS_DIR", tmp_path / "outputs")
    (tmp_path / "outputs").mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("nope")

    with pytest.raises(ValueError):
        await sp._load_video_bytes(str(secret))


@pytest.mark.asyncio
async def test_load_video_bytes_reads_rendered_clip(monkeypatch, tmp_path):
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    clip = outputs / "clip_1.mp4"
    clip.write_bytes(b"video-bytes")
    monkeypatch.setattr(sp, "OUTPUTS_DIR", outputs)

    assert await sp._load_video_bytes(str(clip)) == b"video-bytes"
