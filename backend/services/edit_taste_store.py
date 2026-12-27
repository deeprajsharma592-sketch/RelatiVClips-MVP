"""Persistence for the Edit correction ledger and taste rules.

The pure logic lives in :mod:`backend.services.edit_taste`; this module only
moves rows in and out of Postgres and keeps the rule upsert deterministic.
Keeping the split means the diff/extract/apply transforms stay testable with no
database, and the storage layer stays thin enough to audit.

Charter rules that show up here (``docs/EDIT-PIVOT.md`` §2):

* Events are append-only. Nothing updates or deletes a correction row.
* A rule key is deterministic (creator + predicate), so re-extraction updates
  support rather than duplicating a preference.
* A creator may delete a rule. The ledger keeps its evidence; only the rule is
  removed, because a rule the user cannot reject is a rule they will not trust.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any, Iterable, Mapping, Sequence

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import EditCorrectionModel, EditTasteRuleModel
from .edit_taste import (
    DEFAULT_MIN_SUPPORT,
    document_diff_events,
    extract_rules,
    rule_to_json,
    rules_from_json,
)

# A beta creator cannot produce more useful history than this before the first
# extraction; cap the read so a runaway editor loop cannot exhaust memory.
MAX_EVENTS_FOR_EXTRACTION = 5000


def document_hash(document: Mapping[str, Any] | None) -> str | None:
    """Stable SHA-256 of a document, used to group events by saved version."""
    if not isinstance(document, Mapping):
        return None
    payload = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _event_model(
    event: Mapping[str, Any],
    *,
    user_id: str,
    clip_id: str,
    run_id: str | None = None,
    doc_hash_before: str | None = None,
    doc_hash_after: str | None = None,
) -> EditCorrectionModel:
    return EditCorrectionModel(
        user_id=user_id,
        clip_id=clip_id,
        run_id=event.get("run_id") or run_id,
        kind=str(event.get("kind") or ""),
        actor=str(event.get("actor") or "user"),
        model_id=event.get("model_id"),
        scene_ref=event.get("scene_ref") or None,
        before=event.get("before") or None,
        after=event.get("after") or None,
        t_on_timeline=float(event.get("t_on_timeline") or 0.0),
        doc_hash_before=event.get("doc_hash_before") or doc_hash_before,
        doc_hash_after=event.get("doc_hash_after") or doc_hash_after,
    )


async def record_events(
    session: AsyncSession,
    *,
    user_id: str,
    clip_id: str,
    events: Sequence[Mapping[str, Any]],
    run_id: str | None = None,
    doc_hash_before: str | None = None,
    doc_hash_after: str | None = None,
) -> list[EditCorrectionModel]:
    """Insert already-normalised events and return the rows."""
    rows = [
        _event_model(
            event,
            user_id=user_id,
            clip_id=clip_id,
            run_id=run_id,
            doc_hash_before=doc_hash_before,
            doc_hash_after=doc_hash_after,
        )
        for event in events
    ]
    if rows:
        session.add_all(rows)
        await session.commit()
    return rows


async def record_document_diff(
    session: AsyncSession,
    *,
    user_id: str,
    clip_id: str,
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    actor: str = "user",
    model_id: str | None = None,
    run_id: str | None = None,
) -> list[EditCorrectionModel]:
    """Diff two saved documents, normalise the events, and store them."""
    hash_before = document_hash(before)
    hash_after = document_hash(after)
    events = document_diff_events(
        before,
        after,
        creator_id=user_id,
        actor=actor,
        model_id=model_id,
        run_id=run_id,
        doc_hash_before=hash_before,
        doc_hash_after=hash_after,
    )
    return await record_events(
        session,
        user_id=user_id,
        clip_id=clip_id,
        events=events,
        run_id=run_id,
        doc_hash_before=hash_before,
        doc_hash_after=hash_after,
    )


async def list_events(
    session: AsyncSession,
    *,
    user_id: str,
    clip_id: str | None = None,
    limit: int = 100,
) -> list[EditCorrectionModel]:
    statement = select(EditCorrectionModel).where(EditCorrectionModel.user_id == user_id)
    if clip_id:
        statement = statement.where(EditCorrectionModel.clip_id == clip_id)
    statement = statement.order_by(EditCorrectionModel.created_at.desc()).limit(max(1, min(limit, 500)))
    result = await session.execute(statement)
    return list(result.scalars().all())


def row_to_event(row: EditCorrectionModel) -> dict[str, Any]:
    """The normalised event shape ``extract_rules`` and the API both read."""
    return {
        "run_id": row.run_id,
        "creator_id": row.user_id,
        "scene_ref": row.scene_ref or {},
        "kind": row.kind,
        "before": row.before,
        "after": row.after,
        "t_on_timeline": row.t_on_timeline,
        "actor": row.actor,
        "model_id": row.model_id,
        "doc_hash_before": row.doc_hash_before,
        "doc_hash_after": row.doc_hash_after,
    }


def row_to_payload(row: EditCorrectionModel) -> dict[str, Any]:
    """API view: the event plus its row id and creation time."""
    payload = row_to_event(row)
    payload["id"] = row.id
    payload["clip_id"] = row.clip_id
    payload["created_at"] = row.created_at.isoformat() if row.created_at else None
    return payload


def summarize_kinds(rows: Iterable[EditCorrectionModel]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.kind] = counts.get(row.kind, 0) + 1
    return dict(sorted(counts.items()))


async def load_rule_rows(session: AsyncSession, *, user_id: str) -> list[EditTasteRuleModel]:
    result = await session.execute(
        select(EditTasteRuleModel)
        .where(EditTasteRuleModel.user_id == user_id)
        .order_by(EditTasteRuleModel.support.desc(), EditTasteRuleModel.rule_key.asc())
    )
    return list(result.scalars().all())


async def load_rules(session: AsyncSession, *, user_id: str) -> list[dict[str, Any]]:
    """Decoded, validated rules. A corrupt row is skipped, never fatal."""
    rules: list[dict[str, Any]] = []
    for row in await load_rule_rows(session, user_id=user_id):
        try:
            rules.extend(rules_from_json(row.rule_json))
        except (ValueError, TypeError, json.JSONDecodeError):
            continue
    return rules


async def extract_and_upsert_rules(
    session: AsyncSession,
    *,
    user_id: str,
    min_support: int = DEFAULT_MIN_SUPPORT,
) -> list[dict[str, Any]]:
    """Re-derive rules from the ledger and upsert them by deterministic key."""
    result = await session.execute(
        select(EditCorrectionModel)
        .where(EditCorrectionModel.user_id == user_id)
        .order_by(EditCorrectionModel.created_at.asc())
        .limit(MAX_EVENTS_FOR_EXTRACTION)
    )
    events = [row_to_event(row) for row in result.scalars().all()]
    extracted = extract_rules(events, user_id, min_support=max(1, min(int(min_support), 20)))

    existing = {row.rule_key: row for row in await load_rule_rows(session, user_id=user_id)}
    now = datetime.utcnow()
    for rule in extracted:
        key = str(rule["id"])
        payload = rule_to_json(rule)
        kind = str(rule.get("predicate", {}).get("type") or "")[:40]
        row = existing.get(key)
        if row is None:
            session.add(
                EditTasteRuleModel(
                    user_id=user_id,
                    rule_key=key,
                    kind=kind,
                    support=int(rule.get("support") or 0),
                    version=str(rule.get("version") or ""),
                    rule_json=payload,
                    created_at=now,
                    updated_at=now,
                )
            )
        else:
            row.kind = kind
            row.support = int(rule.get("support") or 0)
            row.version = str(rule.get("version") or "")
            row.rule_json = payload
            row.updated_at = now
    await session.commit()
    return extracted


async def delete_rule(session: AsyncSession, *, user_id: str, rule_key: str) -> bool:
    """Remove one rule for its owner. The correction ledger is untouched."""
    result = await session.execute(
        delete(EditTasteRuleModel).where(
            EditTasteRuleModel.user_id == user_id,
            EditTasteRuleModel.rule_key == rule_key,
        )
    )
    await session.commit()
    return bool(result.rowcount)


__all__ = [
    "MAX_EVENTS_FOR_EXTRACTION",
    "delete_rule",
    "document_hash",
    "extract_and_upsert_rules",
    "list_events",
    "load_rule_rows",
    "load_rules",
    "record_document_diff",
    "record_events",
    "row_to_event",
    "row_to_payload",
    "summarize_kinds",
]
