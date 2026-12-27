"""One final render per approved clip, at most one at a time.

The pipeline never renders while the user is still previewing. ``enqueue``
requires an explicit approve/download trigger. ``submit_edit_render`` first
looks in the content-hash cache (the same ``cache/edit/<hash>/`` the preview
uses) and returns a ``reused`` job when the MP4 already exists; otherwise it
queues exactly one job per cache key. A failed job is never cached and a
missing output is never reported as done.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from schemas.edit_hash import sha256_json

from .edit_cache import EditCache, edit_cache
from .events import EventBus, event_bus

log = logging.getLogger("relativ.render_queue")

APPROVAL_TRIGGERS = ("approve", "download")
RenderFactory = Callable[[], str | Path]


class ApprovalRequired(PermissionError):
    """Raised when a render is requested without an approve/download signal."""


@dataclass
class RenderJob:
    job_id: str
    cache_key: str
    clip_id: str
    task_id: str
    trigger: str
    status: str = "queued"
    output_path: str | None = None
    error: str = ""
    queued_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    attempts: int = 0
    reused: bool = False

    def elapsed_s(self) -> float | None:
        if self.started_at is None:
            return None
        end = self.finished_at or time.time()
        return round(end - self.started_at, 3)

    def as_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "cache_key": self.cache_key,
            "clip_id": self.clip_id,
            "task_id": self.task_id,
            "trigger": self.trigger,
            "status": self.status,
            "output_path": self.output_path,
            "error": self.error,
            "queued_at": self.queued_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed_s": self.elapsed_s(),
            "attempts": self.attempts,
            "reused": self.reused,
        }


class FinalRenderQueue:
    """FIFO queue with a hard concurrency of one, deduped by cache key."""

    def __init__(
        self,
        *,
        max_workers: int = 1,
        cache: EditCache | None = None,
        bus: EventBus | None = None,
        name: str = "final-render",
    ) -> None:
        self.cache = cache or edit_cache()
        self.bus = bus or event_bus()
        self.name = name
        self._queue: queue.Queue[tuple[RenderJob, RenderFactory] | None] = queue.Queue()
        self._jobs: dict[str, RenderJob] = {}
        self._by_key: dict[str, str] = {}
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._running = 0
        self._max_concurrent = 0
        self._renders_done = 0
        self._renders_reused = 0
        self._renders_failed = 0
        self._closed = False
        # Even if max_workers is raised later, the home server renders one at a time.
        self._render_semaphore = threading.BoundedSemaphore(1)
        self._workers = [
            threading.Thread(target=self._worker_loop, name=f"{name}-{i}", daemon=True)
            for i in range(max(1, max_workers))
        ]
        for worker in self._workers:
            worker.start()

    # ---------------------------------------------------------------- submit
    def enqueue(
        self,
        *,
        cache_key: str,
        clip_id: str,
        factory: RenderFactory,
        approved: bool,
        trigger: str,
        task_id: str | None = None,
        emit: bool = True,
    ) -> RenderJob:
        if not approved or trigger not in APPROVAL_TRIGGERS:
            raise ApprovalRequired(
                "final render requires an explicit approve/download signal "
                f"(got approved={approved!r}, trigger={trigger!r})"
            )
        task = task_id or clip_id

        cached = self.cache.get_file("render", cache_key)
        if cached is not None:
            with self._lock:
                existing_id = self._by_key.get(cache_key)
                if existing_id and self._jobs[existing_id].status == "done":
                    job = self._jobs[existing_id]
                else:
                    job = RenderJob(
                        job_id=str(uuid.uuid4()),
                        cache_key=cache_key,
                        clip_id=clip_id,
                        task_id=task,
                        trigger=trigger,
                        status="done",
                        output_path=str(cached),
                        finished_at=time.time(),
                        reused=True,
                    )
                    self._jobs[job.job_id] = job
                    self._by_key[cache_key] = job.job_id
                    self._renders_reused += 1
                    self._cond.notify_all()
            if emit:
                self.bus.emit(
                    task,
                    "render_done",
                    {
                        "job_id": job.job_id,
                        "clip_id": clip_id,
                        "cache_key": cache_key,
                        "output_path": job.output_path,
                        "reused": True,
                        "final": True,
                        "elapsed_s": 0.0,
                    },
                    force=True,
                )
            return job

        with self._lock:
            existing_id = self._by_key.get(cache_key)
            if existing_id:
                existing = self._jobs.get(existing_id)
                if existing and existing.status in {"queued", "running", "done"}:
                    return existing
            job = RenderJob(
                job_id=str(uuid.uuid4()),
                cache_key=cache_key,
                clip_id=clip_id,
                task_id=task,
                trigger=trigger,
            )
            self._jobs[job.job_id] = job
            self._by_key[cache_key] = job.job_id
            self._cond.notify_all()
        self._queue.put((job, factory))
        log.info("queued render %s for clip %s (key %s)", job.job_id, clip_id, cache_key[:12])
        return job

    def submit_edit_render(
        self,
        document: Mapping[str, Any],
        factory: RenderFactory,
        *,
        approved: bool,
        trigger: str,
        task_id: str | None = None,
        render_params: Mapping[str, Any] | None = None,
    ) -> RenderJob:
        key = render_cache_key(self.cache, document, render_params=render_params)
        return self.enqueue(
            cache_key=key,
            clip_id=str(document.get("clip_id") or "clip"),
            factory=factory,
            approved=approved,
            trigger=trigger,
            task_id=task_id,
            emit=True,
        )

    # ---------------------------------------------------------------- status
    def get(self, job_id: str) -> RenderJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def by_key(self, cache_key: str) -> RenderJob | None:
        with self._lock:
            job_id = self._by_key.get(cache_key)
            return self._jobs.get(job_id) if job_id else None

    def wait(self, job_id: str, timeout: float = 600.0) -> RenderJob | None:
        deadline = time.time() + timeout
        with self._cond:
            while True:
                job = self._jobs.get(job_id)
                if job is None or job.status in {"done", "failed"}:
                    return job
                remaining = deadline - time.time()
                if remaining <= 0:
                    return job
                self._cond.wait(timeout=min(remaining, 1.0))

    def stats(self) -> dict[str, Any]:
        with self._lock:
            by_status: dict[str, int] = {}
            for job in self._jobs.values():
                by_status[job.status] = by_status.get(job.status, 0) + 1
            return {
                "jobs": len(self._jobs),
                "by_status": by_status,
                "running": self._running,
                "max_concurrent": self._max_concurrent,
                "done": self._renders_done,
                "reused": self._renders_reused,
                "failed": self._renders_failed,
                "queued": self._queue.qsize(),
            }

    def close(self, timeout: float = 5.0) -> None:
        self._closed = True
        self._queue.put(None)
        for worker in self._workers:
            worker.join(timeout=timeout)

    # ---------------------------------------------------------------- worker
    def _worker_loop(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if item is None:
                    return
                job, factory = item
                self._run(job, factory)
            finally:
                self._queue.task_done()

    def _run(self, job: RenderJob, factory: RenderFactory) -> None:
        with self._render_semaphore:
            with self._cond:
                if job.status != "queued":
                    return
                job.status = "running"
                job.started_at = time.time()
                job.attempts += 1
                self._running += 1
                self._max_concurrent = max(self._max_concurrent, self._running)
                self._cond.notify_all()
            started = time.perf_counter()
            try:
                output = Path(factory())
                if not output.is_file() or output.stat().st_size <= 0:
                    raise RuntimeError(f"render produced no output at {output}")
                with self._cond:
                    job.output_path = str(output)
                try:
                    self.cache.put_file(
                        "render",
                        job.cache_key,
                        output,
                        elapsed_s=time.perf_counter() - started,
                        meta={
                            "extra": {
                                "clip_id": job.clip_id,
                                "task_id": job.task_id,
                                "trigger": job.trigger,
                            }
                        },
                    )
                except Exception as cache_error:
                    # A cache write failure must not lose a good render.
                    log.warning("render cache write failed for %s: %s", job.job_id, cache_error)
                with self._cond:
                    job.status = "done"
                    job.finished_at = time.time()
                    self._renders_done += 1
                    self._cond.notify_all()
                self.bus.emit(
                    job.task_id,
                    "render_done",
                    {
                        "job_id": job.job_id,
                        "clip_id": job.clip_id,
                        "cache_key": job.cache_key,
                        "output_path": job.output_path,
                        "reused": False,
                        "final": True,
                        "elapsed_s": job.elapsed_s(),
                    },
                    force=True,
                )
                log.info("render %s done in %.2fs", job.job_id, job.elapsed_s() or 0.0)
            except Exception as error:
                with self._cond:
                    job.status = "failed"
                    job.error = f"{type(error).__name__}: {error}"[:800]
                    job.finished_at = time.time()
                    self._renders_failed += 1
                    self._cond.notify_all()
                self.bus.emit(
                    job.task_id,
                    "error",
                    {
                        "stage": "render_done",
                        "message": job.error,
                        "job_id": job.job_id,
                        "clip_id": job.clip_id,
                    },
                    force=True,
                )
                log.warning("render %s failed: %s", job.job_id, job.error)
            finally:
                with self._cond:
                    self._running -= 1
                    self._cond.notify_all()


def render_cache_key(
    cache: EditCache,
    document: Mapping[str, Any],
    *,
    render_params: Mapping[str, Any] | None = None,
) -> str:
    """Content key for the final MP4: source + full edit document + encode params."""
    source = document.get("source") if isinstance(document.get("source"), Mapping) else {}
    source_sha = str(source.get("sha256") or "")
    source_path = str(source.get("path") or "") or None
    clip_id = str(document.get("clip_id") or "") or None
    from .render_policy import edit_render_engine, remotion_enabled

    overrides = (
        (document.get("meta") or {}).get("style_overrides")
        if isinstance(document.get("meta"), Mapping)
        else None
    )
    has_brief = bool(
        isinstance(overrides, Mapping) and overrides.get("broll_cutaways")
    )
    engine = "remotion" if (
        (render_params or {}).get("require_remotion") or remotion_enabled(has_brief)
    ) else edit_render_engine()
    params = {
        "fps": document.get("fps"),
        "size": document.get("size"),
        "codec": "h264",
        "crf": 18,
        "preset": "fast",
        "engine": engine,
        **dict(render_params or {}),
    }
    return cache.key(
        "render",
        source=None if source_sha else source_path,
        source_id=None if source_sha else clip_id,
        source_sha=source_sha,
        start=0.0,
        end=float(document.get("duration") or 0.0),
        params=params,
        deps={"edit": sha256_json(document)},
    )


_default_queue: FinalRenderQueue | None = None
_default_lock = threading.Lock()


def final_render_queue() -> FinalRenderQueue:
    global _default_queue
    with _default_lock:
        if _default_queue is None:
            _default_queue = FinalRenderQueue(max_workers=1)
        return _default_queue


__all__ = [
    "APPROVAL_TRIGGERS",
    "ApprovalRequired",
    "FinalRenderQueue",
    "RenderJob",
    "final_render_queue",
    "render_cache_key",
]
