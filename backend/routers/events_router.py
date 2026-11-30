"""SSE stage events for a task/run, alongside the existing polling endpoints.

The old ``GET /api/v1/status/{task_id}`` path is untouched. This router adds::

    GET /api/v1/events/stages                     -> the closed stage-name list
    GET /api/v1/events/{task_id}                  -> text/event-stream
    GET /api/v1/events/{task_id}/snapshot         -> JSON history (polling fallback)

Clients that cannot stream can call ``/snapshot?since=<seq>`` and merge by
``seq``. Events are real completed stages only; there are no synthetic
percentages. ``Last-Event-ID`` is honoured for reconnects.
"""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from ..pipeline.events import EVENT_NAMES, STAGE_NAMES, event_bus

router = APIRouter(prefix="/api/v1/events", tags=["Edit Events"])

HEARTBEAT_S = 15.0
HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


@router.get("/stages")
async def list_stages():
    return {
        "stages": list(STAGE_NAMES),
        "events": list(EVENT_NAMES),
        "error_event": "error",
        "contract": "docs/EDIT_API.md",
    }


@router.get("/{task_id}/snapshot")
async def event_snapshot(
    task_id: str,
    since: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
):
    events = event_bus().history(task_id, since_seq=since, limit=limit)
    return JSONResponse(
        {
            "task_id": task_id,
            "last_seq": event_bus().last_seq(task_id),
            "events": [event.as_dict() for event in events],
        }
    )


@router.get("/{task_id}")
async def event_stream(request: Request, task_id: str):
    last_event_id = request.headers.get("Last-Event-ID") or request.headers.get("last-event-id")
    try:
        since = int(last_event_id) if last_event_id else 0
    except ValueError:
        since = 0
    loop = asyncio.get_running_loop()
    subscription = event_bus().subscribe(task_id, loop=loop, since_seq=since)

    async def generate():
        try:
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(
                        subscription.get_async(), timeout=HEARTBEAT_S
                    )
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                yield event.sse()
                if event.stage == "render_done" and event.payload.get("final") is True:
                    break
        finally:
            event_bus().unsubscribe(task_id, subscription)

    return StreamingResponse(generate(), media_type="text/event-stream", headers=HEADERS)
