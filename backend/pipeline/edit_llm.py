"""LLM -> validated ``EditDocument`` with a path-precise repair loop.

The model never writes HTML and never owns geometry. A caller passes a *base*
document whose ``layout_segments`` came from deterministic vision code; this
module asks the model only for captions / fx / sfx, then merges the answer back
onto the base layout and validates the result. If the model returns an invalid
document, the exact validator lines are sent back for up to
``EDIT_LLM_MAX_ATTEMPTS`` attempts. Nothing is cached here: only successful
documents ever reach the stage cache.
"""

from __future__ import annotations

import copy
import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from schemas.edit import (
    EDIT_SCHEMA_VERSION,
    EditDocument,
    EditValidationError,
    edit_document_json_schema,
    parse_edit_document,
)

MAX_EDIT_ATTEMPTS = 3
RequestFn = Callable[[str], str]


@dataclass
class EditAttempt:
    number: int
    ok: bool
    errors: list[str] = field(default_factory=list)
    raw_chars: int = 0
    latency_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "ok": self.ok,
            "errors": self.errors,
            "raw_chars": self.raw_chars,
            "latency_s": round(self.latency_s, 3),
        }


@dataclass
class EditLLMResult:
    ok: bool
    document: dict[str, Any] | None = None
    errors: list[str] = field(default_factory=list)
    attempts: list[EditAttempt] = field(default_factory=list)

    @property
    def total_latency_s(self) -> float:
        return round(sum(attempt.latency_s for attempt in self.attempts), 3)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "document": self.document,
            "errors": self.errors,
            "attempts": [attempt.to_dict() for attempt in self.attempts],
            "total_latency_s": self.total_latency_s,
        }


def _schema_text() -> str:
    return json.dumps(edit_document_json_schema(), ensure_ascii=False, separators=(",", ":"))


def build_edit_prompt(context: Mapping[str, Any], *, repair_errors: Sequence[str] = ()) -> str:
    """Build the JSON-only prompt. ``base`` supplies the non-negotiable layout."""
    base = context.get("base") or {}
    transcript = context.get("transcript") or {}
    lines = [
        "You are the motion editor for a 9:16 short.",
        "Return ONE JSON object and nothing else. No HTML, no prose, no code fences.",
        "You own captions, fx and sfx only. Copy layout_segments, source, clip_id,",
        "duration, fps, size and meta from the BASE document exactly.",
        "Coordinates are normalised 0..1 and are never yours to invent.",
        "",
        "Contract JSON Schema:",
        _schema_text(),
        "",
        "BASE document (copy the framing fields):",
        json.dumps(base, ensure_ascii=False, indent=2),
        "",
        "Transcript words (clip-relative seconds):",
        json.dumps(transcript, ensure_ascii=False)[:12000],
        "",
        "Style direction: " + str(context.get("style") or "hormozi"),
        "Rules: captions must not overlap and each lasts >= 0.25s; emphasis indexes",
        "must point at existing words; shake only in the first 2s with a non-zero seed;",
        "two heavy camera moves must not overlap.",
    ]
    if repair_errors:
        lines.extend(
            [
                "",
                "Your previous answer was rejected. Fix exactly these problems and",
                "return only the corrected JSON object:",
                *[f"- {error}" for error in repair_errors],
            ]
        )
    return "\n".join(lines)


def _fill_defaults(document: dict[str, Any], base: Mapping[str, Any] | None) -> dict[str, Any]:
    """Fill only optional, non-visual defaults; never invent geometry."""
    merged = copy.deepcopy(document)
    if base:
        for key in ("clip_id", "fps", "size", "duration", "source", "layout_segments"):
            if key in base:
                merged[key] = copy.deepcopy(base[key])
    merged.setdefault("fps", 30)
    merged.setdefault("size", [1080, 1920])
    merged.setdefault("captions", [])
    merged.setdefault("fx", [])
    merged.setdefault("sfx", [])
    meta = merged.get("meta") if isinstance(merged.get("meta"), Mapping) else {}
    meta = dict(meta)
    meta["schema_version"] = meta.get("schema_version") or EDIT_SCHEMA_VERSION
    meta.setdefault("hashes", {})
    merged["meta"] = meta
    return merged


def generate_edit_document(
    request_fn: RequestFn,
    context: Mapping[str, Any],
    *,
    max_attempts: int = MAX_EDIT_ATTEMPTS,
) -> EditLLMResult:
    """Call ``request_fn`` until its answer validates, or attempts run out."""
    base = context.get("base")
    errors: list[str] = []
    attempts: list[EditAttempt] = []
    for number in range(1, max(0, max_attempts) + 1):
        prompt = build_edit_prompt(context, repair_errors=errors)
        started = time.perf_counter()
        try:
            raw = request_fn(prompt)
        except Exception as error:  # network failures are retried like bad JSON
            latency = time.perf_counter() - started
            errors = [f"$: LLM request failed: {type(error).__name__}: {error}"]
            attempts.append(EditAttempt(number, False, errors, 0, latency))
            continue
        latency = time.perf_counter() - started

        try:
            parsed = json.loads(_strip_fences(raw))
            if not isinstance(parsed, dict):
                raise ValueError(f"expected a JSON object, got {type(parsed).__name__}")
            candidate = _fill_defaults(parsed, base if isinstance(base, Mapping) else None)
            document = parse_edit_document(candidate, source="llm")
        except json.JSONDecodeError as error:
            errors = [f"$: invalid JSON at {error.msg} (line {error.lineno}, col {error.colno})"]
            attempts.append(EditAttempt(number, False, errors, len(raw or ""), latency))
            continue
        except (ValueError, EditValidationError) as error:
            if isinstance(error, EditValidationError):
                errors = error.errors
            else:
                errors = [f"$: {error}"]
            attempts.append(EditAttempt(number, False, errors, len(raw or ""), latency))
            continue

        attempts.append(EditAttempt(number, True, [], len(raw or ""), latency))
        return EditLLMResult(True, document.model_dump(mode="json"), [], attempts)

    return EditLLMResult(False, None, errors, attempts)


def _strip_fences(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else ""
        if cleaned.rstrip().endswith("```"):
            cleaned = cleaned.rstrip()[: -3]
    return cleaned.strip()


__all__ = [
    "EditAttempt",
    "EditLLMResult",
    "MAX_EDIT_ATTEMPTS",
    "build_edit_prompt",
    "generate_edit_document",
]
