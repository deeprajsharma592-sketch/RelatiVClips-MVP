"""SSE router contract: closed stage list + replayable snapshot (polling fallback)."""

from __future__ import annotations

from fastapi import FastAPI

pytest = __import__("pytest")
pytest.importorskip("fastapi.testclient")

from fastapi.testclient import TestClient  # noqa: E402

from backend.pipeline.events import STAGE_NAMES, event_bus  # noqa: E402
from backend.routers.events_router import router  # noqa: E402


def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_stage_list_is_the_frozen_contract():
    response = client().get("/api/v1/events/stages")
    assert response.status_code == 200
    body = response.json()
    assert tuple(body["stages"]) == STAGE_NAMES
    assert "error" in body["events"]


def test_snapshot_replays_and_advances_with_since():
    bus = event_bus()
    bus.clear("run-router")
    bus.emit("run-router", "clip_selected", {"clip_id": "c"})
    bus.emit("run-router", "transcribed", {"segments": 2})
    bus.emit("run-router", "layout_ready", {"segments": 1})

    first = client().get("/api/v1/events/run-router/snapshot")
    assert first.status_code == 200
    body = first.json()
    assert body["last_seq"] == 3
    assert [event["stage"] for event in body["events"]] == [
        "clip_selected",
        "transcribed",
        "layout_ready",
    ]

    later = client().get("/api/v1/events/run-router/snapshot?since=2")
    assert [event["stage"] for event in later.json()["events"]] == ["layout_ready"]


def test_snapshot_unknown_run_is_empty_not_404():
    response = client().get("/api/v1/events/does-not-exist/snapshot")
    assert response.status_code == 200
    assert response.json() == {"task_id": "does-not-exist", "last_seq": 0, "events": []}
