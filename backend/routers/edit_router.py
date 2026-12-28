"""Typed edit-pipeline API: analyze (cheap stages), read document, approve render.

The GUI polls ``GET /api/v1/edit/runs/{run_id}`` and streams
``GET /api/v1/events/{run_id}`` during the transition. The final MP4 is only
queued by an explicit approve/download call; analysis never renders.
"""

from __future__ import annotations

import copy
import json
import os
import threading
import uuid
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Mapping
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import ClipModel, TaskModel, UserModel
from ..database.session import get_session
from ..pipeline.edit_cache import edit_cache, source_sha256
from ..pipeline.edit_profiles import resolve_profile
from ..pipeline.edit_render import _resolve_sfx_paths, render_final_mp4
from ..pipeline.edit_stages import (
    ClipWindow,
    EditRunResult,
    Providers,
    apply_brief_cutaways,
    run_edit_stages,
)
from ..pipeline.events import EDIT_STAGE_SEQUENCE
from ..pipeline.look_audition import (
    LOOK_ORDER,
    apply_range_edit,
    build_audition_variants,
    edit_run_history,
    select_audition_passage,
)
from ..pipeline.render_queue import final_render_queue, render_cache_key
from ..services.clip_storage import resolve_clip_urls
from ..services import edit_taste_store
from ..services.edit_access import access_payload, is_edit_beta_user, resolve_tier, sanitize_brief
from ..services.edit_brief import (
    MAX_PROMPT_CHARS,
    BriefValidationError,
    append_brief,
    list_briefs,
    normalize_brief,
)
from ..services.edit_taste import (
    DEFAULT_MIN_SUPPORT,
    apply_rules as apply_taste_rules,
    normalize_event,
)
from ..utils.admin_access import is_admin_email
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
    brief: dict[str, Any] | None = None
    use_saved_look: bool = False

    @model_validator(mode="after")
    def _window(self):
        if self.end <= self.start + 0.1:
            raise ValueError("end must be greater than start by at least 0.1s")
        return self


class ApproveRequest(BaseModel):
    trigger: Literal["approve", "download"] = "approve"
    require_remotion: bool = False
    require_evidence: bool | None = None


class AuditionRequest(BaseModel):
    """Optional explicit passage; otherwise the 10–15 s selector runs."""

    t0: float | None = Field(default=None, ge=0)
    t1: float | None = Field(default=None, gt=0)
    looks: list[Literal["original", "quiet", "illustrated"]] | None = None

    @model_validator(mode="after")
    def _range(self):
        if (self.t0 is None) != (self.t1 is None):
            raise ValueError("t0 and t1 must be sent together")
        if self.t0 is not None and self.t1 is not None and self.t1 <= self.t0 + 0.1:
            raise ValueError("t1 must be greater than t0 by at least 0.1s")
        return self


class RangeEditRequest(BaseModel):
    t0: float = Field(ge=0)
    t1: float = Field(gt=0)
    transcript: dict[str, Any] | None = None
    cut_map: Any | None = None
    locks: list[Any] | None = None
    density: float | None = Field(default=None, ge=0, le=1)
    look: Literal["original", "quiet", "illustrated"] | None = None
    push_history: bool = True
    label: str = Field(default="", max_length=160)

    @model_validator(mode="after")
    def _range(self):
        if self.t1 <= self.t0 + 0.1:
            raise ValueError("t1 must be greater than t0 by at least 0.1s")
        return self


class ClipRenderRequest(BaseModel):
    """Backward-compatible clip-level render payload used by ``edit-api.ts``."""

    edit: dict[str, Any]
    idempotency_key: str | None = Field(default=None, max_length=160)
    schema_version: str = Field(default="1.0.0", max_length=32)
    source_path: str | None = None
    start: float = Field(default=0.0, ge=0)
    end: float | None = Field(default=None, gt=0)
    trigger: Literal["approve", "download"] = "approve"
    require_remotion: bool = False
    require_evidence: bool | None = None


class EditBriefRequest(BaseModel):
    """The creator's direction. Kept small so it can travel with a render."""

    prompt: str = Field(min_length=1, max_length=2000)
    tier: str | None = Field(default=None, max_length=12)
    effort: str | None = Field(default=None, max_length=12)
    source_url: str | None = Field(default=None, max_length=500)
    reference_url: str | None = Field(default=None, max_length=500)
    reference_name: str | None = Field(default=None, max_length=160)
    project_id: str | None = Field(default=None, max_length=120)
    clip_id: str | None = Field(default=None, max_length=120)


def _require_edit_beta(user: UserModel) -> None:
    if not is_edit_beta_user(user.email, is_admin=bool(user.is_admin)):
        raise HTTPException(
            status_code=403,
            detail="The Edit workspace is in a private test. Ask for an invite.",
        )


@router.get("/access")
async def edit_access(user: UserModel = Depends(get_current_user)):
    """Who may enter the Edit workspace, and which model tiers exist."""
    payload = access_payload(user.email, is_admin=bool(user.is_admin))
    allowed_tiers = {item["id"] for item in payload["tiers"] if item["available"]}
    models: list[dict[str, Any]] = []
    seen: set[str] = set()
    for requested in ("go", "pro"):
        profile = resolve_profile(requested)
        # A Pro request falls back to Go when no Pro key is configured. Never
        # advertise a tier twice, and never advertise Pro without its model.
        if profile.tier not in allowed_tiers or profile.tier in seen:
            continue
        seen.add(profile.tier)
        models.append(profile.public())
    for item in payload["tiers"]:
        item["available"] = item["id"] in seen
    payload["models"] = models
    default_tier = resolve_tier(None)
    payload["default_tier"] = default_tier if default_tier in seen else "go"
    payload["brief_max_chars"] = MAX_PROMPT_CHARS
    return payload


@router.get("/briefs")
async def get_briefs(
    user: UserModel = Depends(get_current_user),
    limit: int = 20,
):
    _require_edit_beta(user)
    return {"success": True, "briefs": list_briefs(user.id, limit=limit)}


@router.post("/briefs", status_code=201)
async def create_brief(request: EditBriefRequest, user: UserModel = Depends(get_current_user)):
    _require_edit_beta(user)
    try:
        record = normalize_brief(request.model_dump())
    except BriefValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    stored = {**record, "user_id": user.id}
    append_brief(stored)
    stored.pop("user_id", None)
    return {"success": True, "brief": stored}


# --------------------------------------------------------------------------- #
# Correction ledger + taste rules (docs/EDIT-PIVOT.md §2)
# --------------------------------------------------------------------------- #

_MAX_CORRECTION_DOC_BYTES = 2_000_000
_MAX_CORRECTION_EVENTS = 500


class CorrectionBatchRequest(BaseModel):
    """Either two saved documents (diffed server-side) or explicit events."""

    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    events: list[dict[str, Any]] | None = None
    actor: Literal["user", "model", "system"] = "user"
    model_id: str | None = Field(default=None, max_length=120)
    run_id: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def _shape(self):
        has_before = self.before is not None
        has_after = self.after is not None
        if has_before != has_after:
            raise ValueError("before and after must be sent together")
        if (has_before or has_after) and self.events is not None:
            raise ValueError("send either before/after or events, not both")
        if not has_before and not self.events:
            raise ValueError("send before/after or at least one event")
        if self.events is not None and len(self.events) > _MAX_CORRECTION_EVENTS:
            raise ValueError(f"at most {_MAX_CORRECTION_EVENTS} events per request")
        return self


class ExtractRulesRequest(BaseModel):
    min_support: int = Field(default=DEFAULT_MIN_SUPPORT, ge=1, le=20)


class ApplyRulesRequest(BaseModel):
    document: dict[str, Any]


def _clean_clip_id(value: str) -> str:
    clean = (value or "").strip()
    if not clean or len(clean) > 120 or any(ord(char) < 32 or ord(char) == 127 for char in clean):
        raise HTTPException(status_code=422, detail="invalid clip_id")
    return clean


def _clean_rule_key(value: str) -> str:
    clean = (value or "").strip()
    if not clean or len(clean) > 120 or any(ord(char) < 32 or ord(char) == 127 for char in clean):
        raise HTTPException(status_code=422, detail="invalid rule id")
    return clean


def _assert_document_size(label: str, document: Mapping[str, Any] | None) -> None:
    try:
        size = len(json.dumps(document, ensure_ascii=False))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail=f"{label} must be valid JSON") from None
    if size > _MAX_CORRECTION_DOC_BYTES:
        raise HTTPException(status_code=413, detail=f"{label} exceeds the 2 MB edit document limit")


@router.post("/{clip_id}/corrections", status_code=201)
async def record_corrections(
    clip_id: str,
    request: CorrectionBatchRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Append one save's corrections. The ledger is never rewritten."""
    _require_edit_beta(user)
    clean_clip_id = _clean_clip_id(clip_id)

    if request.events is not None:
        events: list[dict[str, Any]] = []
        for index, raw in enumerate(request.events):
            if not isinstance(raw, Mapping):
                raise HTTPException(status_code=422, detail=f"event {index} must be an object")
            payload = {
                **raw,
                "creator_id": user.id,
                "actor": request.actor,
                "model_id": request.model_id,
                "run_id": request.run_id,
            }
            try:
                events.append(normalize_event(payload))
            except ValueError as error:
                raise HTTPException(status_code=422, detail=f"event {index}: {error}") from None
        rows = await edit_taste_store.record_events(
            session,
            user_id=user.id,
            clip_id=clean_clip_id,
            events=events,
            run_id=request.run_id,
        )
    else:
        if request.before is None or request.after is None:
            raise HTTPException(status_code=422, detail="before and after are required")
        _assert_document_size("before", request.before)
        _assert_document_size("after", request.after)
        rows = await edit_taste_store.record_document_diff(
            session,
            user_id=user.id,
            clip_id=clean_clip_id,
            before=request.before,
            after=request.after,
            actor=request.actor,
            model_id=request.model_id,
            run_id=request.run_id,
        )

    return {
        "success": True,
        "clip_id": clean_clip_id,
        "count": len(rows),
        "kinds": edit_taste_store.summarize_kinds(rows),
    }


@router.get("/{clip_id}/corrections")
async def get_corrections(
    clip_id: str,
    limit: int = 100,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    _require_edit_beta(user)
    clean_clip_id = _clean_clip_id(clip_id)
    rows = await edit_taste_store.list_events(
        session, user_id=user.id, clip_id=clean_clip_id, limit=limit
    )
    return {
        "success": True,
        "clip_id": clean_clip_id,
        "events": [edit_taste_store.row_to_payload(row) for row in rows],
    }


@router.get("/taste/rules")
async def get_taste_rules(
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    _require_edit_beta(user)
    rules = await edit_taste_store.load_rules(session, user_id=user.id)
    rules.sort(key=lambda rule: (-int(rule.get("support") or 0), str(rule.get("id") or "")))
    return {"success": True, "rules": rules, "count": len(rules)}


@router.post("/taste/rules/extract")
async def extract_taste_rules(
    request: ExtractRulesRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Fold the ledger into durable rules. Deterministic for the same events."""
    _require_edit_beta(user)
    rules = await edit_taste_store.extract_and_upsert_rules(
        session, user_id=user.id, min_support=request.min_support
    )
    return {"success": True, "rules": rules, "count": len(rules)}


@router.post("/taste/rules/apply")
async def apply_taste_rule_set(
    request: ApplyRulesRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Apply the creator's stored rules to a fresh document (idempotent)."""
    _require_edit_beta(user)
    _assert_document_size("document", request.document)
    rules = await edit_taste_store.load_rules(session, user_id=user.id)
    document = apply_taste_rules(request.document, rules)
    return {"success": True, "document": document, "rule_count": len(rules)}


@router.delete("/taste/rules/{rule_key}")
async def delete_taste_rule(
    rule_key: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Let a creator reject a learned preference. Evidence stays in the ledger."""
    _require_edit_beta(user)
    clean_rule_key = _clean_rule_key(rule_key)
    removed = await edit_taste_store.delete_rule(
        session, user_id=user.id, rule_key=clean_rule_key
    )
    return {"success": True, "removed": removed}


class CreateProjectRequest(BaseModel):
    clip_id: str = Field(..., min_length=1, max_length=120)
    title: str = Field(default="", max_length=200)
    look_version: str = Field(default="1.0.0", max_length=64)
    document: dict[str, Any] | None = None
    operation_id: str | None = Field(default=None, max_length=120)
    actor: str = Field(default="user", pattern="^(user|model|system)$")


class CommitRevisionRequest(BaseModel):
    document: dict[str, Any]
    base_revision_id: str | None = Field(default=None, max_length=36)
    operation_id: str | None = Field(default=None, max_length=120)
    actor: str = Field(default="user", pattern="^(user|model|system)$")
    model_id: str | None = Field(default=None, max_length=120)
    run_id: str | None = Field(default=None, max_length=120)


class IngestSidecarRequest(BaseModel):
    sidecar: dict[str, Any]


class SaveLookRequest(BaseModel):
    document: dict[str, Any]
    name: str = Field(default="Custom Look", max_length=80)
    look_version: str = Field(default="1.0.0", max_length=32)


class ApplyLookRequest(BaseModel):
    document: dict[str, Any]


class ReferenceStyleRequest(BaseModel):
    reference: dict[str, Any] | None = None


class SoundCuesRequest(BaseModel):
    events: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    fps: int = Field(default=30, ge=1, le=120)
    lufs: float = Field(default=-18.0, ge=-40.0, le=-12.0)
    quiet: bool = False


def _serialize_project(project: Any) -> dict[str, Any]:
    return {
        "id": project.id,
        "clip_id": project.clip_id,
        "title": project.title,
        "look_version": project.look_version,
        "latest_revision_id": project.latest_revision_id,
        "latest_revision_number": project.latest_revision_number,
        "created_at": project.created_at.isoformat() if project.created_at else None,
        "updated_at": project.updated_at.isoformat() if project.updated_at else None,
    }


def _serialize_revision(rev: Any, *, include_document: bool = False) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": rev.id,
        "project_id": rev.project_id,
        "revision_number": rev.revision_number,
        "parent_revision_id": rev.parent_revision_id,
        "operation_id": rev.operation_id,
        "doc_hash": rev.doc_hash,
        "schema_version": rev.schema_version,
        "qc_verdict": rev.qc_verdict,
        "actor": rev.actor,
        "created_at": rev.created_at.isoformat() if rev.created_at else None,
    }
    if include_document:
        payload["document"] = json.loads(rev.document_json)
    if rev.qc_report_json:
        payload["qc_report"] = json.loads(rev.qc_report_json)
    return payload


@router.post("/projects", status_code=201)
async def create_edit_project(
    request: CreateProjectRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Create an owner-scoped Edit project and optional initial revision."""
    from ..services import edit_revisions

    _require_edit_beta(user)
    if request.document is not None:
        _assert_document_size("document", request.document)
    try:
        project, revision = await edit_revisions.create_project(
            session,
            user_id=user.id,
            clip_id=request.clip_id,
            title=request.title,
            look_version=request.look_version,
            initial_document=request.document,
            operation_id=request.operation_id,
            actor=request.actor,
        )
    except edit_revisions.EditValidationError as error:
        raise HTTPException(status_code=422, detail={"errors": error.errors}) from error
    return {
        "success": True,
        "project": _serialize_project(project),
        "revision": _serialize_revision(revision, include_document=True) if revision else None,
    }


@router.get("/projects/{project_id}")
async def get_edit_project(
    project_id: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Return an owned Edit project."""
    from ..services import edit_revisions

    _require_edit_beta(user)
    try:
        project = await edit_revisions.get_owned_project(
            session, project_id=project_id, user_id=user.id
        )
    except edit_revisions.EditProjectNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except edit_revisions.EditOwnershipError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    return {"success": True, "project": _serialize_project(project)}


@router.get("/projects/{project_id}/revisions")
async def list_edit_revisions(
    project_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """List newest-first revisions for an owned Edit project."""
    from ..services import edit_revisions

    _require_edit_beta(user)
    try:
        revisions = await edit_revisions.list_revisions(
            session, project_id=project_id, user_id=user.id, limit=limit
        )
    except edit_revisions.EditProjectNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except edit_revisions.EditOwnershipError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    return {
        "success": True,
        "project_id": project_id,
        "revisions": [_serialize_revision(rev) for rev in revisions],
    }


@router.post("/projects/{project_id}/revisions", status_code=201)
async def commit_edit_revision(
    project_id: str,
    request: CommitRevisionRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Validate and commit a new revision, deduplicating retries and rejecting stale bases."""
    from ..services import edit_revisions

    _require_edit_beta(user)
    _assert_document_size("document", request.document)
    try:
        revision, replayed, correction_count = await edit_revisions.commit_revision(
            session,
            project_id=project_id,
            user_id=user.id,
            document=request.document,
            base_revision_id=request.base_revision_id,
            operation_id=request.operation_id,
            actor=request.actor,
            model_id=request.model_id,
            run_id=request.run_id,
        )
    except edit_revisions.EditProjectNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except edit_revisions.EditOwnershipError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except edit_revisions.EditRevisionConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except edit_revisions.EditValidationError as error:
        raise HTTPException(status_code=422, detail={"errors": error.errors}) from error
    return {
        "success": True,
        "replayed": replayed,
        "correction_count": correction_count,
        "revision": _serialize_revision(revision, include_document=True),
    }


@router.post("/projects/{project_id}/revisions/{revision_id}/sidecar")
async def ingest_edit_sidecar(
    project_id: str,
    revision_id: str,
    request: IngestSidecarRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Verify a renderer sidecar against the revision hash, canvas, frame count, and QC rubric."""
    from ..services import edit_revisions

    _require_edit_beta(user)
    try:
        passed, report, revision = await edit_revisions.ingest_revision_sidecar(
            session,
            project_id=project_id,
            revision_id=revision_id,
            user_id=user.id,
            sidecar=request.sidecar,
        )
    except edit_revisions.EditProjectNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except edit_revisions.EditOwnershipError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    return {
        "success": passed,
        "verdict": report.get("verdict"),
        "report": report,
        "revision": _serialize_revision(revision),
    }


class ApplyPatchRequest(BaseModel):
    op: dict[str, Any]
    base_revision_id: str = Field(..., min_length=1, max_length=36)
    operation_id: str = Field(..., min_length=1, max_length=120)
    actor: str = Field(default="user", pattern="^(user|model|system)$")


class UndoRevisionRequest(BaseModel):
    base_revision_id: str = Field(..., min_length=1, max_length=36)
    operation_id: str = Field(..., min_length=1, max_length=120)
    target_revision_id: str | None = Field(default=None, max_length=36)


@router.post("/projects/{project_id}/patches", status_code=201)
async def apply_edit_patch(
    project_id: str,
    request: ApplyPatchRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Apply a scoped patch to an owned project, protecting locks and unrelated scenes."""
    from ..services import edit_patches, edit_revisions

    _require_edit_beta(user)
    try:
        revision, replayed, correction_count, scene_hashes = await edit_revisions.apply_project_patch(
            session,
            project_id=project_id,
            user_id=user.id,
            op=request.op,
            base_revision_id=request.base_revision_id,
            operation_id=request.operation_id,
            actor=request.actor,
        )
    except edit_revisions.EditProjectNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except (edit_revisions.EditOwnershipError, edit_patches.LockedTargetError) as error:
        status_code = 423 if isinstance(error, edit_patches.LockedTargetError) else 403
        raise HTTPException(status_code=status_code, detail=str(error)) from error
    except edit_revisions.EditRevisionConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except (edit_patches.InvalidPatchTargetError, edit_revisions.EditValidationError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {
        "success": True,
        "replayed": replayed,
        "correction_count": correction_count,
        "scene_hashes": scene_hashes,
        "revision": _serialize_revision(revision, include_document=True),
    }


@router.post("/projects/{project_id}/undo", status_code=201)
async def undo_edit_revision(
    project_id: str,
    request: UndoRevisionRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Undo to the previous (or target) revision as a new append-only revision."""
    from ..services import edit_revisions

    _require_edit_beta(user)
    try:
        revision, replayed = await edit_revisions.undo_revision(
            session,
            project_id=project_id,
            user_id=user.id,
            base_revision_id=request.base_revision_id,
            operation_id=request.operation_id,
            target_revision_id=request.target_revision_id,
        )
    except edit_revisions.EditProjectNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except edit_revisions.EditOwnershipError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except edit_revisions.EditRevisionConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return {
        "success": True,
        "replayed": replayed,
        "revision": _serialize_revision(revision, include_document=True),
    }


class FacelessPrepareRequest(BaseModel):
    topic: str = Field(..., min_length=1, max_length=1200)
    mode: str = Field(default="editorial_collage", max_length=40)
    language: str = Field(default="en", max_length=16)
    script: str | None = Field(default=None, max_length=4000)
    uploaded_audio_path: str | None = Field(default=None, max_length=500)
    tier: str = Field(default="go", max_length=12)
    effort: str = Field(default="medium", max_length=12)


@router.get("/skills")
async def list_edit_skills(user: UserModel = Depends(get_current_user)):
    """Return the 4 canonical RelatiV Edits skills, selectable Faceless modes, and languages."""
    from ..pipeline.faceless import MODE_PALETTES
    from ..pipeline.faceless.scripts.check import FACELESS_MODES
    from ..services.faceless_voice import (
        LANGUAGE_SPECS,
        OPENROUTER_HEYGEN_MODEL,
        OPENROUTER_INWORLD_MODEL,
    )

    _require_edit_beta(user)
    return {
        "success": True,
        "skills": [
            {
                "id": "th1",
                "label": "TH1 · Educational Talking Head",
                "kind": "talking_head",
                "summary": "Speaker-led reel with evolving diagrams and tracked foreground masking.",
            },
            {
                "id": "th2",
                "label": "TH2 · Minimal Talking Head",
                "kind": "talking_head",
                "summary": "Inter + Playfair Display captions, cobalt paper plates, treated B-roll, paintings & dark-grid graphs.",
            },
            {
                "id": "th3",
                "label": "TH3 · Premium Talking-Head Reels",
                "kind": "talking_head",
                "summary": "Two-font hierarchical captions, blue diamond listicles, glass UI pops/counters, blueprint blue scenes.",
            },
            {
                "id": "faceless",
                "label": "Faceless · Autonomous DeepSeek Engine",
                "kind": "faceless",
                "summary": "End-to-end DeepSeek V4.1 1214 scripting, choreography & multi-language voiceover across 5 visual modes.",
                "modes": [
                    {"id": m, "palette": MODE_PALETTES[m]}
                    for m in sorted(FACELESS_MODES)
                ],
                "languages": [
                    {"code": code, "label": spec["label"], "rtl": spec["rtl"], "fonts": spec["fonts"]}
                    for code, spec in LANGUAGE_SPECS.items()
                ],
                "voice_providers": [
                    "recording",
                    OPENROUTER_HEYGEN_MODEL,
                    OPENROUTER_INWORLD_MODEL,
                    "edge-tts",
                ],
            },
        ],
    }


@router.post("/faceless/prepare")
async def prepare_faceless_project(
    request: FacelessPrepareRequest,
    user: UserModel = Depends(get_current_user),
):
    """Run DeepSeek V4.1 1214 3-pass story generation + multi-language voice synthesis."""
    from ..pipeline import faceless
    from ..pipeline.edit_profiles import resolve_profile
    from ..services.faceless_voice import language_font_stack, resolve_faceless_voice

    _require_edit_beta(user)
    mode = faceless.resolve_mode({"faceless_mode": request.mode})
    lang = request.language
    caller = None
    offline = os.getenv("RELATIV_EDIT_OFFLINE", "").strip().lower() in {"1", "true", "yes"}
    if not offline:
        profile = resolve_profile(request.tier, request.effort)
        if profile.available:
            caller = profile.request_fn(request.effort)

    if request.script and request.script.strip():
        from ..pipeline.faceless.scripts.check import check_script_anti_slop

        script_text = request.script.strip()
        try:
            check_script_anti_slop(script_text)
        except ValueError as err:
            raise HTTPException(status_code=422, detail=str(err)) from err
        story = {"mode": mode, "language": lang, "winning_angle": "custom", "hook_type": "custom", "script": script_text}
    else:
        try:
            story = faceless.generate_faceless_script(
                request.topic, mode=mode, language=lang, request_fn=caller
            )
        except ValueError as err:
            raise HTTPException(status_code=422, detail=str(err)) from err

    out_dir = Path(TEMP_DIR).resolve() / "faceless_voice" / str(user.id) / uuid.uuid4().hex[:10]
    try:
        voice = resolve_faceless_voice(
            story["script"],
            output_dir=out_dir,
            language=story["language"],
            uploaded_audio_path=request.uploaded_audio_path,
        )
    except Exception as err:
        raise HTTPException(status_code=502, detail=str(err)) from err

    return {
        "success": True,
        "story": story,
        "voice": voice.as_dict(),
        "typography": language_font_stack(story["language"]),
        "palette": faceless.MODE_PALETTES[mode],
    }


@router.get("/preferences")
async def get_edit_preferences(
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Return the caller's owner-scoped Edit preferences (content-free Look, reference, cues)."""
    from ..services import edit_preferences

    _require_edit_beta(user)
    return {
        "success": True,
        "preferences": await edit_preferences.load_preferences(session, user_id=user.id),
    }


@router.post("/preferences/look")
async def save_edit_look(
    request: SaveLookRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Extract and persist a content-free Look from an approved document."""
    from ..services import edit_preferences

    _require_edit_beta(user)
    _assert_document_size("document", request.document)
    try:
        look = await edit_preferences.save_look_snapshot(
            session,
            user_id=user.id,
            document=request.document,
            name=request.name,
            look_version=request.look_version,
        )
    except edit_preferences.EditPreferenceError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"success": True, "look": look}


@router.post("/preferences/look/apply")
async def apply_saved_edit_look(
    request: ApplyLookRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Apply the caller's saved Look to a new document without overwriting content."""
    from ..services import edit_preferences

    _require_edit_beta(user)
    _assert_document_size("document", request.document)
    try:
        document, applied = await edit_preferences.apply_saved_look(
            session, user_id=user.id, document=request.document
        )
    except edit_preferences.EditPreferenceError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"success": True, "applied": applied, "document": document}


@router.post("/preferences/reference")
async def save_edit_reference_style(
    request: ReferenceStyleRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Persist bounded reference-derived style parameters for this owner."""
    from ..services import edit_preferences

    _require_edit_beta(user)
    try:
        reference_style = await edit_preferences.save_reference_style(
            session, user_id=user.id, reference=request.reference
        )
    except edit_preferences.EditPreferenceError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"success": True, "reference_style": reference_style}


@router.post("/preferences/sound-cues")
async def derive_edit_sound_cues(
    request: SoundCuesRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Derive frame-aligned sound cues from approved events and persist the settings."""
    from ..services import edit_preferences

    _require_edit_beta(user)
    try:
        sound_cues = await edit_preferences.save_sound_cues(
            session,
            user_id=user.id,
            events=request.events,
            fps=request.fps,
            lufs=request.lufs,
            quiet=request.quiet,
        )
    except edit_preferences.EditPreferenceError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"success": True, "cues": sound_cues["cues"], "sound_cues": sound_cues}


# Nominal Edit analysis events in emission order. ``stages`` in run/clip
# payloads is a static contract shape, not proof every stage ran: use
# ``result.timings`` or the event stream/snapshot for actual completion.
_STAGE_NAMES: tuple[str, ...] = EDIT_STAGE_SEQUENCE


@dataclass
class RunState:
    run_id: str
    request: AnalyzeRequest
    source_path: str
    user_id: str | None = None
    status: str = "running"
    result: EditRunResult | None = None
    error: str = ""
    thread: threading.Thread | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)
    cancel_event: threading.Event = field(default_factory=threading.Event)
    brief: dict[str, Any] | None = None
    broll_assets: dict[str, str] = field(default_factory=dict)
    taste_rules: list[dict[str, Any]] = field(default_factory=list)
    saved_look: dict[str, Any] | None = None


_RUNS: dict[str, RunState] = {}
_RUNS_LOCK = threading.Lock()
# Render jobs are keyed by an opaque id and kept in memory by the queue, so the
# owner is remembered here at submission time and re-checked on every read.
_JOB_OWNERS: dict[str, str] = {}
_JOB_OWNERS_LOCK = threading.Lock()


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
    clip_context: dict[str, Any] = {}
    if run.brief:
        clip_context["brief"] = run.brief
    if run.saved_look:
        clip_context["saved_look"] = run.saved_look
    try:
        result = run_edit_stages(
            ClipWindow(
                clip_id=request.clip_id,
                source_path=run.source_path,
                start=request.start,
                end=request.end,
                transcript=request.transcript,
                proxy_path=request.proxy_path,
                clip_context=clip_context,
            ),
            run_id=run.run_id,
            providers=providers,
            style=request.style,
            style_overrides=request.style_overrides,
            cancel_token=run.cancel_event,
            taste_rules=run.taste_rules or None,
        )
        with run.lock:
            run.result = result
            if run.cancel_event.is_set():
                run.status = "cancelled"
                run.error = "preview cancelled"
            else:
                run.status = "done" if result.ok else "failed"
                run.error = "; ".join(result.errors)
    except Exception as error:  # defensive: the stage runner normally returns errors
        with run.lock:
            run.status = "failed"
            run.error = f"{type(error).__name__}: {error}"


def _get_run(run_id: str, *, user_id: str | None = None) -> RunState:
    with _RUNS_LOCK:
        run = _RUNS.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="edit run not found")
    if user_id is not None and run.user_id is not None and str(run.user_id) != str(user_id):
        raise HTTPException(status_code=403, detail="Not authorized for this edit run")
    return run


def _run_payload(run: RunState) -> dict[str, Any]:
    with run.lock:
        return {
            "run_id": run.run_id,
            "clip_id": run.request.clip_id,
            "status": run.status,
            "error": run.error,
            "result": run.result.as_dict() if run.result else None,
            "stages": list(_STAGE_NAMES),
        }


def _resolve_require_evidence(requested: bool | None) -> bool:
    """Explicit request flag wins; otherwise the EDIT_REQUIRE_EVIDENCE env knob."""
    if requested is not None:
        return bool(requested)
    raw = os.getenv("EDIT_REQUIRE_EVIDENCE")
    if raw is None:
        return False
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _asset_versions(paths: Mapping[str, str] | None) -> dict[str, str]:
    """Stable versions for owner-resolved assets, used to scope render caches."""
    versions: dict[str, str] = {}
    for key, raw in (paths or {}).items():
        try:
            stat = Path(str(raw)).stat()
            versions[str(key)] = f"{stat.st_size}:{stat.st_mtime_ns}"
        except OSError:
            continue
    return versions


def _remember_job(job, user_id: str) -> None:
    with _JOB_OWNERS_LOCK:
        _JOB_OWNERS[job.job_id] = str(user_id)


def _job_owner(job) -> str | None:
    with _JOB_OWNERS_LOCK:
        owner = _JOB_OWNERS.get(job.job_id)
    if owner:
        return owner
    task_id = getattr(job, "task_id", None)
    if task_id:
        with _RUNS_LOCK:
            run = _RUNS.get(str(task_id))
        if run is not None and run.user_id is not None:
            return str(run.user_id)
    return None


def _job_for_user(job_id: str, user: UserModel):
    job = final_render_queue().get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="render job not found")
    owner = _job_owner(job)
    if owner is None:
        # Fail closed: a job with no recorded owner is never served.
        raise HTTPException(status_code=404, detail="render job not found")
    if owner != str(user.id):
        raise HTTPException(status_code=403, detail="Not authorized for this render job")
    return job


def _media_type_for(path: Path, kind: str = "") -> str:
    suffix = path.suffix.lower()
    try:
        with path.open("rb") as handle:
            head = handle.read(16)
    except OSError:
        head = b""
    if head[4:8] == b"ftyp":
        return "video/mp4" if kind != "audio" else "audio/mp4"
    if head.startswith(b"\x1aE\xdf\xa3"):
        return "video/webm" if kind != "audio" else "audio/webm"
    if head.startswith(b"\x89PNG"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:4] in {b"RIFF",}:
        return "audio/wav"
    if head.startswith(b"ID3") or head.startswith(b"\xff\xfb"):
        return "audio/mpeg"
    if suffix in {".mp4", ".m4v", ".mov"}:
        return "video/mp4"
    if suffix in {".webm", ".mkv"}:
        return "video/webm"
    if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
        return "image/png"
    if suffix in {".wav", ".mp3", ".aac", ".m4a"}:
        return "audio/mpeg"
    if kind == "video":
        return "video/mp4"
    if kind == "image":
        return "image/png"
    if kind == "audio":
        return "audio/mpeg"
    return "application/octet-stream"


def _find_latest_run_for_clip(clip_id: str, *, user_id: str | None = None) -> RunState | None:
    """Return the most recent run matching ``clip_id``, preferring ready ones."""
    with _RUNS_LOCK:
        matches = [
            run
            for run in _RUNS.values()
            if run.request.clip_id == clip_id
            and (user_id is None or run.user_id is None or str(run.user_id) == str(user_id))
        ]
    if not matches:
        return None
    for run in reversed(matches):
        with run.lock:
            if run.result is not None and run.result.ok and run.result.document is not None:
                return run
    return matches[-1]


def _sfx_urls_for_document(document: dict[str, Any]) -> dict[str, str]:
    resolved = _resolve_sfx_paths(document)
    return {cue_id: f"/api/v1/edit/sfx/{quote(cue_id, safe='')}" for cue_id in resolved}


def _is_public_media_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    return value.startswith(("http://", "https://", "/api/", "/download/", "/thumbnail/", "/videos/", "/demo/"))


def _public_edit_document(document: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy of ``document`` stripped of raw server filesystem paths."""
    doc = copy.deepcopy(document)
    source = doc.get("source")
    if isinstance(source, dict):
        source.pop("path", None)
        if not _is_public_media_url(source.get("proxy_path")):
            source.pop("proxy_path", None)
    mattes = doc.get("matte_ranges")
    if isinstance(mattes, list):
        for item in mattes:
            if not isinstance(item, dict):
                continue
            if not _is_public_media_url(item.get("matte_path")):
                item.pop("matte_path", None)
            cutout = item.get("cutout_path")
            if isinstance(cutout, str) and not _is_public_media_url(cutout):
                if "/" in cutout or "\\" in cutout or ":" in cutout:
                    item.pop("cutout_path", None)
    return doc


def _public_render_job(payload: dict[str, Any]) -> dict[str, Any]:
    clean = dict(payload)
    clean.pop("output_path", None)
    return clean


def _parse_byte_range(range_header: str | None, file_size: int) -> tuple[int, int] | Literal["invalid"] | None:
    if not range_header or not range_header.startswith("bytes="):
        return None
    spec = range_header[len("bytes="):].strip().split(",", 1)[0].strip()
    if "-" not in spec:
        return "invalid"
    start_s, end_s = spec.split("-", 1)
    try:
        if not start_s:
            if not end_s:
                return "invalid"
            suffix = int(end_s)
            if suffix <= 0 or file_size <= 0:
                return "invalid"
            start = max(0, file_size - suffix)
            return start, file_size - 1
        start = int(start_s)
        end = int(end_s) if end_s else file_size - 1
    except ValueError:
        return "invalid"
    if file_size <= 0 or start < 0 or start >= file_size or end < start:
        return "invalid"
    return start, min(end, file_size - 1)


def _stream_media_file(
    path: Path,
    request: Request,
    *,
    media_type: str,
    filename: str | None = None,
    cache_control: str = "private, max-age=0, no-store",
    nosniff: bool = False,
) -> Response:
    """Serve media with ``HEAD`` + HTTP ``Range`` support for Remotion & browser <video>."""
    file_size = path.stat().st_size
    headers: dict[str, str] = {
        "Accept-Ranges": "bytes",
        "Cache-Control": cache_control,
    }
    if filename:
        headers["Content-Disposition"] = f'inline; filename="{filename}"'
    if nosniff:
        headers["X-Content-Type-Options"] = "nosniff"

    if request.method == "HEAD":
        return Response(
            status_code=200,
            headers={**headers, "Content-Type": media_type, "Content-Length": str(file_size)},
        )

    byte_range = _parse_byte_range(
        request.headers.get("Range") or request.headers.get("range"),
        file_size,
    )
    if byte_range == "invalid":
        return Response(
            status_code=416,
            headers={**headers, "Content-Range": f"bytes */{file_size}"},
        )

    if byte_range is not None:
        start, end = byte_range
        remaining = (end - start) + 1

        def iter_slice():
            left = remaining
            with path.open("rb") as handle:
                handle.seek(start)
                while left > 0:
                    chunk = handle.read(min(left, 64 * 1024))
                    if not chunk:
                        break
                    left -= len(chunk)
                    yield chunk

        return StreamingResponse(
            iter_slice(),
            status_code=206,
            media_type=media_type,
            headers={
                **headers,
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Content-Length": str(remaining),
            },
        )

    def iter_all():
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(64 * 1024)
                if not chunk:
                    break
                yield chunk

    return StreamingResponse(
        iter_all(),
        status_code=200,
        media_type=media_type,
        headers={**headers, "Content-Length": str(file_size)},
    )


def _safe_existing_file(raw_path: str | None) -> Path | None:
    if not raw_path or not isinstance(raw_path, str):
        return None
    try:
        candidate = Path(raw_path).expanduser().resolve()
    except OSError:
        return None
    if not candidate.is_file():
        return None
    if not any(candidate.is_relative_to(root) for root in _allowed_roots()):
        return None
    return candidate


def _style_for_clip(caption_style: Any) -> str:
    if isinstance(caption_style, dict):
        preset = str(caption_style.get("preset") or "").strip().lower()
        mapping = {
            "hormozi": "hormozi",
            "impact": "hormozi",
            "karaoke": "karaoke",
            "clean": "clean",
            "minimal": "clean",
            "p1": "p1",
            "p2": "p2",
            "p3": "p3",
            "text-behind": "text-behind",
        }
        if preset in mapping:
            return mapping[preset]
    return "hormozi"


def _synthesize_clip_edit_document(
    *,
    clip_id: str,
    duration: float,
    start: float,
    end: float,
    caption_words: Any,
    caption_style: Any,
    stored_doc: Any,
) -> dict[str, Any]:
    if isinstance(stored_doc, dict) and stored_doc.get("layout_segments"):
        doc = copy.deepcopy(stored_doc)
        doc["clip_id"] = clip_id
        doc.setdefault("fps", 30)
        doc.setdefault("size", [1080, 1920])
        doc.setdefault("duration", duration)
        doc.setdefault("captions", [])
        doc.setdefault("matte_ranges", [])
        doc.setdefault("hero_text", [])
        doc.setdefault("fx", [])
        doc.setdefault("sfx", [])
        return doc

    captions: list[dict[str, Any]] = []
    style_name = _style_for_clip(caption_style)
    if isinstance(caption_words, list):
        rel_shift = start if (
            start > 0.5
            and any(
                isinstance(w, dict) and float(w.get("start") or w.get("t0") or 0.0) >= start - 0.1
                for w in caption_words
            )
        ) else 0.0
        normalized: list[dict[str, Any]] = []
        for entry in caption_words:
            if not isinstance(entry, dict) or entry.get("deleted"):
                continue
            text = str(entry.get("w") or entry.get("word") or "").strip()
            if not text:
                continue
            t0 = max(0.0, float(entry.get("t0") if "t0" in entry else entry.get("start", 0.0)) - rel_shift)
            t1 = max(t0 + 0.12, float(entry.get("t1") if "t1" in entry else entry.get("end", t0 + 0.25)) - rel_shift)
            if t0 >= duration:
                continue
            normalized.append({
                "w": text,
                "t0": round(t0, 3),
                "t1": round(min(duration, t1), 3),
                "emph": int(entry.get("emph") or 0) > 0,
            })
        for idx in range(0, len(normalized), 3):
            group = normalized[idx : idx + 3]
            gt0 = group[0]["t0"]
            gt1 = max(gt0 + 0.25, group[-1]["t1"])
            emphasis = [i for i, item in enumerate(group) if item["emph"]]
            captions.append({
                "t0": gt0,
                "t1": min(duration, gt1),
                "words": [{"w": w["w"], "t0": w["t0"], "t1": w["t1"]} for w in group],
                "emphasis": emphasis,
                "anim": "pop",
                "style": style_name,
            })

    return {
        "clip_id": clip_id,
        "fps": 30,
        "size": [1080, 1920],
        "duration": round(max(0.5, duration), 3),
        "style": style_name,
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": round(max(0.5, duration), 3),
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 0,
                        "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}],
                    }
                ],
            }
        ],
        "captions": captions,
        "matte_ranges": [],
        "hero_text": [],
        "fx": [],
        "sfx": [],
        "meta": {"schema_version": "1.0.0", "hashes": {}},
    }


def _extract_task_brief(job_payload: Any) -> dict[str, Any]:
    if not isinstance(job_payload, dict):
        return {}
    options = job_payload.get("options") if isinstance(job_payload.get("options"), dict) else {}
    creative = options.get("creative_options") if isinstance(options.get("creative_options"), dict) else {}
    brief = creative.get("brief") or options.get("brief") or job_payload.get("brief")
    return dict(brief) if isinstance(brief, dict) else {}


async def _load_generated_clip_row(clip_id: str) -> tuple[ClipModel | None, TaskModel | None]:
    from sqlalchemy import select
    from ..database import session as session_mod

    if not getattr(session_mod, "_DB_AVAILABLE", False):
        return None, None
    try:
        async with session_mod.async_session() as session:
            row = (
                await session.execute(
                    select(ClipModel, TaskModel)
                    .join(TaskModel, ClipModel.task_id == TaskModel.task_id)
                    .where(ClipModel.clip_id == clip_id)
                )
            ).first()
            if row:
                return row[0], row[1]
    except Exception:
        return None, None
    return None, None


async def _lookup_generated_clip(clip_id: str, user: UserModel) -> dict[str, Any] | None:
    from ..pipeline.library_media import resolve_brief_assets
    from ..utils.task_store import task_store

    mem_task: dict[str, Any] | None = None
    mem_clip: dict[str, Any] | None = None
    with task_store._lock:
        for task in task_store._tasks.values():
            for bucket in (task.get("clips") or [], task.get("partial_clips") or []):
                for item in bucket:
                    if isinstance(item, dict) and item.get("clip_id") == clip_id:
                        mem_task = dict(task)
                        mem_clip = dict(item)
                        break
                if mem_clip is not None:
                    break
            if mem_clip is not None:
                break

    db_clip, db_task = await _load_generated_clip_row(clip_id)
    if db_clip is None and mem_clip is None:
        return None

    owner_id = (
        (db_task.user_id if db_task is not None else None)
        or (mem_task.get("user_id") if mem_task else None)
    )
    is_admin = bool(user.is_admin or is_admin_email(user.email))
    if not is_admin:
        if not owner_id or str(owner_id) != str(user.id):
            raise HTTPException(status_code=403, detail="Not authorized for this clip")

    clip_start = float(db_clip.start if db_clip is not None else (mem_clip or {}).get("start", 0.0))
    clip_end = float(db_clip.end if db_clip is not None else (mem_clip or {}).get("end", 0.0))
    duration = max(
        0.5,
        float(
            (db_clip.duration_s if db_clip is not None else None)
            or (mem_clip or {}).get("duration_s")
            or (clip_end - clip_start)
            or 1.0
        ),
    )

    clean_source = (
        _safe_existing_file((mem_clip or {}).get("framed_video_path"))
        if (mem_clip or {}).get("framed_has_subtitles") is not True
        else None
    )
    fallback_local = _safe_existing_file(
        (mem_clip or {}).get("file_path") or (db_clip.file_path if db_clip is not None else None)
    )
    remote_url, _ = (
        resolve_clip_urls(db_clip.storage_key, db_clip.storage_url, db_clip.thumb_storage_url)
        if db_clip is not None
        else (None, None)
    )
    if not remote_url and mem_clip:
        remote_url, _ = resolve_clip_urls(
            mem_clip.get("storage_key"),
            mem_clip.get("storage_url"),
            mem_clip.get("thumb_storage_url"),
        )

    brief_owner = str(owner_id or user.id)
    raw_brief = _extract_task_brief(db_task.job_payload if db_task is not None else None)
    if not raw_brief:
        for source_obj in (mem_clip, mem_task):
            creative = (
                source_obj.get("creative_options")
                if isinstance(source_obj, dict) and isinstance(source_obj.get("creative_options"), dict)
                else None
            )
            if creative and isinstance(creative.get("brief"), dict):
                raw_brief = dict(creative["brief"])
                break
    clean_brief, broll_assets = (
        resolve_brief_assets(brief_owner, sanitize_brief(raw_brief)) if raw_brief else ({}, {})
    )
    if mem_clip and isinstance(mem_clip.get("creative_options"), dict):
        raw_assets = mem_clip["creative_options"].get("broll_assets")
        if isinstance(raw_assets, dict):
            for key, raw_path in raw_assets.items():
                if key not in broll_assets and isinstance(key, str) and key and isinstance(raw_path, str):
                    valid = _safe_existing_file(raw_path)
                    if valid is not None:
                        broll_assets[key] = str(valid)

    document = _synthesize_clip_edit_document(
        clip_id=clip_id,
        duration=duration,
        start=clip_start,
        end=clip_end if clip_end > clip_start else clip_start + duration,
        caption_words=(mem_clip or {}).get("caption_words") or (db_clip.caption_words if db_clip is not None else None),
        caption_style=(mem_clip or {}).get("caption_style") or (db_clip.caption_style if db_clip is not None else None),
        stored_doc=(mem_clip or {}).get("edit_document")
        or (getattr(db_clip, "edit_document", None) if db_clip is not None else None),
    )
    has_cutaways = bool(
        ((document.get("meta") or {}).get("style_overrides") or {}).get("broll_cutaways")
    )
    if clean_brief and not has_cutaways:
        document = apply_brief_cutaways(document, {"brief": clean_brief}, duration)
        has_cutaways = bool(
            ((document.get("meta") or {}).get("style_overrides") or {}).get("broll_cutaways")
        )

    if clean_source is None:
        meta = dict(document.get("meta") or {})
        meta.setdefault("baked_layers", ["layout", "captions", "hero", "fx"])
        document["meta"] = meta

    task_ref = (
        (db_clip.task_id if db_clip is not None else None)
        or (mem_task.get("task_id") if mem_task else None)
        or clip_id
    )
    return {
        "clip_id": clip_id,
        "task_id": str(task_ref),
        "document": document,
        "clean_source": clean_source,
        "fallback_local": fallback_local,
        "remote_url": remote_url,
        "duration": duration,
        "has_brief": bool(clean_brief or has_cutaways),
        "broll_assets": broll_assets,
    }


def _materialize_remote_clip(clip_id: str, remote_url: str) -> Path:
    import httpx

    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", clip_id)[:48] or "clip"
    dest_dir = Path(TEMP_DIR).resolve() / "edit_sources"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{safe_name}.mp4"
    tmp = dest_dir / f".{safe_name}_{uuid.uuid4().hex[:8]}.tmp"
    with httpx.Client(timeout=120.0, follow_redirects=True) as client:
        with client.stream("GET", remote_url) as resp:
            if not (200 <= resp.status_code < 300):
                raise RuntimeError(f"Clip source download failed ({resp.status_code})")
            with tmp.open("wb") as handle:
                for chunk in resp.iter_bytes():
                    if chunk:
                        handle.write(chunk)
    if not tmp.is_file() or tmp.stat().st_size <= 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Downloaded clip source is empty")
    tmp.replace(dest)
    return dest


async def _resolve_clip_render_inputs(
    clip_id: str,
    request: ClipRenderRequest,
    *,
    user: UserModel,
) -> tuple[dict[str, Any], str | None, str | None, float, float, str, bool, dict[str, str]]:
    document = dict(request.edit)
    if not document.get("clip_id"):
        document["clip_id"] = clip_id

    run = _find_latest_run_for_clip(clip_id, user_id=str(user.id))
    generated = None if run is not None else await _lookup_generated_clip(clip_id, user)

    raw_source = request.source_path
    if not raw_source and isinstance(document.get("source"), dict):
        raw_source = document["source"].get("path")
    if not raw_source and run is not None:
        raw_source = run.source_path
    if not raw_source and generated is not None:
        local_src = generated["clean_source"] or generated["fallback_local"]
        if local_src is not None:
            raw_source = str(local_src)

    remote_url = generated["remote_url"] if generated is not None else None
    resolved_source: str | None = None
    if isinstance(raw_source, str) and raw_source:
        resolved_source = str(_validated_source(raw_source))
    elif not remote_url:
        raise HTTPException(
            status_code=400,
            detail="source_path is required when no active edit run exists for clip_id",
        )

    start = float(request.start)
    if request.end is not None:
        end = float(request.end)
    elif run is not None:
        start = float(run.request.start)
        end = float(run.request.end)
    elif generated is not None:
        end = start + float(generated["duration"])
    else:
        end = start + float(document.get("duration") or 0.0)
    if end <= start + 0.1:
        raise HTTPException(status_code=400, detail="end must be greater than start by at least 0.1s")

    from ..pipeline.library_media import asset_path

    meta_cutaways = ((document.get("meta") or {}).get("style_overrides") or {}).get("broll_cutaways")
    doc_cutaways = list(meta_cutaways) if isinstance(meta_cutaways, list) else []

    if run is not None:
        broll_assets = dict(run.broll_assets)
        for item in doc_cutaways:
            if not isinstance(item, dict):
                continue
            key = str(item.get("src") or item.get("id") or "")
            if key and key not in broll_assets:
                resolved = asset_path(user.id, key)
                if resolved is not None:
                    broll_assets[key] = str(resolved)
        return (
            document,
            resolved_source,
            None,
            start,
            end,
            run.run_id,
            bool(run.brief or doc_cutaways),
            broll_assets,
        )
    if generated is not None:
        broll_assets = dict(generated["broll_assets"])
        for item in doc_cutaways:
            if not isinstance(item, dict):
                continue
            key = str(item.get("src") or item.get("id") or "")
            if key and key not in broll_assets:
                resolved = asset_path(user.id, key)
                if resolved is not None:
                    broll_assets[key] = str(resolved)
        return (
            document,
            resolved_source,
            remote_url,
            start,
            end,
            generated["task_id"],
            bool(generated["has_brief"] or doc_cutaways),
            broll_assets,
        )
    broll_assets: dict[str, str] = {}
    for item in doc_cutaways:
        if not isinstance(item, dict):
            continue
        key = str(item.get("src") or item.get("id") or "")
        if key and key not in broll_assets:
            resolved = asset_path(user.id, key)
            if resolved is not None:
                broll_assets[key] = str(resolved)
    return document, resolved_source, None, start, end, clip_id, bool(doc_cutaways), broll_assets


@router.post("/runs", status_code=202)
async def start_run(
    request: AnalyzeRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    from ..pipeline.library_media import resolve_brief_assets

    source = _validated_source(request.source_path)
    # The document may include b-roll cutaways, but a brief only carries opaque
    # asset ids. Resolve them against this owner's staged uploads now.
    brief, broll_assets = resolve_brief_assets(user.id, sanitize_brief(request.brief))
    # Load the caller's learned taste rules so a second upload actually uses
    # them. A missing/offline table must never block a preview run.
    taste_rules: list[dict[str, Any]] = []
    saved_look: dict[str, Any] | None = None
    if session is not None:
        try:
            taste_rules = await edit_taste_store.load_rules(session, user_id=str(user.id))
        except Exception:
            taste_rules = []
        if request.use_saved_look:
            try:
                from ..services import edit_preferences

                prefs = await edit_preferences.load_preferences(session, user_id=str(user.id))
                if isinstance(prefs.get("look"), Mapping):
                    saved_look = dict(prefs["look"])
            except Exception:
                saved_look = None
    run_id = f"edit_{uuid.uuid4().hex[:12]}"
    run = RunState(
        run_id=run_id,
        request=request,
        source_path=str(source),
        user_id=str(user.id),
        brief=brief or None,
        broll_assets=broll_assets,
        taste_rules=taste_rules,
        saved_look=saved_look,
    )
    thread = threading.Thread(target=_execute, args=(run,), name=run_id, daemon=True)
    run.thread = thread
    with _RUNS_LOCK:
        for older in _RUNS.values():
            if (
                older.user_id == str(user.id)
                and older.request.clip_id == request.clip_id
                and older.status == "running"
            ):
                older.cancel_event.set()
                with older.lock:
                    older.status = "cancelled"
                    older.error = "superseded by newer preview"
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
    return _run_payload(_get_run(run_id, user_id=str(user.id)))


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: str, user: UserModel = Depends(get_current_user)):
    """Cancel an in-flight preview run without charging credits or publishing."""
    run = _get_run(run_id, user_id=str(user.id))
    run.cancel_event.set()
    with run.lock:
        if run.status == "running":
            run.status = "cancelled"
            run.error = "preview cancelled"
        status = run.status
    return {"success": True, "run_id": run_id, "status": status, "charges": 0}


@router.get("/runs/{run_id}/document")
async def get_document(run_id: str, user: UserModel = Depends(get_current_user)):
    run = _get_run(run_id, user_id=str(user.id))
    with run.lock:
        if run.result is None or not run.result.ok or run.result.document is None:
            raise HTTPException(status_code=409, detail=run.error or "document is not ready")
        return JSONResponse(run.result.document)


@router.post("/runs/{run_id}/audition")
async def audition_run(
    run_id: str,
    request: AuditionRequest | None = None,
    user: UserModel = Depends(get_current_user),
):
    """Return original / quiet / illustrated variants on one 10–15 s passage."""
    run = _get_run(run_id, user_id=str(user.id))
    with run.lock:
        if run.result is None or not run.result.ok or run.result.document is None:
            raise HTTPException(status_code=409, detail=run.error or "document is not ready")
        document = copy.deepcopy(run.result.document)
    duration = float(
        document.get("duration")
        or max(0.0, float(run.request.end) - float(run.request.start))
    )
    passage = None
    if request is not None and request.t0 is not None and request.t1 is not None:
        passage = {
            "t0": round(float(request.t0), 3),
            "t1": round(float(request.t1), 3),
            "duration": round(float(request.t1) - float(request.t0), 3),
            "band": "explicit",
            "beat_ids": [],
            "beats": [],
            "has_claim": False,
            "has_example": False,
            "has_pause": False,
            "reason": "Explicit audition passage supplied by the caller.",
        }
    looks = list(request.looks) if request is not None and request.looks else list(LOOK_ORDER)
    try:
        result = build_audition_variants(
            document,
            transcript=run.request.transcript,
            captions=document.get("captions") or [],
            layout_segments=document.get("layout_segments") or [],
            duration=duration,
            passage=passage,
            looks=looks,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    for variant in result["variants"]:
        variant["document"] = _public_edit_document(variant["document"])
    result.update(
        {
            "success": True,
            "run_id": run_id,
            "clip_id": run.request.clip_id,
            "proxy_audio_url": f"/api/v1/edit/{quote(run.request.clip_id, safe='')}/source",
        }
    )
    return result


@router.post("/runs/{run_id}/range-edit")
async def range_edit_run(
    run_id: str,
    request: RangeEditRequest,
    user: UserModel = Depends(get_current_user),
):
    """Rebuild only unlocked decisions intersecting ``[t0, t1]``."""
    from schemas.edit import EditValidationError

    run = _get_run(run_id, user_id=str(user.id))
    with run.lock:
        if run.result is None or not run.result.ok or run.result.document is None:
            raise HTTPException(status_code=409, detail=run.error or "document is not ready")
        current = copy.deepcopy(run.result.document)
    try:
        updated = apply_range_edit(
            current,
            t0=request.t0,
            t1=request.t1,
            updated_transcript=request.transcript,
            cut_map=request.cut_map,
            locked_spans=request.locks,
            density=request.density,
            look=request.look,
        )
    except (ValueError, EditValidationError) as error:
        detail = str(error) if isinstance(error, ValueError) else "; ".join(error.errors)
        raise HTTPException(status_code=422, detail=detail) from None
    snapshot = None
    with run.lock:
        if request.push_history:
            if not edit_run_history.list_snapshots(run_id, include_document=False):
                edit_run_history.push_snapshot(
                    run_id,
                    current,
                    label="initial",
                    action="run",
                )
            snapshot = edit_run_history.push_snapshot(
                run_id,
                updated,
                label=request.label or "range edit",
                action="range_edit",
                metadata={"t0": request.t0, "t1": request.t1},
            )
        run.result.document = updated
    snapshots = edit_run_history.list_snapshots(run_id, include_document=False)
    return {
        "success": True,
        "run_id": run_id,
        "range": {"t0": request.t0, "t1": request.t1},
        "document": _public_edit_document(updated),
        "snapshot": (
            {key: value for key, value in snapshot.items() if key != "document"}
            if snapshot
            else None
        ),
        "snapshots": snapshots,
    }


@router.post("/runs/{run_id}/undo")
async def undo_run(
    run_id: str,
    user: UserModel = Depends(get_current_user),
):
    """Restore the previous accepted document snapshot for this run."""
    run = _get_run(run_id, user_id=str(user.id))
    with run.lock:
        if run.result is None or not run.result.ok or run.result.document is None:
            raise HTTPException(status_code=409, detail=run.error or "document is not ready")
        if not edit_run_history.list_snapshots(run_id, include_document=False):
            edit_run_history.push_snapshot(
                run_id,
                run.result.document,
                label="initial",
                action="run",
            )
        restored = edit_run_history.undo_snapshot(run_id)
        if restored is None:
            raise HTTPException(status_code=409, detail="no snapshot available to undo")
        run.result.document = copy.deepcopy(restored["document"])
    snapshots = edit_run_history.list_snapshots(run_id, include_document=False)
    return {
        "success": True,
        "run_id": run_id,
        "restored": {key: value for key, value in restored.items() if key != "document"},
        "document": _public_edit_document(run.result.document),
        "snapshots": snapshots,
    }


@router.get("/runs/{run_id}/history")
async def get_run_history(
    run_id: str,
    user: UserModel = Depends(get_current_user),
):
    run = _get_run(run_id, user_id=str(user.id))
    snapshots = edit_run_history.list_snapshots(run_id, include_document=False)
    return {
        "success": True,
        "run_id": run_id,
        "snapshots": snapshots,
        "count": len(snapshots),
    }


@router.post("/runs/{run_id}/approve", status_code=202)
async def approve_render(
    run_id: str,
    request: ApproveRequest,
    user: UserModel = Depends(get_current_user),
):
    run = _get_run(run_id, user_id=str(user.id))
    with run.lock:
        result = run.result
    if result is None or not result.ok or result.document is None:
        raise HTTPException(status_code=409, detail=run.error or "document is not ready")
    document = result.document
    output = Path(OUTPUTS_DIR) / f"edit_{run_id}_{document['clip_id'][:24]}.mp4"
    asset_versions = _asset_versions(run.broll_assets)
    require_evidence = _resolve_require_evidence(request.require_evidence)

    def factory() -> Path:
        return render_final_mp4(
            document,
            source_path=run.source_path,
            start=run.request.start,
            end=run.request.end,
            output_path=output,
            run_id=run_id,
            has_brief=bool(run.brief),
            asset_paths=run.broll_assets or None,
            force_remotion=bool(request.require_remotion),
            owner_id=str(user.id),
            asset_versions=asset_versions,
            require_evidence=require_evidence,
        )

    render_params: dict[str, Any] = {}
    if request.require_remotion:
        render_params.update({"engine": "remotion", "require_remotion": True})
    if require_evidence:
        render_params["require_evidence"] = True
    job = final_render_queue().submit_edit_render(
        document,
        factory,
        approved=True,  # this endpoint is the explicit user approval
        trigger=request.trigger,
        task_id=run_id,
        render_params=render_params,
    )
    _remember_job(job, user.id)
    payload = _public_render_job(job.as_dict())
    payload["queued"] = job.status in {"queued", "running"}
    payload["cache_key"] = render_cache_key(edit_cache(), document, render_params=render_params)
    payload["download_url"] = f"/api/v1/edit/renders/{job.job_id}"
    payload["download_mp4_url"] = f"/api/v1/edit/renders/{job.job_id}/download"
    return payload


@router.get("/renders/{job_id}")
async def get_render(job_id: str, user: UserModel = Depends(get_current_user)):
    job = _job_for_user(job_id, user)
    payload = _public_render_job(job.as_dict())
    payload["download_url"] = f"/api/v1/edit/renders/{job.job_id}"
    if job.status == "done" and job.output_path and Path(job.output_path).is_file():
        payload["download_mp4_url"] = f"/api/v1/edit/renders/{job.job_id}/download"
    return payload


@router.get("/renders/{job_id}/download")
async def download_render(job_id: str, user: UserModel = Depends(get_current_user)):
    """Serve the finished MP4 to its owner only, once the queue reports done."""
    job = _job_for_user(job_id, user)
    if job.status != "done":
        raise HTTPException(status_code=409, detail=f"render is not ready (status={job.status})")
    path = Path(str(job.output_path or ""))
    if not path.is_file() or path.stat().st_size <= 0:
        raise HTTPException(status_code=404, detail="rendered file is unavailable")
    filename = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{job.clip_id}_{job.job_id[:8]}")[:80] or "clip"
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=f"{filename}.mp4",
        headers={"Cache-Control": "private, max-age=0, no-store"},
    )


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


@router.api_route("/broll/{asset_id}", methods=["GET", "HEAD"])
async def get_broll_asset(
    asset_id: str,
    http_request: Request,
    user: UserModel = Depends(get_current_user),
):
    """Preview a staged b-roll asset the signed-in owner uploaded."""
    from ..pipeline.library_media import asset_path

    path = asset_path(user.id, asset_id)
    if path is None:
        raise HTTPException(status_code=404, detail="asset not found")
    kind = asset_id.rsplit(".", 1)[-1]
    return _stream_media_file(
        path,
        http_request,
        media_type=_media_type_for(path, kind),
        cache_control="private, max-age=0, no-store",
        nosniff=True,
    )


@router.get("/sfx/{sfx_id}")
async def get_sfx_asset(sfx_id: str, user: UserModel = Depends(get_current_user)):
    """Serve a manifest-resolved sound cue for browser Remotion preview playback."""
    if ".." in sfx_id or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", sfx_id):
        raise HTTPException(status_code=404, detail="sfx asset not found")
    resolved = _resolve_sfx_paths({"sfx": [{"id": sfx_id}]})
    raw = resolved.get(sfx_id)
    path = Path(raw) if raw else None
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="sfx asset not found")
    return FileResponse(
        path,
        media_type=_media_type_for(path, "audio"),
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/{clip_id}")
async def get_clip_edit(clip_id: str, user: UserModel = Depends(get_current_user)):
    """Clip-level edit document lookup for in-memory runs and persisted generated clips."""
    run = _find_latest_run_for_clip(clip_id, user_id=str(user.id))
    if run is not None:
        with run.lock:
            if run.result is None or not run.result.ok or run.result.document is None:
                raise HTTPException(status_code=409, detail=run.error or "document is not ready")
            document = run.result.document
        source_file = Path(run.source_path)
        return {
            "clip_id": clip_id,
            "run_id": run.run_id,
            "edit": _public_edit_document(document),
            "source_url": f"/api/v1/edit/{clip_id}/source",
            "source_available": source_file.is_file(),
            "sfx_urls": _sfx_urls_for_document(document),
            "stages": [{"name": stage, "stage": stage} for stage in _STAGE_NAMES],
        }

    generated = await _lookup_generated_clip(clip_id, user)
    if generated is None:
        raise HTTPException(status_code=404, detail="edit document not found")
    document = generated["document"]
    return {
        "clip_id": clip_id,
        "run_id": generated["task_id"],
        "edit": _public_edit_document(document),
        "source_url": f"/api/v1/edit/{clip_id}/source",
        "source_available": generated["clean_source"] is not None,
        "sfx_urls": _sfx_urls_for_document(document),
        "stages": [{"name": stage, "stage": stage} for stage in _STAGE_NAMES],
    }


@router.api_route("/{clip_id}/source", methods=["GET", "HEAD"])
async def get_clip_source(
    clip_id: str,
    http_request: Request,
    user: UserModel = Depends(get_current_user),
):
    """Serve the clean (unrendered) source window file for an owned clip."""
    source: Path | None = None
    run = _find_latest_run_for_clip(clip_id, user_id=str(user.id))
    if run is not None:
        candidate = Path(run.source_path)
        if candidate.is_file():
            source = candidate
    else:
        generated = await _lookup_generated_clip(clip_id, user)
        if generated is None:
            raise HTTPException(status_code=404, detail="edit document not found")
        source = generated["clean_source"]

    if source is None or not source.is_file():
        raise HTTPException(status_code=404, detail="source media is unavailable")
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", clip_id)[:60] or "clip"
    return _stream_media_file(
        source,
        http_request,
        media_type="video/mp4",
        filename=f"{safe_name}_source.mp4",
        cache_control="private, max-age=0, no-store",
    )


@router.post("/{clip_id}/render", status_code=202)
async def render_clip_edit(
    clip_id: str,
    request: ClipRenderRequest,
    user: UserModel = Depends(get_current_user),
):
    """Backward-compatible clip-level render endpoint for ``edit-api.ts``."""
    document, source_path, remote_url, start, end, task_id, has_brief, broll_assets = (
        await _resolve_clip_render_inputs(clip_id, request, user=user)
    )
    safe_clip_id = re.sub(r"[^A-Za-z0-9._-]+", "_", clip_id)[:24] or "clip"
    suffix = re.sub(r"[^A-Za-z0-9._-]+", "_", request.idempotency_key or uuid.uuid4().hex[:12])[:24]
    output = Path(OUTPUTS_DIR) / f"edit_{safe_clip_id}_{suffix}.mp4"

    asset_versions = _asset_versions(broll_assets)
    require_evidence = _resolve_require_evidence(request.require_evidence)

    def factory() -> Path:
        resolved = source_path or str(_materialize_remote_clip(clip_id, str(remote_url or "")))
        return render_final_mp4(
            document,
            source_path=resolved,
            start=start,
            end=end,
            output_path=output,
            run_id=task_id,
            has_brief=has_brief,
            asset_paths=broll_assets or None,
            force_remotion=bool(request.require_remotion),
            owner_id=str(user.id),
            asset_versions=asset_versions,
            require_evidence=require_evidence,
        )

    render_params: dict[str, Any] = {}
    if request.idempotency_key:
        render_params["idempotency_key"] = request.idempotency_key
    if request.require_remotion:
        render_params["engine"] = "remotion"
        render_params["require_remotion"] = True
    if require_evidence:
        render_params["require_evidence"] = True
    job = final_render_queue().submit_edit_render(
        document,
        factory,
        approved=True,
        trigger=request.trigger,
        task_id=task_id,
        render_params=render_params or None,
    )
    _remember_job(job, user.id)
    payload = _public_render_job(job.as_dict())
    payload["queued"] = job.status in {"queued", "running"}
    payload["cache_key"] = render_cache_key(
        edit_cache(), document, render_params=render_params or None
    )
    payload["status_url"] = f"/api/v1/edit/renders/{job.job_id}"
    payload["download_url"] = f"/api/v1/edit/renders/{job.job_id}"
    payload["download_mp4_url"] = f"/api/v1/edit/renders/{job.job_id}/download"
    return payload


__all__ = ["router"]
