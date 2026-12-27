"""Persistence and API-surface coverage for take selection v2 (offline)."""

from __future__ import annotations

import asyncio
import inspect
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from backend.database.models import ClipModel, UserModel
from backend.pipeline import renderer
from backend.routers import edit_router
from backend.services import worker_media
from backend.utils.task_store import TaskStore, task_store


SUMMARY = {
    "version": "1",
    "mode": "active",
    "llm_used": True,
    "groups": [{
        "id": "g1",
        "block_id": None,
        "takes": [
            {"id": "t1", "first_word": 0, "last_word": 6, "start": 0.0,
             "end": 1.8, "text": "we should finish the final report today.",
             "incomplete": False, "penalty": 0.0, "features": {"fillers": 0}},
            {"id": "t2", "first_word": 7, "last_word": 14, "start": 2.7,
             "end": 4.5, "text": "we should finish the final report today.",
             "incomplete": False, "penalty": 0.6, "features": {"fillers": 1}},
        ],
        "action": "keep_one",
        "kept": "t1",
        "source": "llm",
        "reason_code": "cleaner_delivery",
    }],
    "stats": {
        "groups": 1, "kept_one": 1, "kept_all": 0,
        "dropped_words": 8, "dropped_s": 1.8, "fallback_groups": 0,
    },
}


def test_clip_model_and_session_migration_include_take_selection():
    from backend.database import session as db_session

    columns = {column.name for column in ClipModel.__table__.columns}
    assert "take_selection" in columns

    source = inspect.getsource(db_session.init_db)
    statement = "ALTER TABLE clips ADD COLUMN IF NOT EXISTS take_selection JSONB"
    assert statement in source
    assert source.count(statement) == 1


def test_build_clip_rows_preserves_take_selection_and_clip_model_accepts_it():
    row = TaskStore._build_clip_rows("task-1", [{
        "clip_id": "clip-1",
        "start": 0.0,
        "end": 2.0,
        "duration_s": 2.0,
        "viral_title": "Take",
        "take_selection": SUMMARY,
    }])[0]
    assert row["take_selection"] == SUMMARY
    model = ClipModel(**row)
    assert model.take_selection == SUMMARY

    row_without = TaskStore._build_clip_rows("task-1", [{"clip_id": "clip-2"}])[0]
    assert row_without["take_selection"] is None


def test_stage_clips_portable_metadata_preserves_bounded_summary(tmp_path, monkeypatch):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video-bytes")

    cfg = {"public_url": None}
    monkeypatch.setattr(worker_media, "_config", lambda task_id, source=False: cfg)
    monkeypatch.setattr(
        worker_media.storage, "_resolve_local_clip_files", lambda clip: (video, None)
    )

    @contextmanager
    def fake_client():
        yield object()

    monkeypatch.setattr(worker_media, "_client", fake_client)
    monkeypatch.setattr(worker_media.storage, "enforce_r2_storage_budget",
                        lambda *args, **kwargs: True)
    monkeypatch.setattr(worker_media.storage, "_sha256_and_size",
                        lambda path: ("a" * 64, path.stat().st_size))
    monkeypatch.setattr(worker_media, "_put", lambda *args, **kwargs: None)
    monkeypatch.setattr(worker_media, "_verify", lambda *args, **kwargs: None)

    clip = {
        "clip_id": "clip-1",
        "start": 0.0,
        "end": 2.0,
        "duration_s": 2.0,
        "file_path": str(video),
        "viral_title": "Take",
        "take_selection": SUMMARY,
        "edit_document": {"duration": 2.0},
    }
    rows = worker_media.stage_clips("task-1", "claim-token", [clip])
    assert len(rows) == 1
    row = rows[0]
    assert row["take_selection"] == SUMMARY
    assert row["edit_document"] == {"duration": 2.0}
    assert row["storage_key"].startswith("clips/task-1/")
    assert "file_path" not in row


def test_portable_metadata_strips_paths_but_keeps_summary_fields():
    summary = {
        "version": "1",
        "mode": "active",
        "groups": [{
            "id": "g1",
            "text": "keep this",
            "source_path": "/tmp/secret.wav",
            "source_url": "https://secret.example/x",
            "safe": {"note_path": "/tmp/no", "kept": "yes"},
        }],
    }
    cleaned = worker_media._portable_metadata(summary)
    assert cleaned["version"] == "1"
    assert cleaned["mode"] == "active"
    group = cleaned["groups"][0]
    assert group["id"] == "g1" and group["text"] == "keep this"
    assert "source_path" not in group and "source_url" not in group
    assert group["safe"] == {"kept": "yes"}


def test_renderer_returns_take_selection_when_present():
    source = inspect.getsource(renderer.render_clip)
    assert 'take_selection' in source
    assert 'clip["take_selection"]' in source


@pytest.mark.asyncio
async def test_lookup_generated_clip_returns_take_selection_from_memory(monkeypatch):
    user = UserModel(id="user-1", email="admin@example.com", is_admin=True)
    monkeypatch.setattr(edit_router, "resolve_clip_urls", lambda *args, **kwargs: (None, None))

    async def no_db_row(clip_id):
        return None, None

    monkeypatch.setattr(edit_router, "_load_generated_clip_row", no_db_row)
    task = {
        "task_id": "task-1",
        "user_id": "user-1",
        "clips": [{
            "clip_id": "mem-clip",
            "start": 0.0,
            "end": 2.0,
            "duration_s": 2.0,
            "take_selection": SUMMARY,
        }],
        "partial_clips": [],
    }
    with task_store._lock:
        task_store._tasks["task-1"] = task
    try:
        generated = await edit_router._lookup_generated_clip("mem-clip", user)
    finally:
        with task_store._lock:
            task_store._tasks.pop("task-1", None)
    assert generated is not None
    assert generated["take_selection"] == SUMMARY


@pytest.mark.asyncio
async def test_lookup_generated_clip_returns_take_selection_from_db_row(monkeypatch):
    user = UserModel(id="user-1", email="owner@example.com", is_admin=False)
    monkeypatch.setattr(edit_router, "resolve_clip_urls", lambda *args, **kwargs: (None, None))
    monkeypatch.setattr(edit_router, "_safe_existing_file", lambda *args: None)

    with task_store._lock:
        snapshot = dict(task_store._tasks)
        task_store._tasks.clear()
    db_clip = SimpleNamespace(
        clip_id="db-clip",
        task_id="task-db",
        start=0.0,
        end=2.0,
        duration_s=2.0,
        file_path=None,
        storage_key=None,
        storage_url=None,
        thumb_storage_url=None,
        caption_words=None,
        caption_style=None,
        edit_document=None,
        take_selection=SUMMARY,
    )
    db_task = SimpleNamespace(user_id="user-1", job_payload={})

    async def fake_row(clip_id):
        assert clip_id == "db-clip"
        return db_clip, db_task

    monkeypatch.setattr(edit_router, "_load_generated_clip_row", fake_row)
    try:
        generated = await edit_router._lookup_generated_clip("db-clip", user)
    finally:
        with task_store._lock:
            task_store._tasks.update(snapshot)
    assert generated is not None
    assert generated["take_selection"] == SUMMARY


def test_get_clip_edit_includes_take_selection_only_when_present(monkeypatch):
    user = UserModel(id="user-1", email="admin@example.com", is_admin=True)
    document = edit_router._synthesize_clip_edit_document(
        clip_id="clip-1",
        duration=2.0,
        start=0.0,
        end=2.0,
        caption_words=None,
        caption_style=None,
        stored_doc=None,
    )
    generated = {
        "clip_id": "clip-1",
        "task_id": "task-1",
        "document": document,
        "clean_source": None,
        "fallback_local": None,
        "remote_url": None,
        "duration": 2.0,
        "has_brief": False,
        "broll_assets": {},
        "take_selection": SUMMARY,
    }

    async def lookup_with_summary(clip_id, requested_user):
        assert requested_user is user
        return dict(generated)

    monkeypatch.setattr(edit_router, "_find_latest_run_for_clip", lambda *args, **kwargs: None)
    monkeypatch.setattr(edit_router, "_lookup_generated_clip", lookup_with_summary)
    payload = asyncio.run(edit_router.get_clip_edit("clip-1", user=user))
    assert payload["clip_id"] == "clip-1"
    assert payload["take_selection"] == SUMMARY

    async def lookup_without_summary(clip_id, requested_user):
        item = dict(generated)
        item["take_selection"] = None
        return item

    monkeypatch.setattr(edit_router, "_lookup_generated_clip", lookup_without_summary)
    payload = asyncio.run(edit_router.get_clip_edit("clip-1", user=user))
    assert "take_selection" not in payload
