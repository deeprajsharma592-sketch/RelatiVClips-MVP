"""Wave 3 (D3) scoped patch engine, lock protection, scene-hash preservation, and analytics hygiene."""

from __future__ import annotations

import copy
import re
from typing import Any, Mapping, Sequence

from schemas.edit_hash import sha256_json

_SIGNED_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_RAW_TEXT_KEYS = frozenset({"text", "transcript", "words", "w", "raw_text", "caption_text"})


class InvalidPatchTargetError(ValueError):
    """Raised when a patch targets a nonexistent scene, caption, or node ID."""


class LockedTargetError(PermissionError):
    """Raised when a patch attempts to modify a locked target without explicit unlock."""


def _locked_targets(document: Mapping[str, Any]) -> set[str]:
    meta = document.get("meta")
    if not isinstance(meta, Mapping):
        return set()
    locks = meta.get("locks")
    if locks is None and isinstance(meta.get("style_overrides"), Mapping):
        locks = meta["style_overrides"].get("locks")
    if isinstance(locks, list):
        return {str(item) for item in locks if item}
    if isinstance(locks, Mapping):
        return {str(k) for k, v in locks.items() if v}
    return set()


def _set_locked_targets(document: dict[str, Any], locked: set[str]) -> None:
    meta = dict(document.get("meta") or {})
    overrides = dict(meta.get("style_overrides") or {})
    overrides["locks"] = sorted(locked)
    meta["style_overrides"] = overrides
    document["meta"] = meta


def scene_hashes(document: Mapping[str, Any]) -> dict[str, str]:
    """Compute stable SHA-256 hashes per scene/caption/layout target for invariance checks."""
    hashes: dict[str, str] = {}
    for idx, cap in enumerate(document.get("captions") or []):
        hashes[f"captions[{idx}]"] = sha256_json(cap)
    for idx, seg in enumerate(document.get("layout_segments") or []):
        hashes[f"layout_segments[{idx}]"] = sha256_json(seg)
    for idx, node in enumerate(document.get("scene") or []):
        node_id = str(node.get("id") or f"scene[{idx}]") if isinstance(node, Mapping) else f"scene[{idx}]"
        hashes[node_id] = sha256_json(node)
    return hashes


def _resolve_target(document: dict[str, Any], target_id: str) -> tuple[str, int, dict[str, Any]]:
    """Locate ``target_id`` in captions, layout_segments, or V2 scene nodes."""
    cap_match = re.fullmatch(r"captions\[(\d+)\]", target_id)
    if cap_match:
        idx = int(cap_match.group(1))
        caps = document.get("captions") or []
        if 0 <= idx < len(caps):
            return "captions", idx, caps[idx]
        raise InvalidPatchTargetError(f"Unknown caption target: {target_id}")

    seg_match = re.fullmatch(r"layout_segments\[(\d+)\]", target_id)
    if seg_match:
        idx = int(seg_match.group(1))
        segs = document.get("layout_segments") or []
        if 0 <= idx < len(segs):
            return "layout_segments", idx, segs[idx]
        raise InvalidPatchTargetError(f"Unknown layout_segment target: {target_id}")

    scene_nodes = document.get("scene") or []
    for idx, node in enumerate(scene_nodes):
        if isinstance(node, Mapping) and str(node.get("id") or "") == target_id:
            return "scene", idx, node

    raise InvalidPatchTargetError(f"Unknown patch target: {target_id}")


def translate_conversational_patch(
    prompt: str,
    document: Mapping[str, Any],
    *,
    target_id: str | None = None,
) -> dict[str, Any]:
    """Translate a conversational edit request into a deterministic scoped operation."""
    text = (prompt or "").strip()
    lower = text.lower()
    resolved_target = target_id
    if not resolved_target:
        if "second" in lower and len(document.get("scene") or []) >= 2:
            resolved_target = str(document["scene"][1].get("id") or "captions[0]")
        elif document.get("scene"):
            resolved_target = str(document["scene"][0].get("id") or "captions[0]")
        else:
            resolved_target = "captions[0]"

    if "unlock" in lower:
        return {"kind": "unlock_target", "target_id": resolved_target, "params": {}}
    if "lock" in lower:
        return {"kind": "lock_target", "target_id": resolved_target, "params": {}}
    if "simplify" in lower or "speaker" in lower or "remove graphic" in lower:
        return {"kind": "simplify_to_speaker", "target_id": resolved_target, "params": {}}
    y_match = re.search(r"(?:y|position)\s*(?:to|=)?\s*(\d{1,2}(?:\.\d+)?)", lower)
    if "caption" in lower or "move" in lower or y_match:
        y_pct = float(y_match.group(1)) if y_match else 82.0
        return {"kind": "move_caption", "target_id": resolved_target, "params": {"y_pct": y_pct}}
    return {"kind": "update_node", "target_id": resolved_target, "params": {"note": text[:120]}}


def apply_scoped_patch(
    document: Mapping[str, Any],
    op: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, str]]:
    """Apply one scoped patch operation, enforcing target validity and locks."""
    doc = copy.deepcopy(dict(document))
    kind = str(op.get("kind") or "")
    target_id = str(op.get("target_id") or "")
    if not target_id:
        raise InvalidPatchTargetError("Patch operation requires target_id")

    bucket, idx, target_obj = _resolve_target(doc, target_id)
    locked = _locked_targets(doc)

    if kind == "lock_target":
        locked.add(target_id)
        _set_locked_targets(doc, locked)
        return doc, scene_hashes(doc)

    if kind == "unlock_target":
        locked.discard(target_id)
        _set_locked_targets(doc, locked)
        return doc, scene_hashes(doc)

    if target_id in locked and not bool(op.get("unlock")):
        raise LockedTargetError(f"Target {target_id!r} is locked; explicit unlock required")

    params = dict(op.get("params") or {})
    if kind == "move_caption" and bucket == "captions":
        if "y_pct" in params:
            target_obj["y_pct"] = float(params["y_pct"])
    elif kind == "simplify_to_speaker":
        if bucket == "scene":
            target_obj["kind"] = "speaker"
            target_obj.pop("spec_id", None)
        elif bucket == "captions":
            target_obj["anim"] = "pop"
    elif kind == "replace_graphic" and bucket == "scene":
        if "spec_id" in params:
            target_obj["spec_id"] = str(params["spec_id"])
    elif kind == "update_node":
        for k, v in params.items():
            if k not in {"id", "t0", "t1"}:
                target_obj[k] = v
    else:
        raise InvalidPatchTargetError(f"Unsupported patch kind {kind!r} for {bucket}")

    doc[bucket][idx] = target_obj
    return doc, scene_hashes(doc)


def _scrub_value(val: Any) -> Any:
    if isinstance(val, str):
        return _SIGNED_URL_RE.sub("[redacted-url]", val)
    if isinstance(val, Mapping):
        cleaned: dict[str, Any] = {}
        for k, v in val.items():
            if str(k).lower() in _RAW_TEXT_KEYS:
                continue
            cleaned[str(k)] = _scrub_value(v)
        return cleaned
    if isinstance(val, Sequence) and not isinstance(val, (str, bytes)):
        return [_scrub_value(item) for item in val]
    return val


def sanitize_correction_analytics(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Strip raw transcript text and signed URLs from correction analytics payloads."""
    sanitized: list[dict[str, Any]] = []
    for ev in events:
        if isinstance(ev, Mapping):
            sanitized.append(_scrub_value(ev))
    return sanitized
