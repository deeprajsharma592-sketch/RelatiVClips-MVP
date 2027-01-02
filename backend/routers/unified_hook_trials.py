"""Optional separate router module for Step 13 multi-take opening hook trials.

Mount cleanly in `backend/main.py` via `app.include_router(unified_hook_trials.router)`
without modifying `backend/routers/unified_edit_router.py`.

Strict invariants:
  - Owner-isolated auth, session access, media resolution, and artifact storage.
  - Explicit session approval required (`approved_version_id == current_version.version_id`);
    never auto-approves an unapproved session.
  - Exact `approved_version_id` + `approved_timeline_hash` binding (409 on stale preview).
  - Exports 2–3 distinct actual alternate opening takes while leaving `EditSessionState`,
    version history, scene locks, and the baseline approved export untouched.
  - Zero external network, LLM, or paid API calls.
  - Zero filesystem paths leaked in HTTP responses or persisted public manifests.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..database.models import UserModel
from ..pipeline.unified_edit.hook_trials import (
    HookTakeSpec,
    HookTrialError,
    HookTrialPackResult,
    HookTrialValidationError,
    InsufficientAlternateTakesError,
    MAX_HOOK_TRIALS,
    MIN_HOOK_TRIALS,
    UntrustedHookSourceError,
    export_hook_trials,
    list_hook_candidates,
    make_hook_trial_pack_id,
    validate_approved_multitake_session,
)
from ..pipeline.unified_edit.revisions import ApprovalRequiredError, SceneLockedError
from ..services.unified_edit_store import (
    _SAFE_ID_RE,
    _owner_dir,
    cut_cache_path,
    export_output_path,
    job_lease,
    save_session_record,
)
from ..utils.config import TEMP_DIR
from .auth_router import get_current_user
from .unified_edit_router import (
    _load_owned_session_or_404,
    _owner_prefix,
    _require_access,
    _resolve_validated_raw_sources,
    _source_map_hash,
)

router = APIRouter(prefix="/api/v1/edit/unified", tags=["Unified Edit Hook Trials"])


# ---------------------------------------------------------------------------
# Owner-Isolated Storage Helpers
# ---------------------------------------------------------------------------


def _hook_trials_session_dir(user_id: str, session_id: str) -> Path:
    if not _SAFE_ID_RE.fullmatch(str(session_id or "")):
        raise ValueError("Invalid session_id")
    base = (_owner_dir(user_id) / "hook_trials" / session_id).resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base


def _hook_trial_pack_dir(user_id: str, session_id: str, pack_id: str) -> Path:
    if not _SAFE_ID_RE.fullmatch(str(pack_id or "")):
        raise ValueError("Invalid pack_id")
    root = _hook_trials_session_dir(user_id, session_id)
    target = (root / pack_id).resolve()
    if not target.is_relative_to(root):
        raise ValueError("Invalid pack path")
    return target


def _hook_trial_file_path(user_id: str, session_id: str, pack_id: str, trial_id: str, ext: str) -> Path:
    if not _SAFE_ID_RE.fullmatch(str(trial_id or "")):
        raise ValueError("Invalid trial_id")
    pack_dir = _hook_trial_pack_dir(user_id, session_id, pack_id)
    target = (pack_dir / f"{trial_id}{ext}").resolve()
    if not target.is_relative_to(pack_dir):
        raise ValueError("Invalid trial artifact path")
    return target


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", mode="w", encoding="utf-8", delete=False
    ) as tmp:
        json.dump(payload, tmp, indent=2, ensure_ascii=False)
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, path)


def _allowed_source_roots(user: UserModel, validated_sources: Dict[str, str]) -> List[Path]:
    """Return owner-scoped allowed roots strictly covering validated_sources."""
    owner_root = _owner_dir(str(user.id)).resolve()
    uploads_root = (TEMP_DIR / "uploads").resolve()
    owner_tag = _owner_prefix(user.id) + "_"
    roots = [owner_root]
    for spath in validated_sources.values():
        p = Path(spath).resolve()
        if p.is_relative_to(uploads_root) and p.name.startswith(owner_tag):
            if uploads_root not in roots:
                roots.append(uploads_root)
    return roots


def _resolve_baseline_media_for_audio_lock(
    user_id: str,
    rec: Dict[str, Any],
    cur_version_id: str,
    cur_timeline_hash: str,
    baseline_sm_hash: str,
) -> Optional[Path]:
    """Return baseline approved export MP4 (preferred) or cached cut master if matching current approval."""
    extra = rec.get("extra") or {}
    last_export_id = str(extra.get("last_export_id") or "").strip()
    if last_export_id and _SAFE_ID_RE.fullmatch(last_export_id):
        try:
            exp_mp4 = export_output_path(user_id, rec["session"].session_id, last_export_id)
            exp_meta = exp_mp4.with_suffix(".export.json")
            if exp_mp4.is_file() and exp_meta.is_file():
                meta = json.loads(exp_meta.read_text(encoding="utf-8"))
                if (
                    meta.get("exported_version_id") == cur_version_id
                    and meta.get("timeline_hash") == cur_timeline_hash
                ):
                    return exp_mp4
        except (ValueError, OSError, json.JSONDecodeError):
            pass

    try:
        cut_mp4 = cut_cache_path(user_id, rec["session"].session_id, baseline_sm_hash)
        if cut_mp4.is_file():
            return cut_mp4
    except ValueError:
        pass
    return None


def _serialize_public_pack(
    result: HookTrialPackResult,
    *,
    reused_existing_pack: bool = False,
    cost_ledger_summary: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build sanitized JSON manifest with zero internal filesystem paths."""
    base_url = f"/api/v1/edit/unified/sessions/{result.session_id}/hook-trials/{result.pack_id}"
    trials_out: List[Dict[str, Any]] = []
    for item in result.trials:
        trials_out.append({
            "trial_id": item.trial_id,
            "slot_index": item.slot_index,
            "label": item.label,
            "alternate_source_id": item.alternate_source_id,
            "source_map_hash": item.source_map_hash,
            "download_url": f"{base_url}/{item.trial_id}",
            "contact_sheet_url": f"{base_url}/{item.trial_id}/sheet" if item.contact_sheet_path else None,
            "hook_frames": item.hook_frames,
            "body_frames": item.body_frames,
            "total_frames": item.total_frames,
            "hook_duration_sec": item.hook_duration_sec,
            "body_duration_sec": item.body_duration_sec,
            "total_duration_sec": item.total_duration_sec,
            "delta_from_baseline_sec": item.delta_from_baseline_sec,
            "width": item.width,
            "height": item.height,
            "boundary_transition_style": item.boundary_transition_style,
            "body_timing_lock": item.body_timing_lock.to_dict(),
            "audio_lock": item.audio_lock.to_dict(),
            "qa_report": item.qa_report.to_dict(),
            "font_manifest_locked": bool(item.font_manifest),
            "warnings": list(item.warnings),
            "elapsed_sec": item.elapsed_sec,
            "ok": item.ok,
            "issues": list(item.issues),
        })
    return {
        "ok": result.ok,
        "pack_id": result.pack_id,
        "session_id": result.session_id,
        "manifest_url": base_url,
        "approved_version_id": result.approved_version_id,
        "approved_timeline_hash": result.approved_timeline_hash,
        "baseline_source_map_hash": result.baseline_source_map_hash,
        "opening_span_id": result.opening_span_id,
        "baseline_opening_source_id": result.baseline_opening_source_id,
        "baseline_opening_duration_sec": result.baseline_opening_duration_sec,
        "body_span_count": result.body_span_count,
        "body_duration_sec": result.body_duration_sec,
        "polish_audio": result.polish_audio,
        "enable_bed": result.enable_bed,
        "baseline_audio_checked": result.baseline_audio_checked,
        "reused_existing_pack": reused_existing_pack,
        "omitted_alternate_source_ids": list(result.omitted_alternate_source_ids),
        "trial_count": len(trials_out),
        "trials": trials_out,
        "elapsed_sec": result.elapsed_sec,
        "created_at": round(time.time(), 3),
        "issues": list(result.issues),
        **({"cost_ledger": cost_ledger_summary} if cost_ledger_summary is not None else {}),
    }


def _pack_files_intact(user_id: str, session_id: str, pack_id: str, manifest: Dict[str, Any]) -> bool:
    trials = manifest.get("trials") or []
    if len(trials) < MIN_HOOK_TRIALS:
        return False
    for tr in trials:
        tid = str(tr.get("trial_id") or "")
        try:
            mp4 = _hook_trial_file_path(user_id, session_id, pack_id, tid, ".mp4")
        except ValueError:
            return False
        if not mp4.is_file() or mp4.stat().st_size <= 0:
            return False
    return True


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------


class HookTrialSpecInput(BaseModel):
    alternate_source_id: str = Field(min_length=1, max_length=80)
    label: Optional[str] = Field(default=None, max_length=80)
    source_start: Optional[float] = Field(default=None, ge=0.0)
    source_end: Optional[float] = Field(default=None, gt=0.0)


class ExportHookTrialsRequest(BaseModel):
    explicit_export: bool = False
    approved_version_id: str = Field(min_length=1, max_length=40)
    approved_timeline_hash: str = Field(min_length=6, max_length=64)
    alternate_source_ids: Optional[List[str]] = Field(default=None, min_length=MIN_HOOK_TRIALS, max_length=MAX_HOOK_TRIALS)
    hook_specs: Optional[List[HookTrialSpecInput]] = Field(default=None, min_length=MIN_HOOK_TRIALS, max_length=MAX_HOOK_TRIALS)
    polish_audio: bool = True
    enable_bed: bool = False


# ---------------------------------------------------------------------------
# Endpoints (static /candidates MUST precede /{pack_id})
# ---------------------------------------------------------------------------


@router.get("/sessions/{session_id}/hook-trials/candidates")
async def get_hook_trial_candidates(
    session_id: str,
    user: UserModel = Depends(get_current_user),
):
    """Inspect whether an owned session can export 2–3 alternative opening hook trials."""
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    sess = rec["session"]
    cur = sess.current_version
    validated_sources = _resolve_validated_raw_sources(user, sess.raw_sources)
    allowed_roots = _allowed_source_roots(user, validated_sources)

    eligible_cands, all_cands = await asyncio.to_thread(
        list_hook_candidates,
        sess,
        validated_raw_sources=validated_sources,
        allowed_roots=allowed_roots,
        probe_audio=True,
    )

    is_approved = sess.approved_version_id is not None and sess.approved_version_id == cur.version_id
    spans = list((cur.source_map or {}).get("spans") or [])
    opening = spans[0] if spans else None
    opening_end = 0.0
    body_dur = 0.0
    if opening is not None:
        opening_end = float(
            opening.get(
                "cut_end",
                max(0.0, float(opening["source_end"]) - float(opening["source_start"])),
            )
        )
        total_dur = float(cur.timeline_dict.get("duration") or 0.0)
        body_dur = max(0.0, total_dur - opening_end)

    locked_opening: List[str] = []
    locked_body: List[str] = []
    for sc in cur.timeline_dict.get("scenes") or []:
        sid = str(sc.get("id") or "")
        if sid not in sess.locked_scene_ids:
            continue
        if float(sc.get("start", 0.0)) >= opening_end - 0.02:
            locked_body.append(sid)
        else:
            locked_opening.append(sid)

    blocker: Optional[str] = None
    if not is_approved:
        blocker = "approval_required"
    elif len(spans) < 2:
        blocker = "not_multi_span_session"
    elif locked_opening:
        blocker = "opening_scene_locked"
    elif len(eligible_cands) < MIN_HOOK_TRIALS:
        blocker = "insufficient_alternate_takes"
    else:
        try:
            validate_approved_multitake_session(sess)
        except (ApprovalRequiredError, HookTrialValidationError):
            blocker = "invalid_session_topology"

    sanitized_opening: Optional[Dict[str, Any]] = None
    if opening is not None:
        sanitized_opening = {
            k: v for k, v in opening.items() if k != "source_path"
        }
        if sanitized_opening.get("source_id"):
            sanitized_opening["media_url"] = (
                f"/api/v1/edit/unified/sessions/{sess.session_id}/media/{sanitized_opening['source_id']}"
            )

    sanitized_cands: List[Dict[str, Any]] = []
    for cand in all_cands:
        d = cand.to_dict()
        d["media_url"] = (
            f"/api/v1/edit/unified/sessions/{sess.session_id}/media/{cand.source_id}"
            if cand.source_id in validated_sources
            else None
        )
        sanitized_cands.append(d)

    return {
        "session_id": sess.session_id,
        "eligible": blocker is None,
        "blocker_code": blocker,
        "min_trials": MIN_HOOK_TRIALS,
        "max_trials": MAX_HOOK_TRIALS,
        "eligible_count": len(eligible_cands),
        "approved": is_approved,
        "approved_version_id": sess.approved_version_id,
        "current_version_id": cur.version_id,
        "timeline_hash": cur.timeline_hash,
        "source_map_hash": _source_map_hash(cur.source_map),
        "opening_span": sanitized_opening,
        "body_span_count": max(0, len(spans) - 1),
        "body_duration_sec": round(body_dur, 4),
        "locked_opening_scene_ids": sorted(locked_opening),
        "locked_body_scene_ids": sorted(locked_body),
        "candidates": sanitized_cands,
    }


@router.post("/sessions/{session_id}/hook-trials")
async def export_session_hook_trials(
    session_id: str,
    request: ExportHookTrialsRequest,
    user: UserModel = Depends(get_current_user),
):
    """Export 2–3 alternative opening hook MP4s for an already-approved multi-take session."""
    _require_access(user)
    if not request.explicit_export:
        raise HTTPException(
            status_code=400,
            detail="Explicit export confirmation is required to render hook trial MP4s.",
        )

    rec = _load_owned_session_or_404(user, session_id)
    sess = rec["session"]
    ledger = rec["cost_ledger"]
    cur = sess.current_version

    # Require explicit prior approval — never auto-approve on hook-trial export!
    if sess.approved_version_id is None or sess.approved_version_id != cur.version_id:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "approval_required",
                "message": "Approve the current session version before exporting opening hook trials.",
                "current_version_id": cur.version_id,
                "approved_version_id": sess.approved_version_id,
            },
        )
    if cur.version_id != request.approved_version_id or cur.timeline_hash != request.approved_timeline_hash:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "approved_timeline_mismatch",
                "message": "Session version or selected media changed; re-approve before exporting hook trials.",
                "current_version_id": cur.version_id,
                "current_timeline_hash": cur.timeline_hash,
            },
        )

    validated_sources = _resolve_validated_raw_sources(user, sess.raw_sources)
    if not validated_sources:
        raise HTTPException(status_code=422, detail="No validated user-owned source media available.")
    allowed_roots = _allowed_source_roots(user, validated_sources)

    specs: Optional[List[HookTakeSpec]] = None
    if request.hook_specs is not None:
        if request.alternate_source_ids is not None:
            raise HTTPException(
                status_code=422,
                detail="Provide either hook_specs or alternate_source_ids, not both.",
            )
        specs = [
            HookTakeSpec(
                alternate_source_id=s.alternate_source_id,
                label=s.label,
                source_start=s.source_start,
                source_end=s.source_end,
            )
            for s in request.hook_specs
        ]

    # Check idempotent reuse BEFORE rendering when explicit specs/ids map to a deterministic pack_id.
    baseline_sm_hash = _source_map_hash(cur.source_map)
    uid = str(user.id)
    session_root = _hook_trials_session_dir(uid, sess.session_id)
    cut_cache_dir = (_owner_dir(uid) / "cuts" / sess.session_id).resolve()

    if specs is not None:
        candidate_specs = specs
    elif request.alternate_source_ids is not None:
        candidate_specs = [HookTakeSpec(alternate_source_id=sid) for sid in request.alternate_source_ids]
    else:
        eligible_auto, _ = await asyncio.to_thread(
            list_hook_candidates,
            sess,
            validated_raw_sources=validated_sources,
            allowed_roots=allowed_roots,
            probe_audio=False,
        )
        candidate_specs = [
            HookTakeSpec(
                alternate_source_id=c.source_id,
                source_start=c.source_start,
                source_end=c.source_end,
            )
            for c in eligible_auto[:MAX_HOOK_TRIALS]
        ]

    if len(candidate_specs) >= MIN_HOOK_TRIALS:
        expected_pack_id = make_hook_trial_pack_id(
            approved_version_id=cur.version_id,
            approved_timeline_hash=cur.timeline_hash,
            specs=candidate_specs,
            polish_audio=request.polish_audio,
            enable_bed=request.enable_bed,
        )
        existing_manifest_path = _hook_trial_pack_dir(uid, sess.session_id, expected_pack_id) / "manifest.json"
        if existing_manifest_path.is_file():
            try:
                existing = json.loads(existing_manifest_path.read_text(encoding="utf-8"))
                if (
                    existing.get("ok") is True
                    and existing.get("approved_version_id") == cur.version_id
                    and existing.get("approved_timeline_hash") == cur.timeline_hash
                    and _pack_files_intact(uid, sess.session_id, expected_pack_id, existing)
                ):
                    return {**existing, "reused_existing_pack": True}
            except (OSError, json.JSONDecodeError):
                pass
    else:
        expected_pack_id = "pending"

    baseline_media = _resolve_baseline_media_for_audio_lock(
        uid, rec, cur.version_id, cur.timeline_hash, baseline_sm_hash
    )

    def _run_export_with_lease() -> HookTrialPackResult:
        with job_lease(uid, f"hook_trials:{sess.session_id}:{expected_pack_id}", wait=True):
            return export_hook_trials(
                sess,
                output_dir=session_root,
                validated_raw_sources=validated_sources,
                cut_cache_dir=cut_cache_dir,
                baseline_media_path=baseline_media,
                allowed_roots=allowed_roots,
                approved_version_id=request.approved_version_id,
                approved_timeline_hash=request.approved_timeline_hash,
                specs=specs,
                alternate_source_ids=request.alternate_source_ids,
                explicit_export=True,
                polish_audio=request.polish_audio,
                enable_bed=request.enable_bed,
            )

    try:
        result = await asyncio.to_thread(_run_export_with_lease)
    except ApprovalRequiredError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "approval_required", "message": str(exc)},
        ) from None
    except SceneLockedError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "scene_locked", "message": str(exc)},
        ) from None
    except UntrustedHookSourceError as exc:
        raise HTTPException(
            status_code=403,
            detail={"code": "untrusted_source", "message": str(exc)},
        ) from None
    except InsufficientAlternateTakesError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "insufficient_alternate_takes", "message": str(exc)},
        ) from None
    except (HookTrialValidationError, HookTrialError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    ledger.record(
        stage="rendering",
        provider="unified_hook_trials_ffmpeg",
        model_or_op=f"export_{len(result.trials)}_hook_trials",
        actual_spend_usd=0.0,
        commercial_cost_usd=round(result.elapsed_sec * 0.00012, 6),
        elapsed_sec=result.elapsed_sec,
        units={
            "pack_id": result.pack_id,
            "trial_count": len(result.trials),
            "polish_audio": result.polish_audio,
            "ok": result.ok,
        },
    )

    rec = _load_owned_session_or_404(user, session_id)
    sess = rec["session"]
    if (sess.approved_version_id != cur.version_id or sess.current_version.version_id != cur.version_id
            or sess.current_version.timeline_hash != cur.timeline_hash):
        raise HTTPException(status_code=409, detail="Approval changed during export.")
    manifest = _serialize_public_pack(
        result,
        reused_existing_pack=False,
        cost_ledger_summary=ledger.summary(),
    )
    manifest_path = _hook_trial_pack_dir(uid, sess.session_id, result.pack_id) / "manifest.json"
    _atomic_write_json(manifest_path, manifest)

    # Persist pack summary in session extra without modifying versions/approval/locks.
    prior_packs = list((rec.get("extra") or {}).get("hook_trial_packs") or [])
    prior_packs = [p for p in prior_packs if isinstance(p, dict) and p.get("pack_id") != result.pack_id]
    prior_packs.insert(
        0,
        {
            "pack_id": result.pack_id,
            "approved_version_id": result.approved_version_id,
            "approved_timeline_hash": result.approved_timeline_hash,
            "trial_count": len(result.trials),
            "ok": result.ok,
            "created_at": manifest["created_at"],
        },
    )
    save_session_record(
        user_id=uid,
        session=sess,
        cost_ledger=ledger,
        source_video_path=rec["source_video_path"],
        model_mode=rec["model_mode"],
        model_used=rec["model_used"],
        extra={**rec["extra"], "hook_trial_packs": prior_packs[:20]},
    )
    return manifest


@router.get("/sessions/{session_id}/hook-trials")
async def list_session_hook_trial_packs(
    session_id: str,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    _load_owned_session_or_404(user, session_id)
    root = _hook_trials_session_dir(str(user.id), session_id)
    packs: List[Dict[str, Any]] = []
    for mp in sorted(root.glob("*/manifest.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
            if data.get("session_id") == session_id:
                packs.append(data)
        except (OSError, json.JSONDecodeError):
            continue
    return {"session_id": session_id, "packs": packs}


@router.get("/sessions/{session_id}/hook-trials/{pack_id}")
async def get_session_hook_trial_pack(
    session_id: str,
    pack_id: str,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    _load_owned_session_or_404(user, session_id)
    try:
        manifest_path = _hook_trial_pack_dir(str(user.id), session_id, pack_id) / "manifest.json"
    except ValueError:
        raise HTTPException(status_code=404, detail="Hook trial pack not found.") from None
    if not manifest_path.is_file():
        raise HTTPException(status_code=404, detail="Hook trial pack not found.")
    return json.loads(manifest_path.read_text(encoding="utf-8"))


@router.get("/sessions/{session_id}/hook-trials/{pack_id}/{trial_id}")
async def download_hook_trial_mp4(
    session_id: str,
    pack_id: str,
    trial_id: str,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    _load_owned_session_or_404(user, session_id)
    try:
        mp4 = _hook_trial_file_path(str(user.id), session_id, pack_id, trial_id, ".mp4")
    except ValueError:
        raise HTTPException(status_code=404, detail="Hook trial video not found.") from None
    if not mp4.is_file():
        raise HTTPException(status_code=404, detail="Hook trial video not found.")
    return FileResponse(str(mp4), media_type="video/mp4", filename=f"{pack_id}_{trial_id}.mp4")


@router.get("/sessions/{session_id}/hook-trials/{pack_id}/{trial_id}/sheet")
async def download_hook_trial_sheet(
    session_id: str,
    pack_id: str,
    trial_id: str,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    _load_owned_session_or_404(user, session_id)
    try:
        sheet = _hook_trial_file_path(str(user.id), session_id, pack_id, trial_id, ".sheet.jpg")
    except ValueError:
        raise HTTPException(status_code=404, detail="Hook trial contact sheet not found.") from None
    if not sheet.is_file():
        raise HTTPException(status_code=404, detail="Hook trial contact sheet not found.")
    return FileResponse(str(sheet), media_type="image/jpeg", filename=f"{pack_id}_{trial_id}_sheet.jpg")


__all__ = ["router"]
