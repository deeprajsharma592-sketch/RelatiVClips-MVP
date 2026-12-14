"""Tests for durable job specs, restart recovery, and admission control."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.database.models import TaskModel, TaskStatus as DBTaskStatus
from backend.utils import task_queue as tq
from backend.utils.task_queue import (
    FCFSTaskQueue,
    job_is_recoverable,
    max_queue_depth,
    reconcile_stale_tasks,
    recover_queued_tasks,
    register_job_handler,
)
from backend.utils.task_store import TaskStatus, task_store


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar(self):
        return self._rows[0] if self._rows else None


class FakeSession:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.execute = AsyncMock(return_value=FakeResult(self.rows))
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


class FakeSessionFactory:
    """Minimal `async with async_session() as session` stand-in."""

    def __init__(self, session: FakeSession):
        self.session = session

    def __call__(self, *args, **kwargs):
        return self

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *exc_info):
        return False


@pytest.fixture
def clean_task_store():
    created: list[str] = []
    yield created
    for task_id in created:
        task_store._tasks.pop(task_id, None)


@pytest.fixture
def stub_handler(monkeypatch):
    calls: list[tuple[str, dict]] = []

    async def handler(task_id: str, payload: dict) -> None:
        calls.append((task_id, payload))

    register_job_handler("youtube", handler)
    yield calls
    tq._JOB_HANDLERS.pop("youtube", None)


def _queued_row(task_id: str, *, kind="youtube", payload=None, attempts=0, created_at=None):
    now = datetime.now()
    return TaskModel(
        task_id=task_id,
        url="https://youtube.com/watch?v=abc",
        status=DBTaskStatus.QUEUED.value,
        job_kind=kind,
        job_payload=payload if payload is not None else {"url": "https://youtube.com/watch?v=abc"},
        attempts=attempts,
        created_at=created_at or now,
        updated_at=now,
    )


def test_job_is_recoverable_requires_kind_payload_and_handler():
    register_job_handler("youtube", AsyncMock())
    try:
        assert job_is_recoverable("youtube", {"url": "x"})
        assert not job_is_recoverable("youtube", None)
        assert not job_is_recoverable("unknown", {"url": "x"})
        assert not job_is_recoverable(None, {"url": "x"})
    finally:
        tq._JOB_HANDLERS.pop("youtube", None)


def test_max_queue_depth_is_at_least_one(monkeypatch):
    monkeypatch.setenv("PIPELINE_MAX_QUEUE_DEPTH", "0")
    assert max_queue_depth() == 1
    monkeypatch.setenv("PIPELINE_MAX_QUEUE_DEPTH", "not-a-number")
    assert max_queue_depth() == 40


@pytest.mark.asyncio
async def test_enqueue_persists_job_spec(monkeypatch, clean_task_store):
    queue = FCFSTaskQueue(max_concurrent=1)
    session = FakeSession()
    monkeypatch.setattr(
        "backend.database.session.async_session", FakeSessionFactory(FakeSession())
    )
    task = task_store.create_task("durable", persist=False, defer=True)
    clean_task_store.append(task["task_id"])

    await queue.enqueue(
        task["task_id"],
        task["created_at"],
        AsyncMock(),
        kind="youtube",
        payload={"url": "https://youtube.com/watch?v=abc", "nested": {"ok": True}},
        session=session,
        persist=True,
    )
    await queue.stop()

    assert session.commit.await_count >= 1
    assert session.execute.await_count >= 1


@pytest.mark.asyncio
async def test_recover_queued_tasks_rehydrates_and_runs(monkeypatch, clean_task_store, stub_handler):
    row = _queued_row("recover_1")
    session = FakeSession([row])
    monkeypatch.setattr("backend.database.session.async_session", FakeSessionFactory(session))

    queue = FCFSTaskQueue(max_concurrent=1)
    monkeypatch.setattr(tq, "fcfs_queue", queue)
    queue.start()

    recovered = await recover_queued_tasks()
    assert recovered == 1
    clean_task_store.append("recover_1")
    assert task_store.get_task("recover_1") is not None
    assert task_store.get_task("recover_1")["status"] == TaskStatus.QUEUED

    # Let the worker pick it up, then stop the queue.
    for _ in range(50):
        if stub_handler:
            break
        await __import__("asyncio").sleep(0.01)
    await queue.stop()

    assert stub_handler == [("recover_1", row.job_payload)]


@pytest.mark.asyncio
async def test_recovery_skips_exhausted_attempts(monkeypatch, clean_task_store, stub_handler):
    row = _queued_row("recover_exhausted", attempts=2)
    session = FakeSession([row])
    monkeypatch.setattr("backend.database.session.async_session", FakeSessionFactory(session))

    queue = FCFSTaskQueue(max_concurrent=1)
    monkeypatch.setattr(tq, "fcfs_queue", queue)
    queue.start()
    try:
        assert await recover_queued_tasks() == 0
        assert task_store.get_task("recover_exhausted") is None
    finally:
        await queue.stop()


@pytest.mark.asyncio
async def test_recovery_is_idempotent(monkeypatch, clean_task_store, stub_handler):
    row = _queued_row("recover_twice")
    session = FakeSession([row])
    monkeypatch.setattr("backend.database.session.async_session", FakeSessionFactory(session))

    queue = FCFSTaskQueue(max_concurrent=1)
    monkeypatch.setattr(tq, "fcfs_queue", queue)
    # Do not start workers: the job must sit as "pending" so the second call
    # sees it as live and skips it.
    queue._queue = __import__("asyncio").PriorityQueue()
    queue._started = True
    try:
        assert await recover_queued_tasks() == 1
        clean_task_store.append("recover_twice")
        assert await recover_queued_tasks() == 0
        assert len(stub_handler) == 0
    finally:
        queue._started = False


@pytest.mark.asyncio
async def test_startup_reconcile_keeps_recoverable_queued(monkeypatch, stub_handler):
    queued = _queued_row("keep_me")
    unresumable = _queued_row("fail_me", kind=None, payload=None)
    processing = TaskModel(
        task_id="fail_processing",
        url="https://youtube.com/watch?v=abc",
        status=DBTaskStatus.PROCESSING.value,
        created_at=datetime.now() - timedelta(minutes=5),
        updated_at=datetime.now() - timedelta(minutes=5),
    )
    session = FakeSession([queued, unresumable, processing])
    monkeypatch.setattr(
        "backend.utils.task_queue._refund_stale_task_reservations",
        AsyncMock(return_value=0),
    )

    cleaned = await reconcile_stale_tasks(session, user_id=None)

    assert cleaned == 2
    assert queued.status == DBTaskStatus.QUEUED.value
    assert unresumable.status == DBTaskStatus.FAILED.value
    assert processing.status == DBTaskStatus.FAILED.value
    assert session.commit.await_count == 1


@pytest.mark.asyncio
async def test_orphan_reconcile_treats_delivered_clips_as_complete(monkeypatch):
    from backend.utils.task_queue import reconcile_orphaned_running_tasks

    old = datetime.now() - timedelta(minutes=10)
    delivered = TaskModel(
        task_id="delivered_1",
        url="https://youtube.com/watch?v=abc",
        status=DBTaskStatus.PROCESSING.value,
        created_at=old,
        updated_at=old,
    )
    lost = TaskModel(
        task_id="lost_1",
        url="https://youtube.com/watch?v=def",
        status=DBTaskStatus.PROCESSING.value,
        created_at=old,
        updated_at=old,
    )

    session = FakeSession()
    session.execute = AsyncMock(
        side_effect=[FakeResult([delivered, lost]), FakeResult(["delivered_1"])]
    )
    monkeypatch.setattr(
        "backend.database.session.async_session", FakeSessionFactory(session)
    )
    refund = AsyncMock(return_value=1)
    monkeypatch.setattr(
        "backend.utils.task_queue._refund_stale_task_reservations", refund
    )
    monkeypatch.setattr(tq.fcfs_queue, "is_task_live", lambda _task_id: False)

    reconciled = await reconcile_orphaned_running_tasks(stale_after_seconds=1)

    assert reconciled == 2
    assert delivered.status == DBTaskStatus.COMPLETE.value
    assert lost.status == DBTaskStatus.FAILED.value
    refund.assert_awaited_once()
    assert refund.await_args.args[1] == ["lost_1"]


@pytest.mark.asyncio
async def test_enqueue_ignores_duplicate_live_task(monkeypatch, clean_task_store):
    import asyncio as _asyncio

    queue = FCFSTaskQueue(max_concurrent=1)
    queue._queue = _asyncio.PriorityQueue()
    queue._started = True
    task = task_store.create_task("dupe", persist=False, defer=True)
    clean_task_store.append(task["task_id"])

    first = await queue.enqueue(task["task_id"], task["created_at"], AsyncMock(), persist=False)
    second = await queue.enqueue(task["task_id"], task["created_at"], AsyncMock(), persist=False)
    try:
        assert first == 1
        assert second == 1
        assert queue._pending_ids == [task["task_id"]]
        assert queue._queue.qsize() == 1
    finally:
        queue._started = False


@pytest.mark.asyncio
async def test_recovery_skips_completed_in_memory(monkeypatch, clean_task_store, stub_handler):
    row = _queued_row("already_done")
    session = FakeSession([row])
    monkeypatch.setattr("backend.database.session.async_session", FakeSessionFactory(session))

    task_store.hydrate_task(
        task_id="already_done",
        url=row.url,
        status=TaskStatus.COMPLETE,
    )
    clean_task_store.append("already_done")

    queue = FCFSTaskQueue(max_concurrent=1)
    monkeypatch.setattr(tq, "fcfs_queue", queue)
    queue._queue = __import__("asyncio").PriorityQueue()
    queue._started = True
    try:
        assert await recover_queued_tasks() == 0
        assert queue._pending_ids == []
    finally:
        queue._started = False


@pytest.mark.asyncio
async def test_recovery_skips_task_that_already_has_clips(monkeypatch, clean_task_store, stub_handler):
    row = _queued_row("has_clips")
    session = FakeSession()
    session.execute = AsyncMock(
        side_effect=[FakeResult([row]), FakeResult(["has_clips"])]
    )
    monkeypatch.setattr("backend.database.session.async_session", FakeSessionFactory(session))

    queue = FCFSTaskQueue(max_concurrent=1)
    monkeypatch.setattr(tq, "fcfs_queue", queue)
    queue._queue = __import__("asyncio").PriorityQueue()
    queue._started = True
    try:
        assert await recover_queued_tasks() == 0
        assert queue._pending_ids == []
        assert task_store.get_task("has_clips") is None
    finally:
        queue._started = False


@pytest.mark.asyncio
async def test_worker_failure_refunds_reservation(monkeypatch, clean_task_store):
    task = task_store.create_task("will_fail", persist=False, defer=True)
    clean_task_store.append(task["task_id"])
    session = FakeSession()
    monkeypatch.setattr("backend.database.session.async_session", FakeSessionFactory(session))
    refund = AsyncMock(return_value=1)
    monkeypatch.setattr(tq, "_refund_stale_task_reservations", refund)

    queue = FCFSTaskQueue(max_concurrent=1)
    await queue._fail_and_refund(task["task_id"], "handler exploded")

    refund.assert_awaited_once()
    assert refund.await_args.args[1] == [task["task_id"]]
    assert session.commit.await_count >= 1


@pytest.mark.asyncio
async def test_startup_reconcile_fails_exhausted_queued_row(monkeypatch, stub_handler):
    row = _queued_row("exhausted", attempts=2)
    session = FakeSession()
    session.execute = AsyncMock(side_effect=[FakeResult([row]), FakeResult([])])
    monkeypatch.setattr(
        "backend.utils.task_queue._refund_stale_task_reservations",
        AsyncMock(return_value=1),
    )

    cleaned = await reconcile_stale_tasks(session, user_id=None)

    assert cleaned == 1
    assert row.status == DBTaskStatus.FAILED.value


@pytest.mark.asyncio
async def test_reconcile_marks_delivered_processing_row_complete(monkeypatch, stub_handler):
    now = datetime.now()
    row = TaskModel(
        task_id="delivered_processing",
        url="https://youtube.com/watch?v=abc",
        status=DBTaskStatus.PROCESSING.value,
        created_at=now - timedelta(minutes=5),
        updated_at=now - timedelta(minutes=5),
    )
    session = FakeSession()
    session.execute = AsyncMock(side_effect=[FakeResult([row]), FakeResult([row.task_id])])
    refund = AsyncMock(return_value=0)
    monkeypatch.setattr("backend.utils.task_queue._refund_stale_task_reservations", refund)

    cleaned = await reconcile_stale_tasks(session, user_id=None)

    assert cleaned == 0
    assert row.status == DBTaskStatus.COMPLETE.value
    refund.assert_awaited_once()
    assert refund.await_args.args[1] == []


@pytest.mark.asyncio
async def test_reconcile_handles_timezone_aware_updated_at(monkeypatch):
    from datetime import timezone

    old_utc = datetime.now(timezone.utc) - timedelta(minutes=10)
    row = TaskModel(
        task_id="tz_aware_task",
        url="https://youtube.com/watch?v=abc",
        status=DBTaskStatus.PROCESSING.value,
        user_id="user_tz",
        created_at=old_utc,
        updated_at=old_utc,
    )
    session = FakeSession()
    session.execute = AsyncMock(side_effect=[FakeResult([row]), FakeResult([])])
    monkeypatch.setattr(
        "backend.utils.task_queue._refund_stale_task_reservations",
        AsyncMock(return_value=0),
    )

    cleaned = await reconcile_stale_tasks(session, user_id="user_tz")

    assert cleaned == 1
    assert row.status == DBTaskStatus.FAILED.value


@pytest.mark.asyncio
async def test_admit_user_task_reconciles_before_advisory_lock(monkeypatch):
    events = []

    async def fake_reconcile(session, *, user_id=None, stale_after_seconds=90):
        events.append(("reconcile", user_id))
        return 0

    async def fake_execute(stmt, params=None):
        sql = str(stmt)
        if "pg_advisory_xact_lock" in sql:
            events.append(("lock", params))
            return FakeResult([1])
        events.append(("count", sql))
        return FakeResult([0])

    monkeypatch.setattr(tq, "reconcile_stale_tasks", fake_reconcile)
    session = FakeSession()
    session.execute = AsyncMock(side_effect=fake_execute)

    await tq.admit_user_task(
        session,
        user_id="user_1",
        plan_concurrency=1,
        conflict_detail="limit",
    )

    assert events[0][0] == "reconcile"
    assert events[1][0] == "lock"
    assert events[2][0] == "count"


@pytest.mark.asyncio
async def test_persist_task_and_reserve_rolls_back_and_cleans_up_on_error(monkeypatch, clean_task_store):
    from fastapi import HTTPException
    from backend.database.repository import TaskRepository

    task = task_store.create_task("https://youtube.com/watch?v=abc", user_id="user_err", persist=False)
    clean_task_store.append(task["task_id"])

    monkeypatch.setattr(TaskRepository, "create", AsyncMock(return_value=None))
    monkeypatch.setattr(tq, "reserve_for_job", AsyncMock(side_effect=RuntimeError("pooler reset")))

    cleaned_ids = []
    session = FakeSession()

    with pytest.raises(HTTPException) as exc_info:
        await tq.persist_task_and_reserve(
            session,
            task=task,
            user_id="user_err",
            clips_requested=2,
            is_remake=False,
            enable_editing=True,
            conflict_detail="limit",
            on_cleanup=lambda tid: cleaned_ids.append(tid),
            log_label="YouTube",
        )

    assert exc_info.value.status_code == 500
    assert "RuntimeError" in str(exc_info.value.detail)
    assert session.rollback.await_count == 1
    assert cleaned_ids == [task["task_id"]]
    assert task_store.get_task(task["task_id"])["status"] == TaskStatus.FAILED
