"""Targeted tests for optional +50-credit AI editing and credit-balance fixes."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import Response

from backend.database.models import (
    CreditTransactionModel,
    TaskModel,
    TaskStatus as DBTaskStatus,
    UserModel,
)
from backend.routers import auth_router, credits_router, youtube_router
from backend.services.credits import (
    CREDITS_PER_CLIP,
    EDITING_CREDITS_PER_CLIP,
    REMAKE_FEE,
    STARTER_CREDITS,
    CreditReservation,
    calculate_credit_cost,
    reserve_for_job,
    settle_job,
)
from backend.services.entitlements import (
    CLIP_CREDIT_COST,
    EDIT_POLISH_CREDITS,
    ONBOARDING_CREDITS,
)
from backend.utils import task_queue
from backend.utils.task_store import task_store


class _FakeScalarResult:
    def __init__(self, items):
        self._items = list(items)

    def scalar_one_or_none(self):
        return self._items[0] if self._items else None

    def scalar(self):
        return self._items[0] if self._items else None

    def scalar_one(self):
        return self._items[0]

    def scalars(self):
        return self

    def all(self):
        return list(self._items)


class StatefulFakeSession:
    """In-memory AsyncSession stand-in for credit, task, and auth unit tests."""

    def __init__(self, *, users=None, tasks=None, transactions=None):
        self.users: dict[str, UserModel] = {u.id: u for u in (users or [])}
        self.tasks: dict[str, TaskModel] = {t.task_id: t for t in (tasks or [])}
        self.transactions: list[CreditTransactionModel] = list(transactions or [])
        self.added: list[object] = []
        self.committed = 0
        self.rolled_back = 0

    def add(self, obj):
        self.added.append(obj)
        if isinstance(obj, UserModel):
            # Populate SQLAlchemy column defaults that normally run on INSERT/flush
            if obj.plan_tier is None:
                obj.plan_tier = "free"
            if obj.polar_subscription_status is None:
                obj.polar_subscription_status = "none"
            if obj.polar_cancel_at_period_end is None:
                obj.polar_cancel_at_period_end = False
            if obj.is_admin is None:
                obj.is_admin = False
            if obj.is_active is None:
                obj.is_active = True
            self.users[obj.id] = obj
        elif isinstance(obj, TaskModel):
            self.tasks[obj.task_id] = obj
        elif isinstance(obj, CreditTransactionModel):
            self.transactions.append(obj)

    async def flush(self):
        return None

    async def commit(self):
        self.committed += 1

    async def rollback(self):
        self.rolled_back += 1

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        compiled_params = {}
        try:
            compiled_params = stmt.compile().params
        except Exception:
            compiled_params = {}

        if "pg_advisory_xact_lock" in sql:
            return _FakeScalarResult([1])

        if "FROM credit_transactions" in sql:
            matches = list(self.transactions)
            ref_single = compiled_params.get("reference_id_1")
            if isinstance(ref_single, str):
                matches = [t for t in matches if t.reference_id == ref_single]
            else:
                in_vals = [
                    v
                    for k, v in compiled_params.items()
                    if k.startswith("reference_id_") and isinstance(v, (list, tuple, set))
                ]
                if in_vals:
                    allowed = set(in_vals[0])
                    matches = [t for t in matches if t.reference_id in allowed]
                else:
                    expanded = {
                        v
                        for k, v in compiled_params.items()
                        if k.startswith("reference_id_") and isinstance(v, str)
                    }
                    if expanded:
                        matches = [t for t in matches if t.reference_id in expanded]
            user_filter = compiled_params.get("user_id_1")
            if user_filter is not None:
                matches = [t for t in matches if t.user_id == user_filter]
            if "sum(" in sql.lower():
                kind_filters = [
                    v
                    for k, v in compiled_params.items()
                    if k.startswith("kind_") and isinstance(v, (list, tuple, set))
                ]
                if kind_filters:
                    allowed_kinds = set(kind_filters[0])
                    matches = [t for t in matches if t.kind in allowed_kinds]
                return _FakeScalarResult([sum(t.amount for t in matches)])
            return _FakeScalarResult(matches)

        if "FROM tasks" in sql and "count(" in sql.lower():
            uid = compiled_params.get("user_id_1")
            active_statuses = {"queued", "processing"}
            cnt = sum(
                1
                for t in self.tasks.values()
                if (uid is None or t.user_id == uid) and t.status in active_statuses
            )
            return _FakeScalarResult([cnt])

        if "FROM clips" in sql and "count(" in sql.lower():
            return _FakeScalarResult([0])

        if "FROM tasks" in sql:
            statuses = set()
            for k, v in compiled_params.items():
                if k.startswith("status_") and isinstance(v, (list, tuple, set)):
                    statuses.update(v)
                elif k.startswith("status_") and isinstance(v, str):
                    statuses.add(v)
            uid = compiled_params.get("user_id_1")
            rows = [
                t
                for t in self.tasks.values()
                if (not statuses or t.status in statuses)
                and (uid is None or t.user_id == uid)
            ]
            return _FakeScalarResult(rows)

        if "FROM users" in sql:
            uid = compiled_params.get("id_1")
            auth_uid = compiled_params.get("auth_user_id_1")
            email = compiled_params.get("email_1") or compiled_params.get("lower_1")
            rows = list(self.users.values())
            if uid is not None:
                rows = [u for u in rows if u.id == uid]
            elif auth_uid is not None:
                rows = [u for u in rows if u.auth_user_id == auth_uid]
            elif email is not None:
                rows = [u for u in rows if (u.email or "").lower() == str(email).lower()]
            return _FakeScalarResult(rows)

        return _FakeScalarResult([])


def _make_user(*, user_id="user_1", email="creator@example.com", balance=1000, is_admin=False):
    return UserModel(
        id=user_id,
        auth_user_id=user_id,
        email=email,
        role="creator",
        name="Creator",
        is_active=True,
        is_verified=True,
        credit_balance=balance,
        plan_tier="free",
        is_admin=is_admin,
        created_at=datetime.utcnow(),
    )


def test_entitlement_constants_and_credit_cost_with_editing():
    assert CLIP_CREDIT_COST == 200
    assert EDIT_POLISH_CREDITS == 50
    assert ONBOARDING_CREDITS == 400
    assert CREDITS_PER_CLIP == 200
    assert EDITING_CREDITS_PER_CLIP == 50
    assert STARTER_CREDITS == 400

    # Backwards-compatible default (enable_editing=False)
    assert calculate_credit_cost(1) == 200
    assert calculate_credit_cost(2) == 400
    assert calculate_credit_cost(1, is_remake=True) == 600

    # With optional +50/clip AI polished editing enabled
    assert calculate_credit_cost(1, enable_editing=True) == 250
    assert calculate_credit_cost(2, enable_editing=True) == 500
    assert calculate_credit_cost(4, enable_editing=True) == 1000
    assert calculate_credit_cost(1, is_remake=True, enable_editing=True) == 650
    assert calculate_credit_cost(2, is_remake=True, enable_editing=True) == 900

    with pytest.raises(ValueError):
        calculate_credit_cost(0, enable_editing=True)


@pytest.mark.asyncio
async def test_reserve_and_settle_with_optional_editing():
    user = _make_user(balance=1000)
    session = StatefulFakeSession(users=[user])

    reservation = await reserve_for_job(
        session,
        user_id=user.id,
        task_id="task_edit_1",
        clip_count=2,
        enable_editing=True,
    )
    assert reservation.reserved == 500
    assert reservation.enable_editing is True
    assert reservation.balance_after == 500
    assert user.credit_balance == 500
    assert session.transactions[-1].details["enable_editing"] is True

    # Idempotent retry returns the same reservation without double-charging
    retry = await reserve_for_job(
        session,
        user_id=user.id,
        task_id="task_edit_1",
        clip_count=2,
        enable_editing=True,
    )
    assert retry == reservation
    assert user.credit_balance == 500

    # Partial completion (1 clip produced instead of 2) charges 250 and refunds 250
    balance_after_settle = await settle_job(session, reservation, output_clips=1)
    assert balance_after_settle == 750
    assert user.credit_balance == 750
    settle_tx = next(t for t in session.transactions if t.reference_id == "task:task_edit_1:settle")
    assert settle_tx.details["charged"] == 250
    assert settle_tx.details["refunded"] == 250
    assert settle_tx.details["enable_editing"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("admin", [True, False])
async def test_admin_and_allowlisted_accounts_pay_for_jobs(admin, monkeypatch):
    from backend.utils import admin_access
    monkeypatch.setattr(admin_access, "ADMIN_EMAIL_OVERRIDES", {"owner@example.com"})
    user = _make_user(balance=750, is_admin=admin,
                      email="admin@example.com" if admin else "owner@example.com")
    session = StatefulFakeSession(users=[user])
    reservation = await reserve_for_job(
        session, user_id=user.id, task_id="admin_edit", clip_count=3, enable_editing=True,
    )
    assert reservation.reserved == 750
    assert user.credit_balance == 0
    assert session.transactions[0].amount == -750
    with pytest.raises(HTTPException) as exc:
        await reserve_for_job(session, user_id=user.id, task_id="more", clip_count=1)
    assert exc.value.status_code == 402
    assert await settle_job(session, reservation, output_clips=2, edited_clips=2) == 250


@pytest.mark.asyncio
async def test_reserve_insufficient_credits_when_editing_enabled():
    user = _make_user(balance=400)
    session = StatefulFakeSession(users=[user])

    # 2 clips without editing costs 400 (succeeds), but with editing costs 500 (402)
    with pytest.raises(HTTPException) as exc_info:
        await reserve_for_job(
            session,
            user_id=user.id,
            task_id="task_insufficient",
            clip_count=2,
            enable_editing=True,
        )
    assert exc_info.value.status_code == 402
    assert exc_info.value.detail["code"] == "INSUFFICIENT_CREDITS"
    assert exc_info.value.detail["required"] == 500
    assert user.credit_balance == 400


@pytest.mark.asyncio
async def test_reconcile_stale_tasks_refunds_unsettled_reservations():
    user = _make_user(user_id="user_crash", balance=100)
    now = datetime.now()
    orphan_processing = TaskModel(
        task_id="task_orphan_proc",
        user_id=user.id,
        url="https://youtube.com/watch?v=abc12345678",
        status=DBTaskStatus.PROCESSING.value,
        created_at=now - timedelta(minutes=15),
        updated_at=now - timedelta(minutes=15),
    )
    orphan_already_settled = TaskModel(
        task_id="task_orphan_settled",
        user_id=user.id,
        url="https://youtube.com/watch?v=def12345678",
        status=DBTaskStatus.QUEUED.value,
        created_at=now - timedelta(minutes=20),
        updated_at=now - timedelta(minutes=20),
    )
    tx_unsettled = CreditTransactionModel(
        user_id=user.id,
        amount=-600,
        balance_after=100,
        kind="generation_reservation",
        reference_id="task:task_orphan_proc:reserve",
        details={"task_id": "task_orphan_proc", "requested_clips": 2, "is_remake": False, "enable_editing": True},
    )
    tx_settled_reserve = CreditTransactionModel(
        user_id=user.id,
        amount=-400,
        balance_after=700,
        kind="generation_reservation",
        reference_id="task:task_orphan_settled:reserve",
        details={"task_id": "task_orphan_settled", "requested_clips": 2, "is_remake": False},
    )
    tx_settled_done = CreditTransactionModel(
        user_id=user.id,
        amount=400,
        balance_after=1100,
        kind="failed_job_refund",
        reference_id="task:task_orphan_settled:settle",
        details={"task_id": "task_orphan_settled", "output_clips": 0, "charged": 0, "refunded": 400},
    )

    session = StatefulFakeSession(
        users=[user],
        tasks=[orphan_processing, orphan_already_settled],
        transactions=[tx_unsettled, tx_settled_reserve, tx_settled_done],
    )

    cleaned = await task_queue.reconcile_stale_tasks(session, user_id=None)
    assert cleaned == 2
    assert orphan_processing.status == DBTaskStatus.FAILED.value
    assert orphan_already_settled.status == DBTaskStatus.FAILED.value
    # Only the unsettled 600-credit reservation should be refunded (100 -> 700)
    assert user.credit_balance == 700

    refund_txs = [
        t for t in session.transactions if t.reference_id == "task:task_orphan_proc:settle"
    ]
    assert len(refund_txs) == 1
    assert refund_txs[0].amount == 600
    assert refund_txs[0].kind == "failed_job_refund"
    assert refund_txs[0].details["enable_editing"] is True


@pytest.mark.asyncio
async def test_reconcile_stale_tasks_per_user_refunds_unsettled_queued_task():
    user = _make_user(user_id="user_q", balance=0)
    now = datetime.now()
    orphan_queued = TaskModel(
        task_id="task_q_1",
        user_id=user.id,
        url="https://youtube.com/watch?v=xyz12345678",
        status=DBTaskStatus.QUEUED.value,
        created_at=now - timedelta(minutes=10),
        updated_at=now - timedelta(minutes=10),
    )
    reserve_tx = CreditTransactionModel(
        user_id=user.id,
        amount=-400,
        balance_after=0,
        kind="generation_reservation",
        reference_id="task:task_q_1:reserve",
        details={"task_id": "task_q_1", "requested_clips": 2, "is_remake": False},
    )
    session = StatefulFakeSession(users=[user], tasks=[orphan_queued], transactions=[reserve_tx])

    cleaned = await task_queue.reconcile_stale_tasks(session, user_id=user.id)
    assert cleaned == 1
    assert orphan_queued.status == DBTaskStatus.FAILED.value
    assert user.credit_balance == 400


@pytest.mark.asyncio
async def test_supabase_new_user_starter_grant_uses_onboarding_credits(monkeypatch):
    session = StatefulFakeSession()
    monkeypatch.setattr(
        auth_router,
        "get_verified_supabase_user",
        AsyncMock(return_value={
            "id": "supa-user-1",
            "email": "newcreator@example.com",
            "email_confirmed_at": "2026-12-01T00:00:00Z",
            "user_metadata": {"name": "New Creator"},
        }),
    )

    request = Request({
        "type": "http",
        "method": "GET",
        "path": "/api/v1/auth/me",
        "headers": [(b"authorization", b"Bearer valid-supabase-token")],
    })
    user = await auth_router.get_current_user(request, session=session)
    assert user.credit_balance == ONBOARDING_CREDITS == 400
    starter_tx = next(t for t in session.transactions if t.kind == "starter_grant")
    assert starter_tx.amount == ONBOARDING_CREDITS == 400
    assert starter_tx.balance_after == ONBOARDING_CREDITS == 400
    assert starter_tx.reference_id == "user:supa-user-1:starter"


@pytest.mark.asyncio
async def test_legacy_signup_starter_grant_uses_onboarding_credits(monkeypatch):
    session = StatefulFakeSession()
    monkeypatch.setattr(auth_router, "is_supabase_auth_configured", lambda: False)
    monkeypatch.setattr(auth_router, "record_audit_event", AsyncMock())
    monkeypatch.setattr(auth_router, "set_session_cookie", lambda *a, **kw: None)

    from backend.services import email_service
    monkeypatch.setattr(email_service, "send", AsyncMock())

    req = Request({
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/signup",
        "headers": [(b"user-agent", b"pytest")],
    })
    body = auth_router.SignupRequest(
        email="legacy@example.com",
        password="StrongPassword123!",
        name="Legacy User",
        role="creator",
        accept_tos=True,
    )
    resp = await auth_router.signup(body, req, Response(), session=session)
    assert resp.user.credit_balance == ONBOARDING_CREDITS == 400
    starter_tx = next(t for t in session.transactions if t.kind == "starter_grant")
    assert starter_tx.amount == ONBOARDING_CREDITS == 400
    assert starter_tx.balance_after == ONBOARDING_CREDITS == 400


@pytest.mark.asyncio
async def test_credits_router_exposes_edit_polish_credits():
    user = _make_user(balance=700)
    now = datetime.utcnow()
    tx = CreditTransactionModel(
        id="tx_1",
        user_id=user.id,
        amount=400,
        balance_after=400,
        kind="starter_grant",
        reference_id=f"user:{user.id}:starter",
        details={"reason": "onboarding"},
        created_at=now,
    )
    ledger = [
        tx,
        CreditTransactionModel(
            id="tx_2", user_id=user.id, amount=-600, balance_after=400,
            kind="generation_reservation", reference_id="task:one:reserve",
            details={"requested_clips": 3}, created_at=now,
        ),
        CreditTransactionModel(
            id="tx_3", user_id=user.id, amount=200, balance_after=600,
            kind="job_settlement", reference_id="task:one:settle",
            details={"output_clips": 2, "refunded": 200}, created_at=now,
        ),
        CreditTransactionModel(
            id="tx_4", user_id=user.id, amount=-400, balance_after=200,
            kind="remake_reservation", reference_id="task:two:reserve",
            details={"requested_clips": 1, "is_remake": True}, created_at=now,
        ),
        CreditTransactionModel(
            id="tx_5", user_id=user.id, amount=400, balance_after=600,
            kind="failed_job_refund", reference_id="task:two:settle",
            details={"output_clips": 0, "refunded": 400}, created_at=now,
        ),
        CreditTransactionModel(
            id="tx_6", user_id=user.id, amount=1000, balance_after=1600,
            kind="plan_credit_grant", reference_id="plan:one",
            details={}, created_at=now,
        ),
        CreditTransactionModel(
            id="tx_7", user_id=user.id, amount=-500, balance_after=1100,
            kind="polar_subscription_credit_removal", reference_id="polar:remove:one",
            details={}, created_at=now,
        ),
    ]
    session = StatefulFakeSession(users=[user], transactions=ledger)
    payload = await credits_router.get_credits(user=user, session=session)
    assert payload["balance"] == 700
    assert payload["used"] == 400  # 600 charged, 200 refunded; grants/removals excluded
    assert payload["starter_credits"] == 400
    assert payload["credits_per_clip"] == 200
    assert payload["edit_polish_credits"] == 50
    assert payload["remake_fee"] == REMAKE_FEE == 400
    assert len(payload["transactions"]) == 7


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body_extra,expected_editing,expected_reserved,expected_remaining",
    [
        ({}, True, 500, 500),
        ({"enable_editing": True}, True, 500, 500),
        ({"enable_editing": False}, False, 400, 600),
        ({"enable_editing": "false"}, False, 400, 600),
    ],
)
async def test_process_youtube_url_handles_optional_enable_editing(
    monkeypatch,
    body_extra,
    expected_editing,
    expected_reserved,
    expected_remaining,
):
    user = _make_user(user_id="yt_user_1", balance=1000)
    session = StatefulFakeSession(users=[user])

    monkeypatch.setattr("backend.services.dispatch.assign_request_label", AsyncMock(return_value="Clip#0"))
    monkeypatch.setattr(youtube_router, "_get_youtube_video_title", lambda _vid: "Demo Video")
    monkeypatch.setattr(task_queue, "reconcile_stale_tasks", AsyncMock(return_value=0))

    captured = {}

    async def fake_enqueue(task_id, created_at, coro_factory):
        captured["task_id"] = task_id
        captured["coro_factory"] = coro_factory
        return 1

    monkeypatch.setattr(task_queue.fcfs_queue, "enqueue", fake_enqueue)

    pipeline_calls = {}

    async def fake_pipeline(*args, **kwargs):
        pipeline_calls["args"] = args
        pipeline_calls["kwargs"] = kwargs

    monkeypatch.setattr(youtube_router, "run_youtube_pipeline_async", fake_pipeline)

    request_body = {
        "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "clip_count": 2,
        **body_extra,
    }
    resp = await youtube_router.process_youtube_url(request_body, user=user, session=session)
    assert resp.request_label == session.tasks[resp.task_id].request_label == "Clip#0"
    assert resp.credits_reserved == expected_reserved
    assert resp.credits_remaining == expected_remaining
    assert user.credit_balance == expected_remaining

    await captured["coro_factory"]()
    assert pipeline_calls["kwargs"]["enable_editing"] is expected_editing
    assert pipeline_calls["kwargs"]["credit_reservation"].enable_editing is expected_editing


@pytest.mark.asyncio
async def test_run_youtube_pipeline_async_stamps_clip_flags_and_bypasses_non_polished_cache(monkeypatch):
    from backend.caching import service as cache_service
    from backend.database import session as db_session

    # Cache hit lacks hyperframes_rendered=True -> must be skipped when enable_editing=True
    monkeypatch.setattr(db_session, "_DB_AVAILABLE", False)
    monkeypatch.setattr(
        cache_service,
        "get_cached_video",
        AsyncMock(return_value={
            "duration_s": 120.0,
            "clips": [
                {"clip_id": "c1", "start": 0, "end": 25, "hyperframes_rendered": False},
                {"clip_id": "c2", "start": 30, "end": 55, "hyperframes_rendered": False},
            ],
        }),
    )
    monkeypatch.setattr(cache_service, "save_cached_video", AsyncMock())

    orchestrator_seen = {}

    async def fake_orchestrator(*args, **kwargs):
        orchestrator_seen.update(kwargs)
        return {
            "clips": [
                {"clip_id": "new_1", "start": 0, "end": 25, "hyperframes_rendered": True},
                {"clip_id": "new_2", "start": 30, "end": 55, "hyperframes_rendered": True},
            ],
            "llm_cost_usd": 0.0,
            "cost_per_clip_usd": 0.0,
            "llm_provider": "mock",
        }

    monkeypatch.setattr(youtube_router, "run_youtube_orchestrator", fake_orchestrator)
    monkeypatch.setattr(youtube_router, "PIPELINE_VERSION", 2)

    task = task_store.create_task("https://youtu.be/dQw4w9WgXcQ", user_id="u_cache", persist=False)
    tid = task["task_id"]

    await youtube_router.run_youtube_pipeline_async(
        tid,
        "https://youtu.be/dQw4w9WgXcQ",
        lambda *a, **kw: None,
        requested_clip_count=2,
        enable_editing=True,
    )

    assert orchestrator_seen["enable_editing"] is True
    status = task_store.get_task(tid)
    assert status["clips"][0]["enable_editing"] is True
    assert status["clips"][0]["enable_hyperframes"] is True
    assert status["clips"][1]["enable_editing"] is True
    assert status["clips"][1]["enable_hyperframes"] is True


@pytest.mark.parametrize("enable_editing", [True, False])
@pytest.mark.parametrize("checked,repair", [(False, False), (True, False), (True, True)])
def test_moment_pipeline_applies_enable_editing_flag_to_all_clips(monkeypatch, tmp_path, enable_editing, checked, repair):
    from backend.pipeline import rights_media
    from unittest.mock import Mock
    preview = Mock(return_value={"title": "Test talk", "channel_id": "channel", "video_id": "abcdefghijk"})
    monkeypatch.setattr(youtube_router, "_source_preview", preview)
    monkeypatch.setattr(rights_media, "scan", lambda *args: (None, 0, False))
    monkeypatch.setattr(rights_media, "duration", lambda path: 35.0)
    options = {"niche": "gaming", "enable_motion_graphics": True}
    if checked:
        options.update(copyright_check=True, rights_context={"channels": ["channel"], "source_id": "abcdefghijk"})
    from backend.pipeline.moment_detector import Moment
    import backend.signals as signals_mod
    import backend.taste.staged_selection as staged_mod
    import backend.pipeline.cache as cache_mod
    import backend.pipeline.critic as critic_mod
    import backend.segmentation as seg_mod

    fake_video = tmp_path / "clip.mp4"
    fake_video.write_bytes(b"mp4data")

    monkeypatch.setenv("AUDIO_ENERGY_ENABLED", "1")
    monkeypatch.delenv("SCOUT_DOWNLOAD_AUDIO", raising=False)
    download_audio = Mock(return_value=None)
    monkeypatch.setattr(youtube_router, "_download_audio", download_audio)
    monkeypatch.setattr(signals_mod, "fetch_youtube_replay_signal", lambda _url: None)
    monkeypatch.setattr(staged_mod, "scout_candidates", lambda *a, **kw: [])
    monkeypatch.setattr(
        staged_mod,
        "director_generate",
        lambda _prompt, provider_override=None: (
            '{"picks": ['
            '{"moment_index": 1, "confidence": 0.9, "hook": "Hook 1", "retention_bridge": "Bridge 1", "title": "First Clip", "verified": true},'
            '{"moment_index": 2, "confidence": 0.88, "hook": "Hook 2", "retention_bridge": "Bridge 2", "title": "Second Clip", "verified": true}'
            ']}',
            "anthropic_direct_haiku_5_5",
        ),
    )
    if repair:
        from backend.segmentation.units import NarrativeUnit
        units = []
        for i, start in enumerate((10, 60)):
            units.extend([
                NarrativeUnit(2*i, start - 4, start, "A new coach joined the team."),
                NarrativeUnit(2*i+1, start, start + 35,
                              "He was ready to help the players improve their passing and win the league."),
            ])
        monkeypatch.setattr(seg_mod, "build_narrative_units", lambda _: units)
        monkeypatch.setattr(rights_media, "duration", lambda path: 39.0)
    else:
        monkeypatch.setattr(seg_mod, "refine_clip_candidate", lambda p, _nu: (p, None))
        monkeypatch.setattr(seg_mod, "run_clip_check_pass", lambda cand, _nu, llm_callable=None: (True, cand))
    monkeypatch.setattr(cache_mod, "get_cached_segment", lambda *_a, **_kw: fake_video)

    seen_flags = []
    seen_creative_options = []

    def fake_critic(**kw):
        seen_flags.append((kw["clip"].get("enable_editing"), kw["clip"].get("enable_hyperframes")))
        seen_creative_options.append(kw["clip"].get("creative_options"))
        return {
            "file_path": str(fake_video),
            "duration_s": 25.0,
            "start": kw["clip"]["start"],
            "end": kw["clip"]["end"],
        }

    monkeypatch.setattr(critic_mod, "run_critic_loop", fake_critic)

    moments = [
        Moment(index=1, start=10.0, end=45.0, signal_type="density", score=0.82, snippet="First moment in the talk with plenty of words to pass word count."),
        Moment(index=2, start=60.0, end=95.0, signal_type="density", score=0.79, snippet="Second distinct moment later in the video with plenty of words."),
    ]
    info = {
        "duration_s": 120.0,
        "source": "captions",
        "transcript": {
            "video_id": "vid123",
            "title": "Test talk",
            "language": "en",
            "segments": [
                {"start": 10.0, "end": 45.0, "text": "First moment in the talk with plenty of words to pass word count."},
                {"start": 60.0, "end": 95.0, "text": "Second distinct moment later in the video with plenty of words."},
            ],
        },
    }

    if repair:
        info["transcript"]["segments"] = [
            {"start": u.start, "end": u.end, "text": u.text} for u in units
        ]
    result = youtube_router._run_moment_pipeline(
        url="https://youtu.be/abcdefghijk",
        task_id=f"task-flag-{enable_editing}",
        moments=moments,
        top_for_surgery=moments,
        prompt="unused",
        video_meta={"title": "Test talk", "duration_s": 120.0},
        video_duration_s=120.0,
        callback=lambda *a, **kw: None,
        info=info,
        target_clip_count=2,
        enable_editing=enable_editing,
        creative_options=options,
    )

    if repair:
        assert sorted(c["start"] for c in result["clips"]) == [6, 56]
    assert len(result["clips"]) == 2
    assert seen_flags == [(enable_editing, enable_editing), (enable_editing, enable_editing)]
    download_audio.assert_not_called()
    assert preview.call_count == int(checked)
    assert seen_creative_options == [options] * 2
    for clip in result["clips"]:
        assert "rights_context" not in clip["creative_options"]
        assert ("copyright_check" in clip) is checked
        if checked:
            assert clip["copyright_check"]["hold"] is False
    assert all(c["enable_editing"] is enable_editing for c in result["clips"])
    assert all(c["enable_hyperframes"] is enable_editing for c in result["clips"])


@pytest.mark.asyncio
@pytest.mark.parametrize('outputs,edited,failed,charge', [
    (3, 3, False, 750), (3, 1, False, 650), (3, 0, False, 600),
    (2, 1, False, 450), (0, 0, False, 0), (2, 1, True, 0),
    (2, 99, False, 500), (2, -1, False, 400),
])
async def test_settlement_bills_actual_editing_once(outputs, edited, failed, charge):
    user = _make_user(balance=2000)
    session = StatefulFakeSession(users=[user])
    reservation = await reserve_for_job(session, user_id=user.id, task_id='outcomes',
                                        clip_count=3, enable_editing=True)
    assert await settle_job(session, reservation, output_clips=outputs,
                            edited_clips=edited, failed=failed) == 2000 - charge
    assert await settle_job(session, reservation, output_clips=3,
                            edited_clips=3) == 2000 - charge
    assert len(session.transactions) == 2


@pytest.mark.asyncio
async def test_historical_reservation_prices_and_retry_metadata_are_preserved():
    user = _make_user(balance=1000)
    tx = CreditTransactionModel(user_id=user.id, amount=-600, balance_after=1000,
        kind='generation_reservation', reference_id='task:historical:reserve',
        details={'requested_clips': 2, 'is_remake': False, 'enable_editing': True})
    session = StatefulFakeSession(users=[user], transactions=[tx])
    reservation = await reserve_for_job(session, user_id=user.id, task_id='historical',
                                        clip_count=4, is_remake=True, enable_editing=False)
    assert reservation.requested_clips == 2
    assert not reservation.is_remake
    assert reservation.enable_editing
    # Historical bundled price was 300 = 250 generation + 50 editing.
    assert await settle_job(session, reservation, output_clips=1, edited_clips=0) == 1350


@pytest.mark.asyncio
@pytest.mark.parametrize('admin,editing,remake,charge', [
    (True, True, True, 600), (False, False, False, 200), (False, True, True, 600),
])
async def test_outcome_settlement_respects_admin_remake_and_opt_out(admin, editing, remake, charge):
    user = _make_user(balance=2000, is_admin=admin)
    session = StatefulFakeSession(users=[user])
    reservation = await reserve_for_job(session, user_id=user.id, task_id='flags',
        clip_count=2, enable_editing=editing, is_remake=remake)
    assert await settle_job(session, reservation, output_clips=1, edited_clips=0) == 2000 - charge


@pytest.mark.asyncio
async def test_reservation_price_snapshot_survives_pricing_change(monkeypatch):
    from backend.services import credits
    user = _make_user(balance=2000)
    session = StatefulFakeSession(users=[user])
    reservation = await reserve_for_job(session, user_id=user.id, task_id='snapshot',
        clip_count=2, enable_editing=True, is_remake=True)
    monkeypatch.setattr(credits, 'CREDITS_PER_CLIP', 300)
    monkeypatch.setattr(credits, 'EDITING_CREDITS_PER_CLIP', 100)
    monkeypatch.setattr(credits, 'REMAKE_FEE', 500)
    retry = await reserve_for_job(session, user_id=user.id, task_id='snapshot',
        clip_count=2, enable_editing=True, is_remake=True)
    assert retry == reservation
    assert await settle_job(session, retry, output_clips=1, edited_clips=0) == 1400
