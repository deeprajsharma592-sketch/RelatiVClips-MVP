"""ETA: worst-case, duration-aware, and stable between polls (unified estimator)."""
from datetime import datetime, timedelta

from backend.utils.time_estimate import compute_buffered_time_estimate


def _task(**overrides):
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


def test_estimate_held_stable_between_polls():
    task = _task()
    first, first_total = compute_buffered_time_estimate(task, 100)
    second, second_total = compute_buffered_time_estimate(task, 102)
    assert first > 0
    assert (first, first_total) == (second, second_total)


def test_estimate_rounds_and_bounds_jumps_after_window():
    task = _task()
    first, _ = compute_buffered_time_estimate(task, 100)
    task["_eta_at"] = task["_eta_at"] - timedelta(seconds=21)
    nxt, _ = compute_buffered_time_estimate(task, 130)
    assert nxt % 5 == 0
    assert 0.75 * first <= nxt <= 1.25 * first + 30


def test_longer_source_gets_larger_worst_case():
    short = _task(source_duration_s=600.0)
    long = _task(source_duration_s=5400.0)
    short_rem, _ = compute_buffered_time_estimate(short, 60)
    long_rem, _ = compute_buffered_time_estimate(long, 60)
    assert long_rem > short_rem


def test_render_stage_leaves_less_time_than_transcribe():
    transcribe = _task(progress=50, step_number=3)
    render = _task(progress=50, step_number=6)
    t_rem, _ = compute_buffered_time_estimate(transcribe, 300)
    r_rem, _ = compute_buffered_time_estimate(render, 300)
    assert r_rem < t_rem


def test_queue_position_sets_pessimistic_floor():
    task = {"task_id": "q", "status": "queued", "position": 2, "clips_requested": 2}
    remaining, total = compute_buffered_time_estimate(task, 0)
    assert remaining >= 2 * (420 + 70 * 2)
    assert total >= remaining


def test_complete_is_zero_remaining():
    task = _task(progress=100, status="complete")
    remaining, total = compute_buffered_time_estimate(task, 500)
    assert remaining == 0
    assert total >= 1


def test_total_never_below_elapsed_plus_remaining():
    task = _task(progress=70, step_number=5)
    remaining, total = compute_buffered_time_estimate(task, 240)
    assert total >= 240 + remaining


def test_nine_stage_worker_uses_uniform_progress_budget():
    task = {
        "task_id": "w1",
        "status": "processing",
        "progress": 80,
        "step_number": 8,
        "clips_requested": 2,
        "source_duration_s": 1800.0,
        "total_steps": 9,
    }
    remaining, total = compute_buffered_time_estimate(task, 300)
    assert remaining >= 60
    assert total >= 300 + remaining


def test_local_upload_gets_a_longer_render_bound():
    base = {
        "task_id": "l1",
        "status": "processing",
        "progress": 80,
        "step_number": 8,
        "clips_requested": 2,
        "source_duration_s": 120.0,
        "total_steps": 9,
    }
    remote, _ = compute_buffered_time_estimate(dict(base), 120)
    local, _ = compute_buffered_time_estimate({**base, "is_local": True}, 120)
    assert local > remote


def test_first_in_queue_counts_no_jobs_ahead():
    task = {"task_id": "q1", "status": "queued", "position": 1, "clips_requested": 2}
    remaining, total = compute_buffered_time_estimate(task, 0)
    assert 300 <= remaining <= 700  # own worst-case budget, not an extra job
    assert total >= remaining


def test_slow_worker_adjusts_for_actual_processing_and_delivered_clips():
    task = _task(total_steps=9, progress=80, step_number=8)
    slow, _ = compute_buffered_time_estimate(dict(task), 1000)
    queued, _ = compute_buffered_time_estimate({**task, "queue_seconds": 800}, 1000)
    partial, _ = compute_buffered_time_estimate({**task, "delivered_count": 1}, 1000)
    assert slow > queued and slow > partial
