import pytest

from backend.services import pipeline_metrics as metrics


def test_concurrent_intervals_and_failed_stage(monkeypatch):
    monkeypatch.setattr(metrics, "_enabled", False)
    monkeypatch.setattr(metrics, "monotonic", iter([1, 2, 4, 5, 6]).__next__)
    metrics.start()
    with metrics.timed("render"):
        with metrics.timed("render"):
            metrics.record_ms("runpod_queue", 75)
            metrics.record_ms("invalid", float("nan"))
    with pytest.raises(RuntimeError), metrics.timed("download"):
        raise RuntimeError("failure")
    assert metrics.snapshot() == [
        {"stage": "runpod_queue", "duration_ms": 75},
        {"stage": "render", "duration_ms": 3000},
        {"stage": "download", "duration_ms": 1000},
    ]
