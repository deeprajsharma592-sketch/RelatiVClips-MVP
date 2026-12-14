"""Regression tests for distributed editor R2 remake, upload cleanup, and persisted status."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from backend.models import ProcessResponse, TaskStatus
from backend.routers import editor_router, local_router
from backend.utils.task_store import TaskStore


@pytest.mark.asyncio
async def test_editor_remake_hydrates_and_reuploads_r2_clip_in_api_mode(monkeypatch, tmp_path):
    monkeypatch.setenv("PIPELINE_ROLE", "api")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "test-key")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "test-secret")
    monkeypatch.setenv("R2_BUCKET", "relativ-private")
    monkeypatch.setenv("R2_ENDPOINT", "https://r2.example.invalid")
    monkeypatch.delenv("R2_PUBLIC_URL", raising=False)

    monkeypatch.setattr(editor_router, "TEMP_DIR", tmp_path / "temp")
    monkeypatch.setattr(editor_router, "OUTPUTS_DIR", tmp_path / "outputs")
    editor_router.TEMP_DIR.mkdir(parents=True, exist_ok=True)
    editor_router.OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    clip = SimpleNamespace(
        clip_id="clip-r2-1",
        task_id="task-r2-1",
        start=5.0,
        end=25.0,
        duration_s=20.0,
        caption="Hook",
        description="Clip desc",
        viral_title="Clip Title",
        hashtags="#shorts",
        file_path="",
        file_size_mb=1.2,
        storage_key="clips/task-r2-1/claim/clip-r2-1.mp4",
        storage_url="https://r2.example.invalid/old",
        thumb_storage_url="https://r2.example.invalid/old_thumb",
        caption_words=[],
        caption_style={},
        caption_layout=[],
    )
    user = SimpleNamespace(id="user-1", email="u@example.com", is_admin=False)
    session = AsyncMock()
    session.execute = AsyncMock(return_value=SimpleNamespace(first=lambda: (clip, SimpleNamespace(user_id="user-1"))))
    session.commit = AsyncMock()

    monkeypatch.setattr(
        editor_router,
        "reserve_for_job",
        AsyncMock(return_value=SimpleNamespace(task_id="remake-1")),
    )
    monkeypatch.setattr(editor_router, "settle_job", AsyncMock(return_value=95))

    def fake_materialize(target_clip, dest: Path) -> Path:
        assert target_clip.storage_key == "clips/task-r2-1/claim/clip-r2-1.mp4"
        dest.write_bytes(b"source-mp4-bytes")
        return dest

    def fake_rough_cut(src: Path, kept, rough: Path) -> Path:
        assert src.read_bytes() == b"source-mp4-bytes"
        rough.write_bytes(b"rough-mp4")
        return rough

    def fake_render(rough: Path, output: Path, ass_path: Path, layout: str) -> None:
        output.write_bytes(b"remade-mp4-bytes")

    def fake_thumb(cmd: list[str], *, timeout: int = 45) -> None:
        Path(cmd[-1]).write_bytes(b"remade-jpg")

    uploads = []

    def fake_upload(local_path: Path, key: str, *, content_type: str = "", client=None) -> str:
        uploads.append((key, content_type, local_path.read_bytes()))
        return f"https://signed.example.invalid/{key}?X-Amz-Signature=ok"

    monkeypatch.setattr(editor_router, "_materialize_source_clip", fake_materialize)
    monkeypatch.setattr(editor_router, "_make_rough_cut", fake_rough_cut)
    monkeypatch.setattr(editor_router, "_render", fake_render)
    monkeypatch.setattr(editor_router, "_run", fake_thumb)
    monkeypatch.setattr(editor_router, "upload_file", fake_upload)
    monkeypatch.setattr(editor_router, "build_ass", lambda *_args, **_kw: {"style": {}, "layout": []})

    payload = editor_router.ClipRemakeRequest(
        start=0.0,
        end=10.0,
        caption_style=editor_router.CaptionStylePayload(),
        words=[editor_router.WordEdit(w="Hello", start=0.2, end=0.6)],
    )
    res = await editor_router.remake_clip("clip-r2-1", payload, user=user, session=session)

    assert res["status"] == "complete"
    assert len(uploads) == 2
    assert uploads[0][0].startswith("clips/task-r2-1/remake/clip-r2-1_")
    assert uploads[0][0].endswith(".mp4")
    assert uploads[1][0].endswith("_thumb.jpg")
    assert clip.file_path == ""
    assert clip.storage_key == uploads[0][0]
    assert "X-Amz-Signature=ok" in (clip.storage_url or "")
    assert "X-Amz-Signature=ok" in (clip.thumb_storage_url or "")
    assert list((editor_router.TEMP_DIR / "editor").iterdir()) == []
    assert list(editor_router.OUTPUTS_DIR.iterdir()) == []


@pytest.mark.asyncio
async def test_local_upload_unlinks_staged_source_file_in_api_mode(monkeypatch, tmp_path):
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()
    sample = uploads_dir / "u1_source-1.mp4"
    sample.write_bytes(b"video-data")

    monkeypatch.setattr(local_router, "TEMP_DIR", tmp_path)
    monkeypatch.setattr("backend.pipeline.ingestion.get_video_duration", lambda _p: 30.0)
    monkeypatch.setattr(local_router, "_create_source_thumbnail", lambda *_args: None)

    from backend.services import dispatch, worker_media

    monkeypatch.setenv("PIPELINE_ROLE", "api")
    monkeypatch.setattr(worker_media, "stage_source", lambda tid, path: f"sources/{tid}/source.mp4")

    admitted_ids = []

    async def fake_admit(session, user_id, **kwargs):
        admitted_ids.append(kwargs["task_id"])
        return ProcessResponse(task_id=kwargs["task_id"], status=TaskStatus.QUEUED)

    monkeypatch.setattr(dispatch, "admit", fake_admit)

    session = AsyncMock()
    user = SimpleNamespace(
        id="u1",
        email="u@example.com",
        is_admin=False,
        plan_tier="free",
        polar_subscription_status=None,
        polar_cancel_at_period_end=False,
    )
    req = local_router.LocalProcessRequest(file_path=str(sample), idempotency_key="k1")
    resp = await local_router.process_local_video(req, user=user, session=session)
    assert resp.task_id == admitted_ids[0]
    assert not sample.exists()

    sample2 = uploads_dir / "u1_source-2.mp4"
    sample2.write_bytes(b"video-data-2")
    monkeypatch.setattr(
        dispatch,
        "admit",
        AsyncMock(return_value=ProcessResponse(task_id="existing-task-id", status=TaskStatus.QUEUED)),
    )
    discarded = []
    monkeypatch.setattr(
        local_router,
        "_discard_duplicate_source",
        AsyncMock(side_effect=lambda tid, key: discarded.append((tid, key))),
    )
    req2 = local_router.LocalProcessRequest(file_path=str(sample2), idempotency_key="k1")
    resp2 = await local_router.process_local_video(req2, user=user, session=session)
    assert resp2.task_id == "existing-task-id"
    assert len(discarded) == 1
    assert not sample2.exists()


@pytest.mark.asyncio
async def test_persisted_status_combines_pooled_worker_fields_and_estimates():
    store = TaskStore()
    fake_task = SimpleNamespace(
        task_id="task-pool-1",
        user_id="user-1",
        worker_pool="premium",
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        status=TaskStatus.QUEUED.value,
        current_step="Queued",
        progress=0,
        step_number=0,
        step_name="Queued",
        error="Download failed |     raise RuntimeError(",
        created_at=datetime.utcnow() - timedelta(seconds=30),
        clips_requested=2,
        clips_selected=None,
    )
    session_cm = AsyncMock()
    session_obj = AsyncMock()
    session_obj.scalar = AsyncMock(return_value=2)
    session_cm.__aenter__.return_value = session_obj
    session_cm.__aexit__.return_value = False

    with (
        patch("backend.database.session.async_session", return_value=session_cm),
        patch("backend.database.repository.TaskRepository.get", AsyncMock(return_value=fake_task)),
    ):
        status = await store.get_persisted_status("task-pool-1", user_id="user-1")
        denied = await store.get_persisted_status("task-pool-1", user_id="other-user")

    assert denied is None
    assert status is not None
    assert status["queue_position"] == 2
    assert status["total_steps"] == 9
    assert status["source_thumbnail_url"] == "https://img.youtube.com/vi/dQw4w9WgXcQ/hqdefault.jpg"
    assert status["time_estimate_seconds"] >= 2 * (420 + 70 * 2)
    assert status["time_estimate_total_seconds"] >= status["time_estimate_seconds"]
    assert status["error"] == "Download failed"
