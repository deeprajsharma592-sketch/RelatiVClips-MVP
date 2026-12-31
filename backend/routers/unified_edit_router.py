"""Phase 5 — Authenticated Talking-Head Unified Edit API (`/api/v1/edit/unified/*`).

Milestone 1 core loop:
  1. `POST /api/v1/edit/unified/sessions` — upload/source + "Just edit it" (empty prompt valid!)
     -> returns `UnifiedTimeline`, `story_plan`, `source_map`, `qa_report`, `cost_ledger`
     for instant browser preview (ZERO full MP4 render!).
     NEVER falls back silently to an offline fixture when live DeepSeek key is missing (returns 503).
  2. `POST /api/v1/edit/unified/sessions/{id}/lock` — lock/unlock any scene_id (zero render).
  3. `POST /api/v1/edit/unified/sessions/{id}/revise` — localized conversational revision OR
     targeted scene patch/visual swap; refuses locked scenes (409); reuses unchanged scenes/assets;
     supports one-off vs explicit "remember this" 3-scope memory; ZERO full server render!
  4. `POST /api/v1/edit/unified/sessions/{id}/undo` & `/redo` — lossless version rollback (zero render).
  5. `POST /api/v1/edit/unified/sessions/{id}/restore-take` — restore a preserved alternate take.
  6. `POST /api/v1/edit/unified/sessions/{id}/export` — explicit export ONLY matching exact
     `approved_version_id` & `approved_timeline_hash`, running `render_unified_timeline()` +
     deterministic Phase 4 QA + explicit preview-to-export parity verification!
  7. `GET /PUT /POST /api/v1/edit/unified/memory*` — editable, resettable 3-scope CreatorMemory.

Strict user isolation on every route via `Depends(get_current_user)` + per-owner hashed storage.
"""
from __future__ import annotations

import asyncio
from dataclasses import asdict
from pathlib import Path
import re
import time
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..database.models import UserModel
from ..pipeline.unified_edit import (
    AssetRef,
    DirectorAuthRequiredError,
    DirectorBrief,
    ExportCostLedger,
    SceneLockedError,
    UnifiedDirectorConfig,
    extract_sampled_frame_summary,
    plan_scene_revision,
    plan_unified_edit,
    record_correction,
    reset_memory,
    run_deterministic_qa,
    set_preference,
    set_private_signal_consent,
    timeline_to_dict,
)
from ..pipeline.unified_edit.compositor import render_unified_timeline
from ..pipeline.unified_edit.director import probe_planner_models
from ..services.edit_access import is_edit_beta_user
from ..services.unified_edit_store import (
    export_output_path,
    list_user_sessions,
    load_creator_memory,
    load_session_record,
    save_creator_memory,
    save_session_record,
)
from ..utils.config import TEMP_DIR
from .auth_router import get_current_user

router = APIRouter(prefix="/api/v1/edit/unified", tags=["Unified Edit"])

# Injectable hooks strictly for automated tests (NEVER used silently in production!)
_TEST_PLANNER_FN: Optional[Callable[[str], Any]] = None
_TEST_REVISION_FN: Optional[Callable[[str], Any]] = None


def _require_access(user: UserModel) -> None:
    if not is_edit_beta_user(user.email, is_admin=bool(user.is_admin)):
        raise HTTPException(
            status_code=403,
            detail="The Edit workspace is in a private test. Ask for an invite.",
        )


def _owner_prefix(user_id: Any) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", str(user_id))[:12] or "user"


def _resolve_owned_source_video(user: UserModel, raw_path: Optional[str]) -> str:
    if not raw_path or not str(raw_path).strip():
        return ""
    p = Path(str(raw_path)).resolve()
    uploads_root = (TEMP_DIR / "uploads").resolve()
    owner_tag = _owner_prefix(user.id) + "_"
    if not p.is_relative_to(uploads_root) or not p.name.startswith(owner_tag) or not p.is_file():
        raise HTTPException(status_code=403, detail="Choose your own uploaded recording.")
    return str(p)


def _session_payload(rec: Mapping[str, Any], *, rendered_full_mp4: bool = False) -> Dict[str, Any]:
    sess = rec["session"]
    cur = sess.current_version
    tl = sess.current_timeline
    qa = run_deterministic_qa(tl, source_map=sess.current_source_map)
    return {
        "session_id": sess.session_id,
        "version_id": cur.version_id,
        "timeline_hash": cur.timeline_hash,
        "approved_version_id": sess.approved_version_id,
        "model_mode": rec["model_mode"],
        "model_used": rec["model_used"],
        "source_url": f"/api/v1/edit/unified/sessions/{sess.session_id}/source"
        if rec.get("source_video_path")
        else None,
        "locked_scene_ids": sorted(sess.locked_scene_ids),
        "can_undo": sess.current_index > 0,
        "can_redo": sess.current_index < len(sess.versions) - 1,
        "rendered_full_mp4": rendered_full_mp4,
        "timeline": cur.timeline_dict,
        "story_plan": (cur.timeline_dict.get("metadata") or {}).get("story_plan"),
        "source_map": cur.source_map,
        "alternate_takes": sess.alternate_takes,
        "history": sess.history_summary(),
        "qa_report": qa.to_dict(),
        "cost_ledger": rec["cost_ledger"].summary(),
    }


def _load_owned_session_or_404(user: UserModel, session_id: str) -> Dict[str, Any]:
    try:
        rec = load_session_record(str(user.id), session_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Edit session not found.") from None
    if rec is None:
        raise HTTPException(status_code=404, detail="Edit session not found.")
    return rec


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------


class CreateUnifiedSessionRequest(BaseModel):
    title: str = Field(default="Untitled Talking-Head Edit", max_length=140)
    source_path: Optional[str] = None
    prompt: str = Field(default="", max_length=1200)  # Empty -> "Just edit it"
    content_type: Literal["educational", "personal_brand", "product_showcase"] = "educational"
    style_influence: Literal["auto", "th1", "th2", "th3"] = "auto"
    reference_url: str = Field(default="", max_length=500)
    reference_notes: str = Field(default="", max_length=600)
    project_only_prefs: Dict[str, Any] = Field(default_factory=dict)
    transcript: Optional[Dict[str, Any]] = None
    transcript_text: Optional[str] = Field(default=None, max_length=25000)
    duration_sec: Optional[float] = Field(default=None, gt=0.0, le=3600.0)
    source_map: Optional[Dict[str, Any]] = None


class LockSceneRequest(BaseModel):
    scene_id: str = Field(min_length=1, max_length=80)
    locked: bool = True


class ReviseSceneRequest(BaseModel):
    instruction: str = Field(default="", max_length=800)
    target_scene_ids: Optional[List[str]] = None
    # Optional direct localized scene patch (zero LLM latency, instant browser preview update!)
    scene_id: Optional[str] = None
    primitive: Optional[str] = None
    params_patch: Optional[Dict[str, Any]] = None
    # Optional 1-click preference memory update
    remember: bool = False
    memory_scope: Literal["creator_defaults", "content_type_prefs"] = "creator_defaults"
    preference_key: Optional[str] = None
    preference_value: Any = None
    content_type: Optional[str] = None


class RestoreTakeRequest(BaseModel):
    span_id: str = Field(min_length=1, max_length=80)
    alternate_source_id: str = Field(min_length=1, max_length=80)
    source_start: float = Field(default=0.0, ge=0.0)
    source_end: Optional[float] = Field(default=None, gt=0.0)


class ExplicitExportRequest(BaseModel):
    explicit_export: bool = False
    approved_version_id: str = Field(min_length=1, max_length=40)
    approved_timeline_hash: str = Field(min_length=6, max_length=64)
    polish_audio: bool = True


class MemoryUpdateRequest(BaseModel):
    scope: Literal["creator_defaults", "content_type_prefs"] = "creator_defaults"
    content_type: Optional[str] = None
    key: Optional[str] = None
    value: Any = None
    consent_private_signals: Optional[bool] = None
    purge_on_revoke: bool = True


class MemoryResetRequest(BaseModel):
    scope: Literal["all", "creator_defaults", "content_type_prefs"] = "all"
    content_type: Optional[str] = None
    clear_signals: bool = False


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/status")
async def unified_edit_status(user: UserModel = Depends(get_current_user)):
    """Report planner availability honestly without exposing secrets."""
    _require_access(user)
    cfg = UnifiedDirectorConfig.from_env()
    return {
        "planner_model": cfg.model,
        "live_planner_configured": bool(cfg.api_key),
        "silent_fixture_fallback": False,
        "gateway_base_url": cfg.base_url,
    }


@router.get("/sessions")
async def list_sessions(user: UserModel = Depends(get_current_user)):
    _require_access(user)
    return {"sessions": list_user_sessions(str(user.id))}


@router.post("/sessions", status_code=201)
async def create_session(
    request: CreateUnifiedSessionRequest,
    user: UserModel = Depends(get_current_user),
):
    """Start a talking-head edit from 'Just edit it' -> instant browser preview (NO full MP4 render)."""
    _require_access(user)
    src_path = _resolve_owned_source_video(user, request.source_path)

    # Require cached transcript/source_map OR plain transcript_text (no unauthenticated external URLs)
    transcript = request.transcript
    source_map = request.source_map
    if not transcript and not source_map and request.transcript_text and request.transcript_text.strip():
        raw_tokens = [tok for tok in request.transcript_text.strip().split() if tok]
        dur = float(request.duration_sec or 0.0)
        if dur <= 0.0 and src_path:
            try:
                from ..pipeline.ingestion import get_video_duration
                dur = float(await asyncio.to_thread(get_video_duration, src_path) or 0.0)
            except Exception:
                dur = 0.0
        if dur <= 0.0:
            dur = max(3.0, round(len(raw_tokens) * 0.36, 2))
        step = dur / max(1, len(raw_tokens))
        words = [
            {
                "word": tok,
                "start": round(idx * step, 3),
                "end": round(min(dur, (idx + 1) * step), 3),
            }
            for idx, tok in enumerate(raw_tokens)
        ]
        transcript = {
            "language": "en",
            "duration_s": round(dur, 3),
            "text": " ".join(raw_tokens),
            "segments": [{"start": 0.0, "end": round(dur, 3), "words": words}],
        }
    if not transcript and not source_map:
        raise HTTPException(
            status_code=422,
            detail="Provide cached transcript, transcript_text, or source_map for the uploaded recording.",
        )
    if source_map is None and transcript is not None:
        dur = float(transcript.get("duration_s") or 0.0)
        words = [
            w
            for seg in (transcript.get("segments") or [])
            for w in (seg.get("words") or [])
        ]
        if dur <= 0.0 and words:
            dur = max(float(w.get("end", 0.0)) for w in words) + 0.25
        source_map = {
            "version": "1.0",
            "total_raw_duration": round(dur, 4),
            "cut_duration": round(dur, 4),
            "spans": [
                {
                    "span_id": "span_1",
                    "source_id": "primary",
                    "source_path": src_path,
                    "source_start": 0.0,
                    "source_end": round(dur, 4),
                    "cut_start": 0.0,
                    "cut_end": round(dur, 4),
                    "kept_pauses": [],
                }
            ],
            "words": [
                {
                    "word": str(w.get("word") or w.get("text") or ""),
                    "start": float(w.get("start", 0.0)),
                    "end": float(w.get("end", 0.0)),
                    "source_id": "primary",
                    "source_start": float(w.get("start", 0.0)),
                    "source_end": float(w.get("end", 0.0)),
                    "span_id": "span_1",
                }
                for w in words
            ],
            "rejected_takes": [],
        }
    if transcript is None and source_map is not None:
        transcript = {
            "language": "en",
            "duration_s": float(source_map.get("cut_duration") or 0.0),
            "text": " ".join(str(w.get("word") or "") for w in (source_map.get("words") or [])),
            "segments": [{"start": 0.0, "end": float(source_map.get("cut_duration") or 0.0), "words": source_map.get("words") or []}],
            "source_map": source_map,
        }

    session_id = f"ue_{uuid.uuid4().hex[:14]}"
    ledger = ExportCostLedger(job_id=session_id)
    frames_summary = None
    if src_path:
        try:
            frames_summary = await asyncio.to_thread(extract_sampled_frame_summary, src_path, cost_ledger=ledger)
        except Exception:
            frames_summary = None

    memory = load_creator_memory(str(user.id))
    brief = DirectorBrief(
        prompt=request.prompt,
        content_type=request.content_type,
        style_influence=request.style_influence,
        reference_url=request.reference_url,
        reference_notes=request.reference_notes,
        project_only_prefs=dict(request.project_only_prefs),
    )

    cfg = UnifiedDirectorConfig.from_env()
    try:
        # Strict policy: NEVER pass allow_offline_fixture=True on product API!
        plan_res = await asyncio.to_thread(
            plan_unified_edit,
            session_id=session_id,
            title=request.title,
            transcript=transcript,
            source_map=source_map,
            frames_summary=frames_summary,
            brief=brief,
            memory=memory,
            config=cfg,
            request_fn=_TEST_PLANNER_FN,
            raw_sources={"primary": src_path} if src_path else {},
            alternate_takes=source_map.get("rejected_takes") or [],
            cost_ledger=ledger,
            allow_offline_fixture=False,
        )
    except DirectorAuthRequiredError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "live_planner_unconfigured",
                "model": cfg.model,
                "message": str(exc),
                "silent_fixture_fallback": False,
            },
        ) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    save_session_record(
        user_id=str(user.id),
        session=plan_res.session,
        cost_ledger=plan_res.cost_ledger,
        source_video_path=src_path,
        model_mode=plan_res.planner_mode,
        model_used=plan_res.model_used,
    )
    rec = _load_owned_session_or_404(user, session_id)
    return _session_payload(rec, rendered_full_mp4=False)


@router.get("/sessions/{session_id}")
async def get_session_state(session_id: str, user: UserModel = Depends(get_current_user)):
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    return _session_payload(rec, rendered_full_mp4=False)


@router.get("/sessions/{session_id}/source")
async def stream_session_source(session_id: str, user: UserModel = Depends(get_current_user)):
    """Stream the owner's uploaded source recording for browser preview (strictly user-isolated)."""
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    src = rec.get("source_video_path") or ""
    if not src:
        raise HTTPException(status_code=404, detail="Source video unavailable.")
    resolved = _resolve_owned_source_video(user, src)
    return FileResponse(resolved, media_type="video/mp4")


@router.post("/sessions/{session_id}/lock")
async def toggle_scene_lock(
    session_id: str,
    request: LockSceneRequest,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    sess = rec["session"]
    try:
        if request.locked:
            sess.lock_scene(request.scene_id)
        else:
            sess.unlock_scene(request.scene_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None

    save_session_record(
        user_id=str(user.id),
        session=sess,
        cost_ledger=rec["cost_ledger"],
        source_video_path=rec["source_video_path"],
        model_mode=rec["model_mode"],
        model_used=rec["model_used"],
        extra=rec["extra"],
    )
    return _session_payload(rec, rendered_full_mp4=False)


@router.post("/sessions/{session_id}/revise")
async def revise_session(
    session_id: str,
    request: ReviseSceneRequest,
    user: UserModel = Depends(get_current_user),
):
    """Localized conversational revision or targeted scene patch (respects locks, ZERO full render)."""
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    sess = rec["session"]
    ledger = rec["cost_ledger"]
    memory = load_creator_memory(str(user.id))
    changed_scene_ids: List[str] = []
    mem_results: List[Dict[str, Any]] = []

    try:
        if request.scene_id and (request.params_patch is not None or request.primitive is not None):
            ver = sess.patch_scene(
                request.scene_id,
                primitive=request.primitive,
                params_patch=request.params_patch,
                reason=f"localized_patch:{request.instruction or request.scene_id}"[:80],
            )
            changed_scene_ids = list(ver.changed_scene_ids)
        elif request.instruction.strip():
            cfg = UnifiedDirectorConfig.from_env()
            rev_out = await asyncio.to_thread(
                plan_scene_revision,
                session=sess,
                instruction=request.instruction,
                target_scene_ids=request.target_scene_ids,
                memory=memory,
                remember=request.remember,
                memory_scope=request.memory_scope,
                content_type=request.content_type,
                config=cfg,
                request_fn=_TEST_REVISION_FN or _TEST_PLANNER_FN,
                cost_ledger=ledger,
            )
            changed_scene_ids = list(rev_out["changed_scene_ids"])
            mem_results.extend(rev_out.get("memory_results") or [])
        else:
            raise HTTPException(status_code=422, detail="Provide either instruction or scene_id + params_patch.")

        if request.preference_key:
            mem_results.append(
                record_correction(
                    memory,
                    video_id=sess.session_id,
                    key=request.preference_key,
                    value=request.preference_value,
                    remember=request.remember,
                    target_scope=request.memory_scope,
                    content_type=request.content_type,
                    note=request.instruction[:140],
                )
            )
            if request.remember or memory.consent_private_signals:
                save_creator_memory(str(user.id), memory)
    except SceneLockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except DirectorAuthRequiredError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "live_planner_unconfigured", "message": str(exc)},
        ) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    save_session_record(
        user_id=str(user.id),
        session=sess,
        cost_ledger=ledger,
        source_video_path=rec["source_video_path"],
        model_mode=rec["model_mode"],
        model_used=rec["model_used"],
        extra=rec["extra"],
    )
    payload = _session_payload(rec, rendered_full_mp4=False)
    payload["changed_scene_ids"] = changed_scene_ids
    payload["memory_results"] = mem_results
    return payload


@router.post("/sessions/{session_id}/undo")
async def undo_session(session_id: str, user: UserModel = Depends(get_current_user)):
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    rec["session"].undo()
    save_session_record(
        user_id=str(user.id),
        session=rec["session"],
        cost_ledger=rec["cost_ledger"],
        source_video_path=rec["source_video_path"],
        model_mode=rec["model_mode"],
        model_used=rec["model_used"],
        extra=rec["extra"],
    )
    return _session_payload(rec, rendered_full_mp4=False)


@router.post("/sessions/{session_id}/redo")
async def redo_session(session_id: str, user: UserModel = Depends(get_current_user)):
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    rec["session"].redo()
    save_session_record(
        user_id=str(user.id),
        session=rec["session"],
        cost_ledger=rec["cost_ledger"],
        source_video_path=rec["source_video_path"],
        model_mode=rec["model_mode"],
        model_used=rec["model_used"],
        extra=rec["extra"],
    )
    return _session_payload(rec, rendered_full_mp4=False)


@router.post("/sessions/{session_id}/restore-take")
async def restore_take(
    session_id: str,
    request: RestoreTakeRequest,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    try:
        rec["session"].restore_alternate_take(
            request.span_id,
            request.alternate_source_id,
            source_start=request.source_start,
            source_end=request.source_end,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None

    save_session_record(
        user_id=str(user.id),
        session=rec["session"],
        cost_ledger=rec["cost_ledger"],
        source_video_path=rec["source_video_path"],
        model_mode=rec["model_mode"],
        model_used=rec["model_used"],
        extra=rec["extra"],
    )
    return _session_payload(rec, rendered_full_mp4=False)


@router.post("/sessions/{session_id}/export")
async def export_approved_session(
    session_id: str,
    request: ExplicitExportRequest,
    user: UserModel = Depends(get_current_user),
):
    """Explicit export ONLY matching exact approved version & timeline hash + parity verification."""
    _require_access(user)
    if not request.explicit_export:
        raise HTTPException(status_code=400, detail="Explicit export confirmation is required.")

    rec = _load_owned_session_or_404(user, session_id)
    sess = rec["session"]
    ledger = rec["cost_ledger"]
    cur = sess.current_version

    if cur.version_id != request.approved_version_id or cur.timeline_hash != request.approved_timeline_hash:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "approved_timeline_mismatch",
                "message": "Preview timeline changed; re-approve current preview before exporting.",
                "current_version_id": cur.version_id,
                "current_timeline_hash": cur.timeline_hash,
            },
        )

    src_video = rec["source_video_path"]
    if not src_video or not Path(src_video).is_file():
        raise HTTPException(status_code=422, detail="Source video file unavailable for final export.")

    export_id = f"exp_{cur.version_id}_{cur.timeline_hash[:8]}"
    out_mp4 = export_output_path(str(user.id), sess.session_id, export_id)
    sheet_jpg = out_mp4.with_suffix(".sheet.jpg")

    sess.approve_current()
    t0 = time.monotonic()
    exported = await asyncio.to_thread(
        sess.export_approved,
        lambda tl: asdict(
            render_unified_timeline(
                tl,
                src_video,
                out_mp4,
                contact_sheet_path=sheet_jpg,
                polish_audio=request.polish_audio,
            )
        ),
        explicit_export_requested=True,
    )
    elapsed = round(time.monotonic() - t0, 3)
    render_info = exported["render"]
    probe = render_info.get("probe") or {}

    ledger.record(
        stage="rendering",
        provider="unified_ffmpeg_python",
        model_or_op="render_unified_timeline",
        actual_spend_usd=0.0,
        commercial_cost_usd=round(elapsed * 0.00012, 6),
        elapsed_sec=elapsed,
    )
    qa = run_deterministic_qa(
        sess.current_timeline,
        source_map=sess.current_source_map,
        render_report=render_info,
        check_asset_files_exist=True,
    )
    if qa.passed and render_info.get("ok"):
        ledger.mark_export_succeeded()

    tl = sess.current_timeline
    parity_check = {
        "approved_version_match": exported["exported_version_id"] == request.approved_version_id,
        "approved_hash_match": exported["timeline_hash"] == request.approved_timeline_hash,
        "scene_count": len(tl.scenes),
        "expected_duration_sec": round(tl.duration, 3),
        "rendered_duration_sec": round(float(probe.get("duration") or 0.0), 3),
        "duration_match": abs(float(probe.get("duration") or 0.0) - tl.duration) <= 0.15,
        "resolution_match": int(probe.get("width") or 0) == tl.width and int(probe.get("height") or 0) == tl.height,
        "av_sync_delta_ms": round(float(render_info.get("av_sync_delta_ms") or 0.0), 2),
        "av_sync_ok": float(render_info.get("av_sync_delta_ms") or 0.0) <= 50.0,
        "font_manifest_locked": bool(render_info.get("font_manifest")),
        "parity_passed": False,
    }
    parity_check["parity_passed"] = all(
        parity_check[k]
        for k in (
            "approved_version_match",
            "approved_hash_match",
            "duration_match",
            "resolution_match",
            "av_sync_ok",
            "font_manifest_locked",
        )
    ) and qa.passed

    save_session_record(
        user_id=str(user.id),
        session=sess,
        cost_ledger=ledger,
        source_video_path=src_video,
        model_mode=rec["model_mode"],
        model_used=rec["model_used"],
        extra={**rec["extra"], "last_export_id": export_id},
    )

    return {
        "ok": parity_check["parity_passed"],
        "export_id": export_id,
        "download_url": f"/api/v1/edit/unified/sessions/{sess.session_id}/export/{export_id}",
        "exported_version_id": exported["exported_version_id"],
        "timeline_hash": exported["timeline_hash"],
        "parity_check": parity_check,
        "qa_report": qa.to_dict(),
        "cost_ledger": ledger.summary(),
        "font_manifest": render_info.get("font_manifest") or {},
    }


@router.get("/sessions/{session_id}/export/{export_id}")
async def download_exported_mp4(
    session_id: str,
    export_id: str,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    _load_owned_session_or_404(user, session_id)
    try:
        mp4 = export_output_path(str(user.id), session_id, export_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Export not found.") from None
    if not mp4.is_file():
        raise HTTPException(status_code=404, detail="Export file not found.")
    return FileResponse(str(mp4), media_type="video/mp4", filename=f"{export_id}.mp4")


# ---------------------------------------------------------------------------
# Editable, Resettable 3-Scope Creator Memory Routes
# ---------------------------------------------------------------------------


@router.get("/memory")
async def get_creator_memory(user: UserModel = Depends(get_current_user)):
    _require_access(user)
    return load_creator_memory(str(user.id)).to_dict()


@router.put("/memory")
async def update_creator_memory(
    request: MemoryUpdateRequest,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    mem = load_creator_memory(str(user.id))
    try:
        if request.consent_private_signals is not None:
            set_private_signal_consent(mem, request.consent_private_signals, purge_on_revoke=request.purge_on_revoke)
        if request.key is not None:
            set_preference(mem, scope=request.scope, key=request.key, value=request.value, content_type=request.content_type)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    save_creator_memory(str(user.id), mem)
    return mem.to_dict()


@router.post("/memory/reset")
async def reset_creator_memory(
    request: MemoryResetRequest,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    mem = load_creator_memory(str(user.id))
    try:
        reset_memory(mem, scope=request.scope, content_type=request.content_type, clear_signals=request.clear_signals)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    save_creator_memory(str(user.id), mem)
    return mem.to_dict()
