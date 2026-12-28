"""Pass 1 — story beats from aligned transcript words.

The direction loop is deliberately split in two:

1. **Story (this module).** Number the spoken words, split the clip into short
   beats at sentence ends and pauses, and decide what each beat is *for*:
   a confession/reaction that should stay on the speaker's face, an ordered
   sequence, a literal figure, a chapter marker, or plain explanation.
2. **Direction (`graphic_direction`).** Pick at most one catalog graphic for a
   beat, anchored to the supplied word IDs.

Nothing here calls a model or renders. Everything is deterministic from the
transcript so offline tests and cached warm runs are byte-identical.
"""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

STORY_BEATS_VERSION = "story-beats-v1"

SENTENCE_END_RE = re.compile(r"[.!?…]['\")\]]*$")
CONFESSION_RE = re.compile(
    r"\b(i used to|i was wrong|i made (?:a |a big |a huge )?mistake|honestly|"
    r"i felt|i lost|my mistake|i failed|i regret|truth is|i admit|i should have)\b",
    re.I,
)
REACTION_RE = re.compile(
    r"\b(wow|oh my|no way|are you kidding|that(?:'s| is) (?:crazy|insane|wild)|insane|unbelievable|"
    r"wait what|what the hell|are you serious)\b",
    re.I,
)
CHAPTER_RE = re.compile(
    r"^(?:chapter|part|section|step)\s+([0-9]+|one|two|three|four|five|six|seven|eight|nine|ten)\b",
    re.I,
)

_SEQUENCE_MARKERS = frozenset(
    {"first", "second", "third", "fourth", "fifth", "then", "next", "finally", "lastly"}
)
_CHAPTER_WORDS = frozenset({"chapter", "part", "section", "step"})
_NUMBER_WORDS = {
    "one": "01", "two": "02", "three": "03", "four": "04", "five": "05",
    "six": "06", "seven": "07", "eight": "08", "nine": "09", "ten": "10",
}
_LEADING_FILLERS = frozenset(
    {
        "now", "so", "and", "then", "next", "finally", "lastly", "basically",
        "literally", "just", "first", "second", "third", "fourth", "fifth",
        "i", "we", "you", "they", "he", "she", "it", "to", "a", "an", "the",
        "my", "our", "your", "can", "will", "should", "gonna", "going", "want",
        "of", "in", "on", "at", "for", "with", "from", "about", "that", "this",
        "is", "are", "was", "were", "be", "been", "had", "has", "have", "do",
    }
)
_VERBS = frozenset(
    {
        "mark", "find", "cut", "build", "write", "record", "edit", "post", "test",
        "ship", "open", "close", "paste", "copy", "check", "show", "tell", "ask",
        "pick", "choose", "use", "make", "start", "stop", "remove", "add", "keep",
        "fix", "learn", "read", "click", "drag", "drop", "upload", "render",
        "save", "share", "publish", "plan", "script", "create", "track", "measure",
        "change", "swap", "review", "approve", "schedule", "reply", "follow",
    }
)
_UNIT_WORDS = frozenset(
    {
        "percent", "%", "million", "billion", "thousand", "x", "k", "m", "bn",
        "seconds", "second", "minutes", "minute", "hours", "hour", "days",
        "day", "weeks", "week", "months", "month", "years", "year", "dollars",
        "dollar",
    }
)
_ATTACHED_NUMBER_RE = re.compile(
    r"^(?P<prefix>[$₹€£]?)(?P<num>\d[\d,]*(?:\.\d+)?)(?P<unit>%|x|k|m|mm|bn|b)?$",
    re.I,
)
_TRAILING_PUNCT_RE = re.compile(r"^[^A-Za-z0-9$₹€£%+-]+|[^A-Za-z0-9$₹€£%+-]+$")


# --------------------------------------------------------------------------- #
# Words
# --------------------------------------------------------------------------- #


def _clean_word_entry(text: Any) -> str:
    return str(text or "").replace("\ufffd", "").strip()


def numbered_words(
    transcript: Mapping[str, Any] | None = None,
    captions: Sequence[Mapping[str, Any]] | None = None,
    *,
    duration: float | None = None,
) -> list[dict[str, Any]]:
    """Return clip-relative words with stable IDs ``w0…wN``.

    Prefers transcript segment words (or a flat ``transcript.words`` list) and
    falls back to caption group words when the transcript carries none. Word
    times are clamped to ``[0, duration]`` and strictly non-decreasing.
    """
    raw: list[dict[str, Any]] = []
    transcript = transcript if isinstance(transcript, Mapping) else {}
    segments = transcript.get("segments") or []
    if isinstance(segments, list):
        for segment in segments:
            if not isinstance(segment, Mapping):
                continue
            for word in segment.get("words") or []:
                if not isinstance(word, Mapping):
                    continue
                text = _clean_word_entry(word.get("word") or word.get("w"))
                if not text:
                    continue
                start = word.get("start", word.get("t0"))
                end = word.get("end", word.get("t1"))
                try:
                    t0 = float(start)
                    t1 = float(end) if end is not None else t0 + 0.2
                except (TypeError, ValueError):
                    continue
                raw.append({"w": text, "t0": t0, "t1": t1})
    if not raw and isinstance(transcript.get("words"), list):
        for word in transcript.get("words") or []:
            if not isinstance(word, Mapping):
                continue
            text = _clean_word_entry(word.get("word") or word.get("w"))
            if not text:
                continue
            try:
                t0 = float(word.get("start", word.get("t0", 0.0)))
                t1 = float(word.get("end", word.get("t1", t0 + 0.2)))
            except (TypeError, ValueError):
                continue
            raw.append({"w": text, "t0": t0, "t1": t1})
    if not raw and captions:
        for group in captions:
            if not isinstance(group, Mapping):
                continue
            for word in group.get("words") or []:
                if not isinstance(word, Mapping):
                    continue
                text = _clean_word_entry(word.get("w") or word.get("word"))
                if not text:
                    continue
                try:
                    t0 = float(word.get("t0", word.get("start", 0.0)))
                    t1 = float(word.get("t1", word.get("end", t0 + 0.2)))
                except (TypeError, ValueError):
                    continue
                raw.append({"w": text, "t0": t0, "t1": t1})

    raw.sort(key=lambda item: (item["t0"], item["t1"]))
    words: list[dict[str, Any]] = []
    cursor = 0.0
    for item in raw:
        t0 = max(0.0, item["t0"])
        t1 = item["t1"]
        if t1 <= t0:
            t1 = t0 + 0.05
        if duration is not None and duration > 0:
            if t0 >= duration:
                continue
            t1 = min(duration, t1)
            if t1 <= t0:
                continue
        if t0 < cursor:
            t0 = cursor
        if t1 <= t0:
            t1 = t0 + 0.02
        words.append(
            {
                "id": f"w{len(words)}",
                "index": len(words),
                "w": item["w"],
                "t0": round(t0, 3),
                "t1": round(t1, 3),
            }
        )
        cursor = t0 + 0.001
    return words


# --------------------------------------------------------------------------- #
# Beat segmentation
# --------------------------------------------------------------------------- #


def build_story_beats(
    words: Sequence[Mapping[str, Any]],
    duration: float,
    *,
    max_words: int = 26,
    max_span_s: float = 6.5,
    pause_split_s: float = 0.55,
) -> list[dict[str, Any]]:
    """Split numbered words into story beats and classify each beat's intent."""
    ordered = [
        dict(word) for word in words
        if isinstance(word, Mapping) and word.get("id") and float(word.get("t0", 0.0)) < max(0.1, duration)
    ]
    ordered.sort(key=lambda word: (float(word["t0"]), float(word["t1"])))

    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []

    def flush() -> None:
        nonlocal current
        if current:
            groups.append(current)
            current = []

    for word in ordered:
        text = str(word.get("w") or "")
        t0 = float(word["t0"])
        t1 = float(word["t1"])
        if current:
            prev = current[-1]
            gap = t0 - float(prev["t1"])
            span = t1 - float(current[0]["t0"])
            sentence_done = bool(SENTENCE_END_RE.search(str(prev.get("w") or "")))
            if (
                (sentence_done and gap >= 0.02)
                or gap >= pause_split_s
                or len(current) >= max_words
                or (span >= max_span_s and len(current) >= 4)
            ):
                flush()
        current.append(word)
    flush()

    # Merge a stray one-word fragment into the next beat when it has no
    # sentence punctuation and only a tiny pause separates them.
    merged: list[list[dict[str, Any]]] = []
    idx = 0
    while idx < len(groups):
        group = groups[idx]
        if (
            len(group) == 1
            and idx + 1 < len(groups)
            and not SENTENCE_END_RE.search(str(group[0].get("w") or ""))
            and float(groups[idx + 1][0]["t0"]) - float(group[0]["t1"]) < 0.3
        ):
            combined = group + groups[idx + 1]
            groups[idx + 1] = combined
            idx += 1
            continue
        merged.append(group)
        idx += 1
    groups = merged

    beats: list[dict[str, Any]] = []
    for beat_index, group in enumerate(groups):
        beat_id = f"b{beat_index}"
        text = " ".join(str(word.get("w") or "") for word in group).strip()
        word_ids = [str(word["id"]) for word in group]
        t0 = round(float(group[0]["t0"]), 3)
        t1 = round(min(float(duration), max(float(group[-1]["t1"]), t0 + 0.05)), 3)
        intent, purpose, hold, evidence, reason = classify_beat(text, group)
        beats.append(
            {
                "id": beat_id,
                "index": beat_index,
                "t0": t0,
                "t1": t1,
                "word_ids": word_ids,
                "text": text,
                "intent": intent,
                "purpose": purpose,
                "hold_on_speaker": bool(hold),
                "evidence_word_ids": evidence,
                "reason": reason,
            }
        )
    return beats


def summarize_beats(beats: Sequence[Mapping[str, Any]], *, max_text_chars: int = 160) -> list[dict[str, Any]]:
    """Compact, JSON-safe beat list for document provenance / UI."""
    out: list[dict[str, Any]] = []
    for beat in beats:
        if not isinstance(beat, Mapping):
            continue
        out.append(
            {
                "id": str(beat.get("id") or ""),
                "t0": round(float(beat.get("t0", 0.0)), 3),
                "t1": round(float(beat.get("t1", 0.0)), 3),
                "intent": str(beat.get("intent") or ""),
                "purpose": str(beat.get("purpose") or ""),
                "hold_on_speaker": bool(beat.get("hold_on_speaker")),
                "evidence_word_ids": list(beat.get("evidence_word_ids") or []),
                "text": str(beat.get("text") or "")[:max_text_chars],
                "reason": str(beat.get("reason") or "")[:240],
            }
        )
    return out


# --------------------------------------------------------------------------- #
# Classification + extraction
# --------------------------------------------------------------------------- #


def _word_token(word: Mapping[str, Any]) -> str:
    return _TRAILING_PUNCT_RE.sub("", str(word.get("w") or "")).strip()


def _meaningful(words: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [w for w in words if _word_token(w).lower() not in {"", "a", "an", "the", "and", "or", "to", "of", "in", "on", "at", "is", "it"}]


def split_clauses(words: Sequence[Mapping[str, Any]]) -> list[list[Mapping[str, Any]]]:
    """Split a beat into spoken clauses at commas, ``then`` and ``next``."""
    clauses: list[list[Mapping[str, Any]]] = []
    current: list[Mapping[str, Any]] = []
    for word in words:
        raw = str(word.get("w") or "")
        token = _word_token(word).lower()
        boundary = bool(re.search(r"[,;]$", raw.rstrip("\"')]}")))
        if boundary and current:
            current.append(word)
            clauses.append(current)
            current = []
            continue
        if token in {"then", "next", "finally", "lastly"} and current and len(current) >= 1:
            clauses.append(current)
            current = [word]
            continue
        current.append(word)
    if current:
        clauses.append(current)
    return [clause for clause in clauses if clause]


def _strip_clause(clause: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    out = list(clause)
    while out and _word_token(out[0]).lower() in _LEADING_FILLERS:
        out = out[1:]
    return out


def _fit_phrase(words: Sequence[Mapping[str, Any]], max_chars: int) -> tuple[str, str]:
    """Return ``(label, anchor_word_id)`` from a short word run."""
    if not words:
        return "", ""
    kept: list[str] = []
    anchor = ""
    for word in words:
        token = _word_token(word)
        if not token:
            continue
        candidate = " ".join([*kept, token])
        if len(candidate) > max_chars:
            break
        if not anchor:
            anchor = str(word.get("id") or "")
        kept.append(token)
        if len(kept) >= 5:
            break
    if not kept:
        return "", ""
    if not anchor:
        anchor = str(words[0].get("id") or "")
    return " ".join(kept), anchor


def list_items_for_beat(
    beat: Mapping[str, Any],
    words_by_id: Mapping[str, Mapping[str, Any]],
    *,
    max_items: int = 3,
    max_chars: int = 42,
) -> list[dict[str, str]]:
    """Extract 2–3 short list items with word anchors from a sequence beat."""
    beat_words = [words_by_id[wid] for wid in beat.get("word_ids") or [] if wid in words_by_id]
    if not beat_words:
        return []
    clauses = split_clauses(beat_words)
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    for clause in clauses:
        cleaned = _strip_clause(clause)
        if len(cleaned) < 1:
            continue
        # If the clause starts with a lead-in noun/pronoun before a verb, start
        # the label at the first known verb within the opening three words.
        verb_index = next(
            (i for i, word in enumerate(cleaned[:3]) if _word_token(word).lower() in _VERBS),
            -1,
        )
        if verb_index > 0:
            cleaned = cleaned[verb_index:]
        label, anchor = _fit_phrase(cleaned, max_chars)
        label = label.strip(" ,.;:!?")
        if len(label) < 2 or label.lower() in seen:
            continue
        seen.add(label.lower())
        items.append({"label": label, "word_id": anchor})
        if len(items) >= max_items:
            break
    if len(items) < 2:
        return []
    return items


def stat_for_beat(
    beat: Mapping[str, Any],
    words_by_id: Mapping[str, Mapping[str, Any]],
    *,
    max_value_chars: int = 7,
    max_label_chars: int = 28,
) -> dict[str, str] | None:
    """Find a literal spoken number with its unit and a grounded short label."""
    beat_words = [words_by_id[wid] for wid in beat.get("word_ids") or [] if wid in words_by_id]
    for index, word in enumerate(beat_words):
        token = _word_token(word)
        match = _ATTACHED_NUMBER_RE.match(token)
        if not match:
            continue
        number_digits = re.sub(r"[^0-9]", "", match.group("num"))
        # A bare four-digit year is not a stat callout.
        if (
            not match.group("unit")
            and not match.group("prefix")
            and len(number_digits) == 4
            and 1900 <= int(number_digits) <= 2099
        ):
            continue
        value = f"{token}"
        # Attach a separate unit word spoken immediately after ("30" "percent").
        if not match.group("unit") and index + 1 < len(beat_words):
            next_token = _word_token(beat_words[index + 1])
            unit_aliases = {
                "percent": "%", "%": "%", "million": "M", "billion": "B",
                "thousand": "K", "x": "x", "k": "K", "m": "M", "bn": "B",
            }
            if next_token.lower() in _UNIT_WORDS:
                alias = unit_aliases.get(next_token.lower(), next_token)
                value = f"{token}{alias}" if alias in {"%", "x", "M", "B", "K"} else f"{token} {alias}"
        if len(value) > max_value_chars:
            continue
        # Label: nearest meaningful spoken words after the figure, then before.
        after = [
            _word_token(w) for w in beat_words[index + 1:]
            if _word_token(w).lower() not in _LEADING_FILLERS
            and _word_token(w).lower() not in _UNIT_WORDS
            and not _ATTACHED_NUMBER_RE.match(_word_token(w))
            and _word_token(w)
        ]
        before = [
            _word_token(w) for w in reversed(beat_words[:index])
            if _word_token(w).lower() not in _LEADING_FILLERS
            and not _ATTACHED_NUMBER_RE.match(_word_token(w))
            and _word_token(w)
        ]
        label_words: list[str] = []
        for source in (after, before):
            for piece in source:
                candidate = " ".join([*label_words, piece])
                if len(candidate) > max_label_chars:
                    break
                label_words.append(piece)
                if len(label_words) >= 3:
                    break
            if label_words:
                break
        return {
            "value": value,
            "label": " ".join(label_words),
            "word_id": str(word.get("id") or ""),
        }
    return None


def chapter_for_beat(
    beat: Mapping[str, Any],
    words_by_id: Mapping[str, Mapping[str, Any]],
    *,
    max_title_chars: int = 26,
) -> dict[str, str] | None:
    """Extract a chapter number + title when a beat opens with a chapter marker."""
    beat_words = [words_by_id[wid] for wid in beat.get("word_ids") or [] if wid in words_by_id]
    if len(beat_words) < 2:
        return None
    first = _word_token(beat_words[0]).lower()
    if first not in _CHAPTER_WORDS:
        return None
    if len(beat_words) < 3:
        return None
    marker = _word_token(beat_words[1]).lower()
    if marker in _NUMBER_WORDS:
        number = _NUMBER_WORDS[marker]
    elif marker.isdigit():
        number = f"{int(marker):02d}"
    else:
        return None
    title_words = beat_words[2:]
    cleaned = _strip_clause(title_words)
    label, _anchor = _fit_phrase(cleaned or title_words, max_title_chars)
    if len(label) < 2:
        return None
    return {"number": number, "title": label, "word_id": str(beat_words[0].get("id") or "")}


def classify_beat(
    text: str, words: Sequence[Mapping[str, Any]]
) -> tuple[str, str, bool, list[str], str]:
    """Return ``(intent, purpose, hold_on_speaker, evidence_word_ids, reason)``."""
    words = list(words)
    word_ids = [str(word.get("id") or "") for word in words]
    lowered = text.lower()

    if CONFESSION_RE.search(lowered):
        return (
            "confession",
            "Hold on the speaker so the admission lands without decoration.",
            True,
            word_ids[:3],
            "First-person admission or mistake — keep the face visible.",
        )
    if REACTION_RE.search(lowered):
        return (
            "reaction",
            "Hold on the speaker and preserve the pause.",
            True,
            word_ids[:2],
            "Reaction beat — a graphic would compete with the expression.",
        )

    tokens = [_word_token(word).lower() for word in words]
    marker_count = sum(1 for token in tokens if token in _SEQUENCE_MARKERS)
    clauses = split_clauses(words)
    verb_clauses = 0
    for clause in clauses:
        cleaned = _strip_clause(clause)
        if cleaned and _word_token(cleaned[0]).lower() in _VERBS:
            verb_clauses += 1
    if (
        (marker_count >= 2 and len(clauses) >= 2)
        or ("then" in tokens and len(clauses) >= 2)
        or verb_clauses >= 2
    ):
        evidence = [
            str(word.get("id") or "")
            for clause in clauses
            for word in _strip_clause(clause)[:1]
        ]
        return (
            "sequence",
            "Reveal each step as it is spoken so the viewer can follow the order.",
            False,
            evidence[:4],
            "Multiple ordered clauses — list reveal anchored to each spoken item.",
        )

    stat_word = None
    for word in words:
        token = _word_token(word)
        if _ATTACHED_NUMBER_RE.match(token):
            stat_word = word
            break
    if stat_word is not None:
        return (
            "stat",
            "Land the literal spoken figure with a short supporting label.",
            False,
            [str(stat_word.get("id") or "")],
            "Spoken number with a literal unit — callout must preserve it exactly.",
        )

    if words and _word_token(words[0]).lower() in _CHAPTER_WORDS:
        return (
            "chapter",
            "Orient the viewer with a short chapter card.",
            False,
            [str(words[0].get("id") or "")],
            "Explicit chapter marker opens the beat.",
        )

    return (
        "explain",
        "Keep the speaker visible; only use a graphic if it clarifies a relationship.",
        False,
        word_ids[:2],
        "Ordinary explanation — plain A-roll is the default.",
    )


__all__ = [
    "STORY_BEATS_VERSION",
    "build_story_beats",
    "chapter_for_beat",
    "classify_beat",
    "list_items_for_beat",
    "numbered_words",
    "split_clauses",
    "stat_for_beat",
    "summarize_beats",
]
