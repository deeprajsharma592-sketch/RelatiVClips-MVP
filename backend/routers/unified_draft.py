"""Optional separate router module for 480p draft & localized single-beat pickup renders.

Mount cleanly in `backend/main.py` via `app.include_router(unified_draft.router)` without
modifying `backend/routers/unified_edit_router.py`.

Strict invariants:
  - Owner-isolated auth & path validation (reuses unified_edit_router guards).
  - Trusted approved source inputs only (never trusts client filesystem paths).
  - Exact version_id + timeline_hash binding (409 Conflict on stale preview).
  - Drafts never auto-approve or mark `rendered_full_mp4=True`.
  - Pickup exports require explicit approval + exact matching version/hash.
  - Zero external network or LLM calls.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import time
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..database.models import UserModel
from ..pipeline.unified_edit import SceneLockedError, run_deterministic_qa
from ..pipeline.unified_edit.draft import (
    DEFAULT_DRAFT_SHORT_SIDE,
    LockedArtifactError,
    UntrustedSourceError,
    VersionMismatchError,
    load_render_metadata,
    render_draft_timeline,
    render_with_segment_reuse,
)
from ..services.unified_edit_store import (
    _SAFE_ID_RE,
    _owner_dir,
    cut_cache_path,
    export_output_path,
    save_session_record,
)
from ..services.unified_transcription import materialize_source_map_video
from .auth_router import get_current_user
from .unified_edit_router import (
    _load_owned_session_or_404,
    _require_access,
    _resolve_validated_raw_sources,
    _source_map_hash,
)

router = APIRouter(prefix="/api/v1/edit/unified", tags=["Unified Edit Draft"])


def _draft_output_path(user_id: str, session_id: str, draft_id: str) -> Path:
    if not _SAFE_ID_RE.fullmatch(str(session_id or "")) or not _SAFE_ID_RE.fullmatch(str(draft_id or "")):
        raise ValueError("Invalid draft identifier")
    base = (_owner_dir(user_id) / "drafts" / session_id).resolve()
    base.mkdir(parents=True, exist_ok=True)
    target = (base / f"{draft_id}.mp4").resolve()
    if not target.is_relative_to(base):
        raise ValueError("Invalid draft path")
    return target


def _make_draft_id(short_side: int, version_id: str, timeline_hash: str, polish_audio: bool) -> str:
    pol = "_p" if polish_audio else ""
    return f"drf_{short_side}p_{version_id}_{timeline_hash[:8]}{pol}"


def _make_pickup_export_id(version_id: str, timeline_hash: str, polish_audio: bool) -> str:
    pol = "_p" if polish_audio else ""
    return f"pickup_{version_id}_{timeline_hash[:8]}{pol}"


def _sanitize_public_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    """Strip internal filesystem paths before returning metadata over HTTP."""
    public = {"version_id", "timeline_hash", "source_map_hash", "width", "height", "fps",
              "frames_written", "frames_reused", "frames_rendered", "strategy", "mode", "locked_version"}
    return {k: v for k, v in meta.items() if k in public}


def _ensure_cut_master(
    user_id: str,
    session_id: str,
    source_map: Dict[str, Any],
    validated_sources: Dict[str, str],
    fps: int,
    ledger: Any,
) -> tuple[Path, str]:
    sm_hash = _source_map_hash(source_map)
    cut_master = cut_cache_path(user_id, session_id, sm_hash)
    if not cut_master.is_file():
        t_cut = time.monotonic()
        materialize_source_map_video(source_map, validated_sources, cut_master, fps=fps)
        ledger.record(
            stage="rendering",
            provider="narrative_cut_ffmpeg",
            model_or_op="assemble_narrative_cut_for_draft",
            actual_spend_usd=0.0,
            commercial_cost_usd=round((time.monotonic() - t_cut) * 0.00012, 6),
            elapsed_sec=round(time.monotonic() - t_cut, 3),
            units={"spans_count": len(source_map.get("spans") or []), "source_map_hash": sm_hash},
        )
    return cut_master, sm_hash


# ---------------------------------------------------------------------------
# Request Schemas (draft & segment-reuse clearly separated)
# ---------------------------------------------------------------------------


class DraftRenderRequest(BaseModel):
    version_id: str = Field(min_length=1, max_length=40)
    timeline_hash: str = Field(min_length=6, max_length=64)
    short_side: int = Field(default=DEFAULT_DRAFT_SHORT_SIDE, ge=240, le=720)
    polish_audio: bool = False
    enable_bed: Literal[False] = False
    reuse_from_draft_id: Optional[str] = Field(default=None, max_length=80)


class PickupRenderRequest(BaseModel):
    mode: Literal["draft", "export"] = "draft"
    version_id: str = Field(min_length=1, max_length=40)
    timeline_hash: str = Field(min_length=6, max_length=64)
    base_artifact_id: str = Field(min_length=1, max_length=80)
    base_version_id: Optional[str] = Field(default=None, max_length=40)
    base_timeline_hash: Optional[str] = Field(default=None, max_length=64)
    short_side: int = Field(default=DEFAULT_DRAFT_SHORT_SIDE, ge=240, le=720)
    polish_audio: bool = False
    enable_bed: Literal[False] = False
    explicit_export: bool = False


# ---------------------------------------------------------------------------
# Layer 1: Low-Res 480p Draft Endpoints
# ---------------------------------------------------------------------------


@router.post("/sessions/{session_id}/draft")
async def render_session_draft(
    session_id: str,
    request: DraftRenderRequest,
    user: UserModel = Depends(get_current_user),
):
    """Render a fast 480p layout-exact draft MP4 from trusted owner-isolated inputs.

    Does NOT approve the version or mark `rendered_full_mp4=True`.
    """
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    sess = rec["session"]
    ledger = rec["cost_ledger"]
    cur = sess.current_version

    if cur.version_id != request.version_id or cur.timeline_hash != request.timeline_hash:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "version_mismatch",
                "message": "Session version changed; refresh preview before rendering a draft.",
                "current_version_id": cur.version_id,
                "current_timeline_hash": cur.timeline_hash,
            },
        )

    validated_sources = _resolve_validated_raw_sources(user, sess.raw_sources)
    if not validated_sources:
        raise HTTPException(status_code=422, detail="No validated user-owned source media available for draft.")

    try:
        cut_master, sm_hash = await asyncio.to_thread(
            _ensure_cut_master,
            str(user.id),
            sess.session_id,
            cur.source_map,
            validated_sources,
            int(sess.current_timeline.fps or 30),
            ledger,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Unable to assemble the selected recordings.") from None

    draft_id = _make_draft_id(request.short_side, cur.version_id, cur.timeline_hash, request.polish_audio)
    out_mp4 = _draft_output_path(str(user.id), sess.session_id, draft_id)
    sheet_jpg = out_mp4.with_suffix(".sheet.jpg")
    owner_root = _owner_dir(str(user.id))
    allowed_roots = [owner_root]
    tl = sess.current_timeline
    locked_ver = sess.approved_version_id == cur.version_id

    base_draft_path: Optional[Path] = None
    if request.reuse_from_draft_id:
        try:
            cand = _draft_output_path(str(user.id), sess.session_id, request.reuse_from_draft_id)
        except ValueError:
            raise HTTPException(status_code=404, detail="Base draft not found.") from None
        if cand != out_mp4 and cand.is_file():
            base_draft_path = cand

    try:
        if base_draft_path is not None:
            res = await asyncio.to_thread(
                render_with_segment_reuse,
                tl,
                cut_master,
                out_mp4,
                base_video_path=base_draft_path,
                mode="draft",
                short_side=request.short_side,
                version_id=cur.version_id,
                timeline_hash=cur.timeline_hash,
                source_map_hash=sm_hash,
                expected_version_id=request.version_id,
                expected_timeline_hash=request.timeline_hash,
                allowed_source_roots=allowed_roots,
                allowed_asset_roots=allowed_roots,
                locked_scene_ids=sorted(sess.locked_scene_ids),
                locked_version=locked_ver,
                contact_sheet_path=sheet_jpg,
                polish_audio=request.polish_audio,
                enable_bed=request.enable_bed,
            )
        else:
            res = await asyncio.to_thread(
                render_draft_timeline,
                tl,
                cut_master,
                out_mp4,
                short_side=request.short_side,
                version_id=cur.version_id,
                timeline_hash=cur.timeline_hash,
                source_map_hash=sm_hash,
                expected_version_id=request.version_id,
                expected_timeline_hash=request.timeline_hash,
                allowed_source_roots=allowed_roots,
                allowed_asset_roots=allowed_roots,
                locked_version=locked_ver,
                contact_sheet_path=sheet_jpg,
                polish_audio=request.polish_audio,
                enable_bed=request.enable_bed,
            )
    except (LockedArtifactError, VersionMismatchError, SceneLockedError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except UntrustedSourceError as exc:
        raise HTTPException(status_code=403, detail="Media is outside this workspace.") from None

    ledger.record(
        stage="rendering",
        provider="unified_draft_ffmpeg",
        model_or_op=res.strategy,
        actual_spend_usd=0.0,
        commercial_cost_usd=round(res.elapsed_sec * 0.00012, 6),
        elapsed_sec=round(res.elapsed_sec, 3),
        units={
            "draft_id": draft_id,
            "width": res.width,
            "height": res.height,
            "frames_rendered": res.frames_rendered,
            "frames_reused": res.frames_reused,
            "fallback_reason": res.fallback_reason,
        },
    )
    latest = _load_owned_session_or_404(user, session_id)
    current = latest["session"]
    if (current.current_version.version_id != cur.version_id or
            current.current_version.timeline_hash != cur.timeline_hash or
            current.approved_version_id != sess.approved_version_id):
        raise HTTPException(status_code=409, detail="The edit changed during rendering. Refresh the preview.")
    save_session_record(
        user_id=str(user.id),
        session=current,
        cost_ledger=ledger,
        source_video_path=rec["source_video_path"],
        model_mode=rec["model_mode"],
        model_used=rec["model_used"],
        extra=latest["extra"],
    )

    return {
        "ok": res.ok,
        "draft_id": draft_id,
        "download_url": f"/api/v1/edit/unified/sessions/{sess.session_id}/draft/{draft_id}",
        "meta_url": f"/api/v1/edit/unified/sessions/{sess.session_id}/draft/{draft_id}/meta",
        "version_id": res.version_id,
        "timeline_hash": res.timeline_hash,
        "source_map_hash": res.source_map_hash,
        "strategy": res.strategy,
        "fallback_reason": res.fallback_reason,
        "width": res.width,
        "height": res.height,
        "fps": res.fps,
        "frames_written": res.frames_written,
        "frames_rendered": res.frames_rendered,
        "frames_reused": res.frames_reused,
        "dirty_scene_id": res.dirty_scene_id,
        "dirty_frame_range": list(res.dirty_frame_range) if res.dirty_frame_range else None,
        "splice_frame_range": list(res.splice_frame_range) if res.splice_frame_range else None,
        "av_sync_delta_ms": round(res.av_sync_delta_ms, 2),
        "elapsed_sec": round(res.elapsed_sec, 3),
        "rendered_full_mp4": False,
        "locked_version": res.locked_version,
        "cost_ledger": ledger.summary(),
        "issues": list(res.issues),
    }


@router.get("/sessions/{session_id}/draft/{draft_id}")
async def download_session_draft(
    session_id: str,
    draft_id: str,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    _load_owned_session_or_404(user, session_id)
    try:
        mp4 = _draft_output_path(str(user.id), session_id, draft_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Draft not found.") from None
    if not mp4.is_file():
        raise HTTPException(status_code=404, detail="Draft file not found.")
    return FileResponse(str(mp4), media_type="video/mp4", filename=f"{draft_id}.mp4")


@router.get("/sessions/{session_id}/draft/{draft_id}/meta")
async def get_session_draft_meta(
    session_id: str,
    draft_id: str,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    _load_owned_session_or_404(user, session_id)
    try:
        mp4 = _draft_output_path(str(user.id), session_id, draft_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Draft not found.") from None
    meta = load_render_metadata(mp4)
    if meta is None:
        raise HTTPException(status_code=404, detail="Draft metadata not found.")
    return _sanitize_public_meta(meta)


# ---------------------------------------------------------------------------
# Layer 2: Localized Single-Beat Pickup Render Endpoint
# ---------------------------------------------------------------------------


@router.post("/sessions/{session_id}/pickup")
async def render_session_pickup(
    session_id: str,
    request: PickupRenderRequest,
    user: UserModel = Depends(get_current_user),
):
    """Attempt a localized single-beat pickup splice from an owned base draft/export, with full fallback."""
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    sess = rec["session"]
    ledger = rec["cost_ledger"]
    cur = sess.current_version

    if cur.version_id != request.version_id or cur.timeline_hash != request.timeline_hash:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "version_mismatch",
                "message": "Preview timeline changed; refresh before pickup render.",
                "current_version_id": cur.version_id,
                "current_timeline_hash": cur.timeline_hash,
            },
        )

    if request.mode == "export":
        if not request.explicit_export:
            raise HTTPException(status_code=400, detail="Explicit export confirmation is required.")
        if sess.approved_version_id != cur.version_id:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "approval_required",
                    "message": "Approve the current version before running an export pickup render.",
                    "current_version_id": cur.version_id,
                    "approved_version_id": sess.approved_version_id,
                },
            )

    validated_sources = _resolve_validated_raw_sources(user, sess.raw_sources)
    if not validated_sources:
        raise HTTPException(status_code=422, detail="No validated user-owned source media available.")

    try:
        cut_master, sm_hash = await asyncio.to_thread(
            _ensure_cut_master,
            str(user.id),
            sess.session_id,
            cur.source_map,
            validated_sources,
            int(sess.current_timeline.fps or 30),
            ledger,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Unable to assemble the selected recordings.") from None

    owner_root = _owner_dir(str(user.id))
    allowed_roots = [owner_root]
    tl = sess.current_timeline
    try:
        if request.mode == "draft":
            base_mp4 = _draft_output_path(str(user.id), sess.session_id, request.base_artifact_id)
            out_id = _make_draft_id(request.short_side, cur.version_id, cur.timeline_hash, request.polish_audio)
            out_mp4 = _draft_output_path(str(user.id), sess.session_id, out_id)
            download_url = f"/api/v1/edit/unified/sessions/{sess.session_id}/draft/{out_id}"
            locked_ver = sess.approved_version_id == cur.version_id
        else:
            base_mp4 = export_output_path(str(user.id), sess.session_id, request.base_artifact_id)
            out_id = _make_pickup_export_id(cur.version_id, cur.timeline_hash, request.polish_audio)
            out_mp4 = export_output_path(str(user.id), sess.session_id, out_id)
            download_url = f"/api/v1/edit/unified/sessions/{sess.session_id}/export/{out_id}"
            locked_ver = True
    except ValueError:
        raise HTTPException(status_code=404, detail="Invalid artifact identifier.") from None

    sheet_jpg = out_mp4.with_suffix(".sheet.jpg") if request.mode == "export" else None
    try:
        res = await asyncio.to_thread(
            render_with_segment_reuse,
            tl,
            cut_master,
            out_mp4,
            base_video_path=base_mp4 if base_mp4.is_file() else None,
            mode=request.mode,
            short_side=request.short_side,
            version_id=cur.version_id,
            timeline_hash=cur.timeline_hash,
            source_map_hash=sm_hash,
            expected_version_id=request.version_id,
            expected_timeline_hash=request.timeline_hash,
            expected_base_version_id=request.base_version_id,
            expected_base_timeline_hash=request.base_timeline_hash,
            allowed_source_roots=allowed_roots,
            allowed_asset_roots=allowed_roots,
            locked_scene_ids=sorted(sess.locked_scene_ids),
            locked_version=locked_ver,
            contact_sheet_path=sheet_jpg,
            polish_audio=request.polish_audio,
            enable_bed=request.enable_bed,
        )
    except (LockedArtifactError, VersionMismatchError, SceneLockedError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except UntrustedSourceError as exc:
        raise HTTPException(status_code=403, detail="Media is outside this workspace.") from None

    ledger.record(
        stage="rendering",
        provider="unified_pickup_ffmpeg",
        model_or_op=res.strategy,
        actual_spend_usd=0.0,
        commercial_cost_usd=round(res.elapsed_sec * 0.00012, 6),
        elapsed_sec=round(res.elapsed_sec, 3),
        units={
            "mode": request.mode,
            "artifact_id": out_id,
            "base_artifact_id": request.base_artifact_id,
            "frames_rendered": res.frames_rendered,
            "frames_reused": res.frames_reused,
            "dirty_scene_id": res.dirty_scene_id,
            "fallback_reason": res.fallback_reason,
        },
    )

    qa_dict: Optional[Dict[str, Any]] = None
    if request.mode == "export":
        qa = run_deterministic_qa(
            tl,
            source_map=cur.source_map,
            render_report={
                "ok": res.ok,
                "issues": list(res.issues),
                "av_sync_delta_ms": res.av_sync_delta_ms,
                "probe": {"width": res.width, "height": res.height, "duration": res.probe.duration},
                "font_manifest": res.font_manifest,
            },
            check_asset_files_exist=True,
        )
        qa_dict = qa.to_dict()
        if qa.passed and res.ok:
            ledger.mark_export_succeeded()

    latest = _load_owned_session_or_404(user, session_id)
    current = latest["session"]
    if (current.current_version.version_id != cur.version_id or
            current.current_version.timeline_hash != cur.timeline_hash or
            current.approved_version_id != sess.approved_version_id):
        raise HTTPException(status_code=409, detail="The edit changed during rendering. Refresh the preview.")
    save_session_record(
        user_id=str(user.id),
        session=current,
        cost_ledger=ledger,
        source_video_path=rec["source_video_path"],
        model_mode=rec["model_mode"],
        model_used=rec["model_used"],
        extra=latest["extra"],
    )

    return {
        "ok": res.ok,
        "mode": request.mode,
        "artifact_id": out_id,
        "download_url": download_url,
        "version_id": res.version_id,
        "timeline_hash": res.timeline_hash,
        "source_map_hash": res.source_map_hash,
        "strategy": res.strategy,
        "fallback_reason": res.fallback_reason,
        "dirty_scene_id": res.dirty_scene_id,
        "dirty_frame_range": list(res.dirty_frame_range) if res.dirty_frame_range else None,
        "splice_frame_range": list(res.splice_frame_range) if res.splice_frame_range else None,
        "frames_written": res.frames_written,
        "frames_rendered": res.frames_rendered,
        "frames_reused": res.frames_reused,
        "width": res.width,
        "height": res.height,
        "av_sync_delta_ms": round(res.av_sync_delta_ms, 2),
        "elapsed_sec": round(res.elapsed_sec, 3),
        "locked_version": res.locked_version,
        "qa_report": qa_dict,
        "cost_ledger": ledger.summary(),
        "issues": list(res.issues),
    }


__all__ = ["router"]
