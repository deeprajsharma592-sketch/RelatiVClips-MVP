"""ETA: worst-case, stage-aware, and stable between polls."""
from datetime import datetime, timedelta

from backend.utils.task_store import TaskStore


def _processing_task(**overrides):
    task = {
        "task_id": "t1",
        "status": "processing",
        "progress": 30,
        "step_number": 3,
        "clips_requested": 2,
        "source_duration_s": 1800.0,
        "position": None,
    }
    task.update(overrides)
    return task


def test_eta_is_held_stable_between_polls():
    store = TaskStore()
    task = _processing_task()
    first = store._calculate_eta(task, 100)
    second = store._calculate_eta(task, 102)  # same 10s window
    assert first == second
    assert first > 0


def test_eta_is_rounded_and_bounded_after_window():
    store = TaskStore()
    task = _processing_task()
    store._calculate_eta(task, 100)
    task["_eta_at"] = task["_eta_at"] - timedelta(seconds=11)
    nxt = store._calculate_eta(task, 120)
    # Rounded to 5/15/30s buckets, and never a wild jump from the last value.
    assert nxt % 5 == 0
    assert 0.75 * task["_eta_value"] <= nxt <= 1.25 * task["_eta_value"] + 30


def test_eta_uses_stage_budgets_not_linear_progress():
    store = TaskStore()
    # Same global progress, but the render stage (6) should leave less time
    # than the transcribe stage (3) for a 30-minute source with 2 clips.
    early = store._calculate_eta(_processing_task(progress=50, step_number=3), 0)
    late = TaskStore()._calculate_eta(_processing_task(progress=50, step_number=6), 0)
    assert late < early


def test_queued_eta_uses_queue_position():
    store = TaskStore()
    task = {"task_id": "q", "status": "queued", "position": 2, "clips_requested": 2}
    eta = store._calculate_eta(task, 0)
    assert eta >= 2 * (420 + 70 * 2)


def test_complete_eta_is_zero():
    store = TaskStore()
    assert store._calculate_eta(_processing_task(progress=100, status="complete"), 500) == 0
