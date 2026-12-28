"""Final-render gate, queue-once dedupe, cache reuse and concurrency=1."""

from __future__ import annotations

import threading
import time

import pytest

from backend.pipeline.edit_cache import EditCache
from backend.pipeline.events import EventBus
from backend.pipeline.render_queue import (
    ApprovalRequired,
    FinalRenderQueue,
    render_cache_key,
)
from tests.edit_engine.test_edit_document import valid_document


@pytest.fixture
def cache(tmp_path):
    return EditCache(tmp_path / "cache")


@pytest.fixture
def bus():
    return EventBus()


@pytest.fixture
def queue(cache, bus):
    instance = FinalRenderQueue(max_workers=1, cache=cache, bus=bus)
    yield instance
    instance.close()


def test_render_requires_explicit_approval(cache, queue):
    with pytest.raises(ApprovalRequired):
        queue.enqueue(
            cache_key="k",
            clip_id="c",
            factory=lambda: pytest.fail("must not run"),
            approved=False,
            trigger="approve",
        )
    with pytest.raises(ApprovalRequired):
        queue.enqueue(
            cache_key="k",
            clip_id="c",
            factory=lambda: pytest.fail("must not run"),
            approved=True,
            trigger="analyze",
        )


def test_queue_once_dedupes_by_cache_key(cache, queue, tmp_path):
    output = tmp_path / "render.mp4"
    calls = {"n": 0}

    def factory():
        calls["n"] += 1
        time.sleep(0.1)
        output.write_bytes(b"rendered")
        return output

    first = queue.enqueue(
        cache_key="same-key", clip_id="clip", factory=factory, approved=True, trigger="approve"
    )
    second = queue.enqueue(
        cache_key="same-key", clip_id="clip", factory=factory, approved=True, trigger="download"
    )
    assert first.job_id == second.job_id
    done = queue.wait(first.job_id, timeout=5)
    assert done is not None and done.status == "done"
    assert calls["n"] == 1
    assert queue.stats()["done"] == 1


def test_existing_render_cache_is_reused_without_calling_the_factory(cache, queue):
    source = cache.root.parent / "already.mp4"
    source.write_bytes(b"cached-render")
    key = cache.key("render", source_id="clip", start=0, end=5, params={})
    cache.put_file("render", key, source)

    job = queue.enqueue(
        cache_key=key,
        clip_id="clip",
        factory=lambda: pytest.fail("cache hit must not render"),
        approved=True,
        trigger="download",
    )
    assert job.status == "done"
    assert job.reused is True
    assert job.output_path is not None
    assert queue.stats()["reused"] == 1


def test_only_one_render_runs_at_a_time(cache, queue, tmp_path):
    active = {"now": 0, "max": 0}
    lock = threading.Lock()
    jobs = []

    def make_factory(index):
        output = tmp_path / f"r{index}.mp4"

        def factory():
            with lock:
                active["now"] += 1
                active["max"] = max(active["max"], active["now"])
            try:
                time.sleep(0.15)
                output.write_bytes(b"x")
                return output
            finally:
                with lock:
                    active["now"] -= 1

        return factory

    for index in range(3):
        jobs.append(
            queue.enqueue(
                cache_key=f"k{index}",
                clip_id=f"c{index}",
                factory=make_factory(index),
                approved=True,
                trigger="approve",
            )
        )
    for job in jobs:
        assert queue.wait(job.job_id, timeout=10).status == "done"
    assert active["max"] == 1
    assert queue.stats()["max_concurrent"] == 1


def test_failure_is_not_cached_and_emits_error(cache, bus, queue, tmp_path):
    def factory():
        raise RuntimeError("ffmpeg died")

    job = queue.enqueue(
        cache_key="fail-key", clip_id="clip", factory=factory, approved=True, trigger="approve"
    )
    done = queue.wait(job.job_id, timeout=5)
    assert done is not None and done.status == "failed"
    assert "ffmpeg died" in done.error
    assert cache.get_file("render", "fail-key") is None
    events = bus.history("clip")
    assert any(event.stage == "error" for event in events)
    assert queue.stats()["failed"] == 1

    def recover():
        output = tmp_path / "retry.mp4"
        output.write_bytes(b"recovered")
        return output

    retry = queue.enqueue(cache_key="fail-key", clip_id="clip", factory=recover,
                          approved=True, trigger="approve")
    assert retry.job_id != job.job_id
    assert queue.wait(retry.job_id, timeout=5).status == "done"
    assert cache.get_file("render", "fail-key").read_bytes() == b"recovered"


def test_render_key_is_stable_and_invalidates_on_edit_change(cache):
    document = valid_document()
    first = render_cache_key(cache, document)
    assert first == render_cache_key(cache, document)
    changed = valid_document()
    changed["captions"][0]["anim"] = "swipe_left"
    assert render_cache_key(cache, changed) != first
    assert render_cache_key(cache, document, render_params={"crf": 22}) != first


def test_render_done_event_is_terminal_and_final(cache, bus, queue, tmp_path):
    output = tmp_path / "done.mp4"
    output.write_bytes(b"x")
    job = queue.enqueue(
        cache_key="event-key",
        clip_id="clip",
        factory=lambda: output,
        approved=True,
        trigger="download",
    )
    queue.wait(job.job_id, timeout=5)
    events = bus.history("clip")
    done = [event for event in events if event.stage == "render_done"]
    assert len(done) == 1
    assert done[0].payload["final"] is True
    assert done[0].payload["reused"] is False
