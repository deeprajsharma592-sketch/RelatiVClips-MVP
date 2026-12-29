from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Optional
from enum import Enum
import threading
import asyncio

class TaskStatus(str, Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETE = "complete"
    FAILED = "failed"


def ranked_clips(task, clips):
    slots = (getattr(task, "job_payload", None) or {}).get("delivered", {})
    ranks = {entry["id"]: int(slot) for slot, entry in slots.items()}
    return sorted(clips, key=lambda clip: ranks.get(clip.clip_id, len(ranks) + 4)) if ranks else clips


def public_task_error(error: Optional[str]) -> Optional[str]:
    """Strip the source line appended to errors by older YouTube workers."""
    if error and error.endswith("raise RuntimeError("):
        message, separator, suffix = error.rpartition(" | ")
        if separator and suffix.strip() == "raise RuntimeError(":
            return message
    return error


def clip_count_status(task: dict, completed: int) -> dict:
    requested = task.get("clips_requested") or task.get("clips_total")
    selected = task.get("clips_selected")
    partial = task.get("status") == TaskStatus.COMPLETE and requested is not None and completed < requested
    message = None
    if partial:
        message = f"{completed} of {requested} requested clips ready."
        if selected is not None and selected < requested:
            noun = "story" if selected == 1 else "stories"
            message += f" Only {selected} distinct complete {noun} passed selection; no filler was added."
        if selected is not None and completed < selected:
            missing = selected - completed
            noun = "clip" if missing == 1 else "clips"
            message += f" {missing} selected {noun} could not be rendered."
    return {"clips_requested": requested, "clips_selected": selected,
            "clips_completed": completed, "clips_ready": completed, "clips_total": requested,
            "partial_completion": partial, "honest_result": partial, "honest_message": message}


PIPELINE_STEPS = [
    {"number": 1, "name": "Downloading video", "weight": 0.10, "progress_start": 0, "progress_end": 10},
    {"number": 2, "name": "Analyzing audio peaks", "weight": 0.10, "progress_start": 10, "progress_end": 20},
    {"number": 3, "name": "Transcribing audio", "weight": 0.40, "progress_start": 20, "progress_end": 60},
    {"number": 4, "name": "Selecting clips with AI", "weight": 0.10, "progress_start": 60, "progress_end": 70},
    {"number": 5, "name": "Detecting faces", "weight": 0.15, "progress_start": 70, "progress_end": 85},
    {"number": 6, "name": "Rendering clips", "weight": 0.15, "progress_start": 85, "progress_end": 100},
]


# Event loop bridge for sync-to-async DB persistence from worker threads
_event_loop: Optional[asyncio.AbstractEventLoop] = None

def set_event_loop(loop: Optional[asyncio.AbstractEventLoop]):
    global _event_loop
    _event_loop = loop
def _run_async(coro):
    """
    Dispatch a coroutine to the app's event loop from a worker thread.

    BUGFIX 2026-06-16: was block-waiting 5s per DB write. The orchestrator
    calls update_task 50+ times per run → 50+ × 5s = minutes of blocking.
    The event loop gets clogged with DB I/O, /health endpoints time out,
    the server appears wedged. Now we fire-and-forget: the coroutine is
    scheduled on the event loop and we return immediately. If the loop
    is busy, the DB write just queues — that's fine, the in-memory store
    is the source of truth for the UI. The DB is just for crash recovery.

    If no loop is bound (tests, or DB disabled), closes the coroutine to
    suppress Python's `RuntimeWarning: coroutine was never awaited`. The
    in-memory task store still works — only DB persistence is skipped.
    """
    if _event_loop is not None and _event_loop.is_running():
        try:
            # Schedule and return — NO future.result() wait.
            # Errors are caught inside the coroutine itself.
            asyncio.run_coroutine_threadsafe(coro, _event_loop)
        except RuntimeError:
            # Loop was closed between the check and the schedule — close
            # the coroutine to silence warnings.
            try:
                coro.close()
            except Exception:
                pass
        return None
    # No loop — close coroutine to silence the 'never awaited' warning.
    try:
        coro.close()
    except Exception:
        pass
    return None


def _run_async_fire_and_log(coro, label: str = "db-op"):
    """
    Same as _run_async but logs errors from a background thread.
    The coroutine itself catches exceptions, so this is a safety net.
    """
    if _event_loop is not None and _event_loop.is_running():
        try:
            asyncio.run_coroutine_threadsafe(coro, _event_loop)
        except RuntimeError:
            try:
                coro.close()
            except Exception:
                pass
    else:
        try:
            coro.close()
        except Exception:
            pass


class TaskStore:
    """
    In-memory task store with max 2 concurrent task limit.

    WHY THIS MATTERS:
    - RTX 5050 can only handle 1 heavy GPU task + 1 medium task safely
    - Without a lock, multiple requests could trigger CUDA OOM
    - This acts as a "traffic cop" for GPU resources

    The lock ensures only 2 tasks can be in "processing" state at once.
    Additional tasks wait in "queued" state until a slot opens.
    """

    def __init__(self, max_concurrent: int = 2):
        self._tasks = {}
        self._lock = threading.Lock()
        self._max_concurrent = max_concurrent

    def create_task(self, url: str, user_id: str | None = None, *, persist: bool = True,
                    defer: bool = False, task_id: str | None = None) -> dict:
        """Create a new task and assign it a slot or queue position."""
        task_id = task_id or str(uuid.uuid4())

        with self._lock:
            active_count = self._count_by_status(TaskStatus.PROCESSING)

            if not defer and active_count < self._max_concurrent:
                status = TaskStatus.PROCESSING
                position = None
            else:
                status = TaskStatus.QUEUED
                position = self._count_by_status(TaskStatus.QUEUED) + 1

            task = {
                "task_id": task_id,
                "url": url,
                "status": status,
                "position": position,
                "created_at": datetime.now(),
                "current_step": "Waiting in queue..." if status == TaskStatus.QUEUED else "Starting...",
                "progress": 0,
                "step_number": 0,
                "step_name": "Queued" if status == TaskStatus.QUEUED else "Starting",
                "clips": [],
                "clips_requested": None,
                "clips_selected": None,
                "error": None,
                "step_times": [],
                "task_name": url,
                "user_id": user_id,
            }

            self._tasks[task_id] = task

        if persist:
            _run_async(self._db_create_task(task_id, url, status.value, user_id))

        return task

    def hydrate_task(self, task_id, url, status, user_id=None):
        task = self.create_task(url, user_id, persist=False, defer=True, task_id=task_id)
        task["status"] = status
        return task

    async def _db_create_task(self, task_id: str, url: str, status: str, user_id: str | None = None):
        try:
            from ..database.session import async_session
            from ..database.repository import TaskRepository
            async with async_session() as session:
                await TaskRepository.create(session, url, task_id, user_id=user_id)
        except Exception as e:
            print(f"[DB] Failed to persist task {task_id}: {e}")

    def get_task(self, task_id: str) -> Optional[dict]:
        """Retrieve task by ID."""
        return self._tasks.get(task_id)

    def has_user_clip(self, user_id: str, clip_id: str) -> bool:
        """Check locally published clips while legacy persistence is pending."""
        with self._lock:
            return any(
                clip.get("clip_id") == clip_id
                for task in self._tasks.values()
                if task.get("user_id") == user_id
                for field in ("partial_clips", "clips")
                for clip in task.get(field) or []
            )

    async def get_persisted_status(self, task_id: str, *, user_id: str | None = None) -> Optional[dict]:
        """Read durable task state after a worker restart without caching it."""
        from ..database.session import async_session
        from ..database.repository import TaskRepository, ClipRepository

        async with async_session() as session:
            task = await TaskRepository.get(session, task_id)
            if task is None or (user_id is not None and task.user_id != user_id):
                return None
            position = None
            if task.status == TaskStatus.QUEUED and getattr(task, "worker_pool", None):
                from sqlalchemy import func, select, tuple_
                from ..database.models import TaskModel

                # Count the running job too: "position 1" is only honest when
                # nothing ahead is being processed. Including `processing`
                # keeps the queue wait from claiming zero jobs ahead.
                position = await session.scalar(select(func.count()).select_from(TaskModel).where(
                    TaskModel.worker_pool == task.worker_pool,
                    TaskModel.status.in_(("queued", "processing")),
                    tuple_(TaskModel.created_at, TaskModel.task_id) <= tuple_(task.created_at, task.task_id),
                ))
            serialized_clips = []
            if task.status == TaskStatus.COMPLETE or (
                task.status == TaskStatus.PROCESSING and (getattr(task, "job_payload", None) or {}).get("delivered")
            ):
                from ..services.clip_storage import resolve_clip_urls

                clips = await ClipRepository.get_by_task(session, task_id)
                for clip in ranked_clips(task, clips):
                    c_dict = {
                        column.name: getattr(clip, column.name)
                        for column in clip.__table__.columns
                        if column.name not in {"file_path", "created_at", "storage_key"}
                    }
                    resolved_url, resolved_thumb = resolve_clip_urls(
                        clip.storage_key,
                        clip.storage_url,
                        clip.thumb_storage_url,
                    )
                    if resolved_url:
                        c_dict["storage_url"] = resolved_url
                        c_dict["download_url"] = resolved_url
                    if resolved_thumb:
                        c_dict["thumb_storage_url"] = resolved_thumb
                        c_dict["thumbnail_url"] = resolved_thumb
                    serialized_clips.append(c_dict)
            # Worker-pool rows store naive UTC (see the 2026-06 token-refresh
            # fix); legacy local tasks store wall-clock time. Pick per row so
            # elapsed never goes negative.
            now = datetime.utcnow() if getattr(task, "worker_pool", None) else datetime.now()
            end = getattr(task, "updated_at", None) if task.status in (TaskStatus.COMPLETE, TaskStatus.FAILED) else None
            elapsed_seconds = max(0, int(((end or now) - task.created_at).total_seconds())) if task.created_at else 0

            from .time_estimate import compute_buffered_time_estimate
            from .config import OUTPUTS_DIR

            payload = getattr(task, "job_payload", None) or {}
            time_estimate, time_estimate_total = compute_buffered_time_estimate({
                "status": task.status,
                "progress": task.progress or 0,
                "step_number": task.step_number,
                "clips_requested": task.clips_requested,
                "position": position,
                "total_steps": 9 if getattr(task, "worker_pool", None) else 6,
                "is_local": getattr(task, "job_kind", None) == "local",
                "source_duration_s": payload.get("duration_s") or 0,
                "delivered_count": len(payload.get("delivered") or {}),
                "queue_seconds": sum(
                    span.get("duration_ms", 0) for span in (getattr(task, "step_times", None) or [])
                    if span.get("stage") in ("queue", "recovery_wait")
                ) / 1000,
            }, elapsed_seconds)

            from .youtube_urls import search_youtube_id
            yt_id = search_youtube_id(task.url or "")
            first_cloud_thumb = next(
                (c.get("thumb_storage_url") for c in serialized_clips if c.get("thumb_storage_url")),
                None,
            )
            if yt_id:
                source_thumbnail_url = f"https://img.youtube.com/vi/{yt_id}/hqdefault.jpg"
                source_name = f'Youtube Video : "{yt_id}"'
            elif first_cloud_thumb:
                source_thumbnail_url = first_cloud_thumb
                source_name = task.url
            elif (OUTPUTS_DIR / f"{task.task_id}_source.jpg").is_file():
                source_thumbnail_url = f"/source-thumbnail/{task.task_id}"
                source_name = task.url
            else:
                source_thumbnail_url = None
                source_name = task.url

            return {
                "task_id": task.task_id,
                "queue_position": position,
                "source_name": source_name,
                "source_thumbnail_url": source_thumbnail_url,
                "clips_ready": len(serialized_clips),
                "clips_total": task.clips_requested,
                "status": task.status,
                "current_step": task.current_step,
                "progress": task.progress,
                "step_number": task.step_number,
                "step_name": task.step_name,
                "total_steps": 9 if getattr(task, "worker_pool", None) else 6,
                "time_elapsed_seconds": elapsed_seconds,
                "time_estimate_seconds": time_estimate,
                "time_estimate_total_seconds": time_estimate_total,
                "time_estimate_is_upper_bound": False,
                "error": public_task_error(task.error),
                "started_at": task.created_at.isoformat(),
                "clips": serialized_clips,
                **clip_count_status({"status": task.status, "clips_requested": getattr(task, "clips_requested", None), "clips_selected": getattr(task, "clips_selected", None)}, len(serialized_clips)),
            }

    def update_task(self, task_id: str, *, persist: bool = True, **kwargs) -> Optional[dict]:
        """Update task fields.

        BUGFIX 2026-06-16: now rate-limits DB writes. `current_step` is
        updated 20+ times per pipeline run as a noisy progress string —
        persisting every one clogs the DB. We only persist on milestone
        changes (status, step_number, step_name, error, clips) plus the
        final progress %.
        """
        db_snapshot = None
        updated_task = None
        is_milestone = bool(
            {"status", "step_number", "step_name", "error", "clips", "clips_requested", "clips_selected"} & kwargs.keys()
        )
        with self._lock:
            if task_id in self._tasks:
                task = self._tasks[task_id]

                if "step_number" in kwargs and kwargs["step_number"] != task.get("step_number"):
                    task["step_times"].append({
                        "step": kwargs["step_number"],
                        "started_at": datetime.now()
                    })

                task.update(kwargs)

                # BUGFIX 2026-06-16: skip DB persist for noisy current_step
                # text. Only persist milestones + progress at completion.
                if is_milestone or kwargs.get("progress") == 100:
                    db_snapshot = {
                        k: ([dict(c) for c in task[k]] if k == "clips" and isinstance(task[k], list) else task[k])
                        for k in (
                            "status", "current_step", "step_number", "step_name",
                            "progress", "error", "clips", "clips_requested", "clips_selected",
                        )
                        if k in task and (k != "clips" or "clips" in kwargs)
                    }

                updated_task = task

        if persist and db_snapshot is not None:
            _run_async(self._db_update_task(task_id, db_snapshot))
        return updated_task

    @staticmethod
    def _build_clip_rows(task_id: str, clips: list[dict]) -> list[dict]:
        clip_data = []
        for clip in clips:
            clip_id = clip.get("clip_id", "")
            if not clip_id:
                continue
            hashtags = clip.get("hashtags", "")
            if isinstance(hashtags, (list, tuple, set)):
                hashtags = " ".join(str(tag) for tag in hashtags if tag)
            elif hashtags is None:
                hashtags = ""
            raw_score = clip.get("story_score")
            story_score = None
            if isinstance(raw_score, (int, float)) and not isinstance(raw_score, bool):
                story_score = int(round(raw_score))
            clip_data.append({
                "clip_id": clip_id,
                "task_id": task_id,
                "start": clip.get("start", 0),
                "end": clip.get("end", 0),
                "duration_s": clip.get("duration_s", 0),
                "caption": clip.get("caption", ""),
                "description": clip.get("description") or "",
                "viral_title": clip.get("viral_title", ""),
                "hashtags": str(hashtags),
                "file_path": clip.get("file_path", ""),
                "file_size_mb": clip.get("file_size_mb", 0),
                "story_score": story_score,
                "storage_url": clip.get("storage_url"),
                "thumb_storage_url": clip.get("thumb_storage_url"),
                "storage_key": clip.get("storage_key"),
                "caption_words": clip.get("caption_words"),
                "caption_style": clip.get("caption_style"),
                "caption_layout": clip.get("caption_layout"),
                "subject_track": clip.get("subject_track"),
                "edit_document": clip.get("edit_document"),
                "copyright_check": clip.get("copyright_check"),
            })
        return clip_data

    async def _persist_task_completion(
        self,
        task_id: str,
        clips: list[dict],
        task_kwargs: Optional[dict] = None,
    ) -> list[dict]:
        """Upload finished clips + thumbnails to cloud storage and persist to Postgres."""
        from ..database.session import async_session
        from ..database.repository import TaskRepository, ClipRepository
        from ..services.clip_storage import is_clip_storage_configured, upload_clip_bundle

        enriched_clips = [dict(c) for c in clips]
        if enriched_clips and is_clip_storage_configured():
            def _upload_all(items: list[dict]) -> list[dict]:
                uploaded_items = []
                for item in items:
                    copy_item = dict(item)
                    try:
                        uploaded = upload_clip_bundle(copy_item, task_id=task_id)
                        if uploaded.get("storage_url"):
                            copy_item["storage_url"] = uploaded["storage_url"]
                            copy_item["download_url"] = uploaded["storage_url"]
                        if uploaded.get("thumb_storage_url"):
                            copy_item["thumb_storage_url"] = uploaded["thumb_storage_url"]
                            copy_item["thumbnail_url"] = uploaded["thumb_storage_url"]
                        if uploaded.get("storage_key"):
                            copy_item["storage_key"] = uploaded["storage_key"]
                    except Exception as upload_exc:
                        print(f"[ClipStorage] Failed uploading clip {copy_item.get('clip_id')}: {upload_exc}")
                    uploaded_items.append(copy_item)
                return uploaded_items

            enriched_clips = await asyncio.to_thread(_upload_all, enriched_clips)

            with self._lock:
                task = self._tasks.get(task_id)
                if task and isinstance(task.get("clips"), list):
                    by_id = {c.get("clip_id"): c for c in enriched_clips if c.get("clip_id")}
                    updated_mem_clips = []
                    for mem_clip in task["clips"]:
                        cid = mem_clip.get("clip_id")
                        cloud = by_id.get(cid)
                        if cloud:
                            merged = dict(mem_clip)
                            for field in (
                                "storage_url",
                                "thumb_storage_url",
                                "storage_key",
                                "download_url",
                                "thumbnail_url",
                            ):
                                if cloud.get(field):
                                    merged[field] = cloud[field]
                            updated_mem_clips.append(merged)
                        else:
                            updated_mem_clips.append(mem_clip)
                    task["clips"] = updated_mem_clips

        clip_data = self._build_clip_rows(task_id, enriched_clips)
        async with async_session() as session:
            if task_kwargs:
                await TaskRepository.update(session, task_id, **task_kwargs)
            if clip_data:
                await ClipRepository.bulk_create(session, clip_data)
        return enriched_clips

    async def _db_update_task(self, task_id: str, data: dict):
        try:
            from ..database.session import async_session
            from ..database.repository import TaskRepository

            kwargs = {}
            for key in ("status", "current_step", "step_number", "step_name", "progress", "error", "clips_requested", "clips_selected"):
                if key in data:
                    kwargs[key] = data[key]

            clips = data.get("clips", [])
            if clips:
                await self._persist_task_completion(task_id, clips, task_kwargs=kwargs or None)
            elif kwargs:
                async with async_session() as session:
                    await TaskRepository.update(session, task_id, **kwargs)
        except Exception as e:
            print(f"[DB] Failed to update task {task_id}: {e}")

    def set_partial_clips(
        self,
        task_id: str,
        clips: list[dict],
        total: int | None = None,
    ) -> None:
        """Record clips that finished rendering while the batch is still running.

        In-memory only on purpose: the final completion path is the single
        writer of Clip DB rows, so shipping a clip early can never duplicate a
        row (``ClipRepository.bulk_create`` inserts unconditionally). ``/status``
        merges this list into ``clips`` for processing tasks.
        """
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return
            task["partial_clips"] = list(clips)
            if total is not None:
                task["clips_total"] = task.get("clips_requested") or int(total)

    def get_task_status(self, task_id: str) -> Optional[dict]:
        """Get lightweight status object for API responses.

        NEW 2026-06-16: exposes `step_times` + `step_durations` so the
        frontend can show "Step 4 took 12s" type animations and per-stage
        timing breakdowns.
        """
        task = self._tasks.get(task_id)
        if not task:
            return None

        now = datetime.now()
        created_at = task.get("created_at", now)
        elapsed_seconds = int((now - created_at).total_seconds())

        step_number = task.get("step_number", 0)
        progress = task.get("progress", 0)

        from .time_estimate import compute_buffered_time_estimate

        task.setdefault("total_steps", 6)
        time_estimate, time_estimate_total = compute_buffered_time_estimate(task, elapsed_seconds)

        # Build per-step durations for the frontend.
        # step_times is a list of {step, started_at}; diff successive ones
        # to get how long each step took. If we're mid-step, the "current"
        # step gets a duration from its start to now.
        step_times = task.get("step_times", []) or []
        step_durations = []
        for i, st in enumerate(step_times):
            try:
                started = st["started_at"]
                if i + 1 < len(step_times):
                    ended = step_times[i + 1]["started_at"]
                else:
                    ended = now
                dur = max(0, int((ended - started).total_seconds()))
                step_durations.append({
                    "step": st["step"],
                    "duration_s": dur,
                    "started_at": started.isoformat() if hasattr(started, "isoformat") else str(started),
                })
            except Exception:
                pass

        return {
            "task_id": task["task_id"],
            "source_name": task.get("source_name"),
            "source_thumbnail_url": task.get("source_thumbnail_url"),
            "status": task["status"],
            "queue_position": task.get("position"),
            "current_step": task.get("current_step"),
            "progress": progress,
            "step_number": step_number,
            "total_steps": 6,
            "step_name": task.get("step_name", "Processing"),
            "time_elapsed_seconds": elapsed_seconds,
            "time_estimate_seconds": time_estimate,
            "time_estimate_total_seconds": time_estimate_total,
            "llm_estimated_seconds": task.get("llm_estimated_seconds"),
            "time_estimate_is_upper_bound": False,
            "clips": (
                task.get("clips", [])
                if task["status"] == TaskStatus.COMPLETE
                else task.get("partial_clips", [])
            ),
            # Progressive delivery: how many clips are already rendered while
            # the rest are still in the queue. The UI shows each finished clip
            # immediately instead of waiting for the whole batch.
            "clips_ready": (
                len(task.get("clips", []) or [])
                if task["status"] == TaskStatus.COMPLETE
                else len(task.get("partial_clips", []) or [])
            ),
            **clip_count_status(task, len(task.get("clips" if task["status"] == TaskStatus.COMPLETE else "partial_clips", []) or [])),
            "error": public_task_error(task.get("error")),
            # Cost data (added with the verified-picks flow)
            "llm_cost_usd": task.get("llm_cost_usd"),
            "cost_per_clip_usd": task.get("cost_per_clip_usd"),
            "llm_provider": task.get("llm_provider"),
            "clips_verified": task.get("clips_verified"),
            "clips_unverified": task.get("clips_unverified"),
            "clips_requested": task.get("clips_requested"),

            # NEW 2026-06-16: cache + per-stage timing
            "cache_hit": task.get("cache_hit", False),
            "cache_age_hours": task.get("cache_age_hours"),
            "cache_savings_usd": task.get("cache_savings_usd"),
            "step_times": step_durations,
            "started_at": created_at.isoformat() if hasattr(created_at, "isoformat") else str(created_at),
        }

    # Worst-case stage budgets (seconds) as functions of source duration (min)
    # and clip count. Deliberately pessimistic: an ETA that lands early and
    # overshoots reads as broken; one that lands late reads as cautious.
    @staticmethod
    def _stage_budget(step: int, duration_min: float, clips: int) -> float:
        d = max(0.0, min(duration_min, 90.0))
        n = max(1, min(clips, 4))
        budgets = {
            1: 75 + 1.6 * d,          # fetch + captions/audio download
            2: 15 + 0.5 * d,          # audio analysis / energy peaks
            3: 30 + 3.2 * d,          # transcript (captions fast, whisper slow)
            4: 25 + 12 * n,           # LLM clip selection + critic loop
            5: 20 + 2.2 * d,          # face tracking
            6: 70 * n + 0.7 * d,      # ffmpeg render per clip
        }
        if step in budgets:
            return budgets[step]
        return 90.0

    def try_promote_queued(self) -> None:
        """
        Promote next queued task to processing if slots available.

        Called after a task completes or fails to free up a slot.
        """
        promoted_id = None
        with self._lock:
            active_count = self._count_by_status(TaskStatus.PROCESSING)

            if active_count < self._max_concurrent:
                for task_id, task in self._tasks.items():
                    if task["status"] == TaskStatus.QUEUED:
                        task["status"] = TaskStatus.PROCESSING
                        task["position"] = None
                        task["step_number"] = 1
                        task["step_name"] = "Starting..."
                        promoted_id = task_id
                        break

        if promoted_id:
            _run_async(self._db_update_task(promoted_id, {"status": TaskStatus.PROCESSING.value}))

    def get_queue_info(self) -> dict:
        """Get current queue status for API."""
        with self._lock:
            return {
                "active": self._count_by_status(TaskStatus.PROCESSING),
                "queued": self._count_by_status(TaskStatus.QUEUED),
                "completed": self._count_by_status(TaskStatus.COMPLETE),
                "failed": self._count_by_status(TaskStatus.FAILED),
                "max_concurrent": self._max_concurrent
            }

    def _count_by_status(self, status: TaskStatus) -> int:
        """Count tasks with given status."""
        return sum(1 for task in self._tasks.values() if task["status"] == status)

    def remove_task(self, task_id: str) -> bool:
        """Remove completed/failed task from store."""
        should_promote = False
        with self._lock:
            if task_id in self._tasks:
                status = self._tasks[task_id]["status"]
                if status in (TaskStatus.COMPLETE, TaskStatus.FAILED):
                    del self._tasks[task_id]
                    should_promote = True

        if should_promote:
            self.try_promote_queued()
            _run_async(self._db_remove_task(task_id))
            return True
        return False

    async def _db_remove_task(self, task_id: str):
        try:
            from ..database.session import async_session
            from ..database.repository import TaskRepository
            async with async_session() as session:
                await TaskRepository.remove(session, task_id)
        except Exception as e:
            print(f"[DB] Failed to remove task {task_id}: {e}")


task_store = TaskStore(max_concurrent=2)
