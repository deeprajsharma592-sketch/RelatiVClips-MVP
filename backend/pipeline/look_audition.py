"""Slice 2 — Look audition, density dial, surgical range edits and history.

This module is deliberately deterministic and side-effect free except for the
in-memory :class:`EditRunHistory` snapshot store. It turns the Slice 1 story
beats + word-anchored graphics into the "first session" loop:

* **Look tokens** (``original`` / ``quiet`` / ``illustrated``) pin palette,
  type scale, easing curve, SFX palette and a ``0..1`` graphic density.
* **Density filter** lowers density by removing
  ``gfx_list_reveal`` -> ``gfx_kinetic_stat`` -> ``gfx_chapter_card`` first,
  then other decorative overlays, while captions and factual callouts stay.
* **Audition** selects a 10–15 s claim -> example -> pause passage from story
  beats and builds three document variants on that same range.
* **Range-scoped surgical edit** rebuilds only unlocked decisions whose beats
  intersect a highlighted ``[t0, t1]``, remaps output times through a cut map
  and drops reveals whose anchored word was deleted.
* **History** stores accepted document snapshots per run so Studio Undo and
  the correction ledger share one source of truth.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from schemas.edit import parse_edit_document

from .graphic_direction import (
    heuristic_decisions,
    max_cues_for_duration,
    plan_graphics_for_clip,
    validate_and_build_cues,
)
from .story_beats import (
    build_story_beats,
    numbered_words,
    summarize_beats,
)

LOOK_AUDITION_VERSION = "look-audition-v1"

LOOK_ORDER: tuple[str, ...] = ("original", "quiet", "illustrated")

# Project-level Look tokens. Rendering engines may consume these directly; the
# deterministic Python side owns density and selection semantics.
LOOKS: dict[str, dict[str, Any]] = {
    "original": {
        "id": "original",
        "label": "Original",
        "palette": {
            "background": "#141519",
            "surface": "#1E2026",
            "ink": "#FAF8F3",
            "muted": "#9AA0A6",
            "accent": "#2546D8",
            "accent_soft": "#E6EBFF",
        },
        "type_scale": 1.0,
        "easing": "power3.out",
        "sfx_palette": ["hit", "whoosh", "pop"],
        "graphic_density": 1.0,
    },
    "quiet": {
        "id": "quiet",
        "label": "Quiet",
        "palette": {
            "background": "#F6F3EC",
            "surface": "#FAF8F3",
            "ink": "#141519",
            "muted": "#6E6A61",
            "accent": "#2546D8",
            "accent_soft": "#E9ECF7",
        },
        "type_scale": 0.92,
        "easing": "power2.out",
        "sfx_palette": ["tick"],
        "graphic_density": 0.35,
    },
    "illustrated": {
        "id": "illustrated",
        "label": "Illustrated",
        "palette": {
            "background": "#161A2E",
            "surface": "#222A4F",
            "ink": "#FFFDF7",
            "muted": "#B7C0E6",
            "accent": "#FF5A36",
            "accent_soft": "#FFE3D9",
        },
        "type_scale": 1.08,
        "easing": "power4.out",
        "sfx_palette": ["pop", "rise", "hit", "whoosh"],
        "graphic_density": 1.0,
    },
}

# Density lowers in this order. Factual callouts are never removed by the dial.
DENSITY_REMOVAL_ORDER: tuple[str, ...] = (
    "gfx_list_reveal",
    "gfx_kinetic_stat",
    "gfx_chapter_card",
)
FACTUAL_CALLOUT_SPECS: frozenset[str] = frozenset(
    {"gfx_callout_arrow", "gfx_lower_third", "gfx_name_tag", "gfx_quote_card"}
)


def list_looks() -> list[dict[str, Any]]:
    """Return the three Look token sets in canonical order (deep copies)."""
    return [copy.deepcopy(LOOKS[name]) for name in LOOK_ORDER]


def look_tokens(name: str = "original") -> dict[str, Any]:
    """Resolve a Look name to its token set. Unknown names raise ``ValueError``."""
    key = str(name or "original").strip().lower()
    if key not in LOOKS:
        raise ValueError(
            f"unknown look {name!r}; expected one of: {', '.join(LOOK_ORDER)}"
        )
    return copy.deepcopy(LOOKS[key])


# --------------------------------------------------------------------------- #
# Density filter
# --------------------------------------------------------------------------- #


def _clamp_density(value: Any, *, default: float = 1.0) -> float:
    if value is None:
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return max(0.0, min(1.0, number))


def filter_cues_by_density(
    cues: Sequence[Mapping[str, Any]] | None,
    density: float,
) -> list[dict[str, Any]]:
    """Return a strictly nested subset of ``cues`` for ``density`` in 0..1.

    Removing density removes removable overlays starting with
    ``gfx_list_reveal``, then ``gfx_kinetic_stat``, then
    ``gfx_chapter_card``, then other non-factual overlays. Factual callouts
    remain for every density > 0. At density 0 only factual callouts and
    captions (which live outside this list) stay.
    """
    items = [copy.deepcopy(dict(cue)) for cue in (cues or []) if isinstance(cue, Mapping)]
    amount = _clamp_density(density)
    removable: list[tuple[int, dict[str, Any]]] = []
    factual: list[tuple[int, dict[str, Any]]] = []
    for index, cue in enumerate(items):
        spec_id = str(cue.get("spec_id") or "")
        if spec_id in FACTUAL_CALLOUT_SPECS:
            factual.append((index, cue))
        else:
            removable.append((index, cue))
    if not removable:
        return items
    if amount >= 1.0 - 1e-9:
        keep_count = len(removable)
    elif amount <= 0.0:
        keep_count = 0
    else:
        keep_count = min(
            len(removable), int(math.ceil(len(removable) * amount - 1e-9))
        )

    def priority(item: tuple[int, dict[str, Any]]) -> tuple[int, float, int]:
        index, cue = item
        spec_id = str(cue.get("spec_id") or "")
        try:
            rank = DENSITY_REMOVAL_ORDER.index(spec_id)
        except ValueError:
            rank = len(DENSITY_REMOVAL_ORDER)
        # Within the same priority remove later cues first so the earliest
        # story beat tends to survive when the dial is turned down.
        return (rank, -float(cue.get("t0", 0.0) or 0.0), -index)

    ordered = sorted(removable, key=priority)
    kept_indices = {
        index
        for index, _cue in ordered[len(ordered) - keep_count:]
    } if keep_count > 0 else set()
    kept_indices.update(index for index, _cue in factual)
    return [cue for index, cue in enumerate(items) if index in kept_indices]


def apply_density_to_document(
    document: Mapping[str, Any],
    density: float,
    *,
    look: str | None = None,
) -> dict[str, Any]:
    """Return a copy of ``document`` with its catalog graphics filtered."""
    updated = copy.deepcopy(dict(document))
    meta = dict(updated.get("meta") or {})
    overrides = dict(meta.get("style_overrides") or {})
    cues = overrides.get("graphics")
    if isinstance(cues, list):
        overrides["graphics"] = filter_cues_by_density(cues, density)
    overrides["graphics_density"] = round(_clamp_density(density), 4)
    if look in LOOKS:
        tokens = look_tokens(look)
        # Respect an explicit density override on top of the Look token.
        tokens["graphic_density"] = round(_clamp_density(density), 4)
        overrides["look"] = look
        overrides["look_tokens"] = tokens
    meta["style_overrides"] = overrides
    updated["meta"] = meta
    return updated


# --------------------------------------------------------------------------- #
# Audition passage selector + variants
# --------------------------------------------------------------------------- #


def _duration_from_words(words: Sequence[Mapping[str, Any]], duration: float | None) -> float:
    if duration is not None and float(duration) > 0:
        return float(duration)
    if words:
        return max(float(word.get("t1", 0.0)) for word in words) + 0.25
    return 0.0


def select_audition_passage(
    transcript: Mapping[str, Any] | None = None,
    *,
    captions: Sequence[Mapping[str, Any]] | None = None,
    duration: float = 0.0,
    beats: Sequence[Mapping[str, Any]] | None = None,
    target_min: float = 10.0,
    target_max: float = 15.0,
) -> dict[str, Any]:
    """Pick a deterministic 10–15 s claim -> example -> pause window.

    The selector scores windows over story beats: a claim (sequence/stat/
    chapter) followed by an example/explanation and a trailing pause beats a
    flat slice of the transcript. It falls back to the whole clip when the
    source is shorter than ``target_min``.
    """
    words = numbered_words(transcript, captions, duration=float(duration) if duration and duration > 0 else None)
    total = _duration_from_words(words, duration)
    if total <= 0:
        return {
            "t0": 0.0,
            "t1": 0.0,
            "duration": 0.0,
            "band": "empty",
            "beat_ids": [],
            "beats": [],
            "has_claim": False,
            "has_example": False,
            "has_pause": False,
            "reason": "No timed words or duration available.",
        }
    beat_list = [dict(beat) for beat in (beats or [])]
    if not beat_list and words:
        beat_list = build_story_beats(words, total)

    if not beat_list:
        t0, t1 = _fit_window(0.0, min(total, target_max), total, target_min, target_max)
        return {
            "t0": round(t0, 3),
            "t1": round(t1, 3),
            "duration": round(t1 - t0, 3),
            "band": _band(t1 - t0, target_min, target_max),
            "beat_ids": [],
            "beats": [],
            "has_claim": False,
            "has_example": False,
            "has_pause": False,
            "reason": "Fallback window: no story beats were available.",
        }

    best: tuple[float, int, int, float, float, float] | None = None
    for i, start_beat in enumerate(beat_list):
        for j in range(i, len(beat_list)):
            end_beat = beat_list[j]
            t0 = float(start_beat.get("t0", 0.0))
            raw_t1 = min(total, float(end_beat.get("t1", 0.0)))
            if j + 1 < len(beat_list):
                next_t0 = float(beat_list[j + 1].get("t0", raw_t1))
                gap = max(0.0, next_t0 - raw_t1)
            else:
                gap = max(0.0, total - raw_t1)
            # Include up to one second of trailing silence as the pause.
            t1 = min(total, raw_t1 + min(gap, 1.0)) if gap > 0 else raw_t1
            t0, t1 = _fit_window(t0, t1, total, target_min, target_max)
            span = t1 - t0
            selected = beat_list[i : j + 1]
            intents = [str(beat.get("intent") or "") for beat in selected]
            has_claim = any(intent in {"sequence", "stat", "chapter"} for intent in intents)
            has_example = any(intent in {"explain", "sequence", "stat"} for intent in intents)
            has_pause = gap >= 0.55 or (j == len(beat_list) - 1 and total - raw_t1 >= 0.25)
            score = 0.0
            if target_min - 1e-6 <= span <= target_max + 1e-6:
                score += 20.0
            else:
                score -= min(12.0, abs(span - (target_min + target_max) / 2.0))
            if has_claim:
                score += 4.0
            if has_example:
                score += 2.0
            if has_claim and has_example and len(selected) >= 2:
                score += 3.0
            if has_pause:
                score += 2.5
            if len(selected) >= 2:
                score += 1.0
            # Prefer earlier windows when scores tie, and slightly prefer a
            # non-hold opening so the audition starts on content.
            if str(start_beat.get("intent") or "") in {"confession", "reaction"}:
                score -= 0.5
            candidate = (score, -i, j, t0, t1, len(selected))
            if best is None or candidate > best:
                best = candidate

    assert best is not None
    _score, neg_i, j, t0, t1, _count = best
    i = -neg_i
    selected_beats = beat_list[i : j + 1]
    intents = [str(beat.get("intent") or "") for beat in selected_beats]
    has_claim = any(intent in {"sequence", "stat", "chapter"} for intent in intents)
    has_example = any(intent in {"explain", "sequence", "stat"} for intent in intents)
    raw_end = min(total, float(selected_beats[-1].get("t1", t1)))
    next_t0 = (
        float(beat_list[j + 1].get("t0", total)) if j + 1 < len(beat_list) else total
    )
    has_pause = (next_t0 - raw_end) >= 0.55 or (
        j == len(beat_list) - 1 and total - raw_end >= 0.25
    )
    span = t1 - t0
    band = _band(span, target_min, target_max)
    reason = (
        "Selected a claim -> example -> pause window."
        if has_claim and has_example and has_pause
        else "Selected the best story-beat window for audition."
    )
    return {
        "t0": round(t0, 3),
        "t1": round(t1, 3),
        "duration": round(span, 3),
        "band": band,
        "beat_ids": [str(beat.get("id") or "") for beat in selected_beats],
        "beats": summarize_beats(selected_beats),
        "words": [
            dict(word)
            for word in words
            if float(word.get("t1", 0.0)) > t0 + 1e-6 and float(word.get("t0", 0.0)) < t1 - 1e-6
        ],
        "has_claim": has_claim,
        "has_example": has_example,
        "has_pause": has_pause,
        "reason": reason,
    }


def _fit_window(
    t0: float, t1: float, total: float, target_min: float, target_max: float
) -> tuple[float, float]:
    """Clamp a window toward the target band without crossing ``total``."""
    start = max(0.0, min(float(t0), total))
    end = max(start, min(float(t1), total))
    if total <= target_min:
        return 0.0, total
    span = end - start
    if span < target_min:
        # Prefer extending into the trailing pause before pulling the start back.
        end = min(total, start + target_min)
        if end - start < target_min:
            start = max(0.0, end - target_min)
    span = end - start
    if span > target_max:
        end = start + target_max
        if end > total:
            end = total
            start = max(0.0, end - target_max)
    return round(start, 3), round(end, 3)


def _band(span: float, target_min: float, target_max: float) -> str:
    if span < target_min - 1e-6:
        return "short"
    if span > target_max + 1e-6:
        return "long"
    return "target"


def build_audition_variants(
    document: Mapping[str, Any],
    *,
    transcript: Mapping[str, Any] | None = None,
    captions: Sequence[Mapping[str, Any]] | None = None,
    layout_segments: Sequence[Mapping[str, Any]] | None = None,
    duration: float | None = None,
    passage: Mapping[str, Any] | None = None,
    looks: Sequence[str] = LOOK_ORDER,
    request_fn: Any | None = None,
) -> dict[str, Any]:
    """Return ``original`` / ``quiet`` / ``illustrated`` variants on one range.

    Each variant is a complete, valid ``EditDocument`` deep copy with the Look
    tokens applied to ``meta.style_overrides`` and its catalog cues filtered by
    the Look's graphic density. The selected passage is returned alongside so
    the caller can play the same audio window for all three.
    """
    base_document = copy.deepcopy(dict(document))
    doc_duration = float(duration or base_document.get("duration") or 0.0)
    doc_captions = list(captions) if captions is not None else list(base_document.get("captions") or [])
    doc_layout = (
        list(layout_segments)
        if layout_segments is not None
        else list(base_document.get("layout_segments") or [])
    )
    resolved_passage = (
        copy.deepcopy(dict(passage))
        if isinstance(passage, Mapping)
        else select_audition_passage(
            transcript,
            captions=doc_captions,
            duration=doc_duration,
        )
    )
    range_t0 = float(resolved_passage.get("t0", 0.0))
    range_t1 = float(resolved_passage.get("t1", doc_duration))

    overrides = dict((base_document.get("meta") or {}).get("style_overrides") or {})
    base_cues = [
        copy.deepcopy(dict(cue))
        for cue in (overrides.get("graphics") or [])
        if isinstance(cue, Mapping)
    ]
    beats_for_doc = list(overrides.get("story_beats") or [])
    if not base_cues and transcript is not None and doc_duration > 0:
        plan = plan_graphics_for_clip(
            transcript,
            captions=doc_captions,
            layout_segments=doc_layout,
            duration=doc_duration,
            request_fn=request_fn,
            density=1.0,
        )
        base_cues = [
            copy.deepcopy(dict(cue))
            for cue in (plan.get("graphics") or [])
            if isinstance(cue, Mapping)
        ]
        if not beats_for_doc:
            beats_for_doc = list(plan.get("beats") or [])

    variants: list[dict[str, Any]] = []
    for look_name in looks:
        tokens = look_tokens(look_name)
        variant = copy.deepcopy(base_document)
        meta = dict(variant.get("meta") or {})
        variant_overrides = dict(meta.get("style_overrides") or {})
        filtered_cues = filter_cues_by_density(base_cues, tokens["graphic_density"])
        if base_cues:
            variant_overrides["graphics"] = filtered_cues
            variant_overrides["graphics_density"] = tokens["graphic_density"]
        variant_overrides["look"] = look_name
        variant_overrides["look_tokens"] = copy.deepcopy(tokens)
        variant_overrides["palette"] = copy.deepcopy(tokens["palette"])
        variant_overrides["type_scale"] = tokens["type_scale"]
        variant_overrides["easing"] = tokens["easing"]
        variant_overrides["sfx_palette"] = list(tokens["sfx_palette"])
        if beats_for_doc and "story_beats" not in variant_overrides:
            variant_overrides["story_beats"] = copy.deepcopy(beats_for_doc)
        meta["style_overrides"] = variant_overrides
        variant["meta"] = meta
        # SFX palette is part of the Look; keep only cues the Look allows.
        allowed_sfx = set(tokens["sfx_palette"])
        if isinstance(variant.get("sfx"), list):
            variant["sfx"] = [
                cue
                for cue in variant["sfx"]
                if not isinstance(cue, Mapping)
                or not allowed_sfx
                or str(cue.get("id") or "") in allowed_sfx
            ]
        removed = max(0, len(base_cues) - len(filtered_cues))
        variants.append(
            {
                "look": look_name,
                "label": tokens["label"],
                "t0": round(range_t0, 3),
                "t1": round(range_t1, 3),
                "tokens": tokens,
                "document": variant,
                "delta": {
                    "range": {"t0": round(range_t0, 3), "t1": round(range_t1, 3)},
                    "graphics_count": len(filtered_cues),
                    "graphics_removed": removed,
                    "spec_ids": [str(cue.get("spec_id") or "") for cue in filtered_cues],
                    "changed": {
                        key: tokens[key]
                        for key in (
                            "palette",
                            "type_scale",
                            "easing",
                            "sfx_palette",
                            "graphic_density",
                        )
                    },
                },
            }
        )
    return {
        "version": LOOK_AUDITION_VERSION,
        "passage": resolved_passage,
        "range": {"t0": round(range_t0, 3), "t1": round(range_t1, 3)},
        "variants": variants,
    }


# --------------------------------------------------------------------------- #
# Cut map + time remapping
# --------------------------------------------------------------------------- #


def _as_interval(item: Any) -> tuple[float, float] | None:
    if isinstance(item, Mapping):
        a = item.get("t0", item.get("start", item.get("src_t0")))
        b = item.get("t1", item.get("end", item.get("src_t1")))
    elif isinstance(item, Sequence) and not isinstance(item, (str, bytes)) and len(item) >= 2:
        a, b = item[0], item[1]
    else:
        return None
    try:
        t0, t1 = float(a), float(b)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(t0) and math.isfinite(t1)) or t1 <= t0:
        return None
    return t0, t1


def _merge_ranges(ranges: Iterable[tuple[float, float]]) -> list[tuple[float, float]]:
    ordered = sorted((max(0.0, a), b) for a, b in ranges if b > a)
    merged: list[tuple[float, float]] = []
    for a, b in ordered:
        if merged and a <= merged[-1][1] + 1e-6:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


@dataclass
class CutMap:
    """Piecewise source -> output time mapping with deleted source spans."""

    segments: list[tuple[float, float, float, float]]
    source_duration: float
    deleted: list[tuple[float, float]]

    @property
    def duration(self) -> float:
        return max((out1 for _s0, _s1, _o0, out1 in self.segments), default=0.0)

    def is_deleted(self, t: float) -> bool:
        value = float(t)
        return any(a - 1e-6 <= value < b - 1e-6 for a, b in self.deleted)

    def map_start(self, t: float) -> float:
        value = float(t)
        if value <= 0.0:
            return 0.0
        for src0, src1, out0, out1 in self.segments:
            if value < src0:
                return out0
            if value <= src1:
                return out0 + max(0.0, min(src1 - src0, value - src0))
        return self.duration

    def map_end(self, t: float) -> float:
        value = float(t)
        if value <= 0.0:
            return 0.0
        previous_end = 0.0
        for src0, src1, out0, out1 in self.segments:
            if value < src0:
                return previous_end
            if value <= src1:
                return out0 + max(0.0, min(src1 - src0, value - src0))
            previous_end = out1
        return self.duration

    def map_interval(self, a: float, b: float) -> tuple[float, float] | None:
        start, end = float(a), float(b)
        if end <= start:
            return None
        overlaps = [
            seg
            for seg in self.segments
            if min(end, seg[1]) > max(start, seg[0]) + 1e-7
        ]
        if not overlaps:
            return None
        first = overlaps[0]
        last = overlaps[-1]
        out0 = first[2] + max(0.0, min(first[1], max(start, first[0])) - first[0])
        out1 = last[2] + max(0.0, min(last[1], end) - last[0])
        if out1 <= out0 + 1e-7:
            return None
        return out0, out1


def build_cut_map(cut_map: Any, source_duration: float) -> CutMap:
    """Normalise flexible cut-map input into a :class:`CutMap`.

    Accepted shapes:
    * ``None`` — identity mapping.
    * ``{"deletions": [[t0, t1], ...]}`` (also ``deleted``/``cuts``/``removed``)
      — removed source intervals.
    * ``{"segments": [{"src_t0", "src_t1", "out_t0", "out_t1"}, ...]}`` —
      kept source segments; output times default to contiguous placement.
    * A list of kept-segment dicts or a list of deletion pairs/dicts.
    """
    duration = max(0.0, float(source_duration or 0.0))
    if cut_map is None:
        return CutMap([(0.0, duration, 0.0, duration)], duration, [])

    kept_raw: Any = None
    deletions_raw: Any = None
    if isinstance(cut_map, CutMap):
        return cut_map
    if isinstance(cut_map, Mapping):
        if isinstance(cut_map.get("segments"), Sequence):
            kept_raw = cut_map.get("segments")
        else:
            for key in ("deletions", "deleted", "cuts", "removed"):
                if key in cut_map:
                    deletions_raw = cut_map.get(key)
                    break
    elif isinstance(cut_map, Sequence):
        items = list(cut_map)
        if items and all(
            isinstance(item, Mapping)
            and ("src_t0" in item or "source_t0" in item)
            for item in items
        ):
            kept_raw = items
        else:
            deletions_raw = items

    if kept_raw is not None:
        segments: list[tuple[float, float, float, float]] = []
        cursor = 0.0
        for item in kept_raw:
            if not isinstance(item, Mapping):
                interval = _as_interval(item)
                if interval is None:
                    continue
                src0, src1 = interval
                src0 = max(0.0, min(duration, src0)) if duration > 0 else max(0.0, src0)
                src1 = max(src0, min(duration, src1)) if duration > 0 else src1
                if src1 <= src0:
                    continue
                out0 = cursor
                out1 = cursor + (src1 - src0)
                segments.append((src0, src1, out0, out1))
                cursor = out1
                continue
            src0 = item.get("src_t0", item.get("source_t0", item.get("t0")))
            src1 = item.get("src_t1", item.get("source_t1", item.get("t1")))
            if src0 is None or src1 is None:
                continue
            try:
                s0 = max(0.0, float(src0))
                s1 = float(src1)
            except (TypeError, ValueError):
                continue
            if duration > 0:
                s0 = min(duration, s0)
                s1 = min(duration, s1)
            if s1 <= s0:
                continue
            try:
                o0 = float(item["out_t0"]) if item.get("out_t0") is not None else cursor
            except (TypeError, ValueError):
                o0 = cursor
            try:
                o1 = float(item["out_t1"]) if item.get("out_t1") is not None else o0 + (s1 - s0)
            except (TypeError, ValueError):
                o1 = o0 + (s1 - s0)
            if o1 <= o0:
                continue
            segments.append((s0, s1, o0, o1))
            cursor = max(cursor, o1)
        segments.sort(key=lambda seg: (seg[2], seg[0]))
        if not segments:
            return CutMap([], duration, [(0.0, duration)] if duration > 0 else [])
        # Derive deleted source spans as the complement of kept segments.
        deleted: list[tuple[float, float]] = []
        cursor_src = 0.0
        for src0, src1, _o0, _o1 in sorted(segments, key=lambda seg: seg[0]):
            if src0 > cursor_src + 1e-6:
                deleted.append((cursor_src, src0))
            cursor_src = max(cursor_src, src1)
        if duration > 0 and cursor_src < duration - 1e-6:
            deleted.append((cursor_src, duration))
        return CutMap(list(segments), duration, _merge_ranges(deleted))

    raw_deletions = deletions_raw or []
    ranges: list[tuple[float, float]] = []
    for item in raw_deletions:
        interval = _as_interval(item)
        if interval is None:
            continue
        a, b = interval
        if duration > 0:
            a = max(0.0, min(duration, a))
            b = max(0.0, min(duration, b))
        if b > a:
            ranges.append((a, b))
    deletions = _merge_ranges(ranges)
    if not deletions:
        return CutMap([(0.0, duration, 0.0, duration)], duration, [])
    segments = []
    cursor_src = 0.0
    cursor_out = 0.0
    for a, b in deletions:
        if a > cursor_src + 1e-9:
            length = a - cursor_src
            segments.append((cursor_src, a, cursor_out, cursor_out + length))
            cursor_out += length
        cursor_src = max(cursor_src, b)
    if duration <= 0 or cursor_src < duration - 1e-9:
        tail_end = duration if duration > 0 else cursor_src
        if tail_end > cursor_src + 1e-9:
            length = tail_end - cursor_src
            segments.append((cursor_src, tail_end, cursor_out, cursor_out + length))
    return CutMap(segments, duration, deletions)


# --------------------------------------------------------------------------- #
# Range-scoped surgical edit
# --------------------------------------------------------------------------- #


def normalize_locked_spans(locks: Any) -> list[tuple[float, float]]:
    """Normalise ``meta.style_overrides.locks`` into sorted ``[t0, t1]`` pairs."""
    if not isinstance(locks, Sequence) or isinstance(locks, (str, bytes)):
        return []
    out: list[tuple[float, float]] = []
    for item in locks:
        interval = _as_interval(item)
        if interval is not None:
            out.append(interval)
    out.sort(key=lambda pair: pair[0])
    return out


def _cue_intersects(cue: Mapping[str, Any], t0: float, t1: float) -> bool:
    return (
        float(cue.get("t0", 0.0) or 0.0) < t1 - 1e-6
        and float(cue.get("t1", 0.0) or 0.0) > t0 + 1e-6
    )


def _cue_overlaps_locks(cue: Mapping[str, Any], locks: Sequence[tuple[float, float]]) -> bool:
    c0 = float(cue.get("t0", 0.0) or 0.0)
    c1 = float(cue.get("t1", 0.0) or 0.0)
    return any(c0 < lock1 - 1e-6 and c1 > lock0 + 1e-6 for lock0, lock1 in locks)


def _word_alive_at(
    timestamp: float,
    *,
    updated_words: Sequence[Mapping[str, Any]],
    cut: CutMap,
) -> bool:
    if cut.is_deleted(timestamp):
        return False
    if not updated_words:
        return True
    for word in updated_words:
        if float(word.get("t0", 0.0)) - 0.06 <= timestamp <= float(word.get("t1", 0.0)) + 0.06:
            return True
    return False


def _renumber_list_slots(cue: dict[str, Any], reveals: list[dict[str, Any]]) -> None:
    slots = cue.get("slots")
    if not isinstance(slots, Mapping):
        return
    item_names = [name for name in slots if str(name).startswith("item_")]
    if len(item_names) < 2:
        return

    def order(name: str) -> int:
        try:
            return int(str(name).split("_", 1)[1])
        except (TypeError, ValueError):
            return 999

    present_reveal_slots = {str(rev.get("slot") or "") for rev in reveals}
    mapping: dict[str, str] = {}
    new_slots: dict[str, Any] = {k: v for k, v in slots.items() if not str(k).startswith("item_")}
    counter = 1
    for name in sorted(item_names, key=order):
        if name not in present_reveal_slots:
            # A list item must be anchored to a reveal; drop stale slots.
            continue
        new_name = f"item_{counter}"
        mapping[name] = new_name
        new_slots[new_name] = slots[name]
        counter += 1
    for rev in reveals:
        old = str(rev.get("slot") or "")
        if old in mapping:
            rev["slot"] = mapping[old]
    cue["slots"] = new_slots


def _filter_deleted_reveals(
    cue: Mapping[str, Any],
    *,
    updated_words: Sequence[Mapping[str, Any]],
    cut: CutMap,
) -> dict[str, Any] | None:
    """Drop reveals whose anchored word was deleted; drop cue if none remain."""
    filtered = copy.deepcopy(dict(cue))
    reveals = filtered.get("reveals")
    if not isinstance(reveals, list) or not reveals:
        # A cue without reveals is kept unless its whole window was cut.
        if cut.map_interval(
            float(filtered.get("t0", 0.0) or 0.0),
            float(filtered.get("t1", 0.0) or 0.0),
        ) is None:
            return None
        return filtered
    surviving: list[dict[str, Any]] = []
    removed_any = False
    for reveal in reveals:
        if not isinstance(reveal, Mapping):
            continue
        anchor = reveal.get("t")
        alive = True
        if anchor is not None:
            alive = _word_alive_at(
                float(anchor), updated_words=updated_words, cut=cut
            )
        elif updated_words:
            word_id = str(reveal.get("word_id") or "")
            alive = any(str(word.get("id") or "") == word_id for word in updated_words)
        if alive:
            surviving.append(copy.deepcopy(dict(reveal)))
        else:
            removed_any = True
    if not surviving:
        return None
    if removed_any:
        _renumber_list_slots(filtered, surviving)
    filtered["reveals"] = surviving
    return filtered


def _remap_layout(
    segments: Sequence[Mapping[str, Any]], cut: CutMap, new_duration: float
) -> list[dict[str, Any]]:
    mapped: list[dict[str, Any]] = []
    for segment in segments or []:
        if not isinstance(segment, Mapping):
            continue
        interval = cut.map_interval(
            float(segment.get("t0", 0.0) or 0.0),
            float(segment.get("t1", 0.0) or 0.0),
        )
        if interval is None:
            continue
        nt0, nt1 = interval
        if nt1 - nt0 <= 1e-4:
            continue
        new_segment = copy.deepcopy(dict(segment))
        new_segment["t0"] = round(nt0, 3)
        new_segment["t1"] = round(nt1, 3)
        for crop in new_segment.get("crops") or []:
            if not isinstance(crop, Mapping):
                continue
            keyframes = crop.get("keyframes") or []
            mapped_kfs: list[dict[str, Any]] = []
            for kf in keyframes:
                if not isinstance(kf, Mapping):
                    continue
                kt = min(max(cut.map_start(float(kf.get("t", 0.0) or 0.0)), nt0), nt1)
                new_kf = copy.deepcopy(dict(kf))
                new_kf["t"] = round(kt, 3)
                if mapped_kfs and new_kf["t"] <= mapped_kfs[-1]["t"] + 1e-4:
                    # Collapsed deletion: keep one keyframe at the boundary.
                    mapped_kfs[-1] = new_kf
                else:
                    mapped_kfs.append(new_kf)
            if not mapped_kfs:
                base_kf = copy.deepcopy(dict(keyframes[0])) if keyframes else {
                    "t": round(nt0, 3), "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0
                }
                base_kf["t"] = round(nt0, 3)
                mapped_kfs = [base_kf]
            crop["keyframes"] = mapped_kfs
        mapped.append(new_segment)

    if not mapped:
        return [
            {
                "t0": 0.0,
                "t1": round(new_duration, 3),
                "type": "blur_fit",
                "crops": [],
            }
        ]
    mapped.sort(key=lambda seg: (float(seg["t0"]), float(seg["t1"])))
    fixed: list[dict[str, Any]] = []
    cursor = 0.0
    for segment in mapped:
        t0 = float(segment["t0"])
        t1 = float(segment["t1"])
        if t1 <= cursor + 1e-4:
            continue
        if abs(t0 - cursor) > 1e-3:
            t0 = cursor
        t0 = max(0.0, min(t0, new_duration))
        t1 = max(t0, min(t1, new_duration))
        if t1 - t0 <= 1e-4:
            continue
        segment["t0"] = round(t0, 3)
        segment["t1"] = round(t1, 3)
        for crop in segment.get("crops") or []:
            if not isinstance(crop, Mapping):
                continue
            for kf in crop.get("keyframes") or []:
                if isinstance(kf, Mapping):
                    kt = max(segment["t0"], min(segment["t1"], float(kf.get("t", 0.0))))
                    kf["t"] = round(kt, 3)
            kfs = crop.get("keyframes") or []
            # Guarantee strictly increasing times after clamping.
            deduped: list[dict[str, Any]] = []
            for kf in kfs:
                if deduped and float(kf["t"]) <= float(deduped[-1]["t"]) + 1e-4:
                    continue
                deduped.append(kf)
            if not deduped and kfs:
                deduped = [kfs[0]]
                deduped[0]["t"] = segment["t0"]
            crop["keyframes"] = deduped
        fixed.append(segment)
        cursor = float(segment["t1"])
    if not fixed:
        return [
            {
                "t0": 0.0,
                "t1": round(new_duration, 3),
                "type": "blur_fit",
                "crops": [],
            }
        ]
    if abs(float(fixed[-1]["t1"]) - new_duration) > 1e-3:
        fixed[-1]["t1"] = round(new_duration, 3)
        for crop in fixed[-1].get("crops") or []:
            if isinstance(crop, Mapping):
                for kf in crop.get("keyframes") or []:
                    if isinstance(kf, Mapping) and float(kf.get("t", 0.0)) > new_duration:
                        kf["t"] = round(new_duration, 3)
    return fixed


def _remap_captions(
    captions: Sequence[Mapping[str, Any]], cut: CutMap, new_duration: float
) -> list[dict[str, Any]]:
    mapped: list[dict[str, Any]] = []
    previous_end = 0.0
    for caption in captions or []:
        if not isinstance(caption, Mapping):
            continue
        words: list[dict[str, Any]] = []
        for word in caption.get("words") or []:
            if not isinstance(word, Mapping):
                continue
            interval = cut.map_interval(
                float(word.get("t0", 0.0) or 0.0),
                float(word.get("t1", 0.0) or 0.0),
            )
            if interval is None:
                continue
            wt0, wt1 = interval
            if wt1 - wt0 < 0.01:
                wt1 = wt0 + 0.01
            new_word = copy.deepcopy(dict(word))
            new_word["t0"] = round(wt0, 3)
            new_word["t1"] = round(wt1, 3)
            words.append(new_word)
        if not words:
            continue
        interval = cut.map_interval(
            float(caption.get("t0", 0.0) or 0.0),
            float(caption.get("t1", 0.0) or 0.0),
        )
        if interval is None:
            continue
        ct0, ct1 = interval
        ct0 = min(ct0, float(words[0]["t0"]))
        ct1 = max(ct1, float(words[-1]["t1"]))
        ct0 = max(ct0, previous_end, 0.0)
        if ct1 - ct0 < 0.25:
            ct1 = ct0 + 0.25
        if ct1 > new_duration + 1e-6:
            ct1 = new_duration
            if ct1 - ct0 < 0.25 - 1e-6:
                continue
        # Re-clamp words into the caption window, preserving monotonic order.
        cleaned: list[dict[str, Any]] = []
        cursor = ct0
        for word in words:
            wt0 = max(cursor, min(float(word["t0"]), ct1 - 0.01))
            wt1 = max(wt0 + 0.01, min(float(word["t1"]), ct1))
            if wt1 > ct1:
                wt1 = ct1
            if wt0 >= wt1:
                continue
            new_word = dict(word)
            new_word["t0"] = round(wt0, 3)
            new_word["t1"] = round(wt1, 3)
            cleaned.append(new_word)
            cursor = wt1
        if not cleaned:
            continue
        new_caption = copy.deepcopy(dict(caption))
        new_caption["t0"] = round(ct0, 3)
        new_caption["t1"] = round(max(ct1, float(cleaned[-1]["t1"])) if max(ct1, float(cleaned[-1]["t1"])) <= new_duration else new_duration, 3)
        new_caption["words"] = cleaned
        emphasis = new_caption.get("emphasis")
        if isinstance(emphasis, list):
            new_caption["emphasis"] = [
                index
                for index in emphasis
                if isinstance(index, int) and 0 <= index < len(cleaned)
            ]
        if float(new_caption["t1"]) - float(new_caption["t0"]) < 0.25 - 1e-6:
            if float(new_caption["t0"]) + 0.25 <= new_duration + 1e-6:
                new_caption["t1"] = round(float(new_caption["t0"]) + 0.25, 3)
            else:
                continue
        mapped.append(new_caption)
        previous_end = float(new_caption["t1"])
    return mapped


def _remap_simple_ranges(
    items: Sequence[Mapping[str, Any]] | None, cut: CutMap, *, min_span: float = 0.02
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items or []:
        if not isinstance(item, Mapping):
            continue
        interval = cut.map_interval(
            float(item.get("t0", 0.0) or 0.0),
            float(item.get("t1", 0.0) or 0.0),
        )
        if interval is None:
            continue
        nt0, nt1 = interval
        if nt1 - nt0 < min_span:
            continue
        new_item = copy.deepcopy(dict(item))
        new_item["t0"] = round(nt0, 3)
        new_item["t1"] = round(nt1, 3)
        out.append(new_item)
    return out


def _remap_fx(
    fx: Sequence[Mapping[str, Any]] | None, cut: CutMap, new_duration: float
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for effect in fx or []:
        if not isinstance(effect, Mapping):
            continue
        start = float(effect.get("t", 0.0) or 0.0)
        dur = float(effect.get("dur", 0.0) or 0.0)
        interval = cut.map_interval(start, start + max(dur, 0.05))
        if interval is None:
            continue
        ns, ne = interval
        if ne > new_duration:
            ne = new_duration
        if ne - ns < 0.04:
            continue
        if str(effect.get("type") or "") == "shake" and ns > 2.0 + 1e-6:
            continue
        new_effect = copy.deepcopy(dict(effect))
        new_effect["t"] = round(ns, 3)
        new_effect["dur"] = round(max(0.04, ne - ns), 3)
        # Guard against collapse-induced overlap with the previous effect.
        if out:
            prev = out[-1]
            prev_end = float(prev.get("t", 0.0)) + float(prev.get("dur", 0.0))
            if ns < prev_end - 1e-6:
                continue
        out.append(new_effect)
    return out


def _remap_sfx(
    sfx: Sequence[Mapping[str, Any]] | None, cut: CutMap, new_duration: float
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for cue in sfx or []:
        if not isinstance(cue, Mapping):
            continue
        start = float(cue.get("t", 0.0) or 0.0)
        if cut.is_deleted(start):
            continue
        mapped = cut.map_start(start)
        if mapped > new_duration + 1e-6:
            continue
        new_cue = copy.deepcopy(dict(cue))
        new_cue["t"] = round(min(mapped, new_duration), 3)
        out.append(new_cue)
    return out


def _map_graphics_cues(
    cues: Sequence[Mapping[str, Any]], cut: CutMap
) -> list[dict[str, Any]]:
    mapped: list[dict[str, Any]] = []
    for cue in cues:
        if not isinstance(cue, Mapping):
            continue
        interval = cut.map_interval(
            float(cue.get("t0", 0.0) or 0.0),
            float(cue.get("t1", 0.0) or 0.0),
        )
        if interval is None:
            continue
        nt0, nt1 = interval
        if nt1 - nt0 < 0.05:
            continue
        new_cue = copy.deepcopy(dict(cue))
        new_cue["t0"] = round(nt0, 3)
        new_cue["t1"] = round(nt1, 3)
        for reveal in new_cue.get("reveals") or []:
            if isinstance(reveal, Mapping) and reveal.get("t") is not None:
                reveal["t"] = round(cut.map_start(float(reveal["t"])), 3)
        mapped.append(new_cue)
    mapped.sort(key=lambda cue: (float(cue.get("t0", 0.0)), float(cue.get("t1", 0.0))))
    # Renumber deterministically and suppress any collapse-induced overlap.
    final: list[dict[str, Any]] = []
    for cue in mapped:
        if final and float(cue["t0"]) < float(final[-1]["t1"]) - 1e-6:
            continue
        final.append(cue)
    for index, cue in enumerate(final):
        cue["id"] = f"gfx_{index}"
    return final


def apply_range_edit(
    document: Mapping[str, Any],
    *,
    t0: float,
    t1: float,
    updated_transcript: Mapping[str, Any] | None = None,
    transcript: Mapping[str, Any] | None = None,
    cut_map: Any = None,
    locked_spans: Sequence[Any] | None = None,
    density: float | None = None,
    look: str | None = None,
    captions: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Rebuild only unlocked decisions intersecting ``[t0, t1]``.

    Parameters
    ----------
    document:
        Base V1 ``EditDocument`` (source-time timeline).
    t0, t1:
        Highlighted clip-relative source interval to rebuild.
    updated_transcript:
        Post-edit transcript in source time (words removed for deleted speech).
        When omitted, no new decisions are built; only deletion cleanup and
        time remapping happen.
    cut_map:
        Deleted source spans or kept source segments; see :func:`build_cut_map`.
    locked_spans:
        Defaults to ``meta.style_overrides.locks``. Locked cues are hard-kept
        and new decisions are validated against these spans.
    density / look:
        Optional density dial or Look name applied after rebuilding.

    Returns
    -------
    A validated canonical ``EditDocument`` dict.
    """
    doc = copy.deepcopy(dict(document))
    start = float(t0)
    end = float(t1)
    if not (math.isfinite(start) and math.isfinite(end)) or end <= start:
        raise ValueError("range edit requires t1 > t0")
    duration = float(doc.get("duration") or 0.0)
    if duration <= 0:
        raise ValueError("document duration must be positive")

    meta = dict(doc.get("meta") or {})
    doc["meta"] = meta
    overrides = dict(meta.get("style_overrides") or {})
    locks = (
        normalize_locked_spans(locked_spans)
        if locked_spans is not None
        else normalize_locked_spans(overrides.get("locks"))
    )
    cut = build_cut_map(cut_map, duration)
    new_duration = cut.duration if cut_map is not None else duration
    if new_duration <= 0:
        raise ValueError("cut map removes the entire document")

    tx = updated_transcript if updated_transcript is not None else transcript
    updated_words: list[dict[str, Any]] = []
    updated_beats: list[dict[str, Any]] = []
    words_by_id: dict[str, dict[str, Any]] = {}
    if tx is not None:
        updated_words = numbered_words(tx, duration=duration)
        updated_beats = build_story_beats(updated_words, duration)
        words_by_id = {str(word["id"]): word for word in updated_words}

    old_cues = [
        copy.deepcopy(dict(cue))
        for cue in (overrides.get("graphics") or [])
        if isinstance(cue, Mapping)
    ]
    kept_cues: list[dict[str, Any]] = []
    for cue in old_cues:
        cleaned = _filter_deleted_reveals(
            cue, updated_words=updated_words, cut=cut
        )
        if cleaned is None:
            continue
        if _cue_intersects(cue, start, end) and not _cue_overlaps_locks(cue, locks):
            # Unlocked decision inside the highlighted range gets rebuilt.
            continue
        kept_cues.append(cleaned)

    new_cues: list[dict[str, Any]] = []
    if tx is not None and updated_beats:
        range_beats = [
            beat
            for beat in updated_beats
            if float(beat["t1"]) > start + 1e-6 and float(beat["t0"]) < end - 1e-6
        ]
        if range_beats:
            look_density = (
                float(LOOKS[look]["graphic_density"])
                if look in LOOKS
                else None
            )
            effective_density = density if density is not None else look_density
            if effective_density is None:
                cap = max_cues_for_duration(duration)
            elif float(effective_density) <= 1.0:
                cap = int(
                    round(
                        max_cues_for_duration(duration)
                        * _clamp_density(effective_density)
                    )
                )
            else:
                cap = int(effective_density)
            decisions, _notes = heuristic_decisions(
                range_beats, words_by_id, duration=duration, density=cap
            )
            hero_windows = [
                (float(item.get("t0", 0.0)), float(item.get("t1", 0.0)))
                for item in doc.get("hero_text") or []
                if isinstance(item, Mapping) and item.get("enabled", True)
            ]
            built, _skipped, _errors = validate_and_build_cues(
                decisions,
                beats=range_beats,
                words_by_id=words_by_id,
                duration=duration,
                layout_segments=doc.get("layout_segments") or [],
                hero_windows=hero_windows,
                locked_spans=locks,
                source="range_edit",
                density=cap,
            )
            new_cues = [
                cue
                for cue in built
                if _filter_deleted_reveals(
                    cue, updated_words=updated_words, cut=cut
                )
                is not None
            ]

    combined_source = sorted(
        [*kept_cues, *new_cues],
        key=lambda cue: (float(cue.get("t0", 0.0)), float(cue.get("t1", 0.0))),
    )
    mapped_cues = _map_graphics_cues(combined_source, cut)

    look_density = (
        float(LOOKS[look]["graphic_density"]) if look in LOOKS else None
    )
    effective_density = density if density is not None else look_density
    if effective_density is not None:
        mapped_cues = filter_cues_by_density(mapped_cues, effective_density)

    # ---- Remap all remaining timed document fields to output time ----
    doc["duration"] = round(new_duration, 3)
    doc["layout_segments"] = _remap_layout(
        doc.get("layout_segments") or [], cut, new_duration
    )
    doc["captions"] = _remap_captions(
        doc.get("captions") or [], cut, new_duration
    )
    if "hero_text" in doc:
        doc["hero_text"] = _remap_simple_ranges(
            doc.get("hero_text") or [], cut, min_span=0.02
        )
    if "matte_ranges" in doc:
        remapped_mattes = _remap_simple_ranges(
            doc.get("matte_ranges") or [], cut, min_span=0.05
        )
        doc["matte_ranges"] = remapped_mattes
    doc["fx"] = _remap_fx(doc.get("fx") or [], cut, new_duration)
    doc["sfx"] = _remap_sfx(doc.get("sfx") or [], cut, new_duration)

    # ---- Story beats / graphics / locks provenance ----
    source_beats = (
        summarize_beats(updated_beats)
        if updated_beats
        else [copy.deepcopy(dict(beat)) for beat in (overrides.get("story_beats") or []) if isinstance(beat, Mapping)]
    )
    mapped_beats: list[dict[str, Any]] = []
    for beat in source_beats:
        interval = cut.map_interval(
            float(beat.get("t0", 0.0) or 0.0),
            float(beat.get("t1", 0.0) or 0.0),
        )
        if interval is None:
            continue
        new_beat = copy.deepcopy(dict(beat))
        new_beat["t0"] = round(interval[0], 3)
        new_beat["t1"] = round(interval[1], 3)
        mapped_beats.append(new_beat)

    overrides["graphics"] = mapped_cues
    overrides["graphics_source"] = "range_edit"
    if mapped_beats:
        overrides["story_beats"] = mapped_beats
    if locks:
        mapped_locks: list[list[float]] = []
        for lock0, lock1 in locks:
            interval = cut.map_interval(lock0, lock1)
            if interval is not None:
                mapped_locks.append(
                    [round(interval[0], 3), round(interval[1], 3)]
                )
        overrides["locks"] = mapped_locks
    if effective_density is not None:
        overrides["graphics_density"] = round(_clamp_density(effective_density), 4)
    if look in LOOKS:
        tokens = look_tokens(look)
        if effective_density is not None:
            tokens["graphic_density"] = round(_clamp_density(effective_density), 4)
        overrides["look"] = look
        overrides["look_tokens"] = tokens
        overrides["palette"] = copy.deepcopy(tokens["palette"])
        overrides["type_scale"] = tokens["type_scale"]
        overrides["easing"] = tokens["easing"]
        overrides["sfx_palette"] = list(tokens["sfx_palette"])
    overrides["last_range_edit"] = {
        "version": LOOK_AUDITION_VERSION,
        "range": {"t0": round(start, 3), "t1": round(end, 3)},
        "deleted": [[round(a, 3), round(b, 3)] for a, b in cut.deleted],
    }
    meta["style_overrides"] = overrides
    doc["meta"] = meta

    parsed = parse_edit_document(doc, source="range_edit")
    return parsed.model_dump(mode="json")


# --------------------------------------------------------------------------- #
# Reversible history store
# --------------------------------------------------------------------------- #


def _document_hash(document: Any) -> str:
    try:
        payload = json.dumps(
            document, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
    except (TypeError, ValueError):
        payload = repr(document)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class EditRunHistory:
    """Per-run snapshot stack of accepted ``EditDocument`` states.

    Entries are plain JSON-serialisable dicts (deep-copied on every boundary)
    so a snapshot can be persisted alongside the run or streamed to Studio.
    """

    def __init__(self, *, max_snapshots: int = 50) -> None:
        self._entries: dict[str, list[dict[str, Any]]] = {}
        self._lock = threading.RLock()
        self.max_snapshots = max(1, int(max_snapshots))

    def push_snapshot(
        self,
        run_id: str,
        document: Mapping[str, Any],
        *,
        label: str = "",
        action: str = "edit",
        metadata: Mapping[str, Any] | None = None,
        created_at: float | None = None,
    ) -> dict[str, Any]:
        """Append a deep copy of ``document`` to ``run_id``'s stack."""
        key = str(run_id)
        snapshot_doc = copy.deepcopy(dict(document))
        with self._lock:
            stack = self._entries.setdefault(key, [])
            entry = {
                "id": f"snap_{uuid.uuid4().hex[:10]}",
                "run_id": key,
                "sequence": (int(stack[-1].get("sequence", 0)) + 1) if stack else 1,
                "label": str(label or ""),
                "action": str(action or "edit"),
                "created_at": float(created_at if created_at is not None else time.time()),
                "doc_hash": _document_hash(snapshot_doc),
                "metadata": copy.deepcopy(dict(metadata or {})),
                "document": snapshot_doc,
            }
            stack.append(entry)
            if len(stack) > self.max_snapshots:
                del stack[: len(stack) - self.max_snapshots]
            return copy.deepcopy(entry)

    def current_snapshot(
        self, run_id: str, *, include_document: bool = False
    ) -> dict[str, Any] | None:
        key = str(run_id)
        with self._lock:
            stack = self._entries.get(key) or []
            if not stack:
                return None
            entry = copy.deepcopy(stack[-1])
        if not include_document:
            entry.pop("document", None)
        return entry

    def undo_snapshot(self, run_id: str) -> dict[str, Any] | None:
        """Revert to the previous accepted snapshot and return it.

        Pops the latest snapshot when at least two states exist and returns
        the restored previous snapshot (including its ``document``). With a
        single snapshot the earliest state is returned unchanged. Returns
        ``None`` when the run has no history.
        """
        key = str(run_id)
        with self._lock:
            stack = self._entries.get(key) or []
            if not stack:
                return None
            if len(stack) > 1:
                stack.pop()
            return copy.deepcopy(stack[-1])

    def list_snapshots(
        self, run_id: str, *, include_document: bool = True
    ) -> list[dict[str, Any]]:
        """List snapshots in chronological order (oldest first)."""
        key = str(run_id)
        with self._lock:
            stack = self._entries.get(key) or []
            entries = [copy.deepcopy(entry) for entry in stack]
        if not include_document:
            for entry in entries:
                entry.pop("document", None)
        return entries

    def clear(self, run_id: str | None = None) -> None:
        with self._lock:
            if run_id is None:
                self._entries.clear()
            else:
                self._entries.pop(str(run_id), None)

    def dump(self, run_id: str) -> list[dict[str, Any]]:
        """Serialisable snapshot list (same as ``list_snapshots``)."""
        return self.list_snapshots(run_id, include_document=True)

    def load(self, run_id: str, entries: Sequence[Mapping[str, Any]]) -> None:
        """Replace a run's stack from previously dumped JSON entries."""
        key = str(run_id)
        restored: list[dict[str, Any]] = []
        for raw in entries:
            if not isinstance(raw, Mapping):
                continue
            raw_doc = raw.get("document")
            if not isinstance(raw_doc, Mapping):
                continue
            entry = {
                "id": str(raw.get("id") or f"snap_{uuid.uuid4().hex[:10]}"),
                "run_id": key,
                "sequence": len(restored) + 1,
                "label": str(raw.get("label") or ""),
                "action": str(raw.get("action") or "edit"),
                "created_at": float(raw.get("created_at") or time.time()),
                "doc_hash": str(raw.get("doc_hash") or _document_hash(raw_doc)),
                "metadata": copy.deepcopy(dict(raw.get("metadata") or {})),
                "document": copy.deepcopy(dict(raw_doc)),
            }
            restored.append(entry)
        with self._lock:
            self._entries[key] = restored[-self.max_snapshots :]


edit_run_history = EditRunHistory()

# Module-level convenience wrappers around the shared singleton.
def push_snapshot(run_id: str, document: Mapping[str, Any], **kwargs: Any) -> dict[str, Any]:
    return edit_run_history.push_snapshot(run_id, document, **kwargs)


def undo_snapshot(run_id: str) -> dict[str, Any] | None:
    return edit_run_history.undo_snapshot(run_id)


def list_snapshots(run_id: str, **kwargs: Any) -> list[dict[str, Any]]:
    return edit_run_history.list_snapshots(run_id, **kwargs)


__all__ = [
    "DENSITY_REMOVAL_ORDER",
    "FACTUAL_CALLOUT_SPECS",
    "LOOKS",
    "LOOK_AUDITION_VERSION",
    "LOOK_ORDER",
    "CutMap",
    "EditRunHistory",
    "apply_density_to_document",
    "apply_range_edit",
    "build_audition_variants",
    "build_cut_map",
    "edit_run_history",
    "filter_cues_by_density",
    "list_looks",
    "list_snapshots",
    "look_tokens",
    "normalize_locked_spans",
    "push_snapshot",
    "select_audition_passage",
    "undo_snapshot",
]
