"""The critic's contract: Defect, Instruction, Critique + a strict validator.

The model returns strict JSON; this module is the only place that decides
whether that JSON is acceptable. It is deliberately stricter than the judge
rubric: a critique that cannot name a timestamp or an executable fix is not a
critique, it is an opinion.

Verdict rules (frozen, see docs/MULTI_AGENT_PLAN.md section 2.2):

- ``approve`` only when there is no ``blocker`` defect and the weighted score
  is >= 8.0. Weights: hook .30, story .30, readability .20, technical .20.
- ``reject`` only when the source moment cannot be saved by editing, and then
  it must carry a ``re_cut`` (or ``reject``) instruction for the next window.
- At most 3 instructions, ordered by impact.
- Every visual defect names a timestamp (``ts``, seconds into the clip).
"""

from __future__ import annotations

from typing import Any, Mapping, TypedDict


class Defect(TypedDict):
    ts: float
    kind: str
    severity: str
    evidence: str
    fix: str


class Instruction(TypedDict):
    action: str
    target: str
    params: dict[str, Any]
    why: str


class Critique(TypedDict):
    verdict: str
    scores: dict[str, float]
    defects: list[Defect]
    instructions: list[Instruction]
    editor_note: str


VERDICTS = ("approve", "refine", "reject")
DEFECT_KINDS = ("framing", "stacking", "caption", "effect", "pacing", "audio", "selection")
SEVERITIES = ("blocker", "major", "minor")
ACTIONS = ("reframe", "re_edit", "re_cut", "re_render", "reject")
SCORE_KEYS = ("hook", "story", "readability", "technical")
SCORE_WEIGHTS = {"hook": 0.30, "story": 0.30, "readability": 0.20, "technical": 0.20}
APPROVE_THRESHOLD = 8.0
MAX_INSTRUCTIONS = 3
MAX_EDITOR_NOTE = 600
# Kinds that must point at a visible moment; the others may describe a span.
VISUAL_KINDS = ("framing", "stacking", "caption", "effect")


def weighted_score(scores: Mapping[str, Any] | None) -> float:
    """0-10 weighted score; missing or non-numeric dimensions count as 0."""
    if not scores:
        return 0.0
    total = 0.0
    for key, weight in SCORE_WEIGHTS.items():
        try:
            value = float(scores.get(key, 0) or 0)
        except (TypeError, ValueError):
            value = 0.0
        total += max(0.0, min(10.0, value)) * weight
    return round(total, 3)


def has_blocker(defects: object) -> bool:
    if not isinstance(defects, list):
        return False
    return any(
        isinstance(d, Mapping) and str(d.get("severity", "")).lower() == "blocker"
        for d in defects
    )


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_critique(payload: Any) -> list[str]:
    """Return a list of ``$.path: problem`` strings. Empty means valid."""
    errors: list[str] = []
    if not isinstance(payload, Mapping):
        return [f"$: expected a JSON object, got {type(payload).__name__}"]

    verdict = str(payload.get("verdict", "")).lower()
    if verdict not in VERDICTS:
        errors.append(f"$.verdict: must be one of {list(VERDICTS)} (got {payload.get('verdict')!r})")

    scores = payload.get("scores")
    if not isinstance(scores, Mapping):
        errors.append("$.scores: must be an object with hook/story/readability/technical")
    else:
        for key in SCORE_KEYS:
            value = scores.get(key)
            if not _is_number(value):
                errors.append(f"$.scores.{key}: must be a number 1-10 (got {value!r})")
            elif not 1.0 <= float(value) <= 10.0:
                errors.append(f"$.scores.{key}: must be within 1-10 (got {value})")

    defects = payload.get("defects")
    if not isinstance(defects, list):
        errors.append("$.defects: must be an array (use [] when there is nothing to fix)")
        defects = []
    for index, defect in enumerate(defects):
        path = f"$.defects[{index}]"
        if not isinstance(defect, Mapping):
            errors.append(f"{path}: must be an object")
            continue
        ts = defect.get("ts")
        if not _is_number(ts):
            errors.append(f"{path}.ts: every defect names a timestamp in seconds (got {ts!r})")
        elif float(ts) < 0:
            errors.append(f"{path}.ts: must be >= 0 (got {ts})")
        kind = str(defect.get("kind", "")).lower()
        if kind not in DEFECT_KINDS:
            errors.append(f"{path}.kind: must be one of {list(DEFECT_KINDS)} (got {defect.get('kind')!r})")
        severity = str(defect.get("severity", "")).lower()
        if severity not in SEVERITIES:
            errors.append(
                f"{path}.severity: must be one of {list(SEVERITIES)} (got {defect.get('severity')!r})"
            )
        if not _non_empty_str(defect.get("evidence")):
            errors.append(f"{path}.evidence: what the frame/audio proves, no speculation")
        if not _non_empty_str(defect.get("fix")):
            errors.append(f"{path}.fix: one imperative sentence")

    instructions = payload.get("instructions")
    if not isinstance(instructions, list):
        errors.append("$.instructions: must be an array")
        instructions = []
    if len(instructions) > MAX_INSTRUCTIONS:
        errors.append(
            f"$.instructions: at most {MAX_INSTRUCTIONS} instructions, ordered by impact "
            f"(got {len(instructions)})"
        )
    for index, instruction in enumerate(instructions):
        path = f"$.instructions[{index}]"
        if not isinstance(instruction, Mapping):
            errors.append(f"{path}: must be an object")
            continue
        action = str(instruction.get("action", "")).lower()
        if action not in ACTIONS:
            errors.append(f"{path}.action: must be one of {list(ACTIONS)} (got {instruction.get('action')!r})")
        if not _non_empty_str(instruction.get("target")):
            errors.append(f"{path}.target: name the block id, layout, caption or moment")
        params = instruction.get("params", {})
        if params is None:
            params = {}
        if not isinstance(params, Mapping):
            errors.append(f"{path}.params: must be an object")
        if not _non_empty_str(instruction.get("why")):
            errors.append(f"{path}.why: one sentence on the expected effect")

    note = payload.get("editor_note")
    if not isinstance(note, str):
        errors.append("$.editor_note: must be a string (<= 600 chars, imperative, no praise)")
    elif len(note) > MAX_EDITOR_NOTE:
        errors.append(
            f"$.editor_note: must be <= {MAX_EDITOR_NOTE} chars (got {len(note)}); "
            "keep only the executable fixes"
        )

    if not errors and verdict == "approve":
        weighted = weighted_score(scores)
        if has_blocker(defects):
            errors.append("$.verdict: approve is not allowed with a blocker defect; use refine")
        if weighted < APPROVE_THRESHOLD:
            errors.append(
                f"$.verdict: approve needs a weighted score >= {APPROVE_THRESHOLD} "
                f"(got {weighted:.2f}); use refine with concrete fixes"
            )
    if not errors and verdict == "reject":
        has_recut = any(
            isinstance(i, Mapping) and str(i.get("action", "")).lower() in ("re_cut", "reject")
            for i in instructions
        )
        if not has_recut:
            errors.append('$.instructions: reject requires a "re_cut" instruction for the next window')

    return errors


def normalize_critique(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Coerce a parsed critique into the contract after the retry budget.

    Structural errors must already have been handled by the caller (it returns
    a reject critique instead). This only enforces the semantic verdict rules,
    the instruction cap, and the note length, so a borderline "approve" can
    never ship.
    """
    critique = dict(payload)
    verdict = str(critique.get("verdict", "")).lower()
    if verdict not in VERDICTS:
        verdict = "refine"
    scores = critique.get("scores") if isinstance(critique.get("scores"), Mapping) else {}

    defects = [d for d in (critique.get("defects") or []) if isinstance(d, Mapping)]
    instructions = [i for i in (critique.get("instructions") or []) if isinstance(i, Mapping)]
    instructions = instructions[:MAX_INSTRUCTIONS]
    for instruction in instructions:
        instruction.setdefault("params", {})
        if instruction.get("params") is None:
            instruction["params"] = {}

    weighted = weighted_score(scores)
    if verdict == "approve" and (has_blocker(defects) or weighted < APPROVE_THRESHOLD):
        verdict = "refine"
    if verdict == "reject" and not any(
        str(i.get("action", "")).lower() in ("re_cut", "reject") for i in instructions
    ):
        # "Reject" without a next window is just a complaint; treat it as a refine.
        verdict = "refine"

    note = critique.get("editor_note")
    if not isinstance(note, str):
        note = ""
    critique["verdict"] = verdict
    critique["scores"] = dict(scores)
    critique["defects"] = [dict(d) for d in defects]
    critique["instructions"] = [dict(i) for i in instructions]
    critique["editor_note"] = note[:MAX_EDITOR_NOTE]
    critique["weighted_score"] = weighted
    return critique


def error_critique(error: str) -> dict[str, Any]:
    """A safe, contract-shaped reject used when the model could not be parsed."""
    return {
        "verdict": "reject",
        "scores": {key: 1 for key in SCORE_KEYS},
        "defects": [],
        "instructions": [
            {
                "action": "re_cut",
                "target": "next_candidate",
                "params": {},
                "why": "the critic could not verify this render, so it must not publish",
            }
        ],
        "editor_note": "Critic unavailable. Do not publish this window; try the next candidate.",
        "weighted_score": 1.0,
        "error": error,
    }
