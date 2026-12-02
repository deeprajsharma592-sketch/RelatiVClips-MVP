"""Deterministic pre-filter for LLM clip selection.

The LLM should choose taste, not repair arithmetic. This stage does the
arithmetic first:

1. Snap every candidate to word boundaries; drop windows that start or end
   inside a word (a cut mid-word is a defect no prompt can talk its way out of).
2. Drop dead candidates: fewer than 6 words in the first 3 s, or more than 40%
   silence inside the window.
3. Deduplicate overlapping windows (IoU > 0.5), keeping the higher hook score.
4. Score what is left and keep the top 12 for the model:

       0.35 * hook_density(first 3 s)
     + 0.25 * payoff
     + 0.20 * novelty
     + 0.10 * energy
     + 0.10 * pause_quality

Nothing here calls a model or reads a config file, so it is cheap to test and
safe to run on every request.
"""

from __future__ import annotations

import math
import re
from typing import Any, Iterable, Mapping, Sequence

DEFAULT_TOP_K = 12
MIN_WORDS_FIRST_3S = 6
MAX_SILENCE_RATIO = 0.40
DEDUPE_IOU = 0.5
HOOK_WINDOW_S = 3.0
HOOK_DENSITY_TARGET = 8.0  # words in the first 3 s for a full hook-density point
SNAP_TOLERANCE_S = 0.08
SNAP_WINDOW_S = 0.75
SCORE_WEIGHTS = {
    "hook_density": 0.35,
    "payoff": 0.25,
    "novelty": 0.20,
    "energy": 0.10,
    "pause_quality": 0.10,
}
_SENTENCE_END = re.compile(r"[.!?…]\s*$")


# --------------------------------------------------------------------------- #
# Words
# --------------------------------------------------------------------------- #


def word_text(word: Mapping[str, Any]) -> str:
    return str(word.get("w") or word.get("word") or "").strip()


def extract_words(
    transcript: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Normalize a transcript into sorted ``{word, start, end}`` rows.

    Accepts ``{"words": [...]}``, ``{"segments": [{"words": [...]}, ...]}`` or a
    bare list of word rows, because the product has all three shapes.
    """
    if not transcript:
        return []
    if isinstance(transcript, Mapping):
        raw = transcript.get("words")
        if not raw:
            raw = []
            for segment in transcript.get("segments") or []:
                raw.extend(segment.get("words") or [])
    else:
        raw = list(transcript)

    words: list[dict[str, Any]] = []
    for item in raw or []:
        if not isinstance(item, Mapping):
            continue
        text = word_text(item)
        if not text:
            continue
        try:
            start = float(item["start"])
            end = float(item.get("end", start + 0.2))
        except (KeyError, TypeError, ValueError):
            continue
        if end < start:
            end = start
        words.append({"word": text, "start": start, "end": end})
    words.sort(key=lambda w: (w["start"], w["end"]))
    return words


# --------------------------------------------------------------------------- #
# Geometry
# --------------------------------------------------------------------------- #


def iou(a: Mapping[str, Any], b: Mapping[str, Any]) -> float:
    """Intersection over union of two ``{start, end}`` windows."""
    try:
        a_start, a_end = float(a["start"]), float(a["end"])
        b_start, b_end = float(b["start"]), float(b["end"])
    except (KeyError, TypeError, ValueError):
        return 0.0
    inter = max(0.0, min(a_end, b_end) - max(a_start, b_start))
    union = max(a_end, b_end) - min(a_start, b_start)
    if union <= 0:
        return 0.0
    return inter / union


def words_in_window(
    words: Sequence[Mapping[str, Any]], start: float, end: float
) -> list[Mapping[str, Any]]:
    return [
        w
        for w in words
        if float(w["end"]) > start and float(w["start"]) < end
    ]


def speech_seconds(words: Sequence[Mapping[str, Any]], start: float, end: float) -> float:
    """Union of word durations inside a window (pauses counted once, not twice)."""
    spans = sorted(
        (max(start, float(w["start"])), min(end, float(w["end"])))
        for w in words_in_window(words, start, end)
    )
    total = 0.0
    cursor = start
    for a, b in spans:
        a = max(a, cursor)
        if b > a:
            total += b - a
            cursor = b
    return total


def silence_ratio(
    words: Sequence[Mapping[str, Any]], start: float, end: float
) -> float:
    duration = max(1e-6, end - start)
    return max(0.0, min(1.0, 1.0 - speech_seconds(words, start, end) / duration))


# --------------------------------------------------------------------------- #
# Snapping
# --------------------------------------------------------------------------- #


def _snap_point(
    value: float,
    words: Sequence[Mapping[str, Any]],
    *,
    is_start: bool,
    tolerance_s: float,
    snap_window_s: float,
) -> tuple[float, str]:
    """Return ``(snapped_value, reason)``; reason is "" when it is clean.

    A point inside a word is a mid-word cut unless it is within ``tolerance_s``
    of that word's edge, in which case it snaps to the edge. A point in a gap
    snaps across the gap when the gap is short, and is otherwise left alone
    (pauses are legitimate clip boundaries).
    """
    for word in words:
        w_start, w_end = float(word["start"]), float(word["end"])
        if abs(value - w_start) <= 1e-6 or abs(value - w_end) <= 1e-6:
            # Already exactly on an edge; a "gap" search would move it wrongly.
            return value, ""
        if w_start < value < w_end:
            if is_start and value - w_start <= tolerance_s:
                return w_start, ""
            if not is_start and w_end - value <= tolerance_s:
                return w_end, ""
            edge = "start" if is_start else "end"
            return value, f"{edge}s mid-word inside {word_text(word)!r}"

    if is_start:
        upcoming = next((w for w in words if float(w["start"]) > value), None)
        if upcoming is not None and float(upcoming["start"]) - value <= snap_window_s:
            return float(upcoming["start"]), ""
    else:
        previous = next(
            (w for w in reversed(words) if float(w["end"]) < value), None
        )
        if previous is not None and value - float(previous["end"]) <= snap_window_s:
            return float(previous["end"]), ""
    return value, ""


def snap_candidates_to_words(
    candidates: Iterable[Mapping[str, Any]],
    words: Sequence[Mapping[str, Any]],
    *,
    tolerance_s: float = SNAP_TOLERANCE_S,
    snap_window_s: float = SNAP_WINDOW_S,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Snap windows to word edges, rejecting mid-word starts/ends.

    Returns ``(kept, rejected)``. Rejected rows keep the original candidate plus
    a ``reject_reason`` so the caller can log why a moment disappeared.
    """
    kept: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    ordered = list(words)
    for raw in candidates:
        candidate = dict(raw)
        try:
            start = float(candidate["start"])
            end = float(candidate["end"])
        except (KeyError, TypeError, ValueError):
            candidate["reject_reason"] = "missing numeric start/end"
            rejected.append(candidate)
            continue
        if end <= start:
            candidate["reject_reason"] = "end <= start"
            rejected.append(candidate)
            continue

        if ordered:
            start, start_reason = _snap_point(
                start,
                ordered,
                is_start=True,
                tolerance_s=tolerance_s,
                snap_window_s=snap_window_s,
            )
            if start_reason:
                candidate["reject_reason"] = start_reason
                rejected.append(candidate)
                continue
            end, end_reason = _snap_point(
                end,
                ordered,
                is_start=False,
                tolerance_s=tolerance_s,
                snap_window_s=snap_window_s,
            )
            if end_reason:
                candidate["reject_reason"] = end_reason
                rejected.append(candidate)
                continue

        if end <= start:
            candidate["reject_reason"] = "window collapsed after snapping"
            rejected.append(candidate)
            continue
        candidate["start"] = round(start, 3)
        candidate["end"] = round(end, 3)
        kept.append(candidate)
    return kept, rejected


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #


def _clamp01(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(number):
        return default
    if number > 1.0:
        # Signal layers mix 0-1 and 0-100 scales; normalize the latter.
        number = number / 100.0
    return max(0.0, min(1.0, number))


_WEAK_OPENERS = (
    "and then", "so basically", "um ", "uh ", "you know", "and that's", "but yeah",
)
_STRONG_HOOK_TRIGGERS = (
    "why ", "how ", "what if", "never ", "stop ", "secret", "truth", "actually",
    "nobody", "everyone", "biggest", "mistake", "insane", "crazy", "wait",
)


def hook_density(
    candidate: Mapping[str, Any], words: Sequence[Mapping[str, Any]]
) -> float:
    start = float(candidate["start"])
    window_end = start + HOOK_WINDOW_S
    if words:
        opening_words = [
            w for w in words if start <= float(w["start"]) < min(float(candidate["end"]), window_end)
        ]
        density = min(1.0, len(opening_words) / HOOK_DENSITY_TARGET)
        opening_text = " ".join(str(w.get("word") or "") for w in opening_words).lower()
    else:
        density = _clamp01(candidate.get("hook_score"))
        opening_text = str(candidate.get("snippet") or candidate.get("text") or "").lower()[:120]

    bonus = 0.0
    if opening_text:
        if "?" in opening_text or any(tok in opening_text for tok in _STRONG_HOOK_TRIGGERS) or re.search(r"\d", opening_text):
            bonus += 0.2
        if opening_text.startswith(_WEAK_OPENERS):
            bonus -= 0.2
    return max(0.0, min(1.0, density + bonus))


def words_in_first_3s(
    candidate: Mapping[str, Any], words: Sequence[Mapping[str, Any]]
) -> int:
    if words:
        start = float(candidate["start"])
        window_end = start + HOOK_WINDOW_S
        return sum(
            1
            for w in words
            if start <= float(w["start"]) < min(float(candidate["end"]), window_end)
        )
    text = str(candidate.get("snippet") or candidate.get("text") or "")
    return len(re.findall(r"\b[\w']+\b", text))


def payoff_score(candidate: Mapping[str, Any]) -> float:
    if candidate.get("payoff") is not None:
        return _clamp01(candidate.get("payoff"))
    signals: list[float] = []
    text = str(candidate.get("snippet") or candidate.get("text") or "").strip()
    if text:
        signals.append(0.8 if _SENTENCE_END.search(text) else 0.35)
    if candidate.get("payoff_quote") or candidate.get("payoff_text"):
        signals.append(1.0)
    if candidate.get("narrative_unit"):
        signals.append(0.75)
    return max(signals) if signals else 0.5


def pause_quality(candidate: Mapping[str, Any]) -> float:
    """Both edges breathing is ideal: ~0.4-1.2 s of pause, not a 3 s void."""
    pauses = [
        candidate.get("pause_before"),
        candidate.get("pause_after"),
    ]
    scores: list[float] = []
    for value in pauses:
        try:
            pause = max(0.0, float(value))
        except (TypeError, ValueError):
            continue
        if pause <= 0.05:
            scores.append(0.25)
        elif pause <= 1.2:
            scores.append(1.0)
        else:
            scores.append(max(0.0, 1.0 - (pause - 1.2) / 2.0))
    return sum(scores) / len(scores) if scores else 0.5


def score_candidates(
    candidates: Sequence[Mapping[str, Any]],
    words: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Attach ``score_components`` and ``prefilter_score`` to each candidate."""
    scored: list[dict[str, Any]] = []
    for candidate in candidates:
        item = dict(candidate)
        others = [c for c in candidates if c is not candidate]
        novelty = item.get("novelty")
        if novelty is None:
            max_overlap = max((iou(item, other) for other in others), default=0.0)
            novelty = 1.0 - max_overlap
        components = {
            "hook_density": round(hook_density(item, words), 3),
            "payoff": round(payoff_score(item), 3),
            "novelty": round(_clamp01(novelty), 3),
            "energy": round(_clamp01(item.get("energy")), 3),
            "pause_quality": round(pause_quality(item), 3),
        }
        total = sum(components[name] * weight for name, weight in SCORE_WEIGHTS.items())
        item["score_components"] = components
        item["prefilter_score"] = round(total, 4)
        scored.append(item)
    return scored


def dedupe_overlapping(
    candidates: Sequence[Mapping[str, Any]],
    *,
    threshold: float = DEDUPE_IOU,
) -> list[dict[str, Any]]:
    """Keep the higher-hook window when two overlap more than ``threshold``."""
    def hook_value(candidate: Mapping[str, Any]) -> float:
        raw = candidate.get("hook_score", candidate.get("prefilter_score", 0.0))
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return 0.0
        return value / 100.0 if value > 1.0 else value

    ordered = sorted(
        candidates,
        key=lambda c: (-hook_value(c), float(c.get("start", 0.0)), float(c.get("end", 0.0))),
    )
    kept: list[dict[str, Any]] = []
    for candidate in ordered:
        if any(iou(candidate, existing) > threshold for existing in kept):
            continue
        kept.append(dict(candidate))
    kept.sort(key=lambda c: float(c.get("start", 0.0)))
    return kept


# --------------------------------------------------------------------------- #
# The pipeline
# --------------------------------------------------------------------------- #


def prefilter_candidates(
    candidates: Iterable[Mapping[str, Any]],
    *,
    transcript: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None = None,
    words: Sequence[Mapping[str, Any]] | None = None,
    top_k: int = DEFAULT_TOP_K,
    min_words_first_3s: int = MIN_WORDS_FIRST_3S,
    max_silence_ratio: float = MAX_SILENCE_RATIO,
    dedupe_threshold: float = DEDUPE_IOU,
) -> list[dict[str, Any]]:
    """Snap, filter, dedupe, score and rank candidates. Deterministic."""
    word_rows = list(words) if words is not None else extract_words(transcript)
    snapped, _rejected = snap_candidates_to_words(candidates, word_rows)

    alive: list[dict[str, Any]] = []
    for candidate in snapped:
        if words_in_first_3s(candidate, word_rows) < min_words_first_3s:
            continue
        if word_rows and silence_ratio(word_rows, candidate["start"], candidate["end"]) > max_silence_ratio:
            continue
        if not word_rows and candidate.get("silence_ratio") is not None:
            try:
                if float(candidate["silence_ratio"]) > max_silence_ratio:
                    continue
            except (TypeError, ValueError):
                pass
        alive.append(candidate)

    deduped = dedupe_overlapping(alive, threshold=dedupe_threshold)
    scored = score_candidates(deduped, word_rows)
    scored.sort(key=lambda c: (-float(c["prefilter_score"]), float(c["start"])))
    return scored[: max(0, int(top_k))]
