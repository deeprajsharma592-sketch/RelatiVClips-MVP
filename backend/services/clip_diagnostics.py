"""Bounded, PII-free per-slot diagnostics for one processing job.

Why a file: clip selection, downloading, translation, rendering and QA all run
inside the killable render child process, and several of them run on worker
threads. Those threads must never open a database connection, hold a lease or
wait on the child's event loop just to explain what went wrong with one slot.
The child already talks to its supervisor through ``RELATIV_JOB_DIR`` (``step``
and ``result.json``), so diagnostics use the same channel: append one JSON
object per line to ``diagnostics.jsonl`` from any thread, and let the
supervisor drain that file and persist a bounded summary in
``TaskModel.job_payload["diagnostics"]`` while it still holds the lease.

Everything that reaches the database is an allowlisted stage plus an
allowlisted, normalised reason code. Free text (exception messages, URLs,
transcript snippets, user titles) is dropped rather than truncated, so the
summary can never carry customer content into an operator view.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import threading

FILENAME = "diagnostics.jsonl"
CAP_EVENTS = 16
CAP_PER_SLOT = 4
MAX_REASON = 40
MAX_BYTES = 64 * 1024
MAX_SLOTS = 64
JOB_SLOT = -1

STAGES = ("selection", "download", "translation", "render", "qa", "storage", "dedupe", "take")

STAGE_ALIASES = {
    "selection": "selection",
    "select": "selection",
    "moments": "selection",
    "take": "take",
    "takes": "take",
    "download": "download",
    "downloads": "download",
    "fetch": "download",
    "translation": "translation",
    "translate": "translation",
    "captions": "translation",
    "render": "render",
    "rendering": "render",
    "qa": "qa",
    "quality": "qa",
    "validation": "qa",
    "storage": "storage",
    "upload": "storage",
    "publish": "storage",
    "delivery": "storage",
    "dedupe": "dedupe",
    "deduplication": "dedupe",
    "duplicate": "dedupe",
}

# Codes shared by every stage. These describe the outcome, not the cause.
COMMON_REASONS = frozenset({
    "UNKNOWN",
    "EXCEPTION",
    "CANCELLED",
    "TIMEOUT",
    "RETRY",
    "UNAVAILABLE",
    "UNAUTHORIZED",
})

STAGE_REASONS = {
    "selection": frozenset({
        "NO_CANDIDATES", "NO_MOMENTS", "NO_SPEECH", "NO_VISUAL_MOMENTS",
        "STORY_SELECTION_FAILED", "NO_COMPLETE_STORIES", "VISUAL_GATE_REJECTED",
        "COPYRIGHT_REJECTED", "LLM_UNAVAILABLE", "SOURCE_TOO_LONG",
        "RANGE_TOO_SHORT", "DURATION_UNAVAILABLE", "SOURCE_EMPTY",
    }),
    "download": frozenset({
        "DOWNLOAD_FAILED", "DOWNLOAD_UNAVAILABLE", "SEGMENT_UNAVAILABLE",
        "MEDIA_MISSING", "VIDEO_UNAVAILABLE", "SOURCE_TOO_LONG",
        "RANGE_TOO_SHORT", "YOUTUBE_AUTH_EXPIRED", "YOUTUBE_MEDIA_FORBIDDEN",
        "YOUTUBE_FORMAT_UNAVAILABLE", "RATE_LIMITED",
    }),
    "translation": frozenset({
        "CAPTION_TRANSLATION_UNAVAILABLE", "TRANSLATION_FAILED",
        "LANGUAGE_UNSUPPORTED", "TRANSCRIPT_MISSING",
    }),
    "render": frozenset({
        "DOWNLOAD_UNAVAILABLE", "MEDIA_MISSING", "CRITIC_REJECTED",
        "RENDER_DROPPED", "RENDER_FAILED", "ZERO_CLIPS", "NO_VISUAL_MOMENTS",
        "GPU_RENDER_UNAVAILABLE", "RENDER_TIMEOUT", "CAPTION_LANGUAGE_ERROR",
        "ENCODER_UNAVAILABLE", "SOURCE_TOO_SHORT", "AUDIO_MISSING",
    }),
    "qa": frozenset({
        "QC_FAILED", "CRITIC_REJECTED", "DURATION_MISMATCH", "BLACK_FRAMES",
        "FROZEN_FRAMES", "AUDIO_MISSING", "CAPTION_MISMATCH", "NO_VISUAL_MOMENTS",
    }),
    "storage": frozenset({
        "STAGE_FAILED", "UPLOAD_FAILED", "PUBLISH_FAILED", "STORAGE_UNAVAILABLE",
        "STORAGE_KEY_MISSING", "R2_UNAVAILABLE", "DELETE_FAILED",
        "SIGNATURE_FAILED",
    }),
    "dedupe": frozenset({
        "DUPLICATE_CLIP", "NEAR_DUPLICATE", "SOURCE_OVERLAP", "DUPLICATE_SLOT",
        "SLOT_COLLISION",
    }),
    "take": frozenset({
        "TAKE_NO_GROUPS", "TAKE_LLM_FALLBACK", "TAKE_LLM_INVALID",
        "TAKE_AUDIO_FALLBACK", "TAKE_VISUAL_FALLBACK", "TAKE_V2_EXCEPTION",
        "TAKE_ALL_INCOMPLETE", "TAKE_KEEP_ALL",
    }),
}

_LOCK = threading.Lock()
_STATE: dict[str, dict] = {}


def path_for(directory) -> Path:
    """Return the diagnostics file a render child appends to."""
    return Path(directory) / FILENAME


def normalize_stage(stage) -> str | None:
    if not isinstance(stage, str):
        return None
    return STAGE_ALIASES.get(stage.strip().lower())


def normalize_reason(stage: str, reason) -> str | None:
    """Return an allowlisted code, or ``None`` so free text never persists."""
    if not isinstance(reason, str):
        return None
    # Everything after the first colon is detail: exception messages, URLs,
    # clip text. Only the leading token can ever be a recognised code.
    token = reason.strip().split(":", 1)[0]
    token = re.sub(r"[^A-Za-z0-9]+", "_", token).strip("_").upper()[:MAX_REASON]
    if not token:
        return None
    if token in COMMON_REASONS or token in STAGE_REASONS.get(stage, frozenset()):
        return token
    return None


def sanitize_event(item) -> dict | None:
    """Coerce anything into ``{slot, stage, reason}`` or reject it."""
    if not isinstance(item, dict):
        return None
    slot = item.get("slot", JOB_SLOT)
    if type(slot) is not int or not -1 <= slot < MAX_SLOTS:
        return None
    stage = normalize_stage(item.get("stage"))
    if stage is None:
        return None
    reason = normalize_reason(stage, item.get("reason"))
    if reason is None:
        return None
    return {"slot": slot, "stage": stage, "reason": reason}


def _cap_per_slot(rows: list[dict]) -> list[dict]:
    remaining = {slot: CAP_PER_SLOT for slot in {row["slot"] for row in rows}}
    kept: list[dict] = []
    for row in reversed(rows):
        if remaining.get(row["slot"], 0) <= 0:
            continue
        remaining[row["slot"]] -= 1
        kept.append(row)
    kept.reverse()
    return kept


def _rows(value) -> list:
    """Accept a payload value that may be missing, corrupt or not a list."""
    try:
        return list(value or ())
    except TypeError:
        return []


def merge(existing, events) -> list[dict]:
    """Sanitize, dedupe and bound diagnostics; newest entries win when full."""
    rows: list[dict] = []
    seen: set[tuple[int, str, str]] = set()
    for item in [*_rows(existing), *_rows(events)]:
        event = sanitize_event(item)
        if event is None:
            continue
        key = (event["slot"], event["stage"], event["reason"])
        if key in seen:
            continue
        seen.add(key)
        rows.append(event)
    return _cap_per_slot(rows)[-CAP_EVENTS:]


def summarize(rows) -> list[dict]:
    """Re-sanitize stored rows before they reach an operator surface."""
    return merge((), rows)


def _job_directory() -> str | None:
    directory = (os.getenv("RELATIV_JOB_DIR") or "").strip()
    if not directory or not os.path.isdir(directory):
        return None
    return directory


def record(slot: int, stage: str, reason: str) -> bool:
    """Append one bounded diagnostic from any thread. Never raises."""
    try:
        directory = _job_directory()
        if directory is None:
            return False
        event = sanitize_event({"slot": slot, "stage": stage, "reason": reason})
        if event is None:
            return False
        key = (event["slot"], event["stage"], event["reason"])
        path = path_for(directory)
        with _LOCK:
            state = _STATE.setdefault(directory, {"seen": set(), "per_slot": {}, "count": 0})
            if key in state["seen"] or state["count"] >= CAP_EVENTS:
                return False
            if state["per_slot"].get(event["slot"], 0) >= CAP_PER_SLOT:
                return False
            line = json.dumps(event, separators=(",", ":")) + "\n"
            try:
                with open(path, "a", encoding="utf-8") as handle:
                    handle.write(line)
            except OSError:
                return False
            state["seen"].add(key)
            state["per_slot"][event["slot"]] = state["per_slot"].get(event["slot"], 0) + 1
            state["count"] += 1
        return True
    except Exception:  # noqa: BLE001 - diagnostics must never fail a render
        return False


def record_many(events) -> int:
    """Record several ``(slot, stage, reason)`` triples; returns how many stuck."""
    written = 0
    for event in events or ():
        try:
            slot, stage, reason = event
        except (TypeError, ValueError):
            continue
        written += 1 if record(slot, stage, reason) else 0
    return written


def drain(path, offset: int = 0) -> tuple[list[dict], int]:
    """Read complete new lines from ``offset``; returns events and next offset."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return [], offset
    if offset < 0 or offset >= len(data):
        return [], offset
    chunk = data[offset:offset + MAX_BYTES]
    end = chunk.rfind(b"\n")
    if end < 0:
        return [], offset
    events: list[dict] = []
    for line in chunk[:end + 1].splitlines()[:CAP_EVENTS]:
        try:
            item = json.loads(line)
        except (ValueError, TypeError):
            continue
        event = sanitize_event(item)
        if event is not None:
            events.append(event)
    return events, offset + end + 1


class Reader:
    """Track how much of one job's diagnostics file the supervisor has read."""

    def __init__(self, directory):
        self.path = path_for(directory)
        self.offset = 0

    def drain(self) -> list[dict]:
        events, self.offset = drain(self.path, self.offset)
        return events
