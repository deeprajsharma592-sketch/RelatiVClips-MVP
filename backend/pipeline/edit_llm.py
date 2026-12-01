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
    HeroText,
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


def build_hero_text_prompt(
    context: Mapping[str, Any], *, repair_errors: Sequence[str] = ()
) -> str:
    """Narrow JSON-only prompt for hero-word selection.

    Placement and matte paths remain deterministic pipeline concerns; the LLM
    returns exactly the five editorial fields requested by the contract.
    """
    lines = [
        "Select giant hero words for a 9:16 talking-head short.",
        'Return JSON only as {"hero_text":[{"t0":0,"t1":0,"word":"WORD","anim":"slam_scale","color_idx":0}]}.',
        "Every item must have exactly t0, t1, word, anim, color_idx.",
        "Use one strong noun, number, or verb from the transcript (two words maximum).",
        "Use at most one item every 3-6 seconds; the hook is always eligible.",
        "Only select words inside single_face layout segments; never stack_2 or blur_fit.",
        "t0 must match the selected spoken word within one frame.",
        "anim must be slam_scale, swipe_up, swipe_down, swipe_left, swipe_right, bounce_scale, or blur_scale.",
        "Transcript words:",
        json.dumps(context.get("transcript") or {}, ensure_ascii=False)[:12000],
        "Layout segments:",
        json.dumps(context.get("layout_segments") or [], ensure_ascii=False),
    ]
    if repair_errors:
        lines.extend(
            [
                "",
                "Your previous answer was rejected. Fix these issues and return JSON only:",
                *[f"- {error}" for error in repair_errors],
            ]
        )
    return "\n".join(lines)


def parse_hero_text_response(raw: str) -> list[dict[str, Any]]:
    data = json.loads(_strip_fences(raw))
    if not isinstance(data, Mapping) or set(data) != {"hero_text"} or not isinstance(data["hero_text"], list):
        raise ValueError('hero response must be exactly {"hero_text": [...]}')
    out: list[dict[str, Any]] = []
    required = {"t0", "t1", "word", "anim", "color_idx"}
    for index, item in enumerate(data["hero_text"]):
        if not isinstance(item, Mapping) or set(item) != required:
            raise ValueError(f"hero_text[{index}] must contain exactly {sorted(required)}")
        model = HeroText.model_validate(item)
        out.append({key: value for key, value in model.model_dump(mode="json").items() if key in required})
    return out


def generate_hero_text(
    request_fn: RequestFn,
    context: Mapping[str, Any],
    *,
    fps: int = 30,
    max_attempts: int = MAX_EDIT_ATTEMPTS,
) -> list[dict[str, Any]] | None:
    """Ask ``request_fn`` for hero_text JSON with validation + repair retries.

    Enforces Step 3 rules (1-2 words, transcript word alignment within +/-1
    frame, single_face coverage, >=3s spacing unless hook, valid anim/bounds).
    Returns validated hero dicts with editorial defaults, or None if exhausted.
    """
    transcript = context.get("transcript") or {}
    segments = list(context.get("layout_segments") or [])
    duration = float(context.get("duration") or max((float(s.get("t1", 0.0)) for s in segments), default=0.0))
    word_times: list[tuple[str, float]] = []
    raw_words = list(transcript.get("words") or [])
    if not raw_words:
        for seg in transcript.get("segments") or []:
            if isinstance(seg, Mapping):
                raw_words.extend(seg.get("words") or [])
    for w in raw_words:
        if not isinstance(w, Mapping):
            continue
        token = str(w.get("word") or w.get("w") or "").strip(" \t\n.,!?;:\"'()[]{}").upper()
        try:
            wt0 = float(w.get("start", w.get("t0", 0.0)))
        except (TypeError, ValueError):
            continue
        if token:
            word_times.append((token, wt0))

    def single_face_covers(t0: float, t1: float) -> bool:
        cursor = t0
        for seg in segments:
            if not isinstance(seg, Mapping) or seg.get("type") != "single_face":
                continue
            s0, s1 = float(seg.get("t0", 0.0)), float(seg.get("t1", 0.0))
            if s0 <= cursor + 1e-6 and s1 > cursor:
                cursor = min(t1, s1)
                if cursor >= t1 - 1e-6:
                    return True
        return False

    errors: list[str] = []
    frame_tol = 1.0 / max(1, fps) + 1e-4
    for _ in range(max(1, max_attempts)):
        prompt = build_hero_text_prompt(context, repair_errors=errors)
        try:
            raw = request_fn(prompt)
            items = parse_hero_text_response(raw)
        except Exception as exc:
            errors = [str(exc)]
            continue

        errs: list[str] = []
        prev_t0: float | None = None
        for idx, item in enumerate(items):
            t0, t1 = float(item["t0"]), float(item["t1"])
            words_split = [tok for tok in str(item["word"]).strip().upper().split() if tok]
            if not words_split or len(words_split) > 2:
                errs.append(f"hero_text[{idx}]: word must have 1-2 words")
            if t1 <= t0 or (duration > 0 and t1 > duration + 1e-4):
                errs.append(f"hero_text[{idx}]: invalid time range [{t0}, {t1}]")
            if segments and not single_face_covers(t0, t1):
                errs.append(f"hero_text[{idx}]: must stay inside single_face layout_segments")
            if prev_t0 is not None:
                if t0 < prev_t0 - 1e-6:
                    errs.append(f"hero_text[{idx}]: must be ordered by t0")
                elif t0 - prev_t0 < 3.0 - 1e-4:
                    errs.append(f"hero_text[{idx}]: spaced closer than 3.0s to prior hero word")
            prev_t0 = t0
            if word_times:
                first_tok = words_split[0].strip(" \t\n.,!?;:\"'()[]{}") if words_split else ""
                if not any(abs(wt0 - t0) <= frame_tol and (not first_tok or wtok == first_tok or first_tok in wtok) for wtok, wt0 in word_times):
                    errs.append(f"hero_text[{idx}]: t0={t0} must match spoken word '{first_tok}' within 1 frame")
        if not errs:
            return [
                {
                    **item,
                    "word": str(item["word"]).strip().upper(),
                    "enabled": True,
                    "x_pct": 50.0,
                    "y_pct": 28.0,
                    "width_pct": 90.0,
                }
                for item in items
            ]
        errors = errs
    return None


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
    "build_hero_text_prompt",
    "generate_edit_document",
    "generate_hero_text",
    "parse_hero_text_response",
]
