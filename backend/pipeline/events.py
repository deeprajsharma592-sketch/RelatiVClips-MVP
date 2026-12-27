"""In-process stage event bus for SSE (polling keeps working unchanged).

Only the names in ``EVENT_NAMES`` are accepted: the core ``STAGE_NAMES``
(analysis stages plus the Clips ``clip_ready`` and approved-render
``render_done``), the interleaved Edit ``HERO_EVENT_NAMES``, and the single
``error`` event. There are no synthetic percentages and no fake progress: a
subscriber learns that a real stage finished, plus the cache hash it produced.

``EDIT_STAGE_SEQUENCE`` is the emission order of Edit analysis events:
``hero_text_ready`` and ``matte_started`` fire before captions/FX while the
matte worker runs concurrently, and ``matte_ready`` joins before the preview.

``emit`` is safe to call from worker threads. An asyncio subscriber is handed a
loop at construction time and events are marshalled with
``loop.call_soon_threadsafe``; a plain subscriber (tests, CLI) gets a
``queue.Queue``.
"""

from __future__ import annotations

import asyncio
import json
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Deque, Iterable, Mapping

STAGE_NAMES: tuple[str, ...] = (
    "clip_selected",
    "transcribed",
    "layout_ready",
    "captions_ready",
    "fx_ready",
    "preview_ready",
    "clip_ready",
    "render_done",
)
HERO_EVENT_NAMES: tuple[str, ...] = (
    "hero_text_ready",
    "matte_started",
    "matte_ready",
)
#: Edit analysis events in the order ``run_edit_stages`` emits them. Each entry
#: is a closed event name from ``EVENT_NAMES``; ``matte_started`` is a progress
#: notification, not a timed stage.
EDIT_STAGE_SEQUENCE: tuple[str, ...] = (
    "clip_selected",
    "transcribed",
    "layout_ready",
    "hero_text_ready",
    "matte_started",
    "captions_ready",
    "fx_ready",
    "matte_ready",
    "preview_ready",
)
ERROR_EVENT = "error"
EVENT_NAMES: tuple[str, ...] = STAGE_NAMES + HERO_EVENT_NAMES + (ERROR_EVENT,)


@dataclass(frozen=True)
class StageEvent:
    task_id: str
    stage: str
    seq: int
    timestamp: float
    payload: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "stage": self.stage,
            "seq": self.seq,
            "timestamp": self.timestamp,
            "payload": self.payload,
        }

    def sse(self) -> str:
        data = json.dumps(self.as_dict(), ensure_ascii=False, separators=(",", ":"))
        return f"id: {self.seq}\nevent: {self.stage}\ndata: {data}\n\n"


class Subscription:
    """One SSE consumer. Call :meth:`close` when the connection ends."""

    def __init__(self, loop: asyncio.AbstractEventLoop | None = None, maxsize: int = 256) -> None:
        self.loop = loop
        self._closed = False
        self._queue: queue.Queue[StageEvent] | asyncio.Queue[StageEvent]
        if loop is None:
            self._queue = queue.Queue(maxsize=maxsize)
        else:
            self._queue = asyncio.Queue(maxsize=maxsize)

    def _push(self, event: StageEvent) -> None:
        if self._closed:
            return
        if isinstance(self._queue, asyncio.Queue):
            try:
                self._queue.put_nowait(event)
            except asyncio.QueueFull:
                # Slow consumer: drop the oldest so the live stage still lands.
                try:
                    self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    self._queue.put_nowait(event)
                except asyncio.QueueFull:
                    pass
        else:
            try:
                self._queue.put_nowait(event)
            except queue.Full:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    pass
                try:
                    self._queue.put_nowait(event)
                except queue.Full:
                    pass

    def put(self, event: StageEvent) -> None:
        if self.loop is not None and self.loop.is_running():
            self.loop.call_soon_threadsafe(self._push, event)
        else:
            self._push(event)

    def get_nowait(self) -> StageEvent:
        return self._queue.get_nowait()

    def get(self, timeout: float | None = None) -> StageEvent:
        if isinstance(self._queue, asyncio.Queue):
            raise RuntimeError("async subscription: await get_async() instead")
        return self._queue.get(timeout=timeout)

    async def get_async(self) -> StageEvent:
        if not isinstance(self._queue, asyncio.Queue):
            raise RuntimeError("sync subscription: use get()")
        return await self._queue.get()

    def empty(self) -> bool:
        return self._queue.empty()

    def close(self) -> None:
        self._closed = True


class EventBus:
    """Bounded per-task history + live subscribers, all in memory."""

    def __init__(self, history: int = 256) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[str, set[Subscription]] = {}
        self._history: dict[str, Deque[StageEvent]] = {}
        self._seq: dict[str, int] = {}
        self._emitted: dict[str, set[str]] = {}
        self._history_limit = max(1, history)

    # ------------------------------------------------------------------ emit
    def emit(
        self,
        task_id: str,
        stage: str,
        payload: Mapping[str, Any] | None = None,
        *,
        force: bool = False,
    ) -> StageEvent | None:
        """Publish one event. Duplicate stage events are ignored unless forced."""
        if stage not in EVENT_NAMES:
            raise ValueError(f"unknown stage '{stage}'; expected one of {EVENT_NAMES}")
        if not task_id:
            raise ValueError("task_id is required")
        with self._lock:
            seen = self._emitted.setdefault(task_id, set())
            if not force and stage in seen:
                return None
            seen.add(stage)
            seq = self._seq.get(task_id, 0) + 1
            self._seq[task_id] = seq
            event = StageEvent(
                task_id=task_id,
                stage=stage,
                seq=seq,
                timestamp=time.time(),
                payload=dict(payload or {}),
            )
            history = self._history.setdefault(task_id, deque(maxlen=self._history_limit))
            history.append(event)
            subscribers = list(self._subscribers.get(task_id, ()))
        for subscriber in subscribers:
            subscriber.put(event)
        return event

    # ----------------------------------------------------------- subscribe
    def subscribe(
        self,
        task_id: str,
        *,
        loop: asyncio.AbstractEventLoop | None = None,
        since_seq: int = 0,
        replay: bool = True,
    ) -> Subscription:
        subscription = Subscription(loop=loop)
        with self._lock:
            self._subscribers.setdefault(task_id, set()).add(subscription)
            backlog = list(self._history.get(task_id, ())) if replay else []
        for event in backlog:
            if event.seq > since_seq:
                subscription.put(event)
        return subscription

    def unsubscribe(self, task_id: str, subscription: Subscription) -> None:
        subscription.close()
        with self._lock:
            subscribers = self._subscribers.get(task_id)
            if subscribers:
                subscribers.discard(subscription)
                if not subscribers:
                    self._subscribers.pop(task_id, None)

    def subscriber_count(self, task_id: str) -> int:
        with self._lock:
            return len(self._subscribers.get(task_id, ()))

    # -------------------------------------------------------------- history
    def history(self, task_id: str, since_seq: int = 0, limit: int = 100) -> list[StageEvent]:
        with self._lock:
            events: Iterable[StageEvent] = list(self._history.get(task_id, ()))
        return [event for event in events if event.seq > since_seq][-max(1, limit):]

    def last_seq(self, task_id: str) -> int:
        with self._lock:
            return self._seq.get(task_id, 0)

    def clear(self, task_id: str) -> None:
        with self._lock:
            self._history.pop(task_id, None)
            self._seq.pop(task_id, None)
            self._emitted.pop(task_id, None)
            subscribers = self._subscribers.pop(task_id, set())
        for subscriber in subscribers:
            subscriber.close()

    def reset(self) -> None:
        with self._lock:
            task_ids = list(self._subscribers)
        for task_id in task_ids:
            self.clear(task_id)
        with self._lock:
            self._history.clear()
            self._seq.clear()
            self._emitted.clear()


_bus = EventBus()


def event_bus() -> EventBus:
    return _bus


def emit_stage(task_id: str, stage: str, **payload: Any) -> StageEvent | None:
    """Convenience wrapper used by the orchestrator and stage runner."""
    try:
        return _bus.emit(task_id, stage, payload)
    except Exception:
        # A broken listener must never break the pipeline.
        return None


def emit_error(task_id: str, stage: str, message: str, **payload: Any) -> StageEvent | None:
    try:
        return _bus.emit(
            task_id,
            ERROR_EVENT,
            {"stage": stage, "message": str(message)[:800], **payload},
            force=True,
        )
    except Exception:
        return None


__all__ = [
    "EDIT_STAGE_SEQUENCE",
    "ERROR_EVENT",
    "EVENT_NAMES",
    "EventBus",
    "HERO_EVENT_NAMES",
    "STAGE_NAMES",
    "StageEvent",
    "Subscription",
    "emit_error",
    "emit_stage",
    "event_bus",
]
