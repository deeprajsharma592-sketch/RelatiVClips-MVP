"""Typed edit-pipeline API: analyze (cheap stages), read document, approve render.

The GUI polls ``GET /api/v1/edit/runs/{run_id}`` and streams
``GET /api/v1/events/{run_id}`` during the transition. The final MP4 is only
queued by an explicit approve/download call; analysis never renders.
"""

from __future__ import annotations

import threading
import uuid
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, model_validator

from ..database.models import UserModel
from ..pipeline.edit_cache import edit_cache, source_sha256
from ..pipeline.edit_render import render_final_mp4
from ..pipeline.edit_stages import ClipWindow, EditRunResult, Providers, run_edit_stages
from ..pipeline.render_queue import final_render_queue, render_cache_key
from ..utils.config import OUTPUTS_DIR, TEMP_DIR
from .auth_router import get_current_user

router = APIRouter(prefix="/api/v1/edit", tags=["Edit Pipeline"])


class AnalyzeRequest(BaseModel):
    clip_id: str = Field(min_length=1, max_length=120)
    source_path: str = Field(min_length=1)
    start: float = Field(default=0.0, ge=0)
    end: float = Field(gt=0)
    style: Literal["auto", "p1", "p2", "p3", "hormozi", "clean", "karaoke", "text-behind"] = "auto"
    style_overrides: dict[str, Any] | None = None
    transcript: dict[str, Any] | None = None
    layout_segments: list[dict[str, Any]] | None = None
    detections: Any | None = None
    proxy_path: str | None = None

    @model_validator(mode="after")
    def _window(self):
        if self.end <= self.start + 0.1:
            raise ValueError("end must be greater than start by at least 0.1s")
        return self


class ApproveRequest(BaseModel):
    trigger: Literal["approve", "download"] = "approve"


@dataclass
class RunState:
    run_id: str
    request: AnalyzeRequest
    source_path: str
    status: str = "running"
    result: EditRunResult | None = None
    error: str = ""
    thread: threading.Thread | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


_RUNS: dict[str, RunState] = {}
_RUNS_LOCK = threading.Lock()


def _allowed_roots() -> list[Path]:
    return [
        Path(__file__).resolve().parents[2],  # repo root
        Path(TEMP_DIR).resolve(),
        Path(OUTPUTS_DIR).resolve(),
    ]


def _validated_source(path: str) -> Path:
    candidate = Path(path).expanduser()
    try:
        resolved = candidate.resolve()
    except OSError as error:
        raise HTTPException(status_code=400, detail=f"invalid source path: {error}") from None
    if not resolved.is_file():
        raise HTTPException(status_code=400, detail="source_path is not a file")
    if not any(resolved.is_relative_to(root) for root in _allowed_roots()):
        raise HTTPException(status_code=403, detail="source_path is outside the allowed media roots")
    return resolved


def _execute(run: RunState) -> None:
    request = run.request
    providers = Providers()
    if request.layout_segments is not None:
        layout_segments = request.layout_segments
        detections = request.detections

        def layout_provider(clip, transcript, progress):  # noqa: ANN001
            return {
                "layout_segments": layout_segments,
                "detections": detections,
                "provenance": "api",
            }

        providers.layout = layout_provider
    try:
        result = run_edit_stages(
            ClipWindow(
                clip_id=request.clip_id,
                source_path=run.source_path,
                start=request.start,
                end=request.end,
                transcript=request.transcript,
                proxy_path=request.proxy_path,
            ),
            run_id=run.run_id,
            providers=providers,
            style=request.style,
            style_overrides=request.style_overrides,
        )
        with run.lock:
            run.result = result
            run.status = "done" if result.ok else "failed"
            run.error = "; ".join(result.errors)
    except Exception as error:  # defensive: the stage runner normally returns errors
        with run.lock:
            run.status = "failed"
            run.error = f"{type(error).__name__}: {error}"


def _get_run(run_id: str) -> RunState:
    with _RUNS_LOCK:
        run = _RUNS.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="edit run not found")
    return run


def _run_payload(run: RunState) -> dict[str, Any]:
    with run.lock:
        return {
            "run_id": run.run_id,
            "clip_id": run.request.clip_id,
            "status": run.status,
            "error": run.error,
            "result": run.result.as_dict() if run.result else None,
            "stages": [
                "clip_selected",
                "transcribed",
                "layout_ready",
                "captions_ready",
                "matte_started",
                "hero_text_ready",
                "matte_ready",
                "fx_ready",
                "preview_ready",
            ],
        }


@router.post("/runs", status_code=202)
async def start_run(
    request: AnalyzeRequest,
    user: UserModel = Depends(get_current_user),
):
    source = _validated_source(request.source_path)
    run_id = f"edit_{uuid.uuid4().hex[:12]}"
    run = RunState(run_id=run_id, request=request, source_path=str(source))
    thread = threading.Thread(target=_execute, args=(run,), name=run_id, daemon=True)
    run.thread = thread
    with _RUNS_LOCK:
        _RUNS[run_id] = run
    thread.start()
    return {
        "run_id": run_id,
        "status": "running",
        "event_url": f"/api/v1/events/{run_id}",
        "snapshot_url": f"/api/v1/events/{run_id}/snapshot",
        "poll_url": f"/api/v1/edit/runs/{run_id}",
    }


@router.get("/runs/{run_id}")
async def get_run(run_id: str, user: UserModel = Depends(get_current_user)):
    return _run_payload(_get_run(run_id))


@router.get("/runs/{run_id}/document")
async def get_document(run_id: str, user: UserModel = Depends(get_current_user)):
    run = _get_run(run_id)
    with run.lock:
        if run.result is None or not run.result.ok or run.result.document is None:
            raise HTTPException(status_code=409, detail=run.error or "document is not ready")
        return JSONResponse(run.result.document)


@router.post("/runs/{run_id}/approve", status_code=202)
async def approve_render(
    run_id: str,
    request: ApproveRequest,
    user: UserModel = Depends(get_current_user),
):
    run = _get_run(run_id)
    with run.lock:
        result = run.result
    if result is None or not result.ok or result.document is None:
        raise HTTPException(status_code=409, detail=run.error or "document is not ready")
    document = result.document
    output = Path(OUTPUTS_DIR) / f"edit_{run_id}_{document['clip_id'][:24]}.mp4"

    def factory() -> Path:
        return render_final_mp4(
            document,
            source_path=run.source_path,
            start=run.request.start,
            end=run.request.end,
            output_path=output,
            run_id=run_id,
        )

    job = final_render_queue().submit_edit_render(
        document,
        factory,
        approved=True,  # this endpoint is the explicit user approval
        trigger=request.trigger,
        task_id=run_id,
    )
    payload = job.as_dict()
    payload["queued"] = job.status in {"queued", "running"}
    payload["cache_key"] = render_cache_key(edit_cache(), document)
    return payload


@router.get("/renders/{job_id}")
async def get_render(job_id: str, user: UserModel = Depends(get_current_user)):
    job = final_render_queue().get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="render job not found")
    return job.as_dict()


@router.get("/cache/stats")
async def cache_stats(user: UserModel = Depends(get_current_user)):
    return {
        **edit_cache().stats(),
        "render_queue": final_render_queue().stats(),
    }


@router.get("/matte/{content_hash}/{filename}")
async def get_matte_asset(
    content_hash: str,
    filename: str,
    user: UserModel = Depends(get_current_user),
):
    if len(content_hash) != 64 or not all(ch in "0123456789abcdef" for ch in content_hash.lower()):
        raise HTTPException(status_code=404, detail="matte asset not found")
    if Path(filename).name != filename or re.fullmatch(r"cutout_\d+_proxy\.webm", filename) is None:
        raise HTTPException(status_code=404, detail="matte asset not found")
    asset = edit_cache().get_file("matte", content_hash, filename)
    if asset is None:
        raise HTTPException(status_code=404, detail="matte asset not found")
    return FileResponse(asset, media_type="video/webm", filename=filename)


__all__ = ["router"]
