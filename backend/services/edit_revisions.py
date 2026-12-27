"""Owner-scoped project, revision, and sidecar persistence for RelatiV Edit.

Reuses :mod:`backend.services.edit_taste_store` for append-only correction
events and deterministic document hashing, and :mod:`schemas.edit` for V1/V2
validation.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Mapping

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from schemas.edit import validate_edit_document
from ..database.models import EditProjectModel, EditRevisionModel
from .edit_sidecar import validate_sidecar_payload
from .edit_taste_store import document_hash, record_document_diff


class EditProjectNotFoundError(LookupError):
    """Raised when a project or revision does not exist."""


class EditOwnershipError(PermissionError):
    """Raised when a caller attempts to access or mutate another owner's project."""


class EditRevisionConflictError(RuntimeError):
    """Raised when ``base_revision_id`` does not match the project's latest revision."""


class EditValidationError(ValueError):
    """Raised when a document fails V1/V2 structural or semantic validation."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


def _schema_version(document: Mapping[str, Any]) -> str:
    meta = document.get("meta")
    if isinstance(meta, Mapping):
        ver = meta.get("schema_version")
        if isinstance(ver, str) and ver.strip():
            return ver.strip()
    return "1.0.0"


async def get_owned_project(
    session: AsyncSession,
    *,
    project_id: str,
    user_id: str,
) -> EditProjectModel:
    """Fetch a project and enforce caller ownership."""
    row = await session.get(EditProjectModel, project_id)
    if row is None:
        raise EditProjectNotFoundError(f"Project {project_id} not found")
    if row.user_id != user_id:
        raise EditOwnershipError("You do not own this edit project")
    return row


async def create_project(
    session: AsyncSession,
    *,
    user_id: str,
    clip_id: str,
    title: str = "",
    look_version: str = "1.0.0",
    initial_document: Mapping[str, Any] | None = None,
    operation_id: str | None = None,
    actor: str = "user",
) -> tuple[EditProjectModel, EditRevisionModel | None]:
    """Create a new Edit project and optionally commit its first revision."""
    if initial_document is not None:
        errors = validate_edit_document(initial_document)
        if errors:
            raise EditValidationError(errors)

    project = EditProjectModel(
        id=str(uuid.uuid4()),
        user_id=user_id,
        clip_id=clip_id,
        title=title.strip()[:200],
        look_version=look_version.strip()[:64] or "1.0.0",
    )
    session.add(project)
    await session.flush()

    revision: EditRevisionModel | None = None
    if initial_document is not None:
        doc_dict = dict(initial_document)
        doc_hash = document_hash(doc_dict) or ""
        revision = EditRevisionModel(
            id=str(uuid.uuid4()),
            project_id=project.id,
            user_id=user_id,
            revision_number=1,
            parent_revision_id=None,
            operation_id=operation_id,
            doc_hash=doc_hash,
            schema_version=_schema_version(doc_dict),
            document_json=json.dumps(doc_dict, sort_keys=True, ensure_ascii=False),
            actor=actor,
        )
        session.add(revision)
        project.latest_revision_id = revision.id
        project.latest_revision_number = 1

    await session.commit()
    await session.refresh(project)
    if revision is not None:
        await session.refresh(revision)
    return project, revision


async def list_revisions(
    session: AsyncSession,
    *,
    project_id: str,
    user_id: str,
    limit: int = 50,
) -> list[EditRevisionModel]:
    """Return newest-first revisions for an owned project."""
    await get_owned_project(session, project_id=project_id, user_id=user_id)
    capped = max(1, min(int(limit), 200))
    stmt = (
        select(EditRevisionModel)
        .where(EditRevisionModel.project_id == project_id)
        .order_by(EditRevisionModel.revision_number.desc())
        .limit(capped)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_revision(
    session: AsyncSession,
    *,
    project_id: str,
    revision_id: str,
    user_id: str,
) -> EditRevisionModel:
    """Return one revision after verifying project ownership."""
    await get_owned_project(session, project_id=project_id, user_id=user_id)
    rev = await session.get(EditRevisionModel, revision_id)
    if rev is None or rev.project_id != project_id:
        raise EditProjectNotFoundError(f"Revision {revision_id} not found")
    return rev


async def commit_revision(
    session: AsyncSession,
    *,
    project_id: str,
    user_id: str,
    document: Mapping[str, Any],
    base_revision_id: str | None = None,
    operation_id: str | None = None,
    actor: str = "user",
    model_id: str | None = None,
    run_id: str | None = None,
) -> tuple[EditRevisionModel, bool, int]:
    """Validate and commit a new revision, deduplicating retries by ``operation_id``.

    Returns ``(revision, replayed, correction_count)``.
    """
    project = await get_owned_project(session, project_id=project_id, user_id=user_id)

    if operation_id:
        existing_stmt = select(EditRevisionModel).where(
            EditRevisionModel.project_id == project_id,
            EditRevisionModel.operation_id == operation_id,
        )
        existing = (await session.execute(existing_stmt)).scalar_one_or_none()
        if existing is not None:
            return existing, True, 0

    if base_revision_id is not None and project.latest_revision_id != base_revision_id:
        raise EditRevisionConflictError(
            f"Stale base_revision_id {base_revision_id!r}; latest is {project.latest_revision_id!r}"
        )

    errors = validate_edit_document(document)
    if errors:
        raise EditValidationError(errors)

    prev_doc: dict[str, Any] | None = None
    if project.latest_revision_id:
        prev_rev = await session.get(EditRevisionModel, project.latest_revision_id)
        if prev_rev is not None:
            prev_doc = json.loads(prev_rev.document_json)

    doc_dict = dict(document)
    doc_hash = document_hash(doc_dict) or ""
    next_number = int(project.latest_revision_number or 0) + 1
    revision = EditRevisionModel(
        id=str(uuid.uuid4()),
        project_id=project.id,
        user_id=user_id,
        revision_number=next_number,
        parent_revision_id=project.latest_revision_id,
        operation_id=operation_id,
        doc_hash=doc_hash,
        schema_version=_schema_version(doc_dict),
        document_json=json.dumps(doc_dict, sort_keys=True, ensure_ascii=False),
        actor=actor,
    )
    session.add(revision)
    project.latest_revision_id = revision.id
    project.latest_revision_number = next_number
    await session.commit()
    await session.refresh(revision)

    correction_count = 0
    if prev_doc is not None:
        events = await record_document_diff(
            session,
            user_id=user_id,
            clip_id=project.clip_id,
            before=prev_doc,
            after=doc_dict,
            actor=actor,
            model_id=model_id,
            run_id=run_id,
        )
        correction_count = len(events)

    return revision, False, correction_count


async def ingest_revision_sidecar(
    session: AsyncSession,
    *,
    project_id: str,
    revision_id: str,
    user_id: str,
    sidecar: Mapping[str, Any],
) -> tuple[bool, dict[str, Any], EditRevisionModel]:
    """Validate a renderer sidecar against an owned revision and persist the verdict."""
    rev = await get_revision(
        session, project_id=project_id, revision_id=revision_id, user_id=user_id
    )
    document = json.loads(rev.document_json)
    passed, _errors, report = validate_sidecar_payload(
        sidecar,
        document=document,
        expected_doc_hash=rev.doc_hash,
    )
    rev.sidecar_json = json.dumps(dict(sidecar), sort_keys=True, ensure_ascii=False)
    rev.qc_verdict = str(report.get("verdict") or "FAIL")
    rev.qc_report_json = json.dumps(report, sort_keys=True, ensure_ascii=False)
    await session.commit()
    await session.refresh(rev)
    return passed, report, rev


async def apply_project_patch(
    session: AsyncSession,
    *,
    project_id: str,
    user_id: str,
    op: Mapping[str, Any],
    base_revision_id: str,
    operation_id: str,
    actor: str = "user",
) -> tuple[EditRevisionModel, bool, int, dict[str, str]]:
    """Apply a scoped patch to an owned project with lock protection and retry deduplication."""
    from .edit_patches import apply_scoped_patch

    project = await get_owned_project(session, project_id=project_id, user_id=user_id)

    existing_stmt = select(EditRevisionModel).where(
        EditRevisionModel.project_id == project_id,
        EditRevisionModel.operation_id == operation_id,
    )
    existing = (await session.execute(existing_stmt)).scalar_one_or_none()
    if existing is not None:
        from .edit_patches import scene_hashes

        return existing, True, 0, scene_hashes(json.loads(existing.document_json))

    if project.latest_revision_id != base_revision_id:
        raise EditRevisionConflictError(
            f"Stale base_revision_id {base_revision_id!r}; latest is {project.latest_revision_id!r}"
        )

    base_rev = await get_revision(
        session, project_id=project_id, revision_id=base_revision_id, user_id=user_id
    )
    base_doc = json.loads(base_rev.document_json)
    patched_doc, hashes = apply_scoped_patch(base_doc, op)
    rev, replayed, corr_count = await commit_revision(
        session,
        project_id=project_id,
        user_id=user_id,
        document=patched_doc,
        base_revision_id=base_revision_id,
        operation_id=operation_id,
        actor=actor,
    )
    return rev, replayed, corr_count, hashes


async def undo_revision(
    session: AsyncSession,
    *,
    project_id: str,
    user_id: str,
    base_revision_id: str,
    operation_id: str,
    target_revision_id: str | None = None,
) -> tuple[EditRevisionModel, bool]:
    """Revert an owned project to its parent (or ``target_revision_id``) as a new revision."""
    project = await get_owned_project(session, project_id=project_id, user_id=user_id)

    existing_stmt = select(EditRevisionModel).where(
        EditRevisionModel.project_id == project_id,
        EditRevisionModel.operation_id == operation_id,
    )
    existing = (await session.execute(existing_stmt)).scalar_one_or_none()
    if existing is not None:
        return existing, True

    if project.latest_revision_id != base_revision_id:
        raise EditRevisionConflictError(
            f"Stale base_revision_id {base_revision_id!r}; latest is {project.latest_revision_id!r}"
        )

    current_rev = await get_revision(
        session, project_id=project_id, revision_id=base_revision_id, user_id=user_id
    )
    restore_id = target_revision_id or current_rev.parent_revision_id
    if not restore_id:
        raise EditProjectNotFoundError("No prior revision available to undo")

    restore_rev = await get_revision(
        session, project_id=project_id, revision_id=restore_id, user_id=user_id
    )
    restore_doc = json.loads(restore_rev.document_json)
    rev, replayed, _ = await commit_revision(
        session,
        project_id=project_id,
        user_id=user_id,
        document=restore_doc,
        base_revision_id=base_revision_id,
        operation_id=operation_id,
        actor="user",
    )
    return rev, replayed
