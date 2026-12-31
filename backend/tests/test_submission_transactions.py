"""Regression tests for single-host processing admission and rollback."""
from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from backend.database.models import TaskModel, TaskStatus as DBTaskStatus
from backend.utils import task_queue as tq
from backend.utils.task_queue import reconcile_stale_tasks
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


@pytest.fixture
def clean_task_store():
    created: list[str] = []
    yield created
    for task_id in created:
        task_store._tasks.pop(task_id, None)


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
async def test_admit_user_task_reconciles_before_account_lock(monkeypatch):
    events = []

    async def fake_reconcile(session, *, user_id=None, stale_after_seconds=90):
        events.append(("reconcile", user_id))
        return 0

    async def fake_execute(stmt, params=None):
        sql = str(stmt)
        if "FOR UPDATE" in sql and "FROM users" in sql:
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
