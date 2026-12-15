import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import create_engine, text

from backend import overflow, worker


def test_lock_excludes_second_controller(tmp_path, monkeypatch):
    monkeypatch.setattr(overflow, "LOCK", tmp_path / "lock")
    with overflow.slot_lock(), pytest.raises(BlockingIOError):
        overflow.slot_lock()
    with overflow.slot_lock():
        pass


def test_free_masks_premium_secrets(monkeypatch):
    assert overflow.child_env("free")["CUDA_VISIBLE_DEVICES"] == ""
    monkeypatch.setenv("RESIDENTIAL_DOWNLOAD_URL", "https://example.invalid")
    assert overflow.child_env("premium")["RESIDENTIAL_DOWNLOAD_URL"] == "http://127.0.0.1:8765"
    for key in ("RUNPOD_API_KEY", "RESIDENTIAL_DOWNLOAD_TOKEN"):
        monkeypatch.setenv(key, "fixture")
        assert overflow.child_env("free")[key] == ""
        assert overflow.child_env("premium")[key] == "fixture"
    with pytest.raises(KeyError):
        overflow.child_env("legacy")


def test_resource_headroom(tmp_path, monkeypatch):
    monkeypatch.setattr(overflow.os, "sched_getaffinity", lambda _: range(8), raising=False)
    monkeypatch.setattr(overflow.os, "getloadavg", lambda: (2, 0, 0))
    monkeypatch.setenv("OVERFLOW_JOB_MIB", "4096")
    assert not overflow.resources_ok(tmp_path)
    (tmp_path / "net").mkdir()
    tcp = tmp_path / "net/tcp"
    tcp.write_text("header\n")
    memory = tmp_path / "meminfo"
    memory.write_text("MemAvailable: 4194304 kB")
    assert not overflow.resources_ok(tmp_path)
    memory.write_text("MemAvailable: 5242880 kB")
    assert overflow.resources_ok(tmp_path)
    for port in (8765, 8766):
        tcp.write_text(f"header\n0: 0100007F:{port:X} remote 01\n")
        assert not overflow.resources_ok(tmp_path)
    tcp.write_text("header\n")
    monkeypatch.setattr(overflow.os, "getloadavg", lambda: (7, 0, 0))
    assert not overflow.resources_ok(tmp_path)


def test_queue_priority_and_eligibility(monkeypatch):
    now = datetime(2026, 12, 15)
    monkeypatch.setattr(worker.dispatch, "_now", lambda: now)
    monkeypatch.setenv("OVERFLOW_PREMIUM_DELAY_SECONDS", "60")
    monkeypatch.setenv("PIPELINE_QUEUE_TTL_SECONDS", "7200")
    with create_engine("sqlite://").connect() as conn:
        @asynccontextmanager
        async def session():
            yield Mock(scalar=AsyncMock(side_effect=conn.scalar))

        monkeypatch.setattr(worker.db, "async_session", session)
        conn.execute(text("CREATE TABLE tasks (worker_pool, status, attempts, created_at, "
                          "available_at, lease_until)"))

        def add(pool, age, attempts=0, wait=None):
            conn.execute(text("INSERT INTO tasks VALUES (:pool, 'queued', :attempts, "
                              ":created, :wait, NULL)"),
                         dict(pool=pool, attempts=attempts, created=now - timedelta(seconds=age),
                              wait=wait))

        add("premium", 30)
        add("premium", 90, attempts=worker.dispatch.MAX_ATTEMPTS)
        add("premium", 90, wait=now + timedelta(minutes=1))
        add("premium", 7300)
        assert asyncio.run(overflow.next_pool()) is None
        add("free", 1)
        assert asyncio.run(overflow.next_pool()) == "free"
        add("premium", 61)
        assert asyncio.run(overflow.next_pool()) == "premium"


@pytest.mark.parametrize("pool,provider", [("premium", "runpod"), ("free", "local")])
def test_one_lease_only_after_preflight(monkeypatch, pool, provider):
    monkeypatch.setenv("OVERFLOW_PREMIUM_DELAY_SECONDS", "60")
    monkeypatch.setenv("PIPELINE_ROLE", pool)
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "auto")
    monkeypatch.setattr(worker, "select_transcription_provider", Mock())
    monkeypatch.setattr(worker.worker_media, "_config", Mock())
    monkeypatch.setattr(worker.residential_downloader, "is_reachable", lambda: True)
    monkeypatch.setattr(overflow, "resources_ok", lambda: True)
    monkeypatch.setattr(overflow, "next_pool", AsyncMock(return_value=pool))
    claim = object()
    monkeypatch.setattr(worker.dispatch, "claim_next", AsyncMock(return_value=claim))
    monkeypatch.setattr(worker, "execute", AsyncMock())
    stopping = asyncio.Event()
    with pytest.raises(RuntimeError):
        asyncio.run(overflow.run_one(pool, stopping))
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", provider)
    stopping.set()
    asyncio.run(overflow.run_one(pool, stopping))
    worker.dispatch.claim_next.assert_not_awaited()
    stopping.clear()
    asyncio.run(overflow.run_one(pool, stopping))
    worker.dispatch.claim_next.assert_awaited_once_with(
        pool, minimum_age=60 if pool == "premium" else 0, portable_only=True)
    worker.execute.assert_awaited_once_with(claim)


def test_stop_drains_child(monkeypatch):
    stopping = asyncio.Event()
    child = Mock()

    async def drain():
        stopping.set()
        await asyncio.sleep(0)
        return 0

    child.wait = AsyncMock(side_effect=drain)
    spawn = AsyncMock(return_value=child)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(overflow, "resources_ok", lambda: True)
    monkeypatch.setattr(overflow, "next_pool", AsyncMock(return_value="premium"))
    asyncio.run(overflow.serve(Mock(), stopping))
    spawn.assert_awaited_once()
    env = spawn.await_args.kwargs["env"]
    assert (env["PIPELINE_ROLE"], env["TRANSCRIPTION_PROVIDER"]) == ("premium", "runpod")
    child.wait.assert_awaited_once()
    child.terminate.assert_not_called()
    child.kill.assert_not_called()
