"""Wave 4 (D4) owner-scoped preferences, Look reuse, reference style, and sound cues."""

from __future__ import annotations

import copy
import json
from typing import Any, Mapping, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import EditPreferenceModel


def build_look_snapshot(
    document: Mapping[str, Any],
    *,
    look_version: str = "1.0.0",
    name: str = "Custom Look",
) -> dict[str, Any]:
    """Extract content-free Look parameters from an approved document.

    Never copies transcript words, source paths, clip IDs, asset IDs, or
    numeric claims—only reusable visual/timing preferences.
    """
    captions = document.get("captions") or []
    first_cap = captions[0] if captions and isinstance(captions[0], Mapping) else {}
    meta = document.get("meta") if isinstance(document.get("meta"), Mapping) else {}
    overrides = meta.get("style_overrides") if isinstance(meta.get("style_overrides"), Mapping) else {}

    return {
        "look_version": look_version,
        "name": str(name or "Custom Look")[:80],
        "style": document.get("style") or "hormozi",
        "caption_anim": first_cap.get("anim") or "pop",
        "caption_y_pct": first_cap.get("y_pct"),
        "motion_density": str(overrides.get("motion_density") or "balanced"),
        "sfx_lufs": float(overrides.get("sfx_lufs") if overrides.get("sfx_lufs") is not None else -18.0),
        "brand_accent": overrides.get("brand_accent"),
    }


def apply_look_to_document(
    document: Mapping[str, Any],
    look: Mapping[str, Any],
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Apply a saved Look snapshot to a new document without altering its content.

    By default application is additive (fills only unset appearance fields) so
    an explicit creator choice wins. Pass ``overwrite=True`` when the creator
    explicitly reuses a saved Look on a new upload.
    """
    doc = copy.deepcopy(dict(document))
    if look.get("style") and (overwrite or doc.get("style") is None):
        doc["style"] = look["style"]

    for cap in doc.get("captions") or []:
        if isinstance(cap, dict):
            if look.get("caption_anim") and (overwrite or not cap.get("anim")):
                cap["anim"] = look["caption_anim"]
            if look.get("caption_y_pct") is not None and (overwrite or cap.get("y_pct") is None):
                cap["y_pct"] = float(look["caption_y_pct"])

    meta = dict(doc.get("meta") or {})
    overrides = dict(meta.get("style_overrides") or {})
    if look.get("motion_density"):
        if overwrite:
            overrides["motion_density"] = look["motion_density"]
        else:
            overrides.setdefault("motion_density", look["motion_density"])
    if look.get("sfx_lufs") is not None:
        if overwrite:
            overrides["sfx_lufs"] = float(look["sfx_lufs"])
        else:
            overrides.setdefault("sfx_lufs", float(look["sfx_lufs"]))
    if look.get("brand_accent"):
        if overwrite:
            overrides["brand_accent"] = look["brand_accent"]
        else:
            overrides.setdefault("brand_accent", look["brand_accent"])
    meta["style_overrides"] = overrides
    meta["look_version"] = str(look.get("look_version") or "1.0.0")
    doc["meta"] = meta
    return doc


def derive_reference_style(reference: Mapping[str, Any] | None) -> dict[str, Any]:
    """Normalise reference-derived style parameters into safe bounded values."""
    if not isinstance(reference, Mapping):
        return {"motion_density": "balanced", "caption_y_pct": 78.0, "pacing_ms": 450}
    y_pct = float(reference.get("caption_y_pct") or 78.0)
    y_pct = max(55.0, min(88.0, y_pct))
    pacing = int(reference.get("pacing_ms") or 450)
    pacing = max(200, min(1500, pacing))
    density = str(reference.get("motion_density") or "balanced")
    if density not in {"quiet", "balanced", "illustrated"}:
        density = "balanced"
    return {
        "motion_density": density,
        "caption_y_pct": y_pct,
        "pacing_ms": pacing,
    }


def derive_sound_cues(
    approved_events: Sequence[Mapping[str, Any]],
    *,
    fps: int = 30,
    lufs: float = -18.0,
    quiet: bool = False,
) -> list[dict[str, Any]]:
    """Generate frame-aligned sound cues from approved graphic/reveal events."""
    if quiet:
        return []
    clamped_lufs = max(-40.0, min(-12.0, float(lufs)))
    cues: list[dict[str, Any]] = []
    seen_frames: set[int] = set()
    for idx, event in enumerate(approved_events):
        if not isinstance(event, Mapping):
            continue
        if event.get("kind") == "speaker":
            continue
        t0 = float(event.get("t0") or 0.0)
        frame = round(t0 * fps)
        if frame in seen_frames:
            continue
        seen_frames.add(frame)
        cues.append({
            "id": f"cue_{idx}",
            "sfx": "pop_reveal" if "stat" in str(event.get("spec_id") or "") else "whoosh_soft",
            "t": round(frame / fps, 6),
            "lufs": clamped_lufs,
        })
    return cues

# --------------------------------------------------------------------------- #
# Owner-scoped persistence (one row per creator)
# --------------------------------------------------------------------------- #


class EditPreferenceError(ValueError):
    """Raised when a preference payload is structurally invalid."""


def _decode(raw: str | None) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError):
        return None


async def _get_row(
    session: AsyncSession, *, user_id: str, create: bool = False
) -> EditPreferenceModel | None:
    result = await session.execute(
        select(EditPreferenceModel).where(EditPreferenceModel.user_id == str(user_id))
    )
    row = result.scalar_one_or_none()
    if row is None and create:
        row = EditPreferenceModel(user_id=str(user_id))
        session.add(row)
        await session.flush()
    return row


def preferences_payload(row: EditPreferenceModel | None) -> dict[str, Any]:
    """Safe public view of a creator's stored preferences."""
    if row is None:
        return {"look": None, "reference_style": None, "sound_cues": None, "updated_at": None}
    return {
        "look": _decode(row.look_json),
        "reference_style": _decode(row.reference_style_json),
        "sound_cues": _decode(row.sound_cues_json),
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def load_preferences(session: AsyncSession, *, user_id: str) -> dict[str, Any]:
    row = await _get_row(session, user_id=user_id)
    return preferences_payload(row)


async def save_look_snapshot(
    session: AsyncSession,
    *,
    user_id: str,
    document: Mapping[str, Any],
    name: str = "Custom Look",
    look_version: str = "1.0.0",
) -> dict[str, Any]:
    if not isinstance(document, Mapping):
        raise EditPreferenceError("document must be an object")
    look = build_look_snapshot(document, look_version=look_version, name=name)
    row = await _get_row(session, user_id=user_id, create=True)
    assert row is not None
    row.look_json = json.dumps(look, sort_keys=True, ensure_ascii=False)
    await session.commit()
    await session.refresh(row)
    return look


async def apply_saved_look(
    session: AsyncSession,
    *,
    user_id: str,
    document: Mapping[str, Any],
) -> tuple[dict[str, Any], bool]:
    row = await _get_row(session, user_id=user_id)
    look = _decode(row.look_json) if row is not None else None
    if not isinstance(look, Mapping):
        return copy.deepcopy(dict(document)), False
    return apply_look_to_document(document, look, overwrite=True), True


async def save_reference_style(
    session: AsyncSession,
    *,
    user_id: str,
    reference: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if reference is not None and not isinstance(reference, Mapping):
        raise EditPreferenceError("reference must be an object")
    style = derive_reference_style(reference)
    row = await _get_row(session, user_id=user_id, create=True)
    assert row is not None
    row.reference_style_json = json.dumps(style, sort_keys=True, ensure_ascii=False)
    await session.commit()
    await session.refresh(row)
    return style


async def save_sound_cues(
    session: AsyncSession,
    *,
    user_id: str,
    events: Sequence[Mapping[str, Any]],
    fps: int = 30,
    lufs: float = -18.0,
    quiet: bool = False,
) -> dict[str, Any]:
    if not isinstance(events, Sequence) or isinstance(events, (str, bytes)):
        raise EditPreferenceError("events must be an array")
    clean_events = [dict(item) for item in events if isinstance(item, Mapping)][:200]
    cues = derive_sound_cues(clean_events, fps=int(fps), lufs=float(lufs), quiet=bool(quiet))
    payload = {
        "fps": int(fps),
        "lufs": float(lufs),
        "quiet": bool(quiet),
        "cues": cues,
    }
    row = await _get_row(session, user_id=user_id, create=True)
    assert row is not None
    row.sound_cues_json = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    await session.commit()
    await session.refresh(row)
    return payload
