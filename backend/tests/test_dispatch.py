"""Run database races only against an explicit disposable local PostgreSQL socket."""

import asyncio
from datetime import datetime, timedelta
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
import uuid

from fastapi import HTTPException
import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend import worker
from backend.database import session as db
from backend.database.models import (
    Base,
    ClipModel,
    CreditTransactionModel,
    RequestCounter,
    ScheduledPostModel,
    SocialAccountModel,
    TaskModel,
    UserModel,
)
from backend.services import dispatch, worker_media


@pytest.mark.parametrize("plan,status,cancel,pool", [
    ("free", "none", False, "free"),
    ("creator_go", "paid", False, "premium"),
    ("creator_pro", "paid", False, "premium"),
    ("creator_max", "active", False, "premium"),
    # Cancel-at-period-end keeps paid access until the period ends.
    ("pro", "active", True, "premium"),
    ("pro", "none", False, "premium"),
    ("max", "none", False, "premium"),
    ("creator_go", "ended", False, "free"),
    ("go", "active", False, "premium"),
    ("unknown", "active", False, "free"),
])
def test_server_chooses_pool(plan, status, cancel, pool):
    user = SimpleNamespace(plan_tier=plan, polar_subscription_status=status, polar_cancel_at_period_end=cancel)
    assert dispatch.pool_for(user) == pool


def local_claim():
    return dispatch.Claim("task", "token", "local", "Local: upload", {
        "reservation": {"requested_clips": 1}, "source_key": "source",
    }, 1)


@pytest.mark.asyncio
async def test_render_stages_only_paid_for_clips(monkeypatch, tmp_path):
    from backend.routers import local_router
    path = tmp_path / "source.mp4"
    path.touch()
    clips = [{"clip_id": "one", "hyperframes_rendered": True}, {"clip_id": "two"}]
    monkeypatch.setattr(worker_media, "hydrate_source", Mock(return_value=str(path)))
    monkeypatch.setattr(local_router, "run_local_orchestrator", AsyncMock(return_value={"clips": clips}))
    stage = Mock(return_value=[{"clip_id": "unique", "storage_key": "durable"}])
    monkeypatch.setattr(worker_media, "stage_clips", stage)
    rows = await worker.render(local_claim(), Mock())
    stage.assert_called_once_with("task", "token", clips[:1])
    assert rows[0]["hyperframes_rendered"] and not path.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["lost", "queued", "failed", "complete"])
async def test_delete_source_only_when_settled(monkeypatch, status):
    monkeypatch.setattr(worker, "supervise", AsyncMock(return_value={"error": "failed"}))
    monkeypatch.setattr(dispatch, "finish", AsyncMock(return_value=status))
    delete = Mock()
    monkeypatch.setattr(worker_media, "delete_source", delete)
    await worker.execute(local_claim())
    assert delete.called == (status in {"complete", "failed"})


@pytest.mark.asyncio
async def test_child_process_returns_safe_failure(tmp_path):
    claim = dispatch.Claim("task", "token", "unsupported", "", {}, 1)
    assert await worker.supervise(claim, tmp_path) == {"error": worker.FAILED}
    assert worker.failure(RuntimeError("private token")) == {"error": worker.FAILED}
    assert worker.failure(RuntimeError("We couldn't download the audio"))["retry"]
    seg_fail = worker.failure(RuntimeError("Video segment download unavailable (clip 1=download_unavailable)."))
    assert seg_fail["retry"] is True
    assert "download" in seg_fail["error"].lower()


@pytest.mark.asyncio
async def test_child_exits_promptly_even_with_orphaned_thread_pool(tmp_path):
    """Writing result.json in --execute mode must not hang in ThreadPoolExecutor atexit."""
    import asyncio
    import sys

    script = (
        "import concurrent.futures, os, sys, time; "
        "pool = concurrent.futures.ThreadPoolExecutor(max_workers=1); "
        "pool.submit(time.sleep, 60); "
        "pool.shutdown(wait=False, cancel_futures=True); "
        "sys.stdout.flush(); os._exit(0)"
    )
    proc = await asyncio.create_subprocess_exec(sys.executable, "-c", script)
    await asyncio.wait_for(proc.wait(), timeout=3.0)
    assert proc.returncode == 0


@pytest.mark.asyncio
async def test_supervise_forwards_clips_selected_in_heartbeat(tmp_path, monkeypatch):
    """Once selection finishes, heartbeats must persist clips_selected to Postgres."""
    import asyncio

    seen = []

    async def fake_hb(claim, **kwargs):
        seen.append(kwargs)
        return True

    class FakeProc:
        pid = 99999999
        returncode = None

        def __init__(self):
            self.stdin = SimpleNamespace(write=lambda _b: None, close=lambda: None)
            self._calls = 0

        async def wait(self):
            self._calls += 1
            if self._calls == 1:
                (tmp_path / "step").write_text("8")
                (tmp_path / "clips_selected").write_text("3")
                await asyncio.sleep(10)
            self.returncode = 0
            (tmp_path / "result.json").write_text('{"clips": []}')
            return 0

    fake_proc = FakeProc()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=fake_proc))
    monkeypatch.setattr(dispatch, "heartbeat", fake_hb)
    monkeypatch.setattr(worker, "_flush", AsyncMock())
    orig_wait_for = asyncio.wait_for

    async def fast_wait_for(coro, timeout):
        return await orig_wait_for(coro, min(timeout, 0.05))

    monkeypatch.setattr(asyncio, "wait_for", fast_wait_for)
    claim = dispatch.Claim("task", "token", "youtube", "https://youtu.be/abcdefghijk", {}, 1)
    assert await worker.supervise(claim, tmp_path) == {"clips": []}
    assert seen and seen[0]["step"] == 8 and seen[0]["clips_selected"] == 3


@pytest_asyncio.fixture
async def postgres(monkeypatch):
    socket = os.getenv("RELATIV_TEST_PG_SOCKET")
    if not socket:
        pytest.skip("Set RELATIV_TEST_PG_SOCKET to a disposable local PostgreSQL socket directory")
    assert Path(socket).is_absolute() and (Path(socket) / ".s.PGSQL.55471").is_socket()
    schema = "queue_" + uuid.uuid4().hex
    engine = create_async_engine("postgresql+asyncpg://queue_test@/postgres", connect_args={
        "host": socket, "port": 55471, "server_settings": {"search_path": schema},
    })
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db, "async_session", sessions)
    monkeypatch.setenv("PIPELINE_ROLE", "api")
    monkeypatch.setenv("PIPELINE_PAUSED", "0")
    for pool in dispatch.POOLS:
        monkeypatch.setenv(f"PIPELINE_{pool.upper()}_PAUSED", "0")
        monkeypatch.setenv(f"PIPELINE_{pool.upper()}_MAX_DEPTH", "1")
    try:
        async with engine.begin() as connection:
            await connection.execute(text(f"CREATE SCHEMA {schema}"))
            tables = [
                model.__table__
                for model in (RequestCounter, UserModel, TaskModel, ClipModel, CreditTransactionModel, SocialAccountModel, ScheduledPostModel)
            ]
            await connection.run_sync(Base.metadata.create_all, tables=tables)
            await connection.execute(text("CREATE UNIQUE INDEX uq_tasks_request_label ON tasks(request_label) WHERE request_label IS NOT NULL"))
            await connection.execute(text("CREATE UNIQUE INDEX uq_tasks_submission ON tasks(user_id, submission_key) WHERE submission_key IS NOT NULL"))
        async with sessions.begin() as session:
            for name in ("free", "another", "premium"):
                session.add(UserModel(id=name, email=f"{name}@example.invalid", role="creator", credit_balance=1000,
                                      plan_tier="creator_pro" if name == "premium" else "free"))
        yield sessions
    finally:
        async with engine.begin() as connection:
            await connection.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await engine.dispose()


async def submit(user, key=None, source="video"):
    async with db.async_session() as session:
        return await dispatch.admit(session, user, kind="youtube", source=source, options={"enable_editing": True},
                                    clip_count=2, submission_key=key)


@pytest.mark.asyncio
async def test_parallel_admission_claims_and_delivery(postgres, monkeypatch):
    responses = await asyncio.gather(*(submit("premium", "retry") for index in range(12)))
    assert len({response.task_id for response in responses}) == 1
    task_id = responses[0].task_id
    assert not await dispatch.claim_next("free")
    with pytest.raises(HTTPException) as caught:
        await submit("premium", "retry", "different")
    assert caught.value.status_code == 409
    claims = await asyncio.gather(*(dispatch.claim_next("premium") for index in range(12)))
    claim, = [item for item in claims if item]
    assert await dispatch.heartbeat(claim, step=4, progress=45, label="Selecting")
    clips = [{"clip_id": "one", "storage_key": "clips/one.mp4", "hyperframes_rendered": True}]
    done = await asyncio.gather(*(dispatch.finish(claim, clips=clips) for index in range(4)))
    assert sorted(done) == ["complete", "lost", "lost", "lost"]
    assert not await dispatch.heartbeat(claim, step=1, progress=10, label="Late")
    assert (await submit("premium", "retry")).status == "complete"
    assert await dispatch.task_store.get_persisted_status(task_id, user_id="another") is None
    monkeypatch.setenv("R2_PUBLIC_URL", "")
    for field in ("BUCKET", "ACCESS_KEY_ID", "SECRET_ACCESS_KEY", "ACCOUNT_ID"):
        monkeypatch.setenv(f"R2_{field}", "test")
    status = await dispatch.task_store.get_persisted_status(task_id, user_id="premium")
    assert status["partial_completion"] and "file_path" not in status["clips"][0]
    async with postgres() as session:
        assert (await session.get(UserModel, "premium")).credit_balance == 750
        assert await session.scalar(select(func.count()).select_from(CreditTransactionModel)) == 2
        assert await session.scalar(select(func.count()).select_from(ClipModel)) == 1


@pytest.mark.asyncio
async def test_capacity_and_stale_lease_refund(postgres):
    results = await asyncio.gather(submit("free"), submit("another"), return_exceptions=True)
    rejected, = [result for result in results if isinstance(result, HTTPException)]
    assert rejected.status_code == 429
    await submit("premium")
    old = await dispatch.claim_next("free")
    past = datetime.utcnow() - timedelta(hours=3)
    async with postgres.begin() as session:
        await session.execute(update(TaskModel).where(TaskModel.task_id == old.task_id).values(lease_until=past))
    new = await dispatch.claim_next("free")
    assert new.task_id == old.task_id and new.token != old.token and new.attempt == 2
    assert await dispatch.finish(old, error="stale") == "lost"
    async with postgres.begin() as session:
        await session.execute(update(TaskModel).values(lease_until=past, created_at=past))
    assert await dispatch.expire_one() and await dispatch.expire_one()
    assert not await dispatch.expire_one()
    assert await dispatch.finish(new, error="late") == "lost"
    async with postgres() as session:
        assert list(await session.scalars(select(UserModel.credit_balance))) == [1000] * 3
        assert await session.scalar(select(func.count()).select_from(CreditTransactionModel)) == 4


@pytest.mark.asyncio
async def test_delayed_retry_and_invalid_delivery(postgres):
    task = await submit("free")
    assert (await submit("free")).task_id == task.task_id
    status = await dispatch.task_store.get_persisted_status(task.task_id, user_id="free")
    assert status["queue_position"] == 1
    claim = await dispatch.claim_next("free")
    assert await dispatch.finish(claim, retry=True) == "queued"
    assert not await dispatch.claim_next("free")
    async with postgres.begin() as session:
        await session.execute(update(TaskModel).values(available_at=None))
    claim = await dispatch.claim_next("free")
    with pytest.raises(ValueError, match="durable"):
        await dispatch.finish(claim, clips=[{"clip_id": "missing"}])
    assert await dispatch.finish(claim, retry=True) == "failed"
    async with postgres() as session:
        assert (await session.get(UserModel, "free")).credit_balance == 1000


@pytest.mark.asyncio
async def test_twenty_users_poll_while_three_consumers_drain(postgres, monkeypatch):
    from backend import main
    from backend.routers import auth_router

    users = [f"fixture-{index}" for index in range(20)]
    async with postgres.begin() as session:
        for index, user in enumerate(users):
            session.add(UserModel(id=user, email=f"{user}@example.invalid", role="creator",
                                  credit_balance=1000, plan_tier="free" if index < 10 else "creator_pro"))
    for pool in dispatch.POOLS:
        monkeypatch.setenv(f"PIPELINE_{pool.upper()}_MAX_DEPTH", "10")
    monkeypatch.setattr(db, "_DB_AVAILABLE", True)
    monkeypatch.setenv("R2_ENDPOINT", "https://r2.invalid")
    monkeypatch.setenv("R2_PUBLIC_URL", "")
    for field in ("BUCKET", "ACCESS_KEY_ID", "SECRET_ACCESS_KEY"):
        monkeypatch.setenv(f"R2_{field}", "test")

    async def identity(request, session):
        return SimpleNamespace(id=request.headers["x-fixture-id"])

    monkeypatch.setattr(auth_router, "get_current_user", identity)
    admissions = await asyncio.gather(*(submit(user) for user in users))
    requests = {row.task_id: user for row, user in zip(admissions, users)}
    assert len(requests) == 20
    assert await dispatch.claim_next("premium", minimum_age=60) is None
    claimed = set()

    async def consume(pool):
        while claim := await dispatch.claim_next(pool):
            assert claim.task_id not in claimed
            claimed.add(claim.task_id)
            expected = "free" if users.index(requests[claim.task_id]) < 10 else "premium"
            assert pool == expected
            assert await dispatch.heartbeat(claim, step=4, progress=40, label="Rendering")
            clip = {"clip_id": uuid.uuid4().hex, "storage_key": f"clips/{claim.task_id}/fixture.mp4"}
            assert await dispatch.publish_clip(claim, 0, clip)
            assert await dispatch.finish(claim) == "complete"

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
        async def poll(task_id, user):
            result = await client.get("/api/v1/status/" + task_id, headers={"x-fixture-id": user})
            assert result.status_code == 200 and result.json()["task_id"] == task_id
            return result.json()["status"]

        await asyncio.gather(consume("free"), consume("premium"), consume("premium"),
                             *(poll(task, user) for task, user in requests.items()))
        assert claimed == set(requests)
        final = await asyncio.gather(*(poll(task, user) for task, user in requests.items()))
        assert final == ["complete"] * 20
    async with postgres() as session:
        assert await session.scalar(select(func.count()).select_from(ClipModel)) == 20
        assert await session.scalar(select(func.count()).select_from(CreditTransactionModel)) == 40
        assert list(await session.scalars(select(UserModel.credit_balance).where(UserModel.id.in_(users)))) == [800] * 20


@pytest.mark.asyncio
async def test_runpod_checkpoint_fenced_across_worker_restart(postgres):
    await submit("premium")
    owner = await dispatch.claim_next("premium")
    assert await dispatch.runpod_checkpoint(owner, "audio") is None
    with pytest.raises(RuntimeError, match="unknown"):
        await dispatch.runpod_checkpoint(owner, "audio")
    await dispatch.runpod_checkpoint(owner, "audio", "original-job")
    async with postgres.begin() as session:
        await session.execute(update(TaskModel).values(lease_until=datetime.utcnow() - timedelta(minutes=1)))
    replacement = await dispatch.claim_next("premium")
    with pytest.raises(RuntimeError, match="lease"):
        await dispatch.runpod_checkpoint(owner, "audio")
    assert await dispatch.runpod_checkpoint(replacement, "audio") == "original-job"
    assert await dispatch.finish(replacement, error="stopped") == "failed"
    async with postgres() as session:
        assert "runpod_jobs" not in (await session.get(TaskModel, owner.task_id)).job_payload


@pytest.mark.asyncio
async def test_progressive_worker_delivers_before_batch_and_preserves_rank(postgres, monkeypatch):
    from backend.routers import youtube_router
    monkeypatch.setenv("PIPELINE_PROGRESSIVE_CLIPS", "1")
    admission = await submit("premium")
    claim = await dispatch.claim_next("premium")
    ready = asyncio.Event()
    original_publish = dispatch.publish_clip

    async def publish(*args):
        accepted = await original_publish(*args)
        ready.set()
        return accepted

    async def orchestrate(*args, on_clip, **kwargs):
        await asyncio.to_thread(on_clip, 1, {"clip_id": "second", "start": 10})
        await asyncio.wait_for(ready.wait(), 3)
        status = await dispatch.task_store.get_persisted_status(admission.task_id, user_id="premium")
        assert status["status"] == "processing" and status["clips_ready"] == 1
        assert status["clips"][0]["clip_id"] == "second"
        assert await dispatch.task_store.get_persisted_status(admission.task_id, user_id="free") is None
        await asyncio.to_thread(on_clip, 0, {"clip_id": "first", "start": 30, "hyperframes_rendered": True})
        return {"clips": []}

    monkeypatch.setattr(dispatch, "publish_clip", publish)
    monkeypatch.setattr(youtube_router, "run_youtube_orchestrator", orchestrate)
    monkeypatch.setattr(worker_media, "stage_clips", lambda task, token, clips: [
        {**clips[0], "storage_key": "clips/" + clips[0]["clip_id"] + ".mp4"}])
    rows = await worker.render(claim, Mock())
    assert await dispatch.finish(claim, clips=rows) == "complete"
    status = await dispatch.task_store.get_persisted_status(admission.task_id, user_id="premium")
    assert [clip["clip_id"] for clip in status["clips"]] == ["first", "second"]
    async with postgres() as session:
        assert (await session.get(UserModel, "premium")).credit_balance == 550
        task = await session.get(TaskModel, claim.task_id)
        assert sum(span["stage"] == "first_clip" for span in task.step_times) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("crash", ["timeout", "lease", "sweep"])
async def test_preserve_delivered_clips_on_crash(postgres, crash):
    await submit("free")
    claim = await dispatch.claim_next("free")
    clip = {"clip_id": "ready", "storage_key": "clips/ready.mp4"}
    assert await dispatch.publish_clip(claim, 0, clip)
    assert await dispatch.publish_clip(claim, 0, clip)
    assert not await dispatch.publish_clip(claim, 0, {**clip, "clip_id": "duplicate"})
    if crash == "timeout":
        assert await dispatch.finish(claim, retry=True, error="timeout") == "complete"
    else:
        async with postgres.begin() as session:
            await session.execute(update(TaskModel).values(lease_until=datetime.utcnow() - timedelta(minutes=1)))
        assert not await dispatch.publish_clip(claim, 1, {**clip, "clip_id": "late"})
        if crash == "lease":
            assert await dispatch.claim_next("free") is None
        else:
            assert await dispatch.expire_one()
    assert await dispatch.finish(claim, error="late") == "lost"
    async with postgres() as session:
        assert (await session.get(UserModel, "free")).credit_balance == 800
        assert (await session.get(TaskModel, claim.task_id)).status == "complete"
        assert await session.scalar(select(func.count()).select_from(ClipModel)) == 1
        assert await session.scalar(select(func.count()).select_from(CreditTransactionModel)) == 2


@pytest.mark.asyncio
async def test_api_to_worker_to_private_delivery(postgres, monkeypatch):
    from backend import main
    from backend.routers import auth_router, youtube_router

    monkeypatch.setattr(db, "_DB_AVAILABLE", True)
    monkeypatch.setenv("R2_ENDPOINT", "https://media.invalid")
    monkeypatch.setenv("R2_PUBLIC_URL", "")
    for field in ("BUCKET", "ACCESS_KEY_ID", "SECRET_ACCESS_KEY"):
        monkeypatch.setenv(f"R2_{field}", "test")
    viewer = SimpleNamespace(id="premium")

    async def user():
        return viewer

    monkeypatch.setitem(main.app.dependency_overrides, auth_router.get_current_user, user)
    monkeypatch.setattr(auth_router, "get_current_user", AsyncMock(return_value=viewer))
    orchestrator = AsyncMock(return_value={"clips": [{"clip_id": "original"}]})
    monkeypatch.setattr(youtube_router, "run_youtube_orchestrator", orchestrator)
    monkeypatch.setattr(worker_media, "stage_clips", Mock(return_value=[{
        "clip_id": "staged", "storage_key": "clips/task/staged.mp4", "thumb_storage_url": "/thumbnail/staged",
    }]))

    async def supervise(claim, directory):
        return {"clips": await worker.render(claim, Mock())}

    monkeypatch.setattr(worker, "supervise", supervise)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
        response = await client.post("/api/v1/process/youtube", json={
            "url": "https://youtu.be/abcdefghijk", "worker_pool": "free", "clip_count": 1,
        })
        assert response.status_code == 200, response.text
        status_url = "/api/v1/status/" + response.json()["task_id"]
        assert (await client.get(status_url)).json()["status"] == "queued"
        assert not await dispatch.claim_next("free")
        await worker.execute(await dispatch.claim_next("premium"))
        async with postgres() as session:
            task = await session.get(TaskModel, response.json()["task_id"])
            assert [entry["stage"] for entry in task.step_times] == ["queue", "processing", "first_clip"]
            assert all(entry["duration_ms"] >= 0 for entry in task.step_times)
        assert "worker_pool" not in orchestrator.await_args.kwargs
        result = (await client.get(status_url)).json()
        assert result["status"] == "complete"
        assert "X-Amz-Signature=" in result["clips"][0]["download_url"]
        assert (await client.get("/download/staged")).status_code == 307
        assert (await client.get("/api/v1/download-ticket/staged")).status_code == 200
        viewer.id = "another"
        for path in (status_url, "/download/staged", "/api/v1/download-ticket/staged", "/thumbnail/staged"):
            assert (await client.get(path)).status_code == 404


@pytest.mark.asyncio
async def test_overflow_skips_host_local_library_media(postgres):
    async with postgres() as session:
        await dispatch.admit(session, "premium", kind="youtube", source="fixture", clip_count=1,
                             options={"creative_options": {"library_media": ["local.video"]}})
    assert not await dispatch.claim_next("premium", portable_only=True)
    assert await dispatch.claim_next("premium")
    await submit("free")
    assert await dispatch.claim_next("free", portable_only=True)


@pytest.mark.asyncio
async def test_worker_finish_never_enqueues_youtube_uploads(postgres):
    """Finished renders persist clips but never queue a YouTube upload."""
    async with postgres.begin() as session:
        session.add(SocialAccountModel(
            id="yt-acct-1",
            user_id="premium",
            platform="youtube",
            platform_account_id="UC-auto-1",
            account_handle="@creator",
            account_name="Creator",
            access_token="tok-1",
            youtube_auto_upload={
                "visibility": "private",
                "channel_id": "UC-auto-1",
                "grant": "grant-1",
            },
        ))
    admission = await submit("premium", source="https://youtu.be/dQw4w9WgXcQ")
    claim = await dispatch.claim_next("premium")
    assert claim is not None
    status = await dispatch.finish(claim, clips=[{
        "clip_id": "clip-auto-1",
        "start": 0.0,
        "end": 25.0,
        "duration_s": 25.0,
        "viral_title": "Auto Title",
        "caption": "Hook line",
        "description": "Concise upload description.",
        "hashtags": "#shorts #podcast",
        "storage_key": f"clips/{admission.task_id}/token/clip-auto-1.mp4",
    }])
    assert status == "complete"
    async with postgres() as session:
        clip_row = await session.scalar(select(ClipModel).where(ClipModel.clip_id == "clip-auto-1"))
        post_row = await session.scalar(select(ScheduledPostModel).where(ScheduledPostModel.clip_id == "clip-auto-1"))
        assert clip_row is not None
        assert clip_row.description == "Concise upload description."
        assert post_row is None


@pytest.mark.asyncio
async def test_checked_worker_requires_report_before_settlement(postgres):
    async with postgres() as session:
        row = await dispatch.admit(
            session, "premium", kind="youtube", source="https://youtu.be/abcdefghijk",
            options={"creative_options": {"copyright_check": True}}, clip_count=1,
        )
    claim = await dispatch.claim_next("premium")
    assert claim is not None
    status = await dispatch.finish(claim, clips=[{
        "clip_id": "stale", "storage_key": f"clips/{row.task_id}/stale.mp4",
    }])
    assert status == "failed"
    async with postgres() as session:
        assert await session.scalar(select(func.count()).select_from(ClipModel)) == 0
        assert (await session.get(UserModel, "premium")).credit_balance == 1000


@pytest.mark.asyncio
async def test_checked_retry_ignores_volatile_lookup_but_not_switch(postgres):
    async def submit_checked(channels, enabled=True):
        creative = {"copyright_check": True, "rights_context": {
            "source_id": "abcdefghijk", "channels": channels, "claims": [],
        }} if enabled else {}
        async with postgres() as session:
            return await dispatch.admit(
                session, "premium", kind="youtube", source="https://youtu.be/abcdefghijk",
                options={"creative_options": creative}, clip_count=1, submission_key="same",
            )
    initial = await submit_checked(["UC1"])
    retry = await submit_checked([])
    assert retry.task_id == initial.task_id
    with pytest.raises(HTTPException) as conflict:
        await submit_checked([], False)
    assert conflict.value.status_code == 409
    claim = await dispatch.claim_next("premium")
    assert claim.payload["options"]["rights_context"]["channels"] == ["UC1"]
    async with postgres() as session:
        assert (await session.get(UserModel, "premium")).credit_balance == 800


@pytest.mark.asyncio
@pytest.mark.parametrize("report", [
    {"hold": False},
    {"risk": "high", "hold": False, "source_id": "abcdefghijk"},
    {"risk": "uncertain", "hold": True, "source_id": "abcdefghijk"},
    {"risk": "lower", "hold": False, "source_id": "other-source"},
])
async def test_checked_settlement_rejects_invalid_or_overlong_delivery(postgres, report):
    async with postgres() as session:
        await dispatch.admit(
            session, "premium", kind="youtube", source="https://youtu.be/abcdefghijk",
            options={"creative_options": {"copyright_check": True, "rights_context": {
                "source_id": "abcdefghijk", "channels": ["UC1"]}}}, clip_count=1,
        )
    claim = await dispatch.claim_next("premium")
    assert await dispatch.finish(claim, clips=[{
        "clip_id": "broken", "storage_key": "clips/broken.mp4", "start": 0., "end": 61.,
        "duration_s": 61., "copyright_check": {
            "measured_seconds": 61., "shortened": False, "reasons": ["test"],
            "reference_count": 0, "channel_id": "UC1", **report,
        },
    }]) == "failed"
    async with postgres() as session:
        assert (await session.get(UserModel, "premium")).credit_balance == 1000
        assert await session.scalar(select(func.count()).select_from(ClipModel)) == 0


@pytest.mark.asyncio
async def test_checked_postgres_delivery_and_remake(postgres, monkeypatch, tmp_path):
    from backend.routers import editor_router, feedback_router, youtube_router
    from backend.services import rights_review

    source = "https://youtu.be/abcdefghijk?t=42"
    user = SimpleNamespace(id="premium")
    monkeypatch.setattr(rights_review, "fetch_youtube_channel_info", AsyncMock(
        return_value={"platform_account_id": "UC1"}))
    async with postgres.begin() as session:
        # Existing production installs use the JSONB migration, unlike a new ORM schema.
        await session.execute(text("ALTER TABLE clips ALTER COLUMN copyright_check TYPE JSONB USING copyright_check::jsonb"))
        session.add(SocialAccountModel(
            user_id=user.id, platform="youtube", platform_account_id="UC1", account_handle="@creator",
            access_token="test", youtube_auto_upload={"visibility": "private", "channel_id": "UC1", "grant": "approval"},
        ))
    async with postgres() as session:
        admission = await youtube_router.process_checked_youtube_url(
            {"url": source, "clip_count": 2, "enable_editing": False}, user, session,
        )
    claim = await dispatch.claim_next("premium")
    assert claim.payload["options"]["rights_context"]["source_id"] == "abcdefghijk"
    assert "access_token" not in str(claim.payload)
    results = []
    for name, start, hold in [("review", 0, True), ("ready", 80, False)]:
        results.append({
            "clip_id": name, "storage_key": f"clips/{name}.mp4", "start": start, "end": start + 35,
            "duration_s": 35, "copyright_check": {
                "source_id": "abcdefghijk", "channel_id": "UC1", "measured_seconds": 35,
                "hold": hold, "risk": "uncertain" if hold else "lower", "reasons": ["test"],
                "reference_count": 0, "shortened": False,
            },
        })
    assert await dispatch.finish(claim, clips=results) == "complete"
    async with postgres() as session:
        # Nothing uploads automatically: a finished clip waits for a per-clip confirmation.
        assert list(await session.scalars(select(ScheduledPostModel.clip_id))) == []
        assert (await session.get(UserModel, user.id)).credit_balance == 600
        await feedback_router.report_claim("review", feedback_router.ClaimReport(reported=True), session, user)
        context = await rights_review.source_context(session, user.id, "https://youtube.com/watch?v=abcdefghijk")
        assert context["claims"] == [[0, 35]]
        assert (await session.get(TaskModel, admission.task_id)).status == "complete"
        monkeypatch.setattr(editor_router, "TEMP_DIR", tmp_path)
        monkeypatch.setattr(editor_router, "_resolve_clip_source_url", lambda c: "fake")
        monkeypatch.setattr(editor_router, "_materialize_source_clip", lambda c, p: p)
        monkeypatch.setattr(editor_router, "_make_rough_cut", Mock())
        monkeypatch.setattr(editor_router, "_render", lambda src, dst, *args: dst.write_bytes(b"edited"))
        monkeypatch.setattr(editor_router, "_run", Mock())
        monkeypatch.setattr(editor_router, "build_ass", lambda *a: {"word": "", "style": {}})
        monkeypatch.setattr(editor_router, "_stage_remade_clip", lambda *a: ("edited.mp4", "https://example.invalid", None))
        result = await editor_router.remake_clip("ready", editor_router.ClipRemakeRequest(
            start=1, end=20, caption_style=editor_router.CaptionStylePayload(),
        ), user, session)
        assert result["clip"]["copyright_check"]["hold"] is True
        assert await session.scalar(select(ScheduledPostModel.status)) is None


@pytest.mark.asyncio
async def test_progressive_checked_settlement_validates_persisted_clip_model(monkeypatch):
    """Progressive delivery must validate the persisted ClipModel, not a bare clip_id dict."""
    settled = []
    monkeypatch.setattr(dispatch, "settle_job", AsyncMock(side_effect=lambda *a, **kw: settled.append(kw)))

    valid_report = {
        "source_id": "9PbHCVmw7nE", "channel_id": "UCother", "measured_seconds": 58.751,
        "hold": True, "risk": "uncertain", "reasons": ["Source ownership could not be linked."],
        "reference_count": 0, "shortened": False,
    }
    # Simulate Postgres REAL (float4) round-trip precision loss on duration_s.
    persisted = ClipModel(
        task_id="t-prog", clip_id="c1", start=10.0, end=68.751, duration_s=58.750999450683594,
        storage_key="clips/t-prog/tok/c1.mp4", copyright_check=valid_report,
    )
    row = TaskModel(
        task_id="t-prog", user_id="u1", url="https://www.youtube.com/watch?v=9PbHCVmw7nE",
        status="processing", clips_requested=1,
        job_payload={
            "reservation": {"task_id": "t-prog", "user_id": "u1", "reserved": 200, "requested_clips": 1,
                            "is_remake": False, "balance_after": 800, "enable_editing": False},
            "options": {"creative_options": {"copyright_check": True},
                        "rights_context": {"source_id": "9PbHCVmw7nE", "channels": [], "claims": []}},
            "delivered": {"0": {"id": "c1", "edited": False}},
        },
    )
    deleted = []
    session = SimpleNamespace(
        scalars=AsyncMock(return_value=[persisted]),
        delete=AsyncMock(side_effect=deleted.append),
        add_all=Mock(),
    )
    await dispatch._settle(session, row, (), None)
    assert row.status == "complete"
    assert row.error is None
    assert row.clips_selected == 1
    assert deleted == []
    assert settled[-1]["output_clips"] == 1 and settled[-1]["failed"] is False

    # And an invalid persisted clip must still fail closed and be removed.
    bad_clip = ClipModel(
        task_id="t-prog", clip_id="c2", start=0.0, end=65.0, duration_s=65.0,
        storage_key="clips/t-prog/tok/c2.mp4",
        copyright_check={**valid_report, "measured_seconds": 65.0},
    )
    row.job_payload = {**row.job_payload, "delivered": {"0": {"id": "c2", "edited": False}}}
    session.scalars = AsyncMock(return_value=[bad_clip])
    await dispatch._settle(session, row, (), None)
    assert row.status == "failed"
    assert row.error == "Copyright check unavailable. Please retry later."
    assert deleted == [bad_clip]
    assert settled[-1]["output_clips"] == 0 and settled[-1]["failed"] is True


@pytest.mark.asyncio
async def test_settlement_preserves_the_selection_count(monkeypatch):
    """A render failure must not look like a story that never passed selection."""
    settled = []
    monkeypatch.setattr(dispatch, "settle_job", AsyncMock(side_effect=lambda *a, **kw: settled.append(kw)))
    persisted = [
        ClipModel(task_id="t-selected", clip_id=f"c{i}", start=float(i * 10), end=float(i * 10 + 8),
                  duration_s=8.0, storage_key=f"clips/t-selected/c{i}.mp4")
        for i in range(2)
    ]
    row = TaskModel(
        task_id="t-selected", user_id="u1",
        url="https://www.youtube.com/watch?v=9PbHCVmw7nE",
        status="processing", clips_requested=3, clips_selected=3,
        job_payload={
            "reservation": {"task_id": "t-selected", "user_id": "u1", "reserved": 600,
                            "requested_clips": 3, "is_remake": False, "balance_after": 0,
                            "enable_editing": False},
            "options": {},
            "delivered": {"0": {"id": "c0", "edited": False}, "1": {"id": "c1", "edited": False}},
        },
    )
    session = SimpleNamespace(scalars=AsyncMock(return_value=persisted), delete=AsyncMock(), add_all=Mock())
    await dispatch._settle(session, row, (), None)
    assert row.status == "complete"
    assert row.clips_selected == 3
    assert settled[-1]["output_clips"] == 2


@pytest.mark.parametrize("user", [
    SimpleNamespace(plan_tier="free", polar_subscription_status="none", is_admin=True, email="founder@example.com"),
    SimpleNamespace(plan_tier="free", polar_subscription_status="ended", is_admin=False, email="deeprajsharma@relativclips.com"),
    SimpleNamespace(plan_tier="free", polar_subscription_status="none", is_admin=False, email="deeprajsharma592@gmail.com"),
])
def test_admin_routes_to_premium_even_on_free_plan(user):
    assert dispatch.pool_for(user) == "premium"


def test_youtube_sign_in_requests_file_without_retry():
    outcome = worker.failure(worker.residential_downloader.YouTubeSignInRequired())
    assert not outcome.get("retry")
    assert "Use Upload" in outcome["error"]


def test_cpu_child_settings_do_not_affect_gpu_or_free(monkeypatch):
    from types import SimpleNamespace
    job = SimpleNamespace(kind="youtube", task_id="cpu-job")
    monkeypatch.setenv("AZURE_CPU_SEGMENTS", "1")
    monkeypatch.setenv("PIPELINE_ROLE", "premium")
    monkeypatch.setenv("JL_RENDER_ENABLED", "0")
    monkeypatch.setenv("RUNPOD_RENDER_ENABLED", "1")
    monkeypatch.setenv("RUNPOD_RENDER_PERCENT", "0")
    assert worker._render_env(job) == {"LOQ_CPU_SEGMENTS": "1", "PIPELINE_CLIP_PARALLELISM": "1"}
    monkeypatch.setenv("RUNPOD_RENDER_TASK_IDS", job.task_id)
    assert not worker._render_env(job)
    monkeypatch.setenv("PIPELINE_ROLE", "free")
    assert not worker._render_env(job)


def test_media_errors_do_not_send_users_to_sign_in():
    for code in worker.residential_downloader.YouTubeMediaUnavailable.codes:
        result = worker.failure(worker.residential_downloader.YouTubeMediaUnavailable(code))
        assert "sign-in" not in result["error"]
        assert "Upload" in result["error"]
    forbidden = worker.failure(worker.residential_downloader.YouTubeMediaUnavailable("youtube_media_forbidden"))
    assert forbidden["retry"] is True
    fmt = worker.failure(worker.residential_downloader.YouTubeMediaUnavailable("youtube_format_unavailable"))
    assert not fmt.get("retry")


@pytest.mark.asyncio
@pytest.mark.parametrize("tier,limit", [("creator_go", 1), ("creator_pro", 2), ("creator_max", 4)])
async def test_account_slots_and_gapless_clip_numbers(postgres, monkeypatch, tier, limit):
    monkeypatch.setenv("PIPELINE_PREMIUM_MAX_DEPTH", "30")
    async with postgres.begin() as session:
        user = await session.get(UserModel, "premium")
        user.plan_tier = tier
        user.credit_balance = 10000
    results = await asyncio.gather(*(submit("premium", str(i)) for i in range(8)), return_exceptions=True)
    admitted = [r for r in results if not isinstance(r, Exception)]
    rejected = [r for r in results if isinstance(r, Exception)]
    assert {r.request_label for r in admitted} == {f"Clip#{i}" for i in range(limit)}
    assert len(rejected) == 8 - limit
    assert all(isinstance(r, HTTPException) and r.detail["code"] == "ACTIVE_JOB_LIMIT" for r in rejected)
    retry = await submit("premium", str(results.index(admitted[0])))
    assert retry.task_id == admitted[0].task_id and retry.request_label == admitted[0].request_label
    async with postgres() as session:
        assert (await session.get(UserModel, "premium")).credit_balance == 10000 - limit * 500
        await dispatch.cancel_task(session, "premium", retry.task_id)
    assert (await submit("premium", "next")).request_label == f"Clip#{limit}"
    assert (await submit("free", "first")).request_label == f"Clip#{limit + 1}"


@pytest.mark.asyncio
async def test_shared_slots_with_independent_workflow_numbers(postgres, monkeypatch):
    from backend.routers import faceless_router as stories
    from backend.services import edit_access
    monkeypatch.setenv("PIPELINE_PREMIUM_MAX_DEPTH", "10")
    monkeypatch.setattr(edit_access, "is_edit_beta_user", lambda *a, **kw: True)
    monkeypatch.setattr(stories, "_require_faceless_access", lambda user: None)
    async with postgres.begin() as session:
        user = await session.get(UserModel, "premium")
        user.credit_balance = 10000
    async with postgres() as session:
        edit = await dispatch.admit(session, "premium", kind="edit", source="test", clip_count=1,
                                    options={"creative_options": {"brief": {"tier": "go"}}})
    assert edit.request_label == "THEdit#1"
    req = stories.FacelessJobRequest(topic="test", include_images=False, idempotency_key="story")
    async with postgres() as session:
        story = await stories.create_faceless_job(req, user, session)
        retry = await stories.create_faceless_job(req, user, session)
    assert story["request_label"] == retry["request_label"] == "Faceless#1"
    with pytest.raises(HTTPException) as error:
        await submit("premium", "blocked")
    assert error.value.status_code == 409
    async with postgres() as session:
        await dispatch.cancel_task(session, "premium", edit.task_id)
    assert (await submit("premium", "accepted")).request_label == "Clip#0"


@pytest.mark.asyncio
async def test_legacy_and_durable_clips_share_account_sequence(postgres):
    from backend.utils import task_queue
    from backend.utils.task_store import TaskStatus

    task = {"task_id": str(uuid.uuid4()), "url": "upload", "status": TaskStatus.QUEUED}
    async with postgres() as session:
        await task_queue.admit_user_task(session, user_id="premium", plan_concurrency=2, conflict_detail="full")
        await task_queue.persist_task_and_reserve(
            session, task=task, user_id="premium", clips_requested=1, is_remake=False,
            enable_editing=False, conflict_detail="full", on_cleanup=Mock(), log_label="Local",
        )
    assert task["request_label"] == "Clip#0"
    assert (await submit("premium", "youtube")).request_label == "Clip#1"
    with pytest.raises(HTTPException) as error:
        await submit("premium", "full")
    assert error.value.detail["code"] == "ACTIVE_JOB_LIMIT"


@pytest.mark.asyncio
async def test_insufficient_credits_and_rollback_do_not_consume_numbers(postgres, monkeypatch):
    async with postgres.begin() as session:
        (await session.get(UserModel, "free")).credit_balance = 0
    with pytest.raises(HTTPException) as error:
        await submit("free", "unfunded")
    assert error.value.status_code == 402
    async with postgres.begin() as session:
        user = await session.get(UserModel, "free")
        assert await session.get(RequestCounter, "Clip") is None
        user.credit_balance = 500
    async with postgres() as session:
        monkeypatch.setattr(session, "commit", AsyncMock(side_effect=RuntimeError("commit failed")))
        with pytest.raises(RuntimeError, match="commit failed"):
            await dispatch.admit(session, "free", kind="local", source="upload", source_key="fixture", options={}, clip_count=1)
    assert (await submit("free", "funded")).request_label == "Clip#0"


@pytest.mark.asyncio
async def test_parallel_retries_share_one_number_and_charge(postgres):
    responses = await asyncio.gather(*(submit("free", "same-key") for _ in range(6)))
    assert len({response.task_id for response in responses}) == 1
    assert {response.request_label for response in responses} == {"Clip#0"}
    async with postgres() as session:
        user = await session.get(UserModel, "free")
        assert (await session.get(RequestCounter, "Clip")).last_number == 0
        assert user.credit_balance == 500


@pytest.mark.asyncio
async def test_global_numbers_across_accounts_and_pools(postgres, monkeypatch):
    monkeypatch.setenv("PIPELINE_FREE_MAX_DEPTH", "10")
    jobs = await asyncio.gather(*(submit(owner, "first") for owner in ("free", "another", "premium")))
    assert {job.request_label for job in jobs} == {"Clip#0", "Clip#1", "Clip#2"}
