"""
First-Come, First-Served (FCFS) Time-Wise Task Queue & Stale Task Reconciliation.

Ensures:
1. Jobs execute strictly in chronological submission order (created_at, sequence).
2. No more than `max_concurrent` heavy GPU/FFmpeg pipelines run simultaneously.
3. Orphaned `queued`/`processing` rows left in PostgreSQL after crashes or restarts
   are automatically cleaned up so users never get stuck with phantom concurrency locks.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import itertools
import logging
import os
from typing import Awaitable, Callable, Dict, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import (
    ClipModel,
    CreditTransactionModel,
    TaskModel,
    UserModel,
    TaskStatus as DBTaskStatus,
)
from ..services.credits import CreditReservation, reserve_for_job, settle_job
from ..services.dispatch import MAX_ATTEMPTS, max_queue_depth, role
from .task_store import TaskStatus, task_store

logger = logging.getLogger("relativ.queue")
_JOB_HANDLERS = {}


def register_job_handler(kind, handler):
    _JOB_HANDLERS[kind] = handler


def job_is_recoverable(kind, payload):
    return kind in _JOB_HANDLERS and isinstance(payload, dict) and bool(payload)


async def _delivered(session, rows):
    ids = [row.task_id for row in rows]
    result = await session.execute(select(ClipModel.task_id).where(ClipModel.task_id.in_(ids)))
    return {item for item in result.scalars().all() if isinstance(item, str)}


class FCFSTaskQueue:
    """Time-wise First-Come, First-Served async worker queue."""

    def __init__(self, max_concurrent: int = 2):
        self._max_concurrent = max_concurrent
        self._queue: Optional[asyncio.PriorityQueue] = None
        self._workers: list[asyncio.Task] = []
        self._seq = itertools.count(1)
        self._pending_ids: list[str] = []
        self._running_ids: set[str] = set()
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        self._queue = asyncio.PriorityQueue()
        self._started = True
        for i in range(self._max_concurrent):
            worker = asyncio.create_task(self._worker_loop(i), name=f"fcfs-worker-{i}")
            self._workers.append(worker)
        logger.info(f"[FCFSQueue] Started {self._max_concurrent} worker(s)")

    async def stop(self) -> None:
        self._started = False
        for w in self._workers:
            w.cancel()
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()

    def _refresh_queue_positions(self) -> None:
        """Update 1-based FCFS queue positions in task_store for waiting tasks."""
        for idx, tid in enumerate(self._pending_ids, start=1):
            task = task_store.get_task(tid)
            if task and task.get("status") == TaskStatus.QUEUED:
                task_store.update_task(
                    tid,
                    position=idx,
                    current_step=f"Queued (position #{idx} in line)...",
                )

    async def enqueue(
        self,
        task_id: str,
        created_at: datetime,
        coro_factory: Callable[[], Awaitable[None]],
        *, kind=None, payload=None, session=None, persist=False,
    ) -> int:
        """Enqueue a job ordered strictly by (created_at, sequence).

        Returns the initial 1-based queue position (0 if workers are idle and it runs immediately).
        """
        if role() != "legacy":
            raise RuntimeError("Process-local admission disabled in distributed mode")
        if self.is_task_live(task_id):
            return self._pending_ids.index(task_id) + 1 if task_id in self._pending_ids else 0
        if persist:
            await session.execute(update(TaskModel).where(TaskModel.task_id == task_id, TaskModel.worker_pool.is_(None))
                                  .values(job_kind=kind, job_payload=payload, status="queued"))
            await session.commit()
        if not self._started or self._queue is None:
            self.start()

        seq = next(self._seq)
        priority: Tuple[float, int] = (created_at.timestamp(), seq)
        self._pending_ids.append(task_id)
        self._refresh_queue_positions()

        await self._queue.put((priority, task_id, coro_factory))
        pos = self._pending_ids.index(task_id) + 1 if task_id in self._pending_ids else 0
        logger.info(f"[FCFSQueue] Enqueued task {task_id} (seq={seq}, pending={len(self._pending_ids)})")
        return pos

    def is_task_live(self, task_id: str) -> bool:
        """Return True if task is currently running or waiting in the FCFS queue."""
        return task_id in self._running_ids or task_id in self._pending_ids

    async def _fail_and_refund(self, task_id, message):
        from ..database.session import async_session
        async with async_session() as session:
            await session.execute(update(TaskModel).where(TaskModel.task_id == task_id, TaskModel.worker_pool.is_(None))
                                  .values(status="failed", error=message))
            await _refund_stale_task_reservations(session, [task_id])
            await session.commit()

    async def _worker_loop(self, worker_idx: int) -> None:
        assert self._queue is not None
        while self._started:
            try:
                priority, task_id, coro_factory = await self._queue.get()
            except asyncio.CancelledError:
                break

            try:
                if task_id in self._pending_ids:
                    self._pending_ids.remove(task_id)
                self._running_ids.add(task_id)
                self._refresh_queue_positions()

                # Transition task to PROCESSING in task_store right as worker picks it up
                task = task_store.get_task(task_id)
                if task and task.get("status") == TaskStatus.QUEUED:
                    task_store.update_task(
                        task_id,
                        status=TaskStatus.PROCESSING,
                        position=None,
                        step_number=1,
                        step_name="Starting...",
                        current_step="Starting pipeline...",
                    )

                logger.info(f"[FCFSQueue:W{worker_idx}] Running task {task_id}")
                await coro_factory()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error(f"[FCFSQueue:W{worker_idx}] Task {task_id} crashed: {exc}", exc_info=True)
                task_store.update_task(
                    task_id,
                    status=TaskStatus.FAILED,
                    error=f"Pipeline failed: {exc}",
                )
                try:
                    await self._fail_and_refund(task_id, "Processing failed. Please retry.")
                except Exception:
                    logger.exception("Could not settle failed task %s", task_id)
            finally:
                self._running_ids.discard(task_id)
                task_store.try_promote_queued()
                self._queue.task_done()


fcfs_queue = FCFSTaskQueue(max_concurrent=max(1, int(os.getenv("PIPELINE_MAX_CONCURRENT", "2"))))


def _as_naive_local(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize optional aware datetimes to naive local time for safe comparison."""
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone().replace(tzinfo=None)
    return dt


async def _refund_stale_task_reservations(
    session: AsyncSession,
    stale_task_ids: list[str],
) -> int:
    """Refund unsettled credit reservations for orphaned tasks marked failed."""
    if not stale_task_ids:
        return 0

    reserve_refs = [f"task:{task_id}:reserve" for task_id in stale_task_ids]
    settle_refs = [f"task:{task_id}:settle" for task_id in stale_task_ids]
    tx_result = await session.execute(
        select(CreditTransactionModel).where(
            CreditTransactionModel.reference_id.in_(reserve_refs + settle_refs)
        )
    )
    tx_rows = [
        tx
        for tx in tx_result.scalars().all()
        if isinstance(tx, CreditTransactionModel)
    ]
    if not tx_rows:
        return 0

    by_ref = {tx.reference_id: tx for tx in tx_rows}
    # Snapshot plain values before settle_job commits so subsequent iterations
    # never touch expired ORM attributes when expire_on_commit=True.
    pending_refunds: list[CreditReservation] = []
    for task_id in stale_task_ids:
        reserve_tx = by_ref.get(f"task:{task_id}:reserve")
        settle_tx = by_ref.get(f"task:{task_id}:settle")
        if reserve_tx is None or settle_tx is not None:
            continue
        reserved_amount = -int(reserve_tx.amount or 0)
        if reserved_amount <= 0:
            continue
        details = reserve_tx.details or {}
        pending_refunds.append(
            CreditReservation(
                user_id=str(reserve_tx.user_id),
                task_id=task_id,
                reserved=reserved_amount,
                requested_clips=int(details.get("requested_clips") or 1),
                is_remake=bool(details.get("is_remake", False)),
                balance_after=int(reserve_tx.balance_after),
                enable_editing=bool(details.get("enable_editing", False)),
            )
        )

    refunded = 0
    for reservation in pending_refunds:
        try:
            if isinstance(session, AsyncSession):
                # Isolate each refund in a SAVEPOINT so a single failure cannot
                # mark the outer reconciliation transaction as rolled back.
                async with session.begin_nested():
                    await settle_job(session, reservation, output_clips=0, failed=True)
            else:
                await settle_job(session, reservation, output_clips=0, failed=True)
            refunded += 1
        except Exception as exc:
            logger.error(
                f"[QueueReconcile] Failed to refund reservation for task {reservation.task_id}: {exc}",
                exc_info=True,
            )
    return refunded


async def reconcile_stale_tasks(
    session: AsyncSession,
    user_id: Optional[str] = None,
    stale_after_seconds: int = 90,
) -> int:
    """Mark orphaned `queued` or `processing` DB tasks as `failed`.

    - On startup (`user_id=None`): any `queued`/`processing` task in Postgres from a
      previous process has no live worker in this process, so mark it `failed`.
    - Per-user check (`user_id=...`): any `queued`/`processing` task for that user
      that is NOT live in `fcfs_queue` / `task_store` and hasn't been updated recently
      is orphaned and marked `failed`.

    Returns the number of tasks reconciled.
    """
    if role() != "legacy":
        return 0
    query = select(TaskModel).where(
        TaskModel.worker_pool.is_(None),
        TaskModel.status.in_([DBTaskStatus.QUEUED.value, DBTaskStatus.PROCESSING.value])
    )
    if user_id is not None:
        query = query.where(TaskModel.user_id == user_id)

    rows = (await session.execute(query)).scalars().all()
    if not rows:
        return 0

    delivered = await _delivered(session, rows)
    now = datetime.now()
    cutoff = now - timedelta(seconds=stale_after_seconds)
    cleaned = 0
    stale_task_ids: list[str] = []

    for row in rows:
        if row.worker_pool is not None:
            continue
        if row.task_id in delivered:
            row.status, row.progress = "complete", 100
            continue
        if (row.status == "queued" and (row.attempts or 0) < MAX_ATTEMPTS
                and job_is_recoverable(row.job_kind, row.job_payload)):
            continue
        if user_id is None:
            # Startup cleanup: no in-memory workers exist yet
            is_stale = True
        else:
            # Live in this process?
            in_memory = task_store.get_task(row.task_id)
            in_queue = fcfs_queue.is_task_live(row.task_id)
            if in_queue or (in_memory and in_memory.get("status") in (TaskStatus.QUEUED, TaskStatus.PROCESSING)):
                is_stale = False
            else:
                # Not in live memory/queue of this process. If older than cutoff (or
                # not in memory at all on single-worker), mark failed so user isn't blocked.
                updated_at = _as_naive_local(row.updated_at or row.created_at) or now
                is_stale = updated_at <= cutoff or in_memory is None

        if is_stale:
            row.status = DBTaskStatus.FAILED.value
            row.error = (
                "Interrupted by server restart"
                if user_id is None
                else "Previous job timed out or was interrupted"
            )
            row.updated_at = now
            stale_task_ids.append(row.task_id)
            cleaned += 1

    if cleaned > 0 or delivered:
        refunded = await _refund_stale_task_reservations(session, stale_task_ids)
        await session.commit()
        logger.info(
            f"[QueueReconcile] Marked {cleaned} orphaned task(s) as failed "
            f"(user_id={user_id}, refunded={refunded})"
        )

    return cleaned


async def recover_queued_tasks():
    """Recover only explicitly registered, non-distributed legacy jobs."""
    from ..database.session import async_session
    if role() != "legacy":
        return 0
    async with async_session() as session:
        rows = (await session.execute(select(TaskModel).where(
            TaskModel.worker_pool.is_(None), TaskModel.status == "queued",
        ).order_by(TaskModel.created_at))).scalars().all()
        delivered = await _delivered(session, rows)
    recovered = 0
    for row in rows:
        if (row.worker_pool or row.task_id in delivered or fcfs_queue.is_task_live(row.task_id)
                or task_store.get_task(row.task_id) or (row.attempts or 0) >= MAX_ATTEMPTS
                or not job_is_recoverable(row.job_kind, row.job_payload)):
            continue
        task_store.hydrate_task(row.task_id, row.url, TaskStatus.QUEUED, row.user_id)
        await fcfs_queue.enqueue(row.task_id, row.created_at,
                                 lambda job=row: _JOB_HANDLERS[job.job_kind](job.task_id, job.job_payload))
        recovered += 1
    return recovered


async def reconcile_orphaned_running_tasks(stale_after_seconds=90):
    from ..database.session import async_session
    if role() != "legacy":
        return 0
    cutoff = datetime.now() - timedelta(seconds=stale_after_seconds)
    async with async_session() as session:
        rows = (await session.execute(select(TaskModel).where(
            TaskModel.worker_pool.is_(None), TaskModel.status == "processing", TaskModel.updated_at <= cutoff,
        ))).scalars().all()
        rows = [row for row in rows if not fcfs_queue.is_task_live(row.task_id)]
        if not rows:
            return 0
        delivered = await _delivered(session, rows)
        for row in rows:
            row.status = "complete" if row.task_id in delivered else "failed"
        await _refund_stale_task_reservations(session, [row.task_id for row in rows if row.task_id not in delivered])
        await session.commit()
        return len(rows)


async def admit_user_task(
    session: AsyncSession,
    *,
    user_id: str,
    plan_concurrency: int,
    conflict_detail: object,
) -> None:
    """Reconcile stale jobs, acquire per-user lock, and enforce active limit."""
    await reconcile_stale_tasks(session, user_id=user_id)
    # Reconciliation can commit. Lock afterwards, using the same account row
    # as durable admission, and refresh any user cached during authentication.
    await session.execute(select(UserModel).where(UserModel.id == user_id)
                          .execution_options(populate_existing=True).with_for_update())
    active_count = (await session.execute(
        select(func.count(TaskModel.task_id)).where(
            TaskModel.user_id == user_id,
            TaskModel.status.in_([DBTaskStatus.QUEUED.value, DBTaskStatus.PROCESSING.value]),
        )
    )).scalar() or 0
    if active_count >= plan_concurrency:
        raise HTTPException(status_code=409, detail=conflict_detail)


async def persist_task_and_reserve(
    session: AsyncSession,
    *,
    task: dict,
    user_id: str,
    clips_requested: int,
    is_remake: bool,
    enable_editing: bool,
    conflict_detail: object,
    on_cleanup: Callable[[str], None],
    log_label: str,
) -> CreditReservation:
    """Persist TaskModel and reserve credits in one transaction with safe rollback."""
    from ..database.repository import TaskRepository

    try:
        row = await TaskRepository.create(
            session,
            task["url"],
            task["task_id"],
            user_id=user_id,
            status=task["status"].value,
            clips_requested=clips_requested,
            folder_task_id=task.get("folder_task_id"),
            commit=False,
        )
        reservation = await reserve_for_job(
            session,
            user_id=user_id,
            task_id=task["task_id"],
            clip_count=clips_requested,
            is_remake=is_remake,
            enable_editing=enable_editing,
            commit=False,
        )
        from ..services.dispatch import assign_request_label
        user = await session.get(UserModel, user_id)
        label = row.request_label = assign_request_label(user, "Clip")
        await session.commit()
        task["request_label"] = label
        return reservation
    except IntegrityError:
        await session.rollback()
        on_cleanup(task["task_id"])
        task_store.update_task(
            task["task_id"],
            persist=False,
            status=TaskStatus.FAILED,
            error=str(conflict_detail),
        )
        raise HTTPException(status_code=409, detail=conflict_detail) from None
    except HTTPException:
        await session.rollback()
        on_cleanup(task["task_id"])
        task_store.update_task(
            task["task_id"],
            persist=False,
            status=TaskStatus.FAILED,
            error="Task could not be queued",
        )
        raise
    except Exception as exc:
        await session.rollback()
        on_cleanup(task["task_id"])
        task_store.update_task(
            task["task_id"],
            persist=False,
            status=TaskStatus.FAILED,
            error="Task enqueue failed",
        )
        logger.exception("[%s] Failed to persist/reserve task %s", log_label, task["task_id"])
        raise HTTPException(
            status_code=500,
            detail=f"Unable to start processing right now ({type(exc).__name__}). Please try again.",
        ) from exc
