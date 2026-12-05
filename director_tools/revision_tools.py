"""Revision tools: read, patch and validate an ``EditDocumentV2``.

Patch paths use the same ``$``-path syntax the validator emits, so a repair
turn is mechanical: take each message's path and set it.

    $.audio_cues[1].t0: 0.0333 is not on the 30fps frame grid ...
      -> {"op": "set", "path": "$.audio_cues[1].t0", "value": 0.03333333333333333}
"""

from __future__ import annotations

import copy
import re
from typing import Any, Mapping

from schemas.edit import validate_edit_document


# --------------------------------------------------------------------------- #
# $-path parsing (mirrors schemas.edit's validator message format)
# --------------------------------------------------------------------------- #

_SEGMENT_KEY = re.compile(r"\.(?P<name>[A-Za-z_][A-Za-z0-9_]*)")
_SEGMENT_BRACKET_KEY = re.compile(r"\[\s*['\"](?P<name>[^'\"]+)['\"]\s*\]")
_SEGMENT_INDEX = re.compile(r"\[\s*(?P<index>-?\d+)\s*\]")


def parse_path(path: str) -> list[tuple[str, Any]]:
    """Parse a ``$``-path into segments: ``("key", name)`` or ``("index", int)``."""
    text = str(path or "").strip()
    if not text.startswith("$"):
        raise ValueError(f"path must start with '$' (got {text!r})")
    rest = text[1:]
    segments: list[tuple[str, Any]] = []
    position = 0
    while position < len(rest):
        match = _SEGMENT_KEY.match(rest, position)
        if match:
            segments.append(("key", match.group("name")))
            position = match.end()
            continue
        match = _SEGMENT_BRACKET_KEY.match(rest, position)
        if match:
            segments.append(("key", match.group("name")))
            position = match.end()
            continue
        match = _SEGMENT_INDEX.match(rest, position)
        if match:
            segments.append(("index", int(match.group("index"))))
            position = match.end()
            continue
        raise ValueError(f"cannot parse path at {rest[position:]!r} (in {text!r})")
    return segments


def read_path(document: Mapping[str, Any], path: str) -> Any:
    """Return the value at a ``$``-path; raises ``KeyError``/``IndexError``/``ValueError``."""
    value: Any = document
    for kind, segment in parse_path(path):
        if kind == "key":
            if not isinstance(value, Mapping) or segment not in value:
                raise KeyError(f"$.{segment}: key not found at {type(value).__name__}")
            value = value[segment]
        else:
            if not isinstance(value, list):
                raise TypeError(f"expected a list to index with [{segment}], got {type(value).__name__}")
            value = value[segment]  # IndexError propagates for out-of-range
    return value


# --------------------------------------------------------------------------- #
# validation feedback
# --------------------------------------------------------------------------- #


def validation_feedback(document: Mapping[str, Any]) -> list[str]:
    """Path-precise validation errors for a document (empty list when valid)."""
    try:
        return list(validate_edit_document(document))
    except Exception as error:  # a feedback failure must never fail the tool
        return [f"validation itself failed: {error}"]


# --------------------------------------------------------------------------- #
# Tools
# --------------------------------------------------------------------------- #


def validate_document(document: Mapping[str, Any]) -> dict[str, Any]:
    """Validate an edit document; returns the repair-ready error list."""
    errors = validation_feedback(document)
    return {"ok": not errors, "errors": errors, "error_count": len(errors)}


def read_document(document: Mapping[str, Any], *, path: str = "$") -> dict[str, Any]:
    """Read the document (or the value at a ``$``-path) as JSON."""
    try:
        value = read_path(document, path)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        return {"ok": False, "error": f"{path}: {exc}"}
    return {"ok": True, "path": path, "value": value}


def apply_patch(document: Mapping[str, Any], ops: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Apply a list of JSON patch ops addressed by ``$``-paths.

    Ops: ``{"op": "set", "path", "value"}`` (index == list length appends),
    ``{"op": "append", "path", "value"}`` (path must address a list), and
    ``{"op": "remove", "path"}``. The input document is never mutated.
    """
    doc = copy.deepcopy(dict(document))
    applied: list[dict[str, Any]] = []
    for position, op in enumerate(ops or []):
        if not isinstance(op, Mapping):
            return {"ok": False, "error": f"ops[{position}] must be an object"}
        verb = str(op.get("op") or "").strip()
        path = str(op.get("path") or "").strip()
        try:
            segments = parse_path(path)
        except ValueError as exc:
            return {"ok": False, "error": f"ops[{position}]: {exc}"}
        if not segments:
            return {"ok": False, "error": f"ops[{position}]: '$' alone cannot be patched"}

        try:
            parent = _walk_parent(doc, segments)
            kind, last = segments[-1]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            return {"ok": False, "error": f"ops[{position}]: {path}: {exc}"}

        if verb == "set":
            if "value" not in op:
                return {"ok": False, "error": f"ops[{position}]: set needs a 'value'"}
            if kind == "key":
                if not isinstance(parent, dict):
                    return {"ok": False, "error": f"ops[{position}]: {path}: parent is not an object"}
                parent[last] = copy.deepcopy(op["value"])
            else:
                if not isinstance(parent, list):
                    return {"ok": False, "error": f"ops[{position}]: {path}: parent is not an array"}
                if last == len(parent):
                    parent.append(copy.deepcopy(op["value"]))
                elif 0 <= last < len(parent):
                    parent[last] = copy.deepcopy(op["value"])
                else:
                    return {
                        "ok": False,
                        "error": f"ops[{position}]: {path}: index {last} out of range (list has {len(parent)} items); "
                        "only existing indexes or one-past-the-end (append) are settable",
                    }
        elif verb == "append":
            if "value" not in op:
                return {"ok": False, "error": f"ops[{position}]: append needs a 'value'"}
            try:
                target = read_path(doc, path)
            except (KeyError, IndexError, TypeError) as exc:
                return {"ok": False, "error": f"ops[{position}]: {path}: {exc}"}
            if not isinstance(target, list):
                return {"ok": False, "error": f"ops[{position}]: {path}: not an array"}
            target.append(copy.deepcopy(op["value"]))
        elif verb == "remove":
            if isinstance(parent, dict) and kind == "key":
                if last not in parent:
                    return {"ok": False, "error": f"ops[{position}]: {path}: key not found"}
                del parent[last]
            elif isinstance(parent, list) and kind == "index":
                if not -len(parent) <= last < len(parent):
                    return {"ok": False, "error": f"ops[{position}]: {path}: index {last} out of range"}
                del parent[last]
            else:
                return {"ok": False, "error": f"ops[{position}]: {path}: parent is not settable"}
        else:
            return {
                "ok": False,
                "error": f"ops[{position}]: op must be set, append or remove (got {verb!r})",
            }
        applied.append({"op": verb, "path": path})

    errors = validation_feedback(doc)
    return {
        "ok": True,
        "document": doc,
        "applied": applied,
        "validation_errors": errors,
    }


def _walk_parent(document: dict[str, Any], segments: list[tuple[str, Any]]) -> Any:
    value: Any = document
    for kind, segment in segments[:-1]:
        if kind == "key":
            if not isinstance(value, dict):
                raise KeyError(f"expected an object at '{segment}'")
            value = value[segment]
        else:
            if not isinstance(value, list):
                raise TypeError(f"expected an array at index {segment}")
            value = value[segment]
    return value
