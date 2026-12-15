import asyncio
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from backend.database.models import TaskModel
from backend.routers import admin_router as admin


def test_overview_requires_admin():
    route = next(route for route in admin.router.routes if route.endpoint is admin.admin_overview)
    assert admin.require_admin in [dep.call for dep in route.dependant.dependencies]


def test_stage_totals_ignore_legacy_and_private_fields():
    assert admin._stage_totals({"stage": "render", "duration_ms": 1}) == {}
    assert admin._stage_totals([
        None, {"step": 1, "started_at": "yesterday"},
        {"stage": "private", "duration_ms": 42},
        {"stage": ["render"], "duration_ms": 42},
        {"stage": "queue", "duration_ms": True},
        {"stage": "queue", "duration_ms": -1},
        {"stage": "queue", "duration_ms": "42"},
        {"stage": "runpod_queue", "duration_ms": 0},
        {"stage": "render", "duration_ms": 2, "url": "private"},
        {"stage": "render", "duration_ms": 5},
    ]) == {"runpod_queue": 0, "render": 7}


def test_distributed_counts_and_bounded_timings(monkeypatch):
    monkeypatch.setattr(admin, "_SAMPLE_LIMIT", 3)
    now = datetime.utcnow()

    def job(pool, age, status="complete"):
        return TaskModel(
            url="private", worker_pool=pool, status=status,
            updated_at=now - timedelta(hours=age),
            step_times=[{"stage": "processing", "duration_ms": age * 1000}],
        )

    async def check():
        engine = create_async_engine("sqlite+aiosqlite://")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(TaskModel.__table__.create)
            async with AsyncSession(engine) as session:
                session.add_all([
                    job("free", 1), job("premium", 2), job("premium", 3),
                    job("free", 4), job("free", 25), job("free", 0, "failed"),
                    job("premium", 0, "processing"), job("free", 0, "processing"),
                    job("free", 0, "queued"),
                ])
                await session.flush()
                assert await admin._task_counts(session) == {
                    "complete": 5, "failed": 1, "processing": 2, "queued": 1,
                }
                summary = await admin._performance(session, now - timedelta(days=1))
                groups = summary["groups"]
                assert groups["all"] == {"jobs": 3, "stages": [
                    {"stage": "processing", "count": 3, "p50_ms": 2000, "p95_ms": 3000},
                ]}
                assert groups["premium"]["stages"][0]["p50_ms"] == 2500
                assert groups["free"]["jobs"] == 1
                recent = await admin._performance(session, now - timedelta(hours=1))
                assert recent["groups"]["premium"] == {"jobs": 0, "stages": []}
                assert recent["groups"]["all"]["jobs"] == 1
        finally:
            await engine.dispose()

    asyncio.run(check())
