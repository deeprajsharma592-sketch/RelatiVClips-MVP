"""The RunPod cohort must key on the durable task id, not the execution id."""
import pytest

from backend.services.dispatch import Claim


def _claim(task_id):
    return Claim(
        task_id=task_id,
        token="tok",
        kind="youtube",
        source="https://youtu.be/abc12345678",
        payload={"options": {}, "reservation": {"requested_clips": 0}},
        attempt=1,
    )


@pytest.mark.asyncio
async def test_orchestrate_passes_durable_task_id(monkeypatch):
    from backend import worker
    from backend.routers import youtube_router

    captured = {}

    async def fake_orchestrator(execution_id, source, progress, **kwargs):
        captured["execution_id"] = execution_id
        captured["kwargs"] = kwargs
        return {"clips": []}

    monkeypatch.setattr(youtube_router, "run_youtube_orchestrator", fake_orchestrator)
    claim = _claim("durable-task-123")
    await worker._orchestrate(claim, progress=None, on_clip=None)
    assert captured["kwargs"]["durable_task_id"] == "durable-task-123"
    assert captured["execution_id"] != "durable-task-123"
