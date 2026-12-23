"""Offline coverage for per-slot clip diagnostics.

The render child explains slot outcomes by appending bounded codes to
``RELATIV_JOB_DIR/diagnostics.jsonl``; the supervisor drains that file under its
lease and stores a sanitized summary in ``TaskModel.job_payload``. Nothing here
needs Postgres, a render, or a network call.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import json
import threading

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend import worker
from backend.database import session as db
from backend.database.models import (
    CampaignClipModel,
    CampaignModel,
    ClipModel,
    TaskModel,
    UserModel,
)
from backend.routers.admin_router import admin_overview
from backend.services import clip_diagnostics, dispatch


def _claim(task_id="task-diag", token="token", payload=None) -> dispatch.Claim:
    return dispatch.Claim(task_id, token, "youtube", "https://example.test/source", payload or {}, 1)


def _lines(directory) -> list[dict]:
    path = clip_diagnostics.path_for(directory)
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.fixture
def job_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("RELATIV_JOB_DIR", str(tmp_path))
    return tmp_path


# ─── The thread-safe child writer ────────────────────────────────────────────


def test_record_normalizes_allowlisted_codes(job_dir):
    assert clip_diagnostics.record(1, "Render", "download_unavailable") is True
    assert clip_diagnostics.record(-1, "storage", "publish_failed: bucket=clips") is True
    assert _lines(job_dir) == [
        {"slot": 1, "stage": "render", "reason": "DOWNLOAD_UNAVAILABLE"},
        {"slot": -1, "stage": "storage", "reason": "PUBLISH_FAILED"},
    ]


def test_record_many_writes_each_new_code_once(job_dir):
    assert clip_diagnostics.record_many([
        (2, "dedupe", "duplicate_clip"),
        (2, "dedupe", "duplicate_clip"),
        (3, "dedupe", "not a code"),
    ]) == 1
    assert _lines(job_dir) == [{"slot": 2, "stage": "dedupe", "reason": "DUPLICATE_CLIP"}]


def test_record_drops_free_text_and_unknown_stages(job_dir):
    # Exception text, URLs, titles and transcript snippets never persist.
    assert clip_diagnostics.record(0, "render", "exception:RuntimeError: https://youtube.com/watch?v=abc") is True
    assert clip_diagnostics.record(0, "render", "clip starts with the sponsor read") is False
    assert clip_diagnostics.record(0, "nonsense", "TIMEOUT") is False
    assert clip_diagnostics.record("1", "render", "TIMEOUT") is False
    assert clip_diagnostics.record(500, "render", "TIMEOUT") is False
    assert _lines(job_dir) == [{"slot": 0, "stage": "render", "reason": "EXCEPTION"}]


def test_record_needs_a_job_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("RELATIV_JOB_DIR", raising=False)
    assert clip_diagnostics.record(0, "render", "TIMEOUT") is False
    monkeypatch.setenv("RELATIV_JOB_DIR", str(tmp_path / "missing"))
    assert clip_diagnostics.record(0, "render", "TIMEOUT") is False
    assert not (tmp_path / "missing").exists()


def test_record_is_bounded_per_slot_and_per_job(job_dir):
    assert clip_diagnostics.record(0, "render", "TIMEOUT") is True
    assert clip_diagnostics.record(0, "render", "EXCEPTION") is True
    assert clip_diagnostics.record(0, "render", "TIMEOUT") is False  # duplicate
    written = sum(clip_diagnostics.record(0, "render", f"reason_{index}") for index in range(10))
    assert written == 0  # unknown codes are refused, not counted
    for slot in range(1, 12):
        for reason in ("TIMEOUT", "EXCEPTION", "CANCELLED", "UNAVAILABLE"):
            clip_diagnostics.record(slot, "render", reason)
    lines = _lines(job_dir)
    assert len(lines) <= clip_diagnostics.CAP_EVENTS
    per_slot: dict[int, int] = {}
    for line in lines:
        per_slot[line["slot"]] = per_slot.get(line["slot"], 0) + 1
    assert max(per_slot.values()) <= clip_diagnostics.CAP_PER_SLOT


def test_record_is_thread_safe(job_dir):
    def write(slot):
        for reason in ("TIMEOUT", "EXCEPTION", "CANCELLED", "UNAVAILABLE", "UNKNOWN"):
            clip_diagnostics.record(slot, "qa", reason)

    threads = [threading.Thread(target=write, args=(slot,)) for slot in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    lines = _lines(job_dir)  # every line is a complete JSON object
    assert 0 < len(lines) <= clip_diagnostics.CAP_EVENTS
    assert {line["stage"] for line in lines} == {"qa"}


def test_drain_reads_only_new_complete_lines(job_dir):
    reader = clip_diagnostics.Reader(job_dir)
    assert reader.drain() == []
    clip_diagnostics.record(0, "render", "TIMEOUT")
    clip_diagnostics.record(1, "qa", "QC_FAILED")
    assert reader.drain() == [
        {"slot": 0, "stage": "render", "reason": "TIMEOUT"},
        {"slot": 1, "stage": "qa", "reason": "QC_FAILED"},
    ]
    # Offset tracking makes the supervisor's five-second poll idempotent.
    assert reader.drain() == []
    clip_diagnostics.record(2, "selection", "NO_MOMENTS")
    assert reader.drain() == [{"slot": 2, "stage": "selection", "reason": "NO_MOMENTS"}]


def test_drain_ignores_partial_and_junk_lines(job_dir):
    path = clip_diagnostics.path_for(job_dir)
    path.write_text(
        '{"slot": 0, "stage": "render", "reason": "TIMEOUT"}\n'
        "not json\n"
        '{"slot": 1, "stage": "render", "reason": "private clip text"}\n'
        '{"slot": 2, "stage": "render", "reason": "EXC'
    )
    events, offset = clip_diagnostics.drain(path)
    assert events == [{"slot": 0, "stage": "render", "reason": "TIMEOUT"}]
    assert offset == len(path.read_bytes()) - len('{"slot": 2, "stage": "render", "reason": "EXC')


def test_summarize_sanitizes_stored_rows():
    rows = clip_diagnostics.summarize([
        {"slot": 1, "stage": "render", "reason": "NO_VISUAL_MOMENTS", "raw_log": "secret"},
        {"slot": 1, "stage": "render", "reason": "NO_VISUAL_MOMENTS"},
        {"slot": "2", "stage": "render", "reason": "TIMEOUT"},
        {"slot": 2, "stage": "unknown", "reason": "TIMEOUT"},
        {"slot": 3, "stage": "render", "reason": "clip text with the user's words"},
        "nonsense",
        None,
    ])
    assert rows == [{"slot": 1, "stage": "render", "reason": "NO_VISUAL_MOMENTS"}]
    # A corrupt payload value must not break the operator view.
    assert clip_diagnostics.summarize(42) == []
    assert clip_diagnostics.summarize({"diagnostics": []}) == []


# ─── Lease-scoped persistence ────────────────────────────────────────────────


@pytest_asyncio.fixture
async def tasks(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as connection:
        for model in (UserModel, TaskModel, ClipModel, CampaignModel, CampaignClipModel):
            await connection.run_sync(model.__table__.create)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(db, "async_session", maker)
    # SQLite has no clock_timestamp(); plain UTC datetimes compare as strings.
    monkeypatch.setattr(dispatch, "_now", datetime.utcnow)
    async with maker() as session:
        yield session
    await engine.dispose()


async def _seed(session, *, token="token", status="processing", lease_seconds=60, payload=None) -> TaskModel:
    row = TaskModel(
        task_id="task-diag",
        user_id="owner",
        url="https://example.test/source",
        status=status,
        worker_pool="premium",
        job_kind="youtube",
        clips_requested=2,
        attempts=1,
        claim_token=token,
        lease_until=datetime.utcnow() + timedelta(seconds=lease_seconds),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
        job_payload=payload if payload is not None else {
            "options": {"caption_font": "impact"},
            "reservation": {"task_id": "task-diag", "user_id": "owner", "reserved": 400},
            "runpod_jobs": {"fingerprint": "remote"},
        },
    )
    session.add(UserModel(id="owner", email="owner@example.test", role="creator", credit_balance=400))
    await session.flush()
    session.add(row)
    await session.commit()
    return row


@pytest.mark.asyncio
async def test_record_diagnostics_merges_under_the_lease(tasks):
    row = await _seed(tasks)
    claim = _claim(payload=row.job_payload)

    assert await dispatch.record_diagnostics(claim, [
        {"slot": 0, "stage": "render", "reason": "NO_VISUAL_MOMENTS"},
        {"slot": 0, "stage": "render", "reason": "NO_VISUAL_MOMENTS"},
        {"slot": 1, "stage": "download", "reason": "private text"},
    ]) == 1
    assert await dispatch.record_diagnostics(claim, [
        {"slot": 1, "stage": "storage", "reason": "UPLOAD_FAILED"},
    ]) == 2

    await tasks.refresh(row)
    stored = row.job_payload
    assert stored["diagnostics"] == [
        {"slot": 0, "stage": "render", "reason": "NO_VISUAL_MOMENTS"},
        {"slot": 1, "stage": "storage", "reason": "UPLOAD_FAILED"},
    ]
    # Settlement inputs must survive diagnostics untouched.
    assert stored["reservation"]["reserved"] == 400
    assert stored["options"] == {"caption_font": "impact"}
    assert stored["runpod_jobs"] == {"fingerprint": "remote"}


@pytest.mark.asyncio
async def test_record_diagnostics_requires_the_current_lease(tasks):
    row = await _seed(tasks, token="current")
    payload = row.job_payload
    events = [{"slot": 0, "stage": "render", "reason": "TIMEOUT"}]

    assert await dispatch.record_diagnostics(_claim(token="stale", payload=payload), events) == 0
    assert await dispatch.record_diagnostics(_claim(task_id="other", payload=payload), events) == 0
    await tasks.refresh(row)
    assert row.job_payload.get("diagnostics") is None

    await tasks.execute(
        TaskModel.__table__.update()
        .where(TaskModel.task_id == "task-diag")
        .values(lease_until=datetime.utcnow() - timedelta(seconds=1))
    )
    await tasks.commit()
    assert await dispatch.record_diagnostics(_claim(payload=payload), events) == 0


@pytest.mark.asyncio
async def test_record_diagnostics_ignores_finished_jobs_and_empty_events(tasks):
    row = await _seed(tasks, status="complete", payload={})
    assert await dispatch.record_diagnostics(_claim(payload=row.job_payload), [
        {"slot": 0, "stage": "render", "reason": "TIMEOUT"},
    ]) == 0
    assert await dispatch.record_diagnostics(_claim(payload=row.job_payload), []) == 0
    assert await dispatch.record_diagnostics(_claim(payload=row.job_payload), [
        {"slot": 0, "stage": "render", "reason": "not a code"},
    ]) == 0


@pytest.mark.asyncio
async def test_diagnostics_survive_a_retry_and_stay_bounded(tasks):
    row = await _seed(tasks)
    claim = _claim(payload=row.job_payload)
    for slot in range(8):
        await dispatch.record_diagnostics(claim, [
            {"slot": slot, "stage": "render", "reason": "TIMEOUT"},
            {"slot": slot, "stage": "render", "reason": "EXCEPTION"},
        ])

    await tasks.refresh(row)
    stored = row.job_payload
    kept = stored["diagnostics"]
    assert 0 < len(kept) <= clip_diagnostics.CAP_EVENTS
    assert await dispatch.finish(claim, error="Render failed", retry=True) == "queued"
    await tasks.refresh(row)
    stored = row.job_payload
    assert stored["diagnostics"] == kept
    assert stored["reservation"]["reserved"] == 400


# ─── Supervisor IPC ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_flush_persists_child_events_once(tmp_path, monkeypatch):
    monkeypatch.setenv("RELATIV_JOB_DIR", str(tmp_path))
    captured: list[list[dict]] = []

    async def record(claim, events):
        captured.append(list(events))
        return len(events)

    monkeypatch.setattr(dispatch, "record_diagnostics", record)
    clip_diagnostics.record(0, "render", "NO_VISUAL_MOMENTS")
    clip_diagnostics.record(-1, "storage", "PUBLISH_FAILED")

    reader = clip_diagnostics.Reader(tmp_path)
    await worker._flush(_claim(), reader)
    await worker._flush(_claim(), reader)

    assert captured == [[
        {"slot": 0, "stage": "render", "reason": "NO_VISUAL_MOMENTS"},
        {"slot": -1, "stage": "storage", "reason": "PUBLISH_FAILED"},
    ]]


@pytest.mark.asyncio
async def test_flush_never_fails_a_render(tmp_path, monkeypatch):
    monkeypatch.setenv("RELATIV_JOB_DIR", str(tmp_path))

    async def explode(claim, events):
        raise RuntimeError("database down")

    monkeypatch.setattr(dispatch, "record_diagnostics", explode)
    clip_diagnostics.record(0, "render", "TIMEOUT")
    await worker._flush(_claim(), clip_diagnostics.Reader(tmp_path))  # does not raise


@pytest.mark.asyncio
async def test_render_records_storage_failures_per_slot(job_dir, monkeypatch):
    from backend.services import worker_media

    monkeypatch.setenv("PIPELINE_PROGRESSIVE_CLIPS", "1")

    async def orchestrate(claim, progress, on_clip=None, **kwargs):
        await asyncio.to_thread(on_clip, 1, {"clip_id": "second", "start": 10})
        return {"clips": []}

    def staging_failed(*args, **kwargs):
        raise RuntimeError("R2 upload unavailable")

    monkeypatch.setattr(worker, "_orchestrate", orchestrate)
    monkeypatch.setattr(worker_media, "stage_clips", staging_failed)

    claim = dispatch.Claim("task-storage", "token", "local", "Local: upload",
                           {"reservation": {"requested_clips": 2}, "source_key": "key"}, 1)
    with pytest.raises(RuntimeError, match="R2 publication failed"):
        await worker.render(claim, lambda *args, **kwargs: None)

    assert _lines(job_dir) == [
        {"slot": 1, "stage": "storage", "reason": "STAGE_FAILED"},
        {"slot": -1, "stage": "storage", "reason": "PUBLISH_FAILED"},
    ]


# ─── Admin visibility ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_admin_overview_surfaces_requested_saved_and_safe_diagnostics(tasks):
    admin = UserModel(
        id="admin-user", email="deepraj@relativclips.com", role="creator", is_admin=True, credit_balance=0,
    )
    tasks.add(admin)
    await tasks.flush()
    legacy_payload = {
        "options": {},
        "diagnostics": [
            {"slot": 1, "stage": "render", "reason": "NO_VISUAL_MOMENTS", "stderr": "ffmpeg spam"},
            {"slot": -1, "stage": "storage", "reason": "publish_failed"},
            {"slot": 0, "stage": "render", "reason": "the user's private clip title"},
            {"slot": 0, "stage": "render", "reason": "EXCEPTION"},
            {"slot": 4, "stage": "qa", "reason": "QC_FAILED"},
        ],
    }
    tasks.add(TaskModel(
        task_id="task-admin",
        user_id=admin.id,
        url="https://www.youtube.com/watch?v=fixture",
        status="complete",
        clips_requested=2,
        job_kind="youtube",
        job_payload=legacy_payload,
        created_at=datetime(2026, 12, 21, 9, 0, 0),
        updated_at=datetime(2026, 12, 21, 9, 5, 0),
    ))
    await tasks.flush()
    tasks.add(ClipModel(
        clip_id="task-admin-clip-0", task_id="task-admin", start=0.0, end=30.0, duration_s=30.0,
        viral_title="Clip 0",
    ))
    await tasks.commit()

    overview = await admin_overview(_admin=admin, session=tasks)
    job, = overview["recent_jobs"]

    assert job["id"] == "task-admin"
    assert job["clips_requested"] == 2
    assert job["clips_saved"] == 1  # partial: the operator sees 1 of 2
    assert job["diagnostics"] == [
        {"slot": 1, "stage": "render", "reason": "NO_VISUAL_MOMENTS"},
        {"slot": -1, "stage": "storage", "reason": "PUBLISH_FAILED"},
        {"slot": 0, "stage": "render", "reason": "EXCEPTION"},
        {"slot": 4, "stage": "qa", "reason": "QC_FAILED"},
    ]
    assert "stderr" not in json.dumps(job["diagnostics"])


@pytest.mark.asyncio
async def test_admin_overview_defaults_missing_diagnostics_to_empty(tasks):
    tasks.add(UserModel(id="legacy", email="legacy@example.test", role="creator", credit_balance=0))
    await tasks.flush()
    tasks.add(TaskModel(
        task_id="task-legacy",
        user_id="legacy",
        url="https://www.youtube.com/watch?v=legacy",
        status="failed",
        job_kind="youtube",
        job_payload={"options": {}},
    ))
    await tasks.commit()

    overview = await admin_overview(_admin=UserModel(id="a", email="a@b.test"), session=tasks)
    job, = overview["recent_jobs"]
    assert job["diagnostics"] == []


@pytest.mark.asyncio
async def test_supervisor_poll_and_flush_are_offline_safe(tmp_path, monkeypatch):
    """A job directory without diagnostics never triggers a write."""
    calls = []

    async def record(claim, events):
        calls.append(events)

    monkeypatch.setattr(dispatch, "record_diagnostics", record)
    await worker._flush(_claim(), clip_diagnostics.Reader(tmp_path))
    assert calls == []
    await asyncio.sleep(0)
