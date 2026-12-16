"""Tests for mid-process job cancellation, proportional credit settlement, and live option updates."""

from dataclasses import asdict
from datetime import datetime, timezone
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.models import Base, CreditTransactionModel, TaskModel, UserModel
from backend.services.credits import (
    CreditReservation,
    compute_cancellation_charge,
    reserve_for_job,
    settle_cancelled_job,
    settle_job,
)
from backend.services import dispatch


def _make_reservation(reserved: int = 600, requested_clips: int = 3) -> CreditReservation:
    return CreditReservation(
        user_id="user-1",
        task_id="task-1",
        reserved=reserved,
        requested_clips=requested_clips,
        is_remake=False,
        balance_after=400,
        enable_editing=False,
        base_clip_cost=200,
        editing_clip_cost=50,
        remake_fee=400,
    )


def test_compute_cancellation_charge_tiers():
    res = _make_reservation(reserved=600, requested_clips=3)

    # Queued / early stage -> full refund
    assert compute_cancellation_charge(res, status="queued", step_number=0, progress=0) == (0, 600, "early_full_refund")
    assert compute_cancellation_charge(res, status="processing", step_number=2, progress=20) == (0, 600, "early_full_refund")

    # Media prep -> 15% charged
    assert compute_cancellation_charge(res, status="processing", step_number=3, progress=30) == (90, 510, "media_prep")

    # Transcription / AI selection or GPU work -> 35% charged
    assert compute_cancellation_charge(res, status="processing", step_number=5, progress=50) == (210, 390, "ai_analysis")
    assert compute_cancellation_charge(res, status="processing", step_number=2, progress=20, has_gpu_work=True) == (210, 390, "ai_analysis")

    # Framing / rendering -> 60% charged
    assert compute_cancellation_charge(res, status="processing", step_number=8, progress=80) == (360, 240, "rendering_in_progress")

    # Delivered clips -> charge for finished clips, refund rest
    assert compute_cancellation_charge(res, status="processing", step_number=8, progress=80, delivered_clips=1) == (200, 400, "delivered_clips")


@pytest.mark.asyncio
async def test_cancel_task_and_live_options_end_to_end(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    monkeypatch.setattr(dispatch, "_now", lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    async with Session() as session:
        user = UserModel(
            id="user-1",
            email="creator@example.com",
            name="Creator",
            role="creator",
            credit_balance=1000,
            is_active=True,
        )
        session.add(user)
        await session.commit()

        # 1. Early queued task: live option update succeeds, cancel gives 100% refund
        res1 = await reserve_for_job(session, user_id="user-1", task_id="task-queued", clip_count=2, enable_editing=False)
        assert res1.reserved == 400
        assert res1.balance_after == 600

        task1 = TaskModel(
            task_id="task-queued",
            user_id="user-1",
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            status="queued",
            progress=0,
            step_number=0,
            clips_requested=2,
            job_payload={"options": {"creative_options": {"aspect_ratio": "9:16"}}, "reservation": asdict(res1)},
        )
        session.add(task1)
        await session.commit()

        opt_res = await dispatch.update_task_options(
            session,
            "user-1",
            "task-queued",
            {"caption_style": {"preset": "minimal"}, "aspect_ratio": "1:1", "tail_buffer_seconds": 0},
        )
        assert opt_res["applied_to_current_job"] is True
        await session.refresh(task1)
        assert task1.job_payload["options"]["caption_style"]["preset"] == "minimal"
        assert task1.job_payload["options"]["creative_options"]["aspect_ratio"] == "1:1"

        cancel1 = await dispatch.cancel_task(session, "user-1", "task-queued")
        assert cancel1["status"] == "cancelled"
        assert cancel1["credits_charged"] == 0
        assert cancel1["credits_refunded"] == 400
        assert cancel1["credit_balance"] == 1000

        # Idempotent repeat cancel does not double-refund
        cancel1_again = await dispatch.cancel_task(session, "user-1", "task-queued")
        assert cancel1_again["credits_refunded"] == 400
        await session.refresh(user)
        assert user.credit_balance == 1000

        # Concurrent/late worker settle_job must not double-refund
        bal_after_late_settle = await settle_job(session, res1, output_clips=0, failed=True)
        assert bal_after_late_settle == 1000

        # 2. Mid-stage processing task (step 5, progress 50): 35% charged, 65% refunded
        res2 = await reserve_for_job(session, user_id="user-1", task_id="task-mid", clip_count=3, enable_editing=False)
        assert res2.reserved == 600
        assert res2.balance_after == 400

        task2 = TaskModel(
            task_id="task-mid",
            user_id="user-1",
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            status="processing",
            progress=50,
            step_number=5,
            step_name="Transcribing audio",
            claim_token="lease-abc",
            clips_requested=3,
            job_payload={"options": {}, "reservation": asdict(res2)},
        )
        session.add(task2)
        await session.commit()

        # Other user cannot cancel
        with pytest.raises(HTTPException) as exc:
            await dispatch.cancel_task(session, "other-user", "task-mid")
        assert exc.value.status_code == 404

        cancel2 = await dispatch.cancel_task(session, "user-1", "task-mid")
        assert cancel2["credits_charged"] == 210
        assert cancel2["credits_refunded"] == 390
        assert cancel2["credit_balance"] == 790

        await session.refresh(task2)
        assert task2.status == "cancelled"
        assert task2.claim_token is None

        # 3. Late rendering task: live option update returns applied_to_current_job=False
        task3 = TaskModel(
            task_id="task-late",
            user_id="user-1",
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            status="processing",
            progress=80,
            step_number=8,
            clips_requested=2,
            job_payload={"options": {}},
        )
        session.add(task3)
        await session.commit()

        late_opt = await dispatch.update_task_options(
            session, "user-1", "task-late", {"aspect_ratio": "1:1"}
        )
        assert late_opt["applied_to_current_job"] is False

        # Verify ledger rows
        txns = (await session.scalars(select(CreditTransactionModel).where(CreditTransactionModel.kind == "job_cancellation_refund"))).all()
        assert len(txns) == 2

    await engine.dispose()
