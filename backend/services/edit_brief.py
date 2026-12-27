"""Edit briefs: the creator's direction, stored for the five-user test.

A brief is deliberately tiny and boring: a prompt, a tier, an effort level,
and optional source/reference links. It is not an edit document and it never
contains geometry. The pipeline reads the sanitized direction; this store
keeps the product record so testers can reopen what they asked for.

Storage is an append-only JSONL file under ``TEMP_DIR`` rather than a new
table: the beta needs zero migrations, the file is easy to inspect, and a
lost brief must never break a render. When the beta graduates, move this to a
Postgres table behind the same function names.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit

from ..utils.config import TEMP_DIR
from .edit_access import EDIT_EFFORTS, resolve_tier

MAX_PROMPT_CHARS = 2000
MAX_URL_CHARS = 500
MAX_ID_CHARS = 120
MAX_LIST = 50
_FILE_NAME = "edit_briefs.jsonl"
_LOCK = threading.Lock()


class BriefValidationError(ValueError):
    """Raised with a human-readable reason the client can show verbatim."""


def _brief_path() -> Path:
    path = Path(TEMP_DIR) / _FILE_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _clean_id(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or len(cleaned) > MAX_ID_CHARS:
        return None
    if any(ord(char) < 32 or ord(char) == 127 for char in cleaned):
        return None
    return cleaned


def _clean_url(value: Any, *, field: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise BriefValidationError(f"{field} must be a link")
    candidate = value.strip()
    if len(candidate) > MAX_URL_CHARS:
        raise BriefValidationError(f"{field} is too long")
    parts = urlsplit(candidate)
    if parts.scheme != "https" or not parts.netloc:
        raise BriefValidationError(f"{field} must be a full https link")
    return candidate


def normalize_brief(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and shape one brief. Raises :class:`BriefValidationError`."""
    if not isinstance(payload, Mapping):
        raise BriefValidationError("brief must be an object")
    prompt = " ".join(str(payload.get("prompt") or "").split())
    if not prompt:
        raise BriefValidationError("Tell us what to make in a sentence or two.")
    if len(prompt) > MAX_PROMPT_CHARS:
        raise BriefValidationError(f"Keep the direction under {MAX_PROMPT_CHARS} characters.")

    effort = str(payload.get("effort") or "medium").strip().lower()
    if effort not in EDIT_EFFORTS:
        effort = "medium"

    reference_file = payload.get("reference_file")
    reference_name = None
    if isinstance(reference_file, Mapping):
        raw_name = reference_file.get("name")
        if isinstance(raw_name, str) and raw_name.strip():
            reference_name = raw_name.strip()[:160]

    return {
        "id": f"brief_{uuid.uuid4().hex[:12]}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "draft",
        "prompt": prompt,
        "tier": resolve_tier(str(payload.get("tier") or "")),
        "effort": effort,
        "source_url": _clean_url(payload.get("source_url"), field="source_url"),
        "reference_url": _clean_url(payload.get("reference_url"), field="reference_url"),
        "reference_name": reference_name,
        "project_id": _clean_id(payload.get("project_id")),
        "clip_id": _clean_id(payload.get("clip_id")),
    }


def append_brief(record: Mapping[str, Any]) -> None:
    line = json.dumps(dict(record), ensure_ascii=False, separators=(",", ":"))
    with _LOCK:
        with _brief_path().open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def list_briefs(user_id: str, *, limit: int = MAX_LIST) -> list[dict[str, Any]]:
    """Newest-first briefs for one user. Unreadable lines are skipped."""
    path = _brief_path()
    if not path.is_file():
        return []
    wanted = max(1, min(int(limit or 1), MAX_LIST))
    found: list[dict[str, Any]] = []
    with _LOCK:
        try:
            # Beta volumes are tiny; a full read keeps the code obvious and the
            # file bounded by the caller. Guard against an unexpected large file.
            if path.stat().st_size > 4 * 1024 * 1024:
                return []
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
    for line in reversed(lines):
        if len(found) >= wanted:
            break
        try:
            record = json.loads(line)
        except (ValueError, TypeError):
            continue
        if not isinstance(record, dict) or record.get("user_id") != user_id:
            continue
        record.pop("user_id", None)
        found.append(record)
    return found


__all__ = [
    "BriefValidationError",
    "MAX_PROMPT_CHARS",
    "append_brief",
    "list_briefs",
    "normalize_brief",
]
