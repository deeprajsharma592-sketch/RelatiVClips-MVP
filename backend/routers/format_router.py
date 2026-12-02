"""Format-copy API: analyse a reference clip, then apply its format to an edit.

Two steps, both deterministic and cheap:

1. ``POST /api/v1/format/analyze`` accepts a multipart upload (<= 100 MB) or a
   JSON ``source_path`` / ``reference_url``.  The first 60 s are scanned with
   ffmpeg/OpenCV only; no ML model, no LLM and no render is triggered.
2. ``POST /api/v1/format/runs/{run_id}/apply`` writes the measured
   ``recommended_style`` and ``style_overrides`` onto the run's edit document
   (plus an SSE update).  The MP4 is only queued when the user calls the
   existing ``/api/v1/edit/runs/{run_id}/approve`` endpoint.

Format analyses deliberately live in ``_FORMAT_TASKS`` instead of the GPU
``task_store``: they must not take one of the two render/transcription slots.
"""

from __future__ import annotations

import asyncio
import copy
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from starlette.datastructures import UploadFile as StarletteUploadFile
from pydantic import BaseModel, model_validator

from ..pipeline.events import event_bus
from ..pipeline.format_extractor import (
    MAX_SCAN_S,
    MediaError,
    extract_format_blueprint,
    probe_video,
)
from ..utils.config import OUTPUTS_DIR, TEMP_DIR
from schemas.format_blueprint import FormatBlueprint, GradeTokens

router = APIRouter(prefix="/api/v1/format", tags=["Format Copy"])
# The frozen API asks for an alias under the edit prefix.  A router prefix is
# applied when it is mounted, so the alias needs its own (tiny) router.
edit_alias_router = APIRouter(prefix="/api/v1/edit", tags=["Format Copy"])

MAX_UPLOAD_BYTES = 100 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 1024 * 1024
_ALLOWED_SUFFIXES = {".mp4", ".m4v", ".mov", ".webm", ".mkv"}
_ALLOWED_CONTENT_TYPES = {"application/octet-stream", "binary/octet-stream"}

_FORMAT_TASKS: dict[str, dict[str, Any]] = {}
_FORMAT_LOCK = threading.Lock()


# --------------------------------------------------------------------------- #
# task registry
# --------------------------------------------------------------------------- #


def _new_task(source: str = "") -> dict[str, Any]:
    task_id = f"fmt_{uuid.uuid4().hex[:12]}"
    record: dict[str, Any] = {
        "task_id": task_id,
        "status": "queued",
        "progress": 0,
        "blueprint": None,
        "error": None,
        "source": source,
        "created_at": time.time(),
    }
    with _FORMAT_LOCK:
        _FORMAT_TASKS[task_id] = record
    return record


def _update_task(task_id: str, **fields: Any) -> None:
    with _FORMAT_LOCK:
        record = _FORMAT_TASKS.get(task_id)
        if record is not None:
            record.update(fields)


def _get_task(task_id: str) -> dict[str, Any]:
    with _FORMAT_LOCK:
        record = _FORMAT_TASKS.get(task_id)
    if record is None:
        raise HTTPException(status_code=404, detail="format task not found")
    return dict(record)


def _task_payload(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "task_id": record["task_id"],
        "status": record["status"],
        "progress": int(record.get("progress") or 0),
        "blueprint": record.get("blueprint"),
        "error": record.get("error"),
    }


# --------------------------------------------------------------------------- #
# source handling
# --------------------------------------------------------------------------- #


def _allowed_roots() -> list[Path]:
    """Media roots a JSON ``source_path`` may point into (same roots as edit)."""
    return [
        Path(__file__).resolve().parents[2],  # repo root
        Path(TEMP_DIR).resolve(),
        Path(OUTPUTS_DIR).resolve(),
    ]


def _validate_source_path(raw: str) -> Path:
    candidate = Path(raw).expanduser()
    try:
        resolved = candidate.resolve()
    except OSError as error:
        raise HTTPException(status_code=400, detail=f"invalid source path: {error}") from None
    if not resolved.is_file():
        raise HTTPException(status_code=400, detail="source_path is not a file")
    if not any(resolved.is_relative_to(root) for root in _allowed_roots()):
        raise HTTPException(status_code=403, detail="source_path is outside the allowed media roots")
    return resolved


def _upload_dir() -> Path:
    directory = Path(TEMP_DIR) / "format_uploads"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _unlink_quietly(path: Path | None) -> None:
    if path is None:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in {"0", "false", "no", "off", ""}


async def _save_upload(upload: StarletteUploadFile, task_id: str) -> Path:
    filename = str(getattr(upload, "filename", "") or "reference.mp4")
    suffix = Path(filename).suffix.lower()
    if suffix not in _ALLOWED_SUFFIXES:
        await upload.close()
        raise HTTPException(
            status_code=400,
            detail=f"unsupported reference type {suffix or '(none)'}; expected one of {sorted(_ALLOWED_SUFFIXES)}",
        )
    content_type = str(getattr(upload, "content_type", "") or "").lower()
    if content_type and not (content_type.startswith("video/") or content_type in _ALLOWED_CONTENT_TYPES):
        await upload.close()
        raise HTTPException(status_code=400, detail=f"unsupported content-type {content_type}")

    destination = _upload_dir() / f"{task_id}{suffix}"
    total = 0
    try:
        with destination.open("wb") as handle:
            while True:
                chunk = await upload.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="reference upload exceeds 100 MB")
                handle.write(chunk)
    except HTTPException:
        _unlink_quietly(destination)
        raise
    except OSError as error:
        _unlink_quietly(destination)
        raise HTTPException(status_code=500, detail=f"could not save upload: {error}") from None
    finally:
        await upload.close()

    if total == 0:
        _unlink_quietly(destination)
        raise HTTPException(status_code=400, detail="empty reference upload")
    return destination


def _first_minute(*_args: Any) -> list[dict[str, float]]:
    return [{"start_time": 0.0, "end_time": MAX_SCAN_S}]


def _download_reference_clip(url: str, task_id: str) -> Path:
    """yt-dlp only the first 60 s of a remote (YouTube) reference."""
    try:
        from yt_dlp import YoutubeDL
    except ImportError as error:  # pragma: no cover - deployment always has yt-dlp
        raise MediaError("yt-dlp is not installed; pass a local source_path or upload a file") from error

    stem = _upload_dir() / task_id
    options = {
        "format": "best[height<=720][ext=mp4]/best[height<=720]/best",
        "outtmpl": f"{stem}.%(ext)s",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "download_ranges": _first_minute,
        "force_keyframes_at_cuts": True,
        "merge_output_format": "mp4",
        "overwrites": True,
        "socket_timeout": 30,
    }
    try:
        with YoutubeDL(options) as downloader:
            downloader.download([url])
    except Exception as error:
        raise MediaError(f"reference download failed: {error}") from error

    candidates = sorted(p for p in _upload_dir().glob(f"{task_id}.*") if p.is_file())
    if not candidates:
        raise MediaError("reference download produced no file")
    return candidates[0]


# --------------------------------------------------------------------------- #
# analysis
# --------------------------------------------------------------------------- #


def _run_analysis(task_id: str, path: Path, owns_file: bool) -> None:
    _update_task(task_id, status="processing", progress=15, current_step="Scanning reference")
    try:
        blueprint = extract_format_blueprint(path, max_scan_s=MAX_SCAN_S)
        _update_task(
            task_id,
            status="complete",
            progress=100,
            blueprint=blueprint.model_dump(mode="json"),
            error=None,
        )
    except Exception as error:  # keep the reason for the polling client
        _update_task(task_id, status="failed", error=f"{type(error).__name__}: {error}", progress=100)
    finally:
        if owns_file:
            _unlink_quietly(path)


@router.post("/analyze")
async def analyze_reference(request: Request):
    """Queue (or synchronously run) a pure-CV reference analysis.

    Multipart form fields: ``file`` (required) and ``sync`` (default true).
    JSON fields: ``source_path`` or ``reference_url`` plus ``sync``.
    """
    declared = (request.headers.get("content-length") or "").strip()
    if declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES + 8 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="reference upload exceeds 100 MB")

    content_type = request.headers.get("content-type", "").lower()
    sync = True
    record = _new_task()
    task_id = record["task_id"]
    path: Path | None = None
    owns_file = False
    try:
        if content_type.startswith("multipart/form-data"):
            form = await request.form()
            upload = form.get("file")
            if not isinstance(upload, StarletteUploadFile):
                raise HTTPException(status_code=400, detail="multipart request requires a 'file' field")
            sync_raw = form.get("sync")
            if sync_raw is None:
                sync_raw = request.query_params.get("sync")
            sync = _as_bool(sync_raw, True)
            path = await _save_upload(upload, task_id)
            owns_file = True
        else:
            try:
                payload = await request.json()
            except ValueError:
                raise HTTPException(status_code=400, detail="expected multipart form-data or a JSON body") from None
            if not isinstance(payload, dict):
                raise HTTPException(status_code=400, detail="JSON body must be an object")
            sync_raw = payload.get("sync") if "sync" in payload else request.query_params.get("sync")
            sync = _as_bool(sync_raw, True)
            source_path = payload.get("source_path")
            reference_url = str(payload.get("reference_url") or "").strip()
            if source_path:
                path = _validate_source_path(str(source_path))
            elif reference_url:
                if not reference_url.startswith(("http://", "https://")):
                    raise HTTPException(status_code=400, detail="reference_url must be an http(s) URL")
                path = await asyncio.to_thread(_download_reference_clip, reference_url, task_id)
                owns_file = True
            else:
                raise HTTPException(status_code=400, detail="provide 'file', 'source_path' or 'reference_url'")

        # ffprobe validation before any analysis work (also rejects non-video uploads).
        await asyncio.to_thread(probe_video, path)
    except HTTPException as error:
        if owns_file:
            _unlink_quietly(path)
        _update_task(task_id, status="failed", error=str(error.detail))
        raise
    except MediaError as error:
        if owns_file:
            _unlink_quietly(path)
        _update_task(task_id, status="failed", error=str(error))
        raise HTTPException(status_code=400, detail=str(error)) from None
    except Exception as error:
        if owns_file:
            _unlink_quietly(path)
        _update_task(task_id, status="failed", error=f"{type(error).__name__}: {error}")
        raise HTTPException(status_code=500, detail=f"reference analysis failed: {error}") from None

    if sync:
        await asyncio.to_thread(_run_analysis, task_id, path, owns_file)
        done = _get_task(task_id)
        if done["status"] != "complete":
            raise HTTPException(status_code=422, detail=done.get("error") or "reference analysis failed")
        return {
            "task_id": task_id,
            "status": done["status"],
            "blueprint": done["blueprint"],
        }

    threading.Thread(
        target=_run_analysis,
        args=(task_id, path, owns_file),
        name=f"format-{task_id}",
        daemon=True,
    ).start()
    return {"task_id": task_id, "status": "queued"}


@router.get("/tasks/{task_id}")
async def get_format_task(task_id: str):
    return _task_payload(_get_task(task_id))


# --------------------------------------------------------------------------- #
# apply to an edit run
# --------------------------------------------------------------------------- #


class ApplyFormatRequest(BaseModel):
    format_task_id: str | None = None
    task_id: str | None = None
    clip_id: str | None = None
    blueprint: FormatBlueprint | None = None

    @property
    def resolved_task_id(self) -> str | None:
        return self.format_task_id or self.task_id

    @model_validator(mode="after")
    def _one_source(self):
        if self.blueprint is None and not self.resolved_task_id:
            raise ValueError("provide format_task_id or blueprint")
        return self


def _zoom_range(blueprint: FormatBlueprint) -> list[float]:
    points = blueprint.style_overrides.zoom_every_sec or []
    gaps = [round(b - a, 2) for a, b in zip(points, points[1:]) if b - a > 0.05]
    if gaps:
        low, high = min(gaps), max(gaps)
    else:
        median = blueprint.pacing.median_shot_s or 2.5
        low, high = max(1.5, median), max(2.5, median * 1.3)
    return [round(low, 2), round(max(low, high), 2)]


def style_overrides_payload(blueprint: FormatBlueprint) -> dict[str, Any]:
    """Nested overrides shape consumed by ``composer.style.load_style``."""
    grade: GradeTokens = blueprint.style_overrides.grade or blueprint.grade
    zoom_range = _zoom_range(blueprint)
    punch = blueprint.style_overrides.punch_scale
    punch_scale = 1.0 if punch is None else punch
    zoom_cfg: dict[str, Any] = {
        "every_sec": zoom_range,
        "punch_scale": punch_scale,
        "dur": 0.2,
    }
    if blueprint.recommended_style == "p3" and punch_scale <= 1.0:
        zoom_cfg["enabled"] = False
    return {
        "grade": {
            "brightness": grade.css_brightness,
            "contrast": grade.css_contrast,
            "saturate": grade.css_saturate,
        },
        "zoom": zoom_cfg,
        "cadence": {"punch_every_sec": list(zoom_range)},
    }


def apply_blueprint_to_document(document: dict[str, Any], blueprint: FormatBlueprint) -> dict[str, Any]:
    """Mutate ``document`` in place: style, caption styles and meta provenance."""
    style = blueprint.recommended_style
    document["style"] = style
    captions = document.get("captions")
    if isinstance(captions, list):
        for caption in captions:
            if isinstance(caption, dict):
                caption["style"] = style
    meta = document.get("meta")
    if not isinstance(meta, dict):
        meta = {}
        document["meta"] = meta
    meta["style_reason"] = blueprint.match_reason
    meta["style_overrides"] = style_overrides_payload(blueprint)
    return document


def _resolve_blueprint(payload: ApplyFormatRequest) -> FormatBlueprint:
    if payload.blueprint is not None:
        return payload.blueprint
    record = _get_task(str(payload.resolved_task_id))
    if record["status"] != "complete" or not record.get("blueprint"):
        raise HTTPException(status_code=409, detail=f"format task is {record['status']}")
    return FormatBlueprint.model_validate(record["blueprint"])


def _apply_to_run(run_id: str, payload: ApplyFormatRequest) -> dict[str, Any]:
    from .edit_router import _get_run  # lazy: keeps this module importable alone

    run = _get_run(run_id)
    blueprint = _resolve_blueprint(payload)
    overrides = style_overrides_payload(blueprint)
    with run.lock:
        result = run.result
        if result is None or not result.ok or result.document is None:
            raise HTTPException(status_code=409, detail=run.error or "document is not ready")
        apply_blueprint_to_document(result.document, blueprint)
        reason = blueprint.match_reason
        doc_snapshot = copy.deepcopy(result.document)

    try:
        event_bus().emit(
            run_id,
            "captions_ready",
            {"reason": "copy_format", "style": blueprint.recommended_style, "match_reason": reason},
            force=True,
        )
    except Exception:
        # A broken SSE listener must never fail the apply.
        pass

    return {
        "run_id": run_id,
        "status": "applied",
        "style": blueprint.recommended_style,
        "style_reason": reason,
        "style_overrides": overrides,
        "blueprint": blueprint.model_dump(mode="json"),
        "document": doc_snapshot,
        "render_queued": False,
    }


@router.post("/runs/{run_id}/apply")
async def apply_format(run_id: str, payload: ApplyFormatRequest):
    return await asyncio.to_thread(_apply_to_run, run_id, payload)


@edit_alias_router.post("/runs/{run_id}/next-step/copy-format")
async def apply_format_alias(run_id: str, payload: ApplyFormatRequest):
    return await asyncio.to_thread(_apply_to_run, run_id, payload)


__all__ = [
    "MAX_UPLOAD_BYTES",
    "apply_blueprint_to_document",
    "edit_alias_router",
    "router",
    "style_overrides_payload",
]
