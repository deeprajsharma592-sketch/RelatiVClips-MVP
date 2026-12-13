"""Rebuildable job handlers for durable queue recovery.

A handler takes ``(task_id, payload)`` and runs the real pipeline. The router
modules are imported inside the function body on purpose: this module is
imported during startup, before the FastAPI app finishes wiring routers, and a
top-level import would be circular.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

log = logging.getLogger("relativ.jobs")

_registered = False


def _reservation_from_payload(payload: dict) -> Optional[Any]:
    """Rebuild the credit reservation captured when the job was accepted."""
    data = payload.get("reservation")
    if not isinstance(data, dict):
        return None
    from ..services.credits import (
        EDITING_CREDITS_PER_CLIP,
        REMAKE_FEE,
        CreditReservation,
    )

    return CreditReservation(
        user_id=str(data.get("user_id") or ""),
        task_id=str(data.get("task_id") or ""),
        reserved=int(data.get("reserved") or 0),
        requested_clips=int(data.get("requested_clips") or 1),
        is_remake=bool(data.get("is_remake", False)),
        balance_after=int(data.get("balance_after") or 0),
        enable_editing=bool(data.get("enable_editing", False)),
        base_clip_cost=data.get("base_clip_cost"),
        editing_clip_cost=int(data.get("editing_clip_cost") or EDITING_CREDITS_PER_CLIP),
        remake_fee=int(data.get("remake_fee") or REMAKE_FEE),
    )


def reservation_payload(reservation: Any) -> Optional[dict]:
    """Serialize a CreditReservation into the job spec."""
    if reservation is None:
        return None
    return {
        "user_id": reservation.user_id,
        "task_id": reservation.task_id,
        "reserved": reservation.reserved,
        "requested_clips": reservation.requested_clips,
        "is_remake": reservation.is_remake,
        "balance_after": reservation.balance_after,
        "enable_editing": reservation.enable_editing,
        "base_clip_cost": reservation.base_clip_cost,
        "editing_clip_cost": reservation.editing_clip_cost,
        "remake_fee": reservation.remake_fee,
    }


async def run_youtube_job(task_id: str, payload: dict) -> None:
    import inspect

    from ..routers.youtube_router import (
        create_progress_callback,
        run_youtube_pipeline_async,
    )

    data = dict(payload)
    reservation = _reservation_from_payload(data)
    data.pop("reservation", None)
    url = data.pop("url")

    # A payload written by an older build must never crash recovery because a
    # keyword was renamed. Drop unknown keys loudly instead.
    allowed = set(inspect.signature(run_youtube_pipeline_async).parameters) - {
        "task_id",
        "url",
        "callback",
        "credit_reservation",
    }
    dropped = sorted(set(data) - allowed)
    if dropped:
        log.warning("[Jobs] Dropping unknown payload keys for %s: %s", task_id, dropped)
        data = {key: value for key, value in data.items() if key in allowed}

    log.info("[Jobs] Resuming youtube job %s", task_id)
    await run_youtube_pipeline_async(
        task_id,
        url,
        create_progress_callback(task_id),
        credit_reservation=reservation,
        **data,
    )


async def run_local_job(task_id: str, payload: dict) -> None:
    from pathlib import Path

    from ..routers.local_router import run_local_pipeline

    file_path = payload.get("file_path")
    if not file_path or not Path(file_path).exists():
        raise RuntimeError(
            "Local source file is no longer available; re-upload to retry"
        )
    log.info("[Jobs] Resuming local job %s", task_id)
    await run_local_pipeline(
        task_id,
        file_path,
        _reservation_from_payload(payload),
        payload.get("user_id"),
    )


def register_builtin_job_handlers() -> None:
    """Register every job kind the durable queue knows how to rebuild."""
    global _registered
    if _registered:
        return
    from ..utils.task_queue import register_job_handler

    register_job_handler("youtube", run_youtube_job)
    register_job_handler("local", run_local_job)
    _registered = True
