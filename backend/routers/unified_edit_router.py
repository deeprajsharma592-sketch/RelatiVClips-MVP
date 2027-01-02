"""Phase 5 — Authenticated Talking-Head Unified Edit API (`/api/v1/edit/unified/*`).

Milestone 1 + Milestone 2 (P0 Media Correctness, Continuous Preview & Real Upload Flow):
  1. `POST /api/v1/edit/unified/media` — upload 1+ raw talking-head video(s) into owner-isolated
     storage; returns opaque server-validated `media_id`s (clients never choose filesystem paths).
  2. `POST /api/v1/edit/unified/sessions` — raw `media_ids` + "Just edit it" (empty prompt valid,
     NO manual transcript required!) -> cached local/LOQ word-level Whisper + Phase 2.5 narrative
     best-take/mistake removal + lossless `source_map` + cached time-aligned semantic VLM
     observations (`qwen3-vl:4b`, explicit unavailable fallback) + live `deepseek-v4.1-flash-1214`
     -> instant browser preview (ZERO full MP4 render, ZERO silent fixture fallback!).
  3. `GET /api/v1/edit/unified/sessions/{id}/media/{source_id}` & `/assets/{asset_id}` —
     strictly owner-isolated Range-capable media/asset streams consumed by browser preview.
  4. `POST /api/v1/edit/unified/sessions/{id}/lock`, `/revise`, `/undo`, `/redo`, `/restore-take` —
     reversible localized edits & realignable alternate-take restores (respecting scene locks,
     realigning shorter/longer spans, word timings, captions & dependent scenes; ZERO full render).
  5. `POST /api/v1/edit/unified/sessions/{id}/export` — explicit export ONLY matching exact
     approved `version_id` & `timeline_hash` (bound to BOTH timeline AND `source_map`!),
     materializing the exact versioned cut-master from `source_map.spans` + validated `raw_sources`
     before `render_unified_timeline()` so exported video frames & audible speech match preview!
  6. `GET /PUT /POST /api/v1/edit/unified/memory*` — editable, resettable 3-scope CreatorMemory.
"""
from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import logging
from contextvars import ContextVar
from types import SimpleNamespace
import threading
import time
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..database.models import UserModel
from ..pipeline.narrative_cut import probe_media_geometry
from ..pipeline.unified_edit import (
    AssetRef,
    DirectorAuthRequiredError,
    DirectorBrief,
    ExportCostLedger,
    SceneLockedError,
    SemanticVisionSummary,
    UnifiedDirectorConfig,
    extract_sampled_frame_summary,
    extract_semantic_frame_observations,
    plan_scene_revision,
    plan_unified_edit,
    record_correction,
    reset_memory,
    run_deterministic_qa,
    set_preference,
    set_private_signal_consent,
)
from ..pipeline.unified_edit.director import ProviderFailure
from ..pipeline.unified_edit.memory import resolve_effective_preferences
from ..pipeline.unified_edit.compositor import render_unified_timeline
from ..pipeline.unified_edit.semantic_vision import invalidate_and_refresh_span_observations
from ..services.edit_access import is_edit_beta_user
from ..services.unified_reference import (
    ReferenceVlmUnavailableError,
    analyze_paired_reference,
    build_approved_director_reference,
    confirm_paired_reference,
    delete_user_reference,
    get_reference_frame_path,
    get_user_reference,
    list_user_references,
)
from ..services.unified_edit_store import (
    cut_cache_path,
    export_output_path,
    job_input,
    unfinished_jobs,
    job_lease,
    get_user_media_record,
    list_user_edit_jobs,
    list_user_media,
    list_user_sessions,
    load_creator_memory,
    load_edit_job,
    load_session_record,
    register_user_media_file,
    save_creator_memory,
    save_edit_job,
    save_session_record,
)
from ..services.unified_transcription import (
    TranscriptionUnavailableError,
    build_narrative_source_map_for_media,
    local_transcription_capabilities,
    materialize_source_map_video,
)
from ..utils.config import TEMP_DIR
from .auth_router import get_current_user

async def _recover_pending():
    from ..database.session import async_session
    for uid, job in await asyncio.to_thread(lambda: list(unfinished_jobs())):
        try:
            async with async_session() as db:
                user = await db.get(UserModel, uid)
                if user and user.is_active and is_edit_beta_user(user.email, is_admin=bool(user.is_admin)):
                    _resume(user, job)
        except Exception:
            logging.getLogger(__name__).warning("Edit recovery deferred to authenticated polling")


@asynccontextmanager
async def _lifespan(app):
    await _recover_pending()
    yield


router = APIRouter(lifespan=_lifespan, prefix="/api/v1/edit/unified", tags=["Unified Edit"])

# Injectable hooks strictly for automated tests (NEVER used silently in production!)
_TEST_PLANNER_FN: Optional[Callable[[str], Any]] = None
_TEST_REVISION_FN: Optional[Callable[[str], Any]] = None
_TEST_TRANSCRIBER_FN: Optional[Callable[[Path], Dict[str, Any]]] = None
_TEST_VLM_FN: Optional[Callable[[bytes, float, str], Dict[str, Any]]] = None
_TEST_REFERENCE_VLM_FN: Optional[Callable[[List[bytes], float, float], Dict[str, Any]]] = None
_TEST_REFERENCE_FRAME_FN: Optional[Callable[[Path, float], bytes]] = None
_TEST_REFERENCE_DURATION_FN: Optional[Callable[[Path], float]] = None

MAX_UPLOAD_BYTES = 500 * 1024 * 1024  # 500 MB per raw talking-head recording


_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="edit")
_pending = set()
_pending_lock = threading.Lock()
_uncertain_plan = ContextVar("uncertain_plan", default=False)
_progress = ContextVar("edit_progress", default=lambda stage: None)

_SESSION_JOB_STAGES: List[tuple[str, str, int]] = [
    ("upload_complete", "Upload complete", 15),
    ("transcribing", "Understanding your recording", 32),
    ("selecting_takes", "Selecting the strongest takes", 48),
    ("visual_analysis", "Analyzing framing & visuals", 66),
    ("planning_edit", "Planning your edit", 84),
    ("preparing_preview", "Preparing preview", 95),
]

_EXPORT_JOB_STAGES: List[tuple[str, str, int]] = [
    ("assembling_cut", "Assembling approved cut", 25),
    ("rendering_export", "Rendering vertical MP4", 72),
    ("verifying_parity", "Verifying audio/video parity", 95),
]


def _stage_checklist(
    kind: str,
    current_stage: str,
    *,
    completed: bool = False,
    failed: bool = False,
) -> List[Dict[str, Any]]:
    defs = _EXPORT_JOB_STAGES if kind == "export_session" else _SESSION_JOB_STAGES
    cur_idx = next((i for i, (key, _, _) in enumerate(defs) if key == current_stage), 0)
    out: List[Dict[str, Any]] = []
    for idx, (key, label, _pct) in enumerate(defs):
        if completed:
            st = "done"
        elif failed and idx == cur_idx:
            st = "failed"
        elif idx < cur_idx:
            st = "done"
        elif idx == cur_idx:
            st = "active"
        else:
            st = "pending"
        out.append({"key": key, "label": label, "status": st})
    return out


def _progress_for_stage(kind: str, stage: str) -> int:
    defs = _EXPORT_JOB_STAGES if kind == "export_session" else _SESSION_JOB_STAGES
    for key, _, pct in defs:
        if key == stage:
            return pct
    return 10


def _require_access(user: UserModel) -> None:
    if not is_edit_beta_user(user.email, is_admin=bool(user.is_admin)):
        raise HTTPException(
            status_code=403,
            detail="The Edit workspace is in a private test. Ask for an invite.",
        )


def _owner_prefix(user_id: Any) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", str(user_id))[:12] or "user"


def _resolve_legacy_owned_upload(user: UserModel, raw_path: Optional[str]) -> str:
    """Strict legacy path guard (only accepts files under TEMP_DIR/uploads owned by this user)."""
    if not raw_path or not str(raw_path).strip():
        return ""
    p = Path(str(raw_path)).resolve()
    uploads_root = (TEMP_DIR / "uploads").resolve()
    owner_tag = _owner_prefix(user.id) + "_"
    if not p.is_relative_to(uploads_root) or not p.name.startswith(owner_tag) or not p.is_file():
        raise HTTPException(status_code=403, detail="Choose your own uploaded recording.")
    return str(p)


def _resolve_validated_raw_sources(user: UserModel, raw_sources: Mapping[str, str]) -> Dict[str, str]:
    """Re-validate every source path belongs strictly to this user's isolated media or owned upload dir."""
    uploads_root = (TEMP_DIR / "uploads").resolve()
    owner_tag = _owner_prefix(user.id) + "_"
    resolved: Dict[str, str] = {}
    for sid, spath in (raw_sources or {}).items():
        if not spath:
            continue
        # First check opaque media_id ownership
        mrec = get_user_media_record(str(user.id), sid)
        if mrec and mrec.get("_internal_path"):
            resolved[str(sid)] = str(mrec["_internal_path"])
            continue
        p = Path(str(spath)).resolve()
        # Accept files strictly inside this user's isolated store media dir or owned uploads dir
        if p.is_file():
            is_legacy_owned = p.is_relative_to(uploads_root) and p.name.startswith(owner_tag)
            # Check if file resides inside user's isolated unified_edit_store media directory
            m_any = next(
                (
                    get_user_media_record(str(user.id), m["media_id"])
                    for m in list_user_media(str(user.id))
                    if (get_user_media_record(str(user.id), m["media_id"]) or {}).get("_internal_path") == str(p)
                ),
                None,
            )
            if is_legacy_owned or m_any is not None:
                resolved[str(sid)] = str(p)
    return resolved


def _sanitize_public_source_map(session_id: str, sm: Optional[Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
    if not sm:
        return None
    out = deepcopy(dict(sm))
    clean_spans: List[Dict[str, Any]] = []
    for sp in out.get("spans") or []:
        c = {k: v for k, v in sp.items() if k != "source_path"}
        sid = str(c.get("source_id") or "primary")
        c["media_url"] = f"/api/v1/edit/unified/sessions/{session_id}/media/{sid}"
        clean_spans.append(c)
    out["spans"] = clean_spans
    clean_rej: List[Dict[str, Any]] = []
    for r in out.get("rejected_takes") or []:
        cr = {k: v for k, v in r.items() if k != "source_path"}
        if cr.get("source_id"):
            cr["media_url"] = f"/api/v1/edit/unified/sessions/{session_id}/media/{cr['source_id']}"
        clean_rej.append(cr)
    out["rejected_takes"] = clean_rej
    return out


def _sanitize_public_alternate_takes(session_id: str, takes: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for t in takes or []:
        ct = {k: v for k, v in t.items() if k not in {"source_path", "words"}}
        ct["word_count"] = len(t.get("words") or [])
        if ct.get("source_id"):
            ct["media_url"] = f"/api/v1/edit/unified/sessions/{session_id}/media/{ct['source_id']}"
        out.append(ct)
    return out


def _sanitize_public_timeline(session_id: str, tl_dict: Mapping[str, Any]) -> Dict[str, Any]:
    out = deepcopy(dict(tl_dict))
    assets = out.get("assets")
    if isinstance(assets, dict):
        mask_ids = {str((s.get("params") or {}).get("mask_asset_id")) for s in out.get("scenes", [])
                    if (s.get("params") or {}).get("speaker_layout") == "masked_keyword"}
        clean_assets: Dict[str, Any] = {}
        for aid, ref in assets.items():
            if isinstance(ref, Mapping):
                c = {k: v for k, v in ref.items() if k != "path"}
                c["asset_url"] = f"/api/v1/edit/unified/sessions/{session_id}/assets/{aid}"
                if any((sc.get("params") or {}).get("speaker_layout") for sc in out.get("scenes", [])):
                    from PIL import Image
                    from ..pipeline.unified_edit.speaker_layouts import validate_supplied_mask
                    try:
                        with Image.open(str(ref.get("path", ""))) as image:
                            c["aspect"] = image.width / image.height
                            if aid in mask_ids:
                                mask = validate_supplied_mask(image)
                                c["matte"] = dict(valid=mask.valid, width=mask.width, height=mask.height,
                                    has_alpha="A" in image.getbands(), is_grayscale="A" not in image.getbands(),
                                    foreground_fraction=mask.foreground_fraction)
                    except (OSError, ValueError, Image.DecompressionBombError):
                        c.pop("asset_url", None)
                clean_assets[str(aid)] = c
        out["assets"] = clean_assets
    return out


def _source_map_hash(sm: Mapping[str, Any]) -> str:
    payload = [
        {
            "span_id": sp.get("span_id"),
            "source_id": sp.get("source_id"),
            "source_start": round(float(sp.get("source_start", 0.0)), 4),
            "source_end": round(float(sp.get("source_end", 0.0)), 4),
        }
        for sp in (sm.get("spans") or [])
    ]
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:12]


def _session_payload(rec: Mapping[str, Any], *, rendered_full_mp4: bool = False) -> Dict[str, Any]:
    sess = rec["session"]
    cur = sess.current_version
    tl = sess.current_timeline
    qa = run_deterministic_qa(tl, source_map=sess.current_source_map)
    media_urls = {
        str(sid): f"/api/v1/edit/unified/sessions/{sess.session_id}/media/{sid}"
        for sid in (sess.raw_sources or {}).keys()
    }
    first_source_id = next(iter(media_urls.keys()), None)
    extra = rec.get("extra") or {}
    return {
        "session_id": sess.session_id,
        "version_id": cur.version_id,
        "timeline_hash": cur.timeline_hash,
        "source_map_hash": _source_map_hash(cur.source_map),
        "approved_version_id": sess.approved_version_id,
        "model_mode": rec["model_mode"],
        "model_used": rec["model_used"],
        "source_url": media_urls.get(first_source_id) if first_source_id else None,
        "media_urls": media_urls,
        "locked_scene_ids": sorted(sess.locked_scene_ids),
        "can_undo": sess.current_index > 0,
        "can_redo": sess.current_index < len(sess.versions) - 1,
        "rendered_full_mp4": rendered_full_mp4,
        "timeline": _sanitize_public_timeline(sess.session_id, cur.timeline_dict),
        "story_plan": (cur.timeline_dict.get("metadata") or {}).get("story_plan"),
        "semantic_vision": extra.get("semantic_vision"),
        "reference_id": extra.get("reference_id"),
        "reference_analysis_status": extra.get("reference_analysis_status") or ("analyzed" if extra.get("reference_id") else "none"),
        "transcription_meta": extra.get("transcription_meta") or [],
        "source_map": _sanitize_public_source_map(sess.session_id, cur.source_map),
        "alternate_takes": _sanitize_public_alternate_takes(sess.session_id, sess.alternate_takes),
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


def _unified_vlm_enabled() -> bool:
    return os.getenv("UNIFIED_VLM_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}


class CreateUnifiedSessionRequest(BaseModel):
    title: str = Field(default="Untitled Talking-Head Edit", max_length=140)
    media_ids: List[str] = Field(default_factory=list, max_length=12)
    source_path: Optional[str] = None  # Legacy fallback strictly checked against owned uploads
    prompt: str = Field(default="", max_length=1200)  # Empty -> "Just edit it"
    content_type: Literal["educational", "personal_brand", "product_showcase"] = "educational"
    style_influence: Literal["auto", "th1", "th2", "th3"] = "auto"
    reference_url: str = Field(default="", max_length=500)
    reference_notes: str = Field(default="", max_length=600)
    reference_id: Optional[str] = Field(default=None, max_length=80)
    project_only_prefs: Dict[str, Any] = Field(default_factory=dict)
    transcript: Optional[Dict[str, Any]] = None
    source_map: Optional[Dict[str, Any]] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=120)


class AnalyzeReferenceRequest(BaseModel):
    raw_media_id: str = Field(min_length=1, max_length=80)
    edited_media_id: str = Field(min_length=1, max_length=80)
    rights_confirmed: bool = False
    timing_pairs: Optional[List[List[float]]] = Field(default=None, max_length=12)
    max_samples: int = Field(default=6, ge=1, le=12)


class ConfirmReferenceRequest(BaseModel):
    confirmed: bool = False
    rights_confirmed: bool = False
    approved_times: List[float] = Field(default_factory=list, max_length=12)
    save_preference: bool = False
    memory_scope: Literal["creator_defaults", "content_type_prefs"] = "creator_defaults"
    content_type: Optional[Literal["educational", "personal_brand", "product_showcase"]] = None


def _resolve_approved_reference_or_http(
    user: UserModel,
    reference_id: Optional[str],
) -> tuple[Optional[str], Optional[Dict[str, Any]]]:
    rid = (reference_id or "").strip()
    if not rid:
        return None, None
    try:
        guidance = build_approved_director_reference(str(user.id), rid)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Reference analysis not found.") from None
    except PermissionError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "reference_not_approved", "message": str(exc)},
        ) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return rid, guidance


class LockSceneRequest(BaseModel):
    scene_id: str = Field(min_length=1, max_length=80)
    locked: bool = True


class ReviseSceneRequest(BaseModel):
    instruction: str = Field(default="", max_length=800)
    target_scene_ids: Optional[List[str]] = None
    scene_id: Optional[str] = None
    primitive: Optional[str] = None
    params_patch: Optional[Dict[str, Any]] = None
    remember: bool = False
    memory_scope: Literal["creator_defaults", "content_type_prefs"] = "creator_defaults"
    preference_key: Optional[str] = None
    preference_value: Any = None
    content_type: Optional[str] = None


class RestoreTakeRequest(BaseModel):
    span_id: str = Field(min_length=1, max_length=80)
    alternate_source_id: str = Field(min_length=1, max_length=80)
    source_start: Optional[float] = Field(default=None, ge=0.0)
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
# Status & Owner-Isolated Media Upload Endpoints
# ---------------------------------------------------------------------------


@router.get("/status")
async def unified_edit_status(user: UserModel = Depends(get_current_user)):
    """Report live planner, local/LOQ transcription, and semantic VLM capabilities honestly."""
    _require_access(user)
    cfg = UnifiedDirectorConfig.from_env()
    tx_caps = local_transcription_capabilities()
    return {
        "planner_model": cfg.model,
        "live_planner_configured": bool(cfg.api_key),
        "silent_fixture_fallback": False,
        "gateway_base_url": cfg.base_url,
        "transcription": tx_caps,
        "semantic_vlm_model": os.getenv("SEMANTIC_VLM_MODEL", "qwen3-vl:4b"),
        "semantic_vlm_host": os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434"),
    }


@router.get("/media")
async def get_owned_media(user: UserModel = Depends(get_current_user)):
    _require_access(user)
    return {"media": list_user_media(str(user.id))}


@router.post("/media", status_code=201)
async def upload_unified_media(
    files: List[UploadFile] = File(...),
    user: UserModel = Depends(get_current_user),
):
    """Upload 1+ raw talking-head video(s) into owner-isolated storage; returns opaque media_ids."""
    _require_access(user)
    if not files:
        raise HTTPException(status_code=422, detail="Attach at least one talking-head recording.")
    if len(files) > 12:
        raise HTTPException(status_code=422, detail="Upload up to 12 recordings per session.")

    uploaded: List[Dict[str, Any]] = []
    for f in files:
        raw_bytes = await f.read()
        if not raw_bytes:
            raise HTTPException(status_code=422, detail=f"Empty file: {f.filename}")
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=f"File exceeds 500 MB limit: {f.filename}")
        try:
            meta = register_user_media_file(
                str(user.id),
                filename=f.filename or "recording.mp4",
                content_bytes=raw_bytes,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

        # Probe real video geometry & duration on the server-validated file
        rec = get_user_media_record(str(user.id), meta["media_id"])
        if rec and rec.get("_internal_path"):
            try:
                w, h, _rot, dur = await asyncio.to_thread(probe_media_geometry, rec["_internal_path"])
                meta = register_user_media_file(
                    str(user.id),
                    filename=meta["filename"],
                    content_bytes=raw_bytes,
                    duration=dur,
                    width=w,
                    height=h,
                    media_id=meta["media_id"],
                )
            except Exception:
                pass
        uploaded.append(meta)

    return {"media": uploaded}


# ---------------------------------------------------------------------------
# Session Endpoints
# ---------------------------------------------------------------------------


@router.get("/sessions")
async def list_sessions(user: UserModel = Depends(get_current_user)):
    _require_access(user)
    return {"sessions": list_user_sessions(str(user.id))}


@router.post("/sessions", status_code=201)
async def create_session(
    request: CreateUnifiedSessionRequest,
    user: UserModel = Depends(get_current_user),
):
    """Start a talking-head edit from raw upload + 'Just edit it' -> instant browser preview (NO full MP4 render)."""
    _require_access(user)
    idem_key = (request.idempotency_key or "").strip()
    if idem_key:
        for summary in list_user_sessions(str(user.id)):
            existing = load_session_record(str(user.id), summary["session_id"])
            if existing and (existing.get("extra") or {}).get("idempotency_key") == idem_key:
                payload = _session_payload(existing, rendered_full_mp4=False)
                payload["reused_existing_session"] = True
                return payload
    if _uncertain_plan.get():
        raise HTTPException(409, detail={"code": "planner_outcome_unknown",
            "message": "Worker stopped during planning. Reconcile provider usage before retrying."})
    session_id = f"ue_{uuid.uuid4().hex[:14]}"
    ledger = ExportCostLedger(job_id=session_id)

    # 1. Strictly resolve server-validated user-owned media & optional approved reference
    approved_ref_id, approved_ref_guidance = _resolve_approved_reference_or_http(
        user, request.reference_id
    )
    media_entries: List[Dict[str, Any]] = []
    for mid in request.media_ids:
        rec = get_user_media_record(str(user.id), mid)
        if rec is None:
            raise HTTPException(status_code=403, detail=f"Media {mid!r} is not owned by your account.")
        media_entries.append({
            "source_id": mid,
            "path": rec["_internal_path"],
            "sha256": rec.get("sha256"),
            "duration": float(rec.get("duration") or 0.0),
            "filename": rec.get("filename"),
        })

    if not media_entries and request.source_path:
        legacy_path = _resolve_legacy_owned_upload(user, request.source_path)
        if legacy_path:
            media_entries.append({
                "source_id": "primary",
                "path": legacy_path,
                "sha256": None,
                "duration": 0.0,
            })

    transcript = request.transcript
    source_map = request.source_map
    raw_sources: Dict[str, str] = {m["source_id"]: m["path"] for m in media_entries}
    alternate_takes: List[Dict[str, Any]] = []
    tx_meta: List[Dict[str, Any]] = []

    # 2. Automatic cached local/LOQ word-level transcription + Phase 2.5 narrative cut
    #    whenever raw media is uploaded without a precomputed transcript/source_map!
    if media_entries and not transcript and not source_map:
        try:
            cut_bundle = await asyncio.to_thread(
                build_narrative_source_map_for_media,
                media_entries,
                analyze_media=True,
                cost_ledger=ledger,
                transcriber_fn=_TEST_TRANSCRIBER_FN,
                on_select=lambda: _progress.get()("selecting_takes"),
            )
        except TranscriptionUnavailableError as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "transcription_unavailable",
                    "message": str(exc),
                },
            ) from None
        source_map = cut_bundle["source_map"]
        transcript = cut_bundle["transcript"]
        raw_sources = cut_bundle["raw_sources"]
        alternate_takes = cut_bundle["alternate_takes"]
        tx_meta = cut_bundle["transcription_meta"]
    elif not transcript and not source_map:
        raise HTTPException(
            status_code=422,
            detail="Upload at least one talking-head recording (media_ids) or provide a cached word-level transcript.",
        )
    else:
        # Caller supplied cached word-level transcript / source_map alongside owned media
        primary_sid = media_entries[0]["source_id"] if media_entries else "primary"
        primary_path = media_entries[0]["path"] if media_entries else ""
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
                        "source_id": primary_sid,
                        "source_path": primary_path,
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
                        "source_id": primary_sid,
                        "source_start": float(w.get("start", 0.0)),
                        "source_end": float(w.get("end", 0.0)),
                        "span_id": "span_1",
                    }
                    for w in words
                ],
                "rejected_takes": [],
            }
        else:
            # Never trust source_path inside client-supplied source_map; bind strictly to validated raw_sources!
            source_map = deepcopy(dict(source_map))
            for sp in source_map.get("spans") or []:
                sid = str(sp.get("source_id") or primary_sid)
                if sid in raw_sources:
                    sp["source_path"] = raw_sources[sid]
                elif primary_path:
                    sp["source_id"] = primary_sid
                    sp["source_path"] = primary_path
                else:
                    sp["source_path"] = ""
        if transcript is None and source_map is not None:
            transcript = {
                "language": "en",
                "duration_s": float(source_map.get("cut_duration") or 0.0),
                "text": " ".join(str(w.get("word") or "") for w in (source_map.get("words") or [])),
                "segments": [
                    {
                        "start": 0.0,
                        "end": float(source_map.get("cut_duration") or 0.0),
                        "words": source_map.get("words") or [],
                    }
                ],
                "source_map": source_map,
            }
        alternate_takes = list(source_map.get("rejected_takes") or [])

    # 3. Extract lightweight sampled frames + bounded, disk-cached Semantic VLM observations!
    #    Use the primary selected span's validated file so VLM inspects real pixels.
    lead_span = (source_map.get("spans") or [{}])[0]
    lead_sid = str(lead_span.get("source_id") or (media_entries[0]["source_id"] if media_entries else ""))
    lead_path = raw_sources.get(lead_sid) or (media_entries[0]["path"] if media_entries else "")

    memory = load_creator_memory(str(user.id))
    preferences = resolve_effective_preferences(
        memory, content_type=request.content_type, project_only=request.project_only_prefs,
    )["preferences"]
    vision_options = {
        "product_mode": request.content_type == "product_showcase",
        "flip_x": preferences.get("default_flip_x") is True,
    }
    frames_summary = None
    _progress.get()("visual_analysis")
    semantic_vision: Optional[SemanticVisionSummary] = None
    if lead_path and Path(lead_path).is_file():
        try:
            frames_summary = await asyncio.to_thread(extract_sampled_frame_summary, lead_path, cost_ledger=ledger)
        except Exception:
            frames_summary = None

        vlm_cache_dir = Path(os.getenv("SEMANTIC_VLM_CACHE_DIR", str(TEMP_DIR / "unified_vlm_cache")))
        if _unified_vlm_enabled() or _TEST_VLM_FN is not None:
            try:
                semantic_vision = await asyncio.to_thread(
                    extract_semantic_frame_observations,
                    lead_path,
                    duration=float(source_map.get("cut_duration") or 0.0),
                    source_map=source_map,
                    raw_sources=raw_sources,
                    **vision_options,
                    words=source_map.get("words") or [],
                    max_frames=int(os.getenv("SEMANTIC_VLM_MAX_FRAMES", "3")),
                    timeout_sec=float(os.getenv("SEMANTIC_VLM_TIMEOUT_SEC", "80.0")),
                    cache_dir=vlm_cache_dir,
                    vlm_fn=_TEST_VLM_FN,
                    cost_ledger=ledger,
                )
            except Exception as exc:
                semantic_vision = SemanticVisionSummary(
                    available=False,
                    status="unavailable",
                    unavailable_reason=f"semantic_vlm_error:{type(exc).__name__}",
                )
        else:
            semantic_vision = SemanticVisionSummary(
                available=False,
                status="unavailable",
                unavailable_reason="disabled_by_env",
            )

    _progress.get()("planning_edit")
    # Never pass external reference URLs or raw notes into director prompts; only an
    # explicitly human-confirmed `paired-reference-guidance/1` packet may enter DirectorBrief.
    brief = DirectorBrief(
        prompt=request.prompt,
        content_type=request.content_type,
        style_influence=request.style_influence,
        reference_url="",
        reference_notes="",
        reference_analysis=approved_ref_guidance,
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
            semantic_vision=semantic_vision,
            brief=brief,
            memory=memory,
            config=cfg,
            request_fn=_TEST_PLANNER_FN,
            raw_sources=raw_sources,
            alternate_takes=alternate_takes,
            cost_ledger=ledger,
            allow_offline_fixture=False,
        )
    except ProviderFailure as exc:
        raise HTTPException(503, detail={"code": "planner_gateway_failed", "message": str(exc), "cost_ledger": ledger.summary()}) from None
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

    _progress.get()("preparing_preview")
    save_session_record(
        user_id=str(user.id),
        session=plan_res.session,
        cost_ledger=plan_res.cost_ledger,
        source_video_path=lead_path,
        model_mode=plan_res.planner_mode,
        model_used=plan_res.model_used,
        extra={
            "vision_options": vision_options,
            "semantic_vision": semantic_vision.to_dict() if semantic_vision else None,
            "reference_id": approved_ref_id,
            "reference_analysis_status": brief.reference_analysis_status,
            "reference_metadata_omitted": bool(
                (request.reference_url or "").strip() or (request.reference_notes or "").strip()
            ),
            "transcription_meta": tx_meta,
            **({"idempotency_key": idem_key} if idem_key else {}),
        },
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
    """Stream the primary owned source recording for browser preview (strictly user-isolated)."""
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    sess = rec["session"]
    validated = _resolve_validated_raw_sources(user, sess.raw_sources)
    lead_span = (sess.current_source_map.get("spans") or [{}])[0]
    sid = str(lead_span.get("source_id") or "")
    target = validated.get(sid) or next(iter(validated.values()), "")
    if not target or not Path(target).is_file():
        raise HTTPException(status_code=404, detail="Source video unavailable.")
    return FileResponse(target, media_type="video/mp4")


@router.get("/sessions/{session_id}/media/{source_id}")
async def stream_session_media_take(
    session_id: str,
    source_id: str,
    user: UserModel = Depends(get_current_user),
):
    """Stream one specific server-validated owned take belonging to this session (supports Range seeks)."""
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    sess = rec["session"]
    validated = _resolve_validated_raw_sources(user, sess.raw_sources)
    target = validated.get(source_id)
    if not target or not Path(target).is_file():
        raise HTTPException(status_code=404, detail="Session media take not found.")
    return FileResponse(target, media_type="video/mp4")


@router.get("/sessions/{session_id}/assets/{asset_id}")
async def stream_session_asset(
    session_id: str,
    asset_id: str,
    user: UserModel = Depends(get_current_user),
):
    """Stream one session-referenced visual asset so browser preview matches exported graphics."""
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    sess = rec["session"]
    assets = sess.current_version.timeline_dict.get("assets") or {}
    ref = assets.get(asset_id)
    if not isinstance(ref, Mapping) or not ref.get("path"):
        raise HTTPException(status_code=404, detail="Session asset not found.")
    p = Path(str(ref["path"])).resolve()
    if not p.is_file():
        raise HTTPException(status_code=404, detail="Session asset file unavailable.")
    return FileResponse(str(p))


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
            effective_targets = request.target_scene_ids or (
                [request.scene_id] if request.scene_id else None
            )
            rev_out = await asyncio.to_thread(
                plan_scene_revision,
                session=sess,
                instruction=request.instruction,
                target_scene_ids=effective_targets,
                memory=memory,
                remember=request.remember,
                memory_scope=request.memory_scope,
                content_type=request.content_type,
                config=cfg,
                request_fn=_TEST_REVISION_FN or _TEST_PLANNER_FN,
                cost_ledger=ledger,
            )
            rec["model_used"] = rev_out["model_used"]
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
    except ProviderFailure as exc:
        raise HTTPException(503, detail={"code": "planner_gateway_failed", "message": str(exc), "cost_ledger": ledger.summary()}) from None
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


def _move_history(rec, *, redo: bool):
    """Vision belongs to the selected footage, independently of scene-only edits."""
    session = rec["session"]
    extra = rec["extra"]
    before = _source_map_hash(session.current_source_map)
    history = extra.setdefault("vision_by_cut", {})
    history[before] = extra.get("semantic_vision")
    (session.redo if redo else session.undo)()
    after = _source_map_hash(session.current_source_map)
    extra["semantic_vision"] = history.get(after, {
        "available": False, "status": "unavailable", "observations": [],
        "unavailable_reason": "no_vision_for_historical_cut",
    })


@router.post("/sessions/{session_id}/undo")
async def undo_session(session_id: str, user: UserModel = Depends(get_current_user)):
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    _move_history(rec, redo=False)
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
    _move_history(rec, redo=True)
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
    """Restore a server-validated alternate take into a cut span (respects locks, realigns timing/captions, ZERO full render)."""
    _require_access(user)
    rec = _load_owned_session_or_404(user, session_id)
    sess = rec["session"]

    validated_sources = _resolve_validated_raw_sources(user, sess.raw_sources)
    alt_path = validated_sources.get(request.alternate_source_id)
    if not alt_path:
        # Also allow restoring an owned media_id registered by this user
        mrec = get_user_media_record(str(user.id), request.alternate_source_id)
        if mrec and mrec.get("_internal_path"):
            alt_path = str(mrec["_internal_path"])
            sess.raw_sources[request.alternate_source_id] = alt_path
    if not alt_path:
        raise HTTPException(
            status_code=403,
            detail=f"Alternate take {request.alternate_source_id!r} is not an owned recording in this session.",
        )

    alt_rec = next(
        (t for t in sess.alternate_takes if str(t.get("source_id") or "") == request.alternate_source_id),
        None,
    )
    s_start = (
        float(request.source_start)
        if request.source_start is not None
        else float((alt_rec or {}).get("source_start", 0.0))
    )
    s_end = (
        float(request.source_end)
        if request.source_end is not None
        else ((alt_rec or {}).get("source_end"))
    )

    old_span = next(
        (sp for sp in (sess.current_source_map.get("spans") or []) if str(sp.get("span_id") or "") == request.span_id),
        None,
    )
    rec["extra"].setdefault("vision_by_cut", {})[_source_map_hash(sess.current_source_map)] = (
        rec["extra"].get("semantic_vision")
    )
    old_c0 = float((old_span or {}).get("cut_start", 0.0))
    old_c1 = float((old_span or {}).get("cut_end", 0.0))

    try:
        sess.restore_alternate_take(
            request.span_id,
            request.alternate_source_id,
            source_path=alt_path,
            source_start=s_start,
            source_end=float(s_end) if s_end is not None else None,
        )
    except SceneLockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    # Invalidate ONLY the replaced span's VLM observations, shift later ones, and selectively refresh
    new_span = next(
        (sp for sp in (sess.current_source_map.get("spans") or []) if str(sp.get("span_id") or "") == request.span_id),
        None,
    )
    if new_span is not None and isinstance(rec["extra"].get("semantic_vision"), dict):
        vlm_cache_dir = Path(os.getenv("SEMANTIC_VLM_CACHE_DIR") or (TEMP_DIR / "semantic_vlm_cache"))
        rec["extra"]["semantic_vision"] = await asyncio.to_thread(
            invalidate_and_refresh_span_observations,
            rec["extra"]["semantic_vision"],
            **rec["extra"].get("vision_options", {}),
            affected_cut_start=old_c0,
            affected_cut_end=old_c1,
            new_cut_start=float(new_span.get("cut_start", 0.0)),
            new_cut_end=float(new_span.get("cut_end", 0.0)),
            new_source_id=request.alternate_source_id,
            new_source_start=float(new_span.get("source_start", s_start)),
            new_source_end=float(new_span.get("source_end", float(s_end) if s_end is not None else s_start)),
            raw_sources=validated_sources,
            words=sess.current_source_map.get("words") or [],
            cache_dir=vlm_cache_dir,
            vlm_fn=_TEST_VLM_FN,
            enable_ollama=_unified_vlm_enabled() and os.getenv("ENABLE_LOQ_SEMANTIC_VLM", "1").strip() != "0",
            timeout_sec=float(os.getenv("SEMANTIC_VLM_TIMEOUT_SEC", "80.0")),
            cost_ledger=rec["cost_ledger"],
        )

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


@router.post("/sessions/{session_id}/export")
async def export_approved_session(
    session_id: str,
    request: ExplicitExportRequest,
    user: UserModel = Depends(get_current_user),
):
    """Explicit export ONLY matching exact approved version & timeline+source_map hash.

    Assembles the exact versioned cut-master from `source_map.spans` + server-validated
    `raw_sources` so restored takes, trims, and cuts produce real matching frames & speech!
    """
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
                "message": "Preview timeline or selected media changed; re-approve current preview before exporting.",
                "current_version_id": cur.version_id,
                "current_timeline_hash": cur.timeline_hash,
            },
        )

    validated_sources = _resolve_validated_raw_sources(user, sess.raw_sources)
    if not validated_sources:
        raise HTTPException(status_code=422, detail="No validated user-owned source media available for export.")

    # Materialize exact versioned cut-master MP4 from current_source_map (cached by source_map_hash!)
    sm_hash = _source_map_hash(cur.source_map)
    cut_master_mp4 = cut_cache_path(str(user.id), sess.session_id, sm_hash)
    cut_assembly_info: Dict[str, Any] = {"cache_hit": True, "source_map_hash": sm_hash}
    if not cut_master_mp4.is_file():
        t_cut = time.monotonic()
        try:
            cut_assembly_info = await asyncio.to_thread(
                materialize_source_map_video,
                cur.source_map,
                validated_sources,
                cut_master_mp4,
                fps=int(sess.current_timeline.fps or 30),
            )
            cut_assembly_info["cache_hit"] = False
            cut_assembly_info["source_map_hash"] = sm_hash
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        ledger.record(
            stage="rendering",
            provider="narrative_cut_ffmpeg",
            model_or_op="assemble_narrative_cut",
            actual_spend_usd=0.0,
            commercial_cost_usd=round((time.monotonic() - t_cut) * 0.00012, 6),
            elapsed_sec=round(time.monotonic() - t_cut, 3),
            units={"spans_count": len(cur.source_map.get("spans") or []), "source_map_hash": sm_hash},
        )

    export_id = f"exp_{cur.version_id}_{cur.timeline_hash[:8]}"
    out_mp4 = export_output_path(str(user.id), sess.session_id, export_id)
    sheet_jpg = out_mp4.with_suffix(".sheet.jpg")
    export_meta_path = out_mp4.with_suffix(".export.json")

    # Idempotent export reuse: if this exact approved version + source_map + polish flag
    # was already rendered, return the existing verified artifact (zero duplicate render/charge).
    if out_mp4.is_file() and export_meta_path.is_file():
        try:
            cached_export = json.loads(export_meta_path.read_text(encoding="utf-8"))
            if (
                cached_export.get("exported_version_id") == cur.version_id
                and cached_export.get("timeline_hash") == cur.timeline_hash
                and cached_export.get("source_map_hash") == sm_hash
                and bool(cached_export.get("polish_audio", True)) == bool(request.polish_audio)
            ):
                return {**cached_export, "reused_existing_export": True}
        except Exception:
            pass

    _progress.get()("rendering_export")
    sess.approve_current()
    t0 = time.monotonic()
    exported = await asyncio.to_thread(
        sess.export_approved,
        lambda tl: asdict(
            render_unified_timeline(
                tl,
                cut_master_mp4,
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
    _progress.get()("verifying_parity")
    qa = run_deterministic_qa(
        sess.current_timeline,
        source_map=sess.current_source_map,
        render_report=render_info,
        check_asset_files_exist=True,
    )
    if qa.passed and render_info.get("ok"):
        ledger.mark_export_succeeded()

    tl = sess.current_timeline
    metadata_parity = {
        "approved_version_match": exported["exported_version_id"] == request.approved_version_id,
        "approved_hash_match": exported["timeline_hash"] == request.approved_timeline_hash,
        "source_map_hash": sm_hash,
        "selected_span_sources": [sp.get("source_id") for sp in (cur.source_map.get("spans") or [])],
        "scene_count": len(tl.scenes),
        "expected_duration_sec": round(tl.duration, 3),
        "rendered_duration_sec": round(float(probe.get("duration") or 0.0), 3),
        "duration_match": abs(float(probe.get("duration") or 0.0) - tl.duration) <= 0.25,
        "resolution_match": int(probe.get("width") or 0) == tl.width and int(probe.get("height") or 0) == tl.height,
        "av_sync_delta_ms": round(float(render_info.get("av_sync_delta_ms") or 0.0), 2),
        "av_sync_ok": float(render_info.get("av_sync_delta_ms") or 0.0) <= 50.0,
        "font_manifest_locked": bool(render_info.get("font_manifest")),
    }
    parity_passed = all(
        metadata_parity[k]
        for k in (
            "approved_version_match",
            "approved_hash_match",
            "duration_match",
            "resolution_match",
            "av_sync_ok",
            "font_manifest_locked",
        )
    ) and qa.passed
    parity_check = {**metadata_parity, "parity_passed": parity_passed}

    save_session_record(
        user_id=str(user.id),
        session=sess,
        cost_ledger=ledger,
        source_video_path=rec["source_video_path"],
        model_mode=rec["model_mode"],
        model_used=rec["model_used"],
        extra={**rec["extra"], "last_export_id": export_id},
    )

    response_payload = {
        "ok": parity_passed,
        "export_id": export_id,
        "download_url": f"/api/v1/edit/unified/sessions/{sess.session_id}/export/{export_id}",
        "contact_sheet_url": f"/api/v1/edit/unified/sessions/{sess.session_id}/export/{export_id}/sheet",
        "exported_version_id": exported["exported_version_id"],
        "timeline_hash": exported["timeline_hash"],
        "source_map_hash": sm_hash,
        "polish_audio": bool(request.polish_audio),
        "reused_existing_export": False,
        "cut_assembly": cut_assembly_info,
        "parity_check": parity_check,
        "metadata_parity": metadata_parity,
        "visual_evidence": {
            "contact_sheet_generated": sheet_jpg.is_file(),
            "browser_vs_export_frame_check": "external_browser_verification",
        },
        "qa_report": qa.to_dict(),
        "cost_ledger": ledger.summary(),
        "font_manifest": render_info.get("font_manifest") or {},
    }
    try:
        export_meta_path.write_text(json.dumps(response_payload, indent=2), encoding="utf-8")
    except Exception:
        pass
    return response_payload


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


@router.get("/sessions/{session_id}/export/{export_id}/sheet")
async def download_exported_sheet(
    session_id: str,
    export_id: str,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    _load_owned_session_or_404(user, session_id)
    try:
        sheet = export_output_path(str(user.id), session_id, export_id).with_suffix(".sheet.jpg")
    except ValueError:
        raise HTTPException(status_code=404, detail="Contact sheet not found.") from None
    if not sheet.is_file():
        raise HTTPException(status_code=404, detail="Contact sheet not found.")
    return FileResponse(str(sheet), media_type="image/jpeg", filename=f"{export_id}_sheet.jpg")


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


# ---------------------------------------------------------------------------
# Phase 5.5 — Durable Background Editing Jobs (HTTP 202 Async Request-Reply)
# ---------------------------------------------------------------------------


def _update_job(
    user_id: str,
    job: Dict[str, Any],
    *,
    status: Optional[str] = None,
    stage: Optional[str] = None,
    progress_pct: Optional[int] = None,
    result: Optional[Dict[str, Any]] = None,
    error: Optional[Dict[str, Any]] = None,
    last_completed_stage: Optional[str] = None,
) -> Dict[str, Any]:
    if status is not None:
        job["status"] = status
    if stage is not None:
        job["stage"] = stage
    if progress_pct is not None:
        job["progress_pct"] = progress_pct
    elif stage is not None:
        job["progress_pct"] = 100 if job["status"] == "completed" else _progress_for_stage(job["kind"], stage)
    if last_completed_stage is not None:
        job["last_completed_stage"] = last_completed_stage
    if result is not None:
        job["result"] = result
    if error is not None:
        job["error"] = error
    job["stages"] = _stage_checklist(
        job["kind"],
        str(job.get("stage") or ""),
        completed=(job["status"] == "completed"),
        failed=(job["status"] == "failed"),
    )
    job["updated_at"] = round(time.time(), 3)
    return save_edit_job(user_id, job)


def _execute_job(user, jid):
    uid = str(user.id)
    with job_lease(uid, jid) as claimed:
        if not claimed:
            return
        job = load_edit_job(uid, jid)
        if not job or job["status"] not in ("queued", "running"):
            return

        def progress(stage):
            _update_job(uid, job, status="running", stage=stage, last_completed_stage=job["stage"])

        uncertain = job["status"] == "running" and job["stage"] in ("planning_edit", "preparing_preview")
        uncertain_token = _uncertain_plan.set(uncertain)
        token = _progress.set(progress)
        try:
            payload = job_input(uid, jid)
            if payload is None:
                raise HTTPException(503, "Legacy job has no saved input. Please resubmit.")
            if job["kind"] == "create_session":
                if not uncertain:
                    _update_job(uid, job, status="running", stage="transcribing", last_completed_stage="upload_complete")
                result = asyncio.run(create_session(CreateUnifiedSessionRequest(**payload), user=user))
                job["session_id"] = result["session_id"]
                final = "preparing_preview"
            else:
                _update_job(uid, job, status="running", stage="assembling_cut")
                result = asyncio.run(export_approved_session(
                    job["session_id"], ExplicitExportRequest(**payload), user=user,
                ))
                final = "verifying_parity"
            _update_job(uid, job, status="completed", stage=final, last_completed_stage=final, result=result)
        except Exception as exc:
            code = exc.status_code if isinstance(exc, HTTPException) else 500
            detail = exc.detail if isinstance(exc, HTTPException) else "Editing failed. Retry this job."
            _update_job(uid, job, status="failed", error={
                "status_code": code, "retryable": code >= 500,
                **(detail if isinstance(detail, dict) else {"message": detail}),
            })
        finally:
            _progress.reset(token)
            _uncertain_plan.reset(uncertain_token)


def _resume(user, job):
    if job["status"] not in ("queued", "running"):
        return
    key = (str(user.id), job["job_id"])
    with _pending_lock:
        if key in _pending:
            return
        _pending.add(key)
    principal = SimpleNamespace(id=user.id, email=user.email, is_admin=user.is_admin)

    def run():
        try:
            _execute_job(principal, job["job_id"])
        finally:
            with _pending_lock:
                _pending.discard(key)
    _pool.submit(run)


def _submit(user, response, kind, key, payload, sid=None):
    uid = str(user.id)
    jid = "uej_" + hashlib.sha256(f"{kind}:{key}".encode()).hexdigest()[:32]
    with job_lease(uid, "submit:" + jid, wait=True):
        job = load_edit_job(uid, jid)
        if job and (job.get("error") or {}).get("code") == "planner_outcome_unknown":
            raise HTTPException(409, detail=job["error"])
        reused = bool(job and job["status"] != "failed")
        if not reused:
            stage = "assembling_cut" if sid else "upload_complete"
            now = time.time()
            job_input(uid, jid, payload)
            job = save_edit_job(uid, {
                "job_id": jid, "kind": kind, "status": "queued", "stage": stage,
                "progress_pct": _progress_for_stage(kind, stage),
                "stages": _stage_checklist(kind, stage), "last_completed_stage": None if sid else stage,
                "idempotency_key": key, "session_id": sid, "result": None, "error": None,
                "created_at": now, "updated_at": now,
            })
    _resume(user, job)
    response.headers["Location"] = f"/api/v1/edit/unified/jobs/{jid}"
    return {**job, "reused_existing_job": reused}


@router.get("/jobs")
async def list_edit_jobs(user: UserModel = Depends(get_current_user)):
    _require_access(user)
    jobs = list_user_edit_jobs(str(user.id), limit=20)
    for job in jobs:
        _resume(user, job)
    return {"jobs": jobs}


@router.get("/jobs/{job_id}")
async def get_edit_job_status(job_id: str, user: UserModel = Depends(get_current_user)):
    _require_access(user)
    try:
        job = load_edit_job(str(user.id), job_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Edit job not found.") from None
    if job is None:
        raise HTTPException(status_code=404, detail="Edit job not found.")
    _resume(user, job)
    return job


@router.post("/jobs", status_code=202)
async def create_session_job(
    request: CreateUnifiedSessionRequest,
    response: Response,
    user: UserModel = Depends(get_current_user),
):
    """Acknowledge a long-running talking-head edit immediately with HTTP 202 and durable stage progress."""
    _require_access(user)
    # Synchronously validate owned media & optional approved reference before queueing
    for mid in request.media_ids:
        if get_user_media_record(str(user.id), mid) is None:
            raise HTTPException(status_code=403, detail=f"Media {mid!r} is not owned by your account.")
    _resolve_approved_reference_or_http(user, request.reference_id)

    payload = request.model_dump(mode="json")
    key = (request.idempotency_key or "").strip() or hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()
    ).hexdigest()
    payload["idempotency_key"] = key
    return _submit(user, response, "create_session", key, payload)


@router.post("/sessions/{session_id}/export-jobs", status_code=202)
async def create_export_job(
    session_id: str,
    request: ExplicitExportRequest,
    response: Response,
    user: UserModel = Depends(get_current_user),
):
    """Acknowledge an explicit final MP4 export with HTTP 202, deduplicating duplicate clicks."""
    _require_access(user)
    if not request.explicit_export:
        raise HTTPException(status_code=400, detail="Explicit export confirmation is required.")
    rec = _load_owned_session_or_404(user, session_id)
    cur = rec["session"].current_version
    if cur.version_id != request.approved_version_id or cur.timeline_hash != request.approved_timeline_hash:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "approved_timeline_mismatch",
                "message": "Preview timeline or selected media changed; re-approve current preview before exporting.",
                "current_version_id": cur.version_id,
                "current_timeline_hash": cur.timeline_hash,
            },
        )

    idem_key = f"{session_id}:{cur.version_id}:{cur.timeline_hash}:{int(bool(request.polish_audio))}"
    return _submit(user, response, "export_session", idem_key, request.model_dump(mode="json"), session_id)


# ---------------------------------------------------------------------------
# Step 5 — Opt-In Paired Raw/Edited Reference Analysis (Owner-Isolated)
# ---------------------------------------------------------------------------


@router.get("/references")
async def list_paired_references(user: UserModel = Depends(get_current_user)):
    _require_access(user)
    return {"references": list_user_references(str(user.id))}


@router.post("/references/analyze", status_code=201)
async def analyze_reference_pair(
    request: AnalyzeReferenceRequest,
    user: UserModel = Depends(get_current_user),
):
    """Analyze a user-owned raw/edited video pair into a pending-review draft (never auto-applied)."""
    _require_access(user)
    if not request.rights_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Confirm ownership or permission for both reference recordings before analysis.",
        )
    try:
        record = await asyncio.to_thread(
            analyze_paired_reference,
            str(user.id),
            raw_media_id=request.raw_media_id,
            edited_media_id=request.edited_media_id,
            rights_confirmed=request.rights_confirmed,
            timing_pairs=request.timing_pairs,
            max_samples=request.max_samples,
            vlm_fn=_TEST_REFERENCE_VLM_FN,
            frame_fn=_TEST_REFERENCE_FRAME_FN,
            duration_fn=_TEST_REFERENCE_DURATION_FN,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from None
    except ReferenceVlmUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "reference_vlm_unavailable", "message": str(exc)},
        ) from None
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return record


@router.get("/references/{reference_id}")
async def get_paired_reference(
    reference_id: str,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    try:
        rec = get_user_reference(str(user.id), reference_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Reference analysis not found.") from None
    if rec is None:
        raise HTTPException(status_code=404, detail="Reference analysis not found.")
    return rec


@router.get("/references/{reference_id}/frames/{sample_index}/{kind}")
async def stream_reference_frame(
    reference_id: str,
    sample_index: int,
    kind: Literal["raw", "edited"],
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    try:
        target = get_reference_frame_path(str(user.id), reference_id, sample_index, kind)
    except ValueError:
        raise HTTPException(status_code=404, detail="Reference frame not found.") from None
    if target is None:
        raise HTTPException(status_code=404, detail="Reference frame not found.")
    return FileResponse(str(target), media_type="image/jpeg")


@router.post("/references/{reference_id}/confirm")
async def confirm_reference_pair(
    reference_id: str,
    request: ConfirmReferenceRequest,
    user: UserModel = Depends(get_current_user),
):
    """Explicit human confirmation producing prose-free guidance; preference storage is strictly opt-in."""
    _require_access(user)
    try:
        return confirm_paired_reference(
            str(user.id),
            reference_id,
            confirmed=request.confirmed,
            rights_confirmed=request.rights_confirmed,
            approved_times=request.approved_times,
            save_preference=request.save_preference,
            memory_scope=request.memory_scope,
            content_type=request.content_type,
        )
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Reference analysis not found.") from None
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.delete("/references/{reference_id}")
async def delete_paired_reference(
    reference_id: str,
    user: UserModel = Depends(get_current_user),
):
    _require_access(user)
    try:
        deleted = delete_user_reference(str(user.id), reference_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Reference analysis not found.") from None
    if not deleted:
        raise HTTPException(status_code=404, detail="Reference analysis not found.")
    return {"deleted": True, "reference_id": reference_id}
