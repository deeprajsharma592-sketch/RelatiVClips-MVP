"""Edit taste ledger: the correction half of the moat (``docs/EDIT-PIVOT.md`` §2).

This module is the *pure* core of the taste agent. It owns three transforms and
nothing else:

1. :func:`diff_documents` — turn "before document → after document" into one
   typed correction event per change, each carrying the *minimal changed
   subtree* (charter §2.1). This is what makes a row re-readable as a rule
   later instead of being an opaque blob. Every kind in the closed set of 21
   (captions, cuts, graphics, transitions, zoom, b-roll, **audio cues**, mattes,
   **hero text**, layers) is emitted by name: a kind that cannot be named is a
   correction that is silently lost.
2. :func:`normalize_event` — validate/normalise a single raw correction against
   the closed :data:`CORRECTION_KINDS` set and stamp ``actor``/``model_id``.
3. :func:`extract_rules` / :func:`apply_rules` — fold repeated corrections into
   durable, inspectable predicates per creator (charter §2.2.2), then re-apply
   those predicates to a fresh document. Predicates are *content-relative* by
   construction: :func:`reject_absolute_time_predicate` refuses any predicate
   keyed on a second offset, and :func:`_rule` raises rather than emit one.
   Rules live in a table and are shown to the user, so they serialise through
   :func:`rule_to_json` / :func:`rules_from_json` with an explicit ``version``.

Contract (deliberate, do not relax):

* **Pure.** No database, no HTTP, no async, no wall clock, no unseeded
  randomness, no network. Every function is a total function of its arguments,
  so the same events always produce byte-identical rule JSON (the replay eval
  in charter §2.2.3 depends on that).
* **Append-only friendly.** Nothing here mutates its input. ``apply_rules``
  returns a new document; ``extract_rules`` returns new dicts.
* **Dependency-light.** Standard library only — the pydantic models live in
  ``schemas/edit.py`` and this layer must stay importable from a worker, a
  router, a test and a replay harness without pulling in SQLAlchemy.

The repository layer (``edit_correction_events``) and the ``edit_router``
endpoints are intentionally *not* here: see the wiring notes in the wave report.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Iterable, Mapping, Sequence

# --------------------------------------------------------------------------- #
# Closed sets (charter §2.1 — keep byte-identical to the charter)
# --------------------------------------------------------------------------- #

#: Every kind of correction the ledger accepts. Order follows the charter text
#: so a diff of this tuple against the doc is reviewable at a glance.
CORRECTION_KINDS: tuple[str, ...] = (
    "caption_move",
    "caption_text",
    "caption_style",
    "caption_add",
    "caption_delete",
    "cut_in",
    "cut_out",
    "graphic_add",
    "graphic_swap",
    "graphic_move",
    "graphic_delete",
    "transition_swap",
    "zoom_toggle",
    "broll_swap",
    "audio_swap",
    "matte_disable",
    "hero_toggle",
    "layer_order",
    "accept",
    "reject",
    "export",
)

CORRECTION_KIND_SET: frozenset[str] = frozenset(CORRECTION_KINDS)

#: Who produced the row. ``user`` is the default because the whole point of the
#: ledger is user corrections; ``system`` is a deterministic gate, ``model`` is
#: an LLM/vision decision that was applied without the creator touching it.
ACTOR_KINDS: tuple[str, ...] = ("user", "system", "model")

#: Version stamped on every derived rule so an old rule set can be replayed
#: against a new extractor without ambiguity (charter §2.2.2: "versioned").
#: Bumped to 2.0.0 when predicates stopped carrying absolute learned windows
#: (charter §2.2, ruling of 2026-12-27) and gained ``basis``.
RULE_VERSION = "2.0.0"

#: How a rule's scope was established. ``beat`` is the strong case (the run
#: supplied semantic beats); ``relative-window`` is the no-beat fallback and is
#: always marked low confidence; ``global`` is a preference with no time scope
#: at all (caption height, caption look), so no beat is needed.
RULE_BASES: tuple[str, ...] = ("beat", "relative-window", "global")


#: Correction events are the ledger; a rule needs this many independent
#: corrections before it is allowed to claim it is a preference.
DEFAULT_MIN_SUPPORT = 3

# Canvas safe band for caption centres, mirroring ``Caption.y_pct`` in
# ``schemas/edit.py`` (ge=5, le=95).
CAPTION_Y_MIN = 5.0
CAPTION_Y_MAX = 95.0

# Caption-height thirds. Used to turn scattered ``y_pct`` corrections into one
# human sentence ("captions bottom-third") instead of a magic number.
_Y_BANDS: tuple[tuple[str, float, float], ...] = (
    ("top", CAPTION_Y_MIN, 100.0 / 3.0),
    ("middle", 100.0 / 3.0, 200.0 / 3.0),
    ("bottom", 200.0 / 3.0, CAPTION_Y_MAX),
)

#: Clip-position bands, expressed as fractions of the clip duration, never as
#: seconds (charter §2.2: "Rules must be content-relative, never absolute-time").
#: ``(name, low, high, human phrase)``; the last band is the fallback used when
#: the correction carries no duration to divide by.
_POSITION_BANDS: tuple[tuple[str, float, float, str], ...] = (
    ("first_third", 0.0, 1.0 / 3.0, "in the first third of the clip"),
    ("middle", 1.0 / 3.0, 2.0 / 3.0, "in the middle of the clip"),
    ("last_third", 2.0 / 3.0, 1.0, "in the last third of the clip"),
    ("whole_clip", 0.0, 1.0, "anywhere in the clip"),
)

#: The ``relative_window`` a band stands for, rounded once so rule JSON is
#: byte-stable ([0.0, 0.333] / [0.333, 0.667] / [0.667, 1.0] / [0.0, 1.0]).
_POSITION_WINDOW: dict[str, list[float]] = {
    name: [round(low, 3), round(high, 3)] for name, low, high, _phrase in _POSITION_BANDS
}

#: Human phrase per band, used in ``human_text``.
_POSITION_TEXT: dict[str, str] = {
    name: phrase for name, _low, _high, phrase in _POSITION_BANDS
}

# Default duration applied by ``apply_rules`` for a non-cut transition. Matches
# the 0.4s feel of the existing edit profile defaults.
_TRANSITION_DEFAULT_DUR = 0.4


# --------------------------------------------------------------------------- #
# Small numeric / JSON helpers (deterministic by construction)
# --------------------------------------------------------------------------- #


def _round(value: float, digits: int = 6) -> float:
    """Round and normalise -0.0 so equal inputs hash equal."""
    rounded = round(float(value), digits)
    return 0.0 if rounded == 0 else rounded


def _num(value: Any) -> float | None:
    """Return a finite float, or None. ``bool`` is not a number here."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _canonical(value: Any) -> str:
    """Stable JSON text: sorted keys, tight separators, no NaN surprises."""
    return json.dumps(
        _json_safe(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def _json_safe(value: Any) -> Any:
    """Recursively coerce to plain JSON types with sorted keys.

    Everything in this module is stored in JSON columns, so "safe" has to mean
    deterministic: mapping keys are sorted, tuples become lists, and anything
    exotic degrades to ``str`` rather than raising inside a ledger write.
    """
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return _round(value) if math.isfinite(value) else str(value)
    if isinstance(value, Mapping):
        return {
            str(key): _json_safe(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return str(value)


def _maps(value: Any) -> list[Mapping[str, Any]]:
    """The mapping entries of a list-ish document field, in document order."""
    if not isinstance(value, (list, tuple)):
        return []
    return [item for item in value if isinstance(item, Mapping)]


def _time_key(item: Mapping[str, Any], field: str) -> tuple[str, float] | None:
    moment = _num(item.get(field))
    return None if moment is None else (field, _round(moment, 3))


def _changed(
    before: Mapping[str, Any], after: Mapping[str, Any], fields: Sequence[str]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return only the fields that differ, as two minimal fragments.

    This is the "smallest changed subtree" rule from charter §2.1: a caption
    whose ``y_pct`` moved must never be logged as the whole caption, let alone
    the whole document.
    """
    before_fragment: dict[str, Any] = {}
    after_fragment: dict[str, Any] = {}
    for field in fields:
        old = before.get(field)
        new = after.get(field)
        if _canonical(old) != _canonical(new):
            before_fragment[field] = _json_safe(old)
            after_fragment[field] = _json_safe(new)
    return before_fragment, after_fragment


def _event(
    kind: str,
    scene_ref: Mapping[str, Any],
    before: Any,
    after: Any,
    t_on_timeline: float | None,
) -> dict[str, Any]:
    """Build one correction event in the canonical ledger shape."""
    moment = _num(t_on_timeline)
    return {
        "kind": kind,
        "scene_ref": _json_safe(scene_ref),
        "before": _json_safe(before),
        "after": _json_safe(after),
        "t_on_timeline": _round(max(0.0, moment)) if moment is not None else 0.0,
    }


def _match(
    before: Sequence[Mapping[str, Any]],
    after: Sequence[Mapping[str, Any]],
    primary,
    secondary=None,
) -> list[tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]]:
    """Pair two ordered lists of document objects.

    ``primary`` maps ``(index, item) -> key``; objects sharing a key are paired
    in order. ``secondary`` is an optional identity fallback used when a
    primary key moved (for example a caption dragged half a second later).
    Unpaired objects come back as ``(item, None)`` / ``(None, item)``.

    Pairing by identity, not by index, is what keeps a single inserted scene
    node from being reported as a rename of everything after it.
    """
    buckets: dict[Any, list[int]] = {}
    for index, item in enumerate(after):
        buckets.setdefault(primary(index, item), []).append(index)

    used: set[int] = set()
    pairs: list[tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]] = []
    pending_before: list[Mapping[str, Any]] = []

    for index, item in enumerate(before):
        candidates = buckets.get(primary(index, item)) or []
        match = None
        while candidates:
            candidate = candidates.pop(0)
            if candidate not in used:
                match = candidate
                break
        if match is None:
            pending_before.append(item)
        else:
            used.add(match)
            pairs.append((item, after[match]))

    remaining_after = [item for index, item in enumerate(after) if index not in used]

    if pending_before and remaining_after:
        still_before: list[Mapping[str, Any]] = []
        for item in pending_before:
            wanted = secondary(item) if secondary is not None else None
            found = None
            if wanted is not None:
                for position, candidate in enumerate(remaining_after):
                    if secondary(candidate) == wanted:
                        found = position
                        break
            if found is None:
                still_before.append(item)
            else:
                pairs.append((item, remaining_after.pop(found)))
        pending_before = still_before

    pairs.extend((item, None) for item in pending_before)
    pairs.extend((None, item) for item in remaining_after)
    return pairs


def _word_texts(caption: Mapping[str, Any]) -> tuple[str, ...]:
    """The exact on-screen words, ignoring their timings."""
    words = caption.get("words")
    if not isinstance(words, (list, tuple)):
        return ()
    tokens: list[str] = []
    for word in words:
        if isinstance(word, Mapping):
            tokens.append(str(word.get("w") or ""))
        else:
            tokens.append(str(word))
    return tuple(tokens)


def _words_signature(caption: Mapping[str, Any]) -> tuple[str, ...] | None:
    words = caption.get("words")
    if not isinstance(words, (list, tuple)) or not words:
        return None
    tokens: list[str] = []
    for word in words:
        if isinstance(word, Mapping):
            tokens.append(str(word.get("w") or "").strip().lower())
        else:
            tokens.append(str(word).strip().lower())
    if not any(tokens):
        return None
    return tuple(tokens)


# --------------------------------------------------------------------------- #
# diff_documents — before/after document → typed minimal-payload events
# --------------------------------------------------------------------------- #


def diff_documents(
    before: Mapping[str, Any], after: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """Return one typed correction event per changed subtree.

    Handles both contract versions: the frozen V1 document (``captions``,
    ``layout_segments``, ``matte_ranges``, ``hero_text``, ``fx``, ``sfx``) and V2
    (``tracks``, ``scene``, ``transitions``, ``audio_cues`` plus the V1 fields it
    keeps).

    Every kind in :data:`CORRECTION_KINDS` that a document change can express is
    emitted by name: a correction that cannot be named is dropped, and lost data
    does not come back (charter §2.1, ruling of 2026-12-27). A change the closed
    set genuinely cannot name (a layout type swap, a shake edit, a new duration,
    a hero word edit) is still deliberately *not* reported rather than forced
    into the wrong kind.
    """
    if not isinstance(before, Mapping) or not isinstance(after, Mapping):
        raise TypeError("diff_documents expects two edit documents (mappings)")

    events: list[dict[str, Any]] = []
    _diff_captions(before, after, events)
    _diff_cuts(before, after, events)
    _diff_graphics(before, after, events)
    _diff_transitions(before, after, events)
    _diff_zoom(before, after, events)
    _diff_mattes(before, after, events)
    _diff_hero(before, after, events)
    _diff_audio(before, after, events)
    _diff_layers(before, after, events)

    # Timeline order is what a human reads when auditing the ledger; the
    # remaining keys only exist to make ties total and stable.
    _KIND_RANK = {kind: index for index, kind in enumerate(CORRECTION_KINDS)}
    events.sort(
        key=lambda event: (
            event["t_on_timeline"],
            _KIND_RANK.get(event["kind"], len(_KIND_RANK)),
            _canonical(event["scene_ref"]),
            _canonical(event["before"]),
            _canonical(event["after"]),
        )
    )
    return events


def _diff_captions(
    before: Mapping[str, Any], after: Mapping[str, Any], events: list[dict[str, Any]]
) -> None:
    pairs = _match(
        _maps(before.get("captions")),
        _maps(after.get("captions")),
        primary=lambda index, item: _time_key(item, "t0") or ("index", index),
        secondary=_words_signature,
    )

    for position, (old, new) in enumerate(pairs):
        if old is None and new is not None:
            # A brand-new caption: the caption *is* the minimal subtree.
            events.append(
                _event(
                    "caption_add",
                    {"kind": "caption", "index": position, "t0": _json_safe(new.get("t0"))},
                    None,
                    new,
                    _num(new.get("t0")),
                )
            )
            continue
        if new is None and old is not None:
            events.append(
                _event(
                    "caption_delete",
                    {"kind": "caption", "index": position, "t0": _json_safe(old.get("t0"))},
                    old,
                    None,
                    _num(old.get("t0")),
                )
            )
            continue
        if old is None or new is None:
            continue

        scene_ref = {
            "kind": "caption",
            "index": position,
            "t0": _json_safe(new.get("t0") if new.get("t0") is not None else old.get("t0")),
            "t1": _json_safe(new.get("t1") if new.get("t1") is not None else old.get("t1")),
        }
        moment = _num(new.get("t0")) if _num(new.get("t0")) is not None else _num(old.get("t0"))

        # Placement: the y band is the thing creators actually fight with.
        y_before, y_after = _changed(old, new, ("y_pct",))
        if y_before or y_after:
            events.append(_event("caption_move", scene_ref, y_before, y_after, moment))

        # Copy vs retime. Word timings live inside ``words``, so a caption
        # dragged on the timeline would otherwise be logged as a text edit.
        text_changed = _word_texts(old) != _word_texts(new)
        if text_changed:
            w_before, w_after = _changed(old, new, ("words",))
            if w_before or w_after:
                events.append(_event("caption_text", scene_ref, w_before, w_after, moment))

        # Timing: interval and/or word timings moved. There is no
        # caption_retime kind, so it stays a move of the on-screen interval.
        t_before, t_after = _changed(old, new, ("t0", "t1"))
        if not text_changed and _canonical(old.get("words")) != _canonical(new.get("words")):
            t_before["words"] = _json_safe(old.get("words"))
            t_after["words"] = _json_safe(new.get("words"))
        if t_before or t_after:
            events.append(_event("caption_move", scene_ref, t_before, t_after, moment))

        # Look: anim / style / emphasis / pill background.
        s_before, s_after = _changed(old, new, ("anim", "style", "emphasis", "pill_bg"))
        if s_before or s_after:
            events.append(_event("caption_style", scene_ref, s_before, s_after, moment))


def _diff_cuts(
    before: Mapping[str, Any], after: Mapping[str, Any], events: list[dict[str, Any]]
) -> None:
    # V1 layout segments are contiguous and identified by position.
    segments = _match(
        _maps(before.get("layout_segments")),
        _maps(after.get("layout_segments")),
        primary=lambda index, item: index,
    )
    for position, (old, new) in enumerate(segments):
        scene_ref = {
            "kind": "segment",
            "index": position,
            "t0": _json_safe((new or old or {}).get("t0")),
            "t1": _json_safe((new or old or {}).get("t1")),
        }
        if old is None and new is not None:
            events.append(
                _event(
                    "cut_in",
                    scene_ref,
                    None,
                    {"t0": _json_safe(new.get("t0")), "t1": _json_safe(new.get("t1"))},
                    _num(new.get("t0")),
                )
            )
            continue
        if new is None and old is not None:
            events.append(
                _event(
                    "cut_out",
                    scene_ref,
                    {"t0": _json_safe(old.get("t0")), "t1": _json_safe(old.get("t1"))},
                    None,
                    _num(old.get("t1")),
                )
            )
            continue
        if old is None or new is None:
            continue
        t0_before, t0_after = _changed(old, new, ("t0",))
        if t0_before or t0_after:
            events.append(
                _event("cut_in", scene_ref, t0_before, t0_after, _num(new.get("t0")))
            )
        t1_before, t1_after = _changed(old, new, ("t1",))
        if t1_before or t1_after:
            events.append(
                _event("cut_out", scene_ref, t1_before, t1_after, _num(new.get("t1")))
            )

    # V2 track clips are identified by clip id, so an inserted cut does not
    # shift every later comparison.
    for old_track, new_track in _match_tracks(before, after):
        old_clips = _maps((old_track or {}).get("clips"))
        new_clips = _maps((new_track or {}).get("clips"))
        track_id = (new_track or old_track or {}).get("id")
        for old_clip, new_clip in _match(
            old_clips,
            new_clips,
            primary=lambda index, item: str(item.get("id") or f"#{index}"),
        ):
            clip_id = (new_clip or old_clip or {}).get("id")
            scene_ref = {
                "kind": "clip",
                "track_id": _json_safe(track_id),
                "clip_id": _json_safe(clip_id),
                "t0": _json_safe((new_clip or old_clip or {}).get("t0")),
            }
            if old_clip is None and new_clip is not None:
                events.append(
                    _event(
                        "cut_in",
                        scene_ref,
                        None,
                        {
                            "t0": _json_safe(new_clip.get("t0")),
                            "t1": _json_safe(new_clip.get("t1")),
                        },
                        _num(new_clip.get("t0")),
                    )
                )
                continue
            if new_clip is None and old_clip is not None:
                events.append(
                    _event(
                        "cut_out",
                        scene_ref,
                        {
                            "t0": _json_safe(old_clip.get("t0")),
                            "t1": _json_safe(old_clip.get("t1")),
                        },
                        None,
                        _num(old_clip.get("t1")),
                    )
                )
                continue
            if old_clip is None or new_clip is None:
                continue
            t0_before, t0_after = _changed(old_clip, new_clip, ("t0",))
            if t0_before or t0_after:
                events.append(
                    _event("cut_in", scene_ref, t0_before, t0_after, _num(new_clip.get("t0")))
                )
            t1_before, t1_after = _changed(old_clip, new_clip, ("t1",))
            if t1_before or t1_after:
                events.append(
                    _event("cut_out", scene_ref, t1_before, t1_after, _num(new_clip.get("t1")))
                )
            n_before, n_after = _changed(old_clip, new_clip, ("node_ids",))
            if n_before or n_after:
                events.append(
                    _event(
                        "layer_order", scene_ref, n_before, n_after, _num(new_clip.get("t0"))
                    )
                )


def _match_tracks(
    before: Mapping[str, Any], after: Mapping[str, Any]
) -> list[tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]]:
    return _match(
        _maps(before.get("tracks")),
        _maps(after.get("tracks")),
        primary=lambda index, item: str(item.get("id") or f"#{index}"),
    )


def _flatten_scene(
    nodes: Any, prefix: str = ""
) -> dict[str, tuple[str, Mapping[str, Any]]]:
    """Index a V2 scene tree (including nested groups) by node id."""
    flat: dict[str, tuple[str, Mapping[str, Any]]] = {}
    for index, node in enumerate(_maps(nodes)):
        node_id = node.get("id")
        path = f"{prefix}[{index}]" if not prefix else f"{prefix}.children[{index}]"
        if isinstance(node_id, str) and node_id:
            flat[node_id] = (path, node)
        children = node.get("children")
        if isinstance(children, (list, tuple)) and children:
            for child_id, value in _flatten_scene(children, path).items():
                flat.setdefault(child_id, value)
    return flat


def _diff_graphics(
    before: Mapping[str, Any], after: Mapping[str, Any], events: list[dict[str, Any]]
) -> None:
    old_nodes = _flatten_scene(before.get("scene"))
    new_nodes = _flatten_scene(after.get("scene"))

    for node_id in sorted(set(old_nodes) | set(new_nodes)):
        _, old = old_nodes.get(node_id, (None, None))  # type: ignore[assignment]
        _, new = new_nodes.get(node_id, (None, None))  # type: ignore[assignment]
        node_kind = (new or old or {}).get("kind")
        # A video node is the edit's own footage: swapping it is a b-roll swap,
        # not a graphic. Everything else in the scene graph is a graphic.
        is_footage = node_kind == "video"
        add_kind = "broll_swap" if is_footage else "graphic_add"
        delete_kind = "broll_swap" if is_footage else "graphic_delete"

        if old is None and new is not None:
            events.append(
                _event(
                    add_kind,
                    {"kind": "node", "node_id": node_id, "node_kind": node_kind},
                    None,
                    new,
                    _num(new.get("t0")),
                )
            )
            continue
        if new is None and old is not None:
            events.append(
                _event(
                    delete_kind,
                    {"kind": "node", "node_id": node_id, "node_kind": node_kind},
                    old,
                    None,
                    _num(old.get("t0")),
                )
            )
            continue
        if old is None or new is None:
            continue

        scene_ref = {
            "kind": "node",
            "node_id": node_id,
            "node_kind": node_kind,
            "t0": _json_safe((new or old or {}).get("t0")),
        }
        moment = _num(new.get("t0"))

        if is_footage:
            src_before, src_after = _changed(old, new, ("src",))
            if src_before or src_after:
                events.append(_event("broll_swap", scene_ref, src_before, src_after, moment))
        else:
            content_before, content_after = _changed(old, new, ("src", "text"))
            if content_before or content_after:
                events.append(
                    _event("graphic_swap", scene_ref, content_before, content_after, moment)
                )

        old_transform = old.get("transform") if isinstance(old.get("transform"), Mapping) else {}
        new_transform = new.get("transform") if isinstance(new.get("transform"), Mapping) else {}
        move_before, move_after = _changed(
            old_transform or {}, new_transform or {}, ("x", "y", "w", "h", "rotation")
        )
        if move_before or move_after:
            events.append(_event("graphic_move", scene_ref, move_before, move_after, moment))

        t_before, t_after = _changed(old, new, ("t0", "t1"))
        if t_before or t_after:
            events.append(_event("graphic_move", scene_ref, t_before, t_after, moment))


def _diff_transitions(
    before: Mapping[str, Any], after: Mapping[str, Any], events: list[dict[str, Any]]
) -> None:
    pairs = _match(
        _maps(before.get("transitions")),
        _maps(after.get("transitions")),
        primary=lambda index, item: _time_key(item, "t") or ("index", index),
    )
    for old, new in pairs:
        if old is None and new is not None:
            events.append(
                _event(
                    "transition_swap",
                    {"kind": "transition", "t": _json_safe(new.get("t"))},
                    None,
                    {"type": _json_safe(new.get("type")), "dur": _json_safe(new.get("dur"))},
                    _num(new.get("t")),
                )
            )
            continue
        if new is None and old is not None:
            events.append(
                _event(
                    "transition_swap",
                    {"kind": "transition", "t": _json_safe(old.get("t"))},
                    {"type": _json_safe(old.get("type")), "dur": _json_safe(old.get("dur"))},
                    None,
                    _num(old.get("t")),
                )
            )
            continue
        if old is None or new is None:
            continue
        t_before, t_after = _changed(old, new, ("type", "dur", "easing"))
        if t_before or t_after:
            events.append(
                _event(
                    "transition_swap",
                    {"kind": "transition", "t": _json_safe(new.get("t"))},
                    t_before,
                    t_after,
                    _num(new.get("t")),
                )
            )


def _diff_zoom(
    before: Mapping[str, Any], after: Mapping[str, Any], events: list[dict[str, Any]]
) -> None:
    """Punch-zoom on/off. Shake has no kind in the closed set, so it is skipped."""

    def zoom_only(doc: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        return [fx for fx in _maps(doc.get("fx")) if fx.get("type") == "punch_zoom"]

    old_zooms = zoom_only(before)
    new_zooms = zoom_only(after)

    # Pair by index among zooms only: a zoom moved in time is still "the zoom".
    for index in range(max(len(old_zooms), len(new_zooms))):
        old = old_zooms[index] if index < len(old_zooms) else None
        new = new_zooms[index] if index < len(new_zooms) else None
        scene_ref = {
            "kind": "fx",
            "fx": "punch_zoom",
            "index": index,
            "t": _json_safe((new or old or {}).get("t")),
        }
        if old is None and new is not None:
            events.append(
                _event(
                    "zoom_toggle",
                    scene_ref,
                    {"enabled": False},
                    {"enabled": True},
                    _num(new.get("t")),
                )
            )
            continue
        if new is None and old is not None:
            events.append(
                _event(
                    "zoom_toggle",
                    scene_ref,
                    {"enabled": True},
                    {"enabled": False},
                    _num(old.get("t")),
                )
            )
            continue
        if old is None or new is None:
            continue
        config_before, config_after = _changed(old, new, ("t", "intensity", "dur"))
        if config_before or config_after:
            events.append(
                _event("zoom_toggle", scene_ref, config_before, config_after, _num(new.get("t")))
            )


def _diff_mattes(
    before: Mapping[str, Any], after: Mapping[str, Any], events: list[dict[str, Any]]
) -> None:
    """Matte-range on/off.

    Disabling keeps the dedicated ``matte_disable`` kind it has always used;
    re-enabling is a hero toggle. The two are exclusive, so one change can never
    produce both rows.
    """
    pairs = _match(
        _maps(before.get("matte_ranges")),
        _maps(after.get("matte_ranges")),
        primary=lambda index, item: _time_key(item, "t0") or ("index", index),
    )
    for old, new in pairs:
        scene_ref = {
            "kind": "matte",
            "t0": _json_safe((new or old or {}).get("t0")),
        }
        if old is None and new is not None:
            if new.get("enabled") is False:
                events.append(
                    _event(
                        "matte_disable",
                        scene_ref,
                        {"enabled": True},
                        {"enabled": False},
                        _num(new.get("t0")),
                    )
                )
            continue
        if new is None and old is not None:
            events.append(
                _event(
                    "matte_disable",
                    scene_ref,
                    {"enabled": True},
                    {"enabled": False},
                    _num(old.get("t0")),
                )
            )
            continue
        if old is None or new is None:
            continue
        if old.get("enabled", True) and new.get("enabled") is False:
            events.append(
                _event(
                    "matte_disable",
                    scene_ref,
                    {"enabled": True},
                    {"enabled": False},
                    _num(new.get("t0")),
                )
            )
        elif not old.get("enabled", True) and new.get("enabled", True):
            events.append(
                _event(
                    "hero_toggle",
                    scene_ref,
                    {"enabled": False},
                    {"enabled": True},
                    _num(new.get("t0")),
                )
            )


def _hero_ref(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "kind": "hero_text",
        "t0": _json_safe(entry.get("t0")),
        "word": _json_safe(entry.get("word")),
    }


def _diff_hero(
    before: Mapping[str, Any], after: Mapping[str, Any], events: list[dict[str, Any]]
) -> None:
    """Hero text behind the subject: on/off, plus appearing and disappearing.

    There is no hero_add / hero_delete kind, and an on/off switch is exactly what
    ``hero_toggle`` names, so an added or removed hero word is logged as the
    toggle it produces rather than dropped. A word *edit* has no kind and is
    left alone (see the wave report).
    """
    pairs = _match(
        _maps(before.get("hero_text")),
        _maps(after.get("hero_text")),
        primary=lambda index, item: _time_key(item, "t0") or ("index", index),
        secondary=lambda item: (
            str(item.get("word") or ""),
            _round(_num(item.get("t0")) or 0.0, 3),
        ),
    )
    for old, new in pairs:
        if old is None and new is not None:
            # A new entry is an on-state appearing; if it arrived disabled the
            # row still has to be true, so the pair always flips.
            after_enabled = new.get("enabled") is not False
            events.append(
                _event(
                    "hero_toggle",
                    _hero_ref(new),
                    {"enabled": not after_enabled},
                    {"enabled": after_enabled},
                    _num(new.get("t0")),
                )
            )
            continue
        if new is None and old is not None:
            before_enabled = old.get("enabled") is not False
            events.append(
                _event(
                    "hero_toggle",
                    _hero_ref(old),
                    {"enabled": before_enabled},
                    {"enabled": not before_enabled},
                    _num(old.get("t0")),
                )
            )
            continue
        if old is None or new is None:
            continue
        if (old.get("enabled") is not False) != (new.get("enabled") is not False):
            events.append(
                _event(
                    "hero_toggle",
                    _hero_ref(new),
                    {"enabled": old.get("enabled") is not False},
                    {"enabled": new.get("enabled") is not False},
                    _num(new.get("t0")),
                )
            )


#: Fields a V2 audio cue is compared on. Identity first, then what it sounds
#: like; ``id`` is included so a rename is visible rather than silent.
_AUDIO_CUE_FIELDS: tuple[str, ...] = (
    "id",
    "kind",
    "t0",
    "dur",
    "src",
    "lufs",
    "fade_in",
    "fade_out",
    "loop",
)


def _audio_ref(cue: Mapping[str, Any]) -> dict[str, Any]:
    return {"kind": "audio", "cue_id": _json_safe(cue.get("id")), "t0": _json_safe(cue.get("t0"))}


def _audio_fragment(cue: Mapping[str, Any]) -> dict[str, Any]:
    """The smallest useful description of one new/removed cue."""
    fragment = {field: _json_safe(cue.get(field)) for field in _AUDIO_CUE_FIELDS if field in cue}
    return fragment


def _diff_audio(
    before: Mapping[str, Any], after: Mapping[str, Any], events: list[dict[str, Any]]
) -> None:
    """V2 ``audio_cues``: a one-shot sfx, a music bed or a voiceover.

    Audio was the gap the ledger agent reported: a change here used to be
    dropped entirely, so a creator's choice of bed or sting never became
    training signal (charter §2.1, ruling of 2026-12-27).
    """
    pairs = _match(
        _maps(before.get("audio_cues")),
        _maps(after.get("audio_cues")),
        primary=lambda index, item: str(item.get("id") or f"#{index}"),
        secondary=lambda item: (
            str(item.get("kind") or ""),
            _canonical(item.get("src")),
            _round(_num(item.get("t0")) or 0.0, 3),
        ),
    )
    for old, new in pairs:
        if old is None and new is not None:
            events.append(
                _event(
                    "audio_swap",
                    _audio_ref(new),
                    None,
                    _audio_fragment(new),
                    _num(new.get("t0")),
                )
            )
            continue
        if new is None and old is not None:
            events.append(
                _event(
                    "audio_swap",
                    _audio_ref(old),
                    _audio_fragment(old),
                    None,
                    _num(old.get("t0")),
                )
            )
            continue
        if old is None or new is None:
            continue
        cue_before, cue_after = _changed(old, new, _AUDIO_CUE_FIELDS)
        if cue_before or cue_after:
            events.append(
                _event("audio_swap", _audio_ref(new), cue_before, cue_after, _num(new.get("t0")))
            )


def _diff_layers(
    before: Mapping[str, Any], after: Mapping[str, Any], events: list[dict[str, Any]]
) -> None:
    old_tracks = _maps(before.get("tracks"))
    new_tracks = _maps(after.get("tracks"))
    if not old_tracks and not new_tracks:
        return

    old_order = [str(track.get("id")) for track in old_tracks]
    new_order = [str(track.get("id")) for track in new_tracks]
    if old_order != new_order:
        events.append(
            _event(
                "layer_order",
                {"kind": "tracks"},
                {"track_ids": old_order},
                {"track_ids": new_order},
                0.0,
            )
        )

    for old_track, new_track in _match_tracks(before, after):
        if old_track is None or new_track is None:
            continue
        track_id = new_track.get("id")
        clip_t0 = None
        for clip in _maps(new_track.get("clips")):
            clip_t0 = _num(clip.get("t0"))
            if clip_t0 is not None:
                break
        scene_ref = {"kind": "track", "track_id": _json_safe(track_id)}
        changed_before, changed_after = _changed(old_track, new_track, ("hidden", "muted", "name"))
        if changed_before or changed_after:
            events.append(
                _event("layer_order", scene_ref, changed_before, changed_after, clip_t0)
            )


# --------------------------------------------------------------------------- #
# normalize_event — one raw correction → one validated ledger row
# --------------------------------------------------------------------------- #

_KNOWN_EVENT_FIELDS = frozenset(
    {
        "run_id",
        "creator_id",
        "scene_ref",
        "kind",
        "before",
        "after",
        "t_on_timeline",
        "actor",
        "model_id",
        "doc_hash_before",
        "doc_hash_after",
    }
)

_MAX_ID_CHARS = 120
_HEX64 = set("0123456789abcdef")


def _clean_text(value: Any, *, field: str, limit: int = _MAX_ID_CHARS) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > limit:
        raise ValueError(f"{field} must be at most {limit} characters")
    if any(ord(char) < 32 or ord(char) == 127 for char in cleaned):
        raise ValueError(f"{field} must not contain control characters")
    return cleaned


def _clean_hash(value: Any, *, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a hex sha256 string")
    cleaned = value.strip().lower()
    if not cleaned:
        return None
    if len(cleaned) != 64 or not set(cleaned) <= _HEX64:
        raise ValueError(f"{field} must be a 64-character hex sha256")
    return cleaned


def _clean_fragment(value: Any, *, field: str) -> dict[str, Any] | None:
    """A minimal changed subtree: ``None`` means "this side did not exist"."""
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be a mapping (the minimal changed subtree)")
    cleaned = _json_safe(value)
    y = _num(cleaned.get("y_pct"))
    if y is not None:
        cleaned["y_pct"] = _round(_clamp(y, CAPTION_Y_MIN, CAPTION_Y_MAX))
    return cleaned


def _clean_scene_ref(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError("scene_ref must be a mapping")
    cleaned = _json_safe(value)
    t0 = _num(cleaned.get("t0"))
    if t0 is not None:
        cleaned["t0"] = _round(max(0.0, t0))
    # Optional beat annotations let extract_rules learn "no zoom on sad beats"
    # without a second table; they ride inside the scene_ref JSON column.
    # Charter §2.1: the key is always present on a row that has a scene, and
    # explicitly null when the run supplied no beats — an absent key reads as
    # "unknown" in a JSON column, a null reads as "there were none".
    if cleaned.get("beat_type") is None:
        cleaned["beat_type"] = None
    else:
        cleaned["beat_type"] = str(cleaned["beat_type"]).strip().lower()[:64] or None
    if "topic_boundary" in cleaned:
        cleaned["topic_boundary"] = bool(cleaned["topic_boundary"])
    return cleaned


def normalize_event(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalise one raw correction into the ledger row shape.

    Raises :class:`ValueError` on an unknown ``kind`` (charter §2.1 closes the
    set) or on a structurally invalid field. Unknown *top-level* keys are
    dropped rather than rejected: losing a writer's extra field is cheaper than
    losing the correction, which is the one thing this ledger cannot rebuild.

    No timestamps are invented here — ``created_at`` belongs to the database,
    and a wall clock in library code would break replay determinism.
    """
    if not isinstance(raw, Mapping):
        raise ValueError("correction event must be a mapping")

    kind = raw.get("kind")
    if not isinstance(kind, str):
        raise ValueError("correction event needs a string 'kind'")
    kind = kind.strip().lower()
    if kind not in CORRECTION_KIND_SET:
        raise ValueError(
            f"unknown correction kind '{kind}'; valid kinds: {list(CORRECTION_KINDS)}"
        )

    actor = raw.get("actor") or "user"
    if not isinstance(actor, str) or actor.strip().lower() not in ACTOR_KINDS:
        raise ValueError(f"actor must be one of {list(ACTOR_KINDS)}")

    moment = _num(raw.get("t_on_timeline"))
    t_on_timeline = _round(max(0.0, moment)) if moment is not None else 0.0

    before = _clean_fragment(raw.get("before"), field="before")
    after = _clean_fragment(raw.get("after"), field="after")

    return {
        "run_id": _clean_text(raw.get("run_id"), field="run_id"),
        "creator_id": _clean_text(raw.get("creator_id"), field="creator_id"),
        "scene_ref": _clean_scene_ref(raw.get("scene_ref")),
        "kind": kind,
        "before": before,
        "after": after,
        "t_on_timeline": t_on_timeline,
        "actor": actor.strip().lower(),
        "model_id": _clean_text(raw.get("model_id"), field="model_id"),
        "doc_hash_before": _clean_hash(raw.get("doc_hash_before"), field="doc_hash_before"),
        "doc_hash_after": _clean_hash(raw.get("doc_hash_after"), field="doc_hash_after"),
    }


# --------------------------------------------------------------------------- #
# Predicate policy — content-relative by construction (charter §2.2)
# --------------------------------------------------------------------------- #

#: Every key a predicate is allowed to carry. A predicate answers *when* a
#: preference applies using only things that recur across uploads: beat role,
#: position as a fraction of duration, word-count band, layout type, emphasis,
#: whether a graphic is already on screen, and transition context. Everything
#: else is either the action (``fx``, ``transition``, ``value`` …) or display
#: metadata, never a clock reading.
LEGAL_PREDICATE_KEYS: frozenset[str] = frozenset(
    {
        # what to do
        "type",
        "fx",
        "field",
        "value",
        "band",
        "y_pct",
        "transition",
        "dur",
        # when — the legal scope vocabulary
        "beat_type",
        "position",
        "relative_window",
        "word_count",
        "layout_type",
        "has_emphasis",
        "graphic_presence",
        "transition_context",
        # never evaluated, never applied: free annotation for the ledger UI
        "metadata",
    }
)

#: Keys that mean "a second offset from clip start". A predicate carrying one
#: is noise dressed as a rule: it does not transfer to the next upload.
ABSOLUTE_TIME_PREDICATE_KEYS: frozenset[str] = frozenset(
    {
        "at",
        "t",
        "t0",
        "t1",
        "range",
        "ranges",
        "window",
        "windows",
        "abs_window",
        "absolute_window",
        "learned_window",
        "seconds",
        "start",
        "end",
        "time",
        "times",
        "t_on_timeline",
        "offset",
    }
)

#: Numeric scope fields that are legal only on a 0..1 scale.
_RELATIVE_SCOPE_KEYS: frozenset[str] = frozenset({"relative_window"})


def _is_relative_scale(value: Any) -> bool:
    """True for a legal ``[low, high]`` pair of clip fractions."""
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return False
    low, high = _num(value[0]), _num(value[1])
    if low is None or high is None:
        return False
    return 0.0 <= low <= high <= 1.0


def reject_absolute_time_predicate(predicate: Any) -> bool:
    """True when ``predicate`` must be refused because it keys on absolute time.

    The check is a whitelist, not a blacklist: an unknown key is rejected too,
    so a writer cannot smuggle ``"start_s": 4.2`` past the known bad names, and
    a fraction field holding seconds (``relative_window: [0, 4.2]``) fails the
    0..1 scale check. ``"metadata"`` is exempt because nothing evaluates it.
    """
    if not isinstance(predicate, Mapping):
        return True
    for raw_key, value in predicate.items():
        key = str(raw_key)
        if key == "metadata":
            # Display-only annotation. It may echo what was observed; no
            # application path reads it, so it cannot make a rule absolute.
            continue
        if key in ABSOLUTE_TIME_PREDICATE_KEYS:
            return True
        if key not in LEGAL_PREDICATE_KEYS:
            return True
        if isinstance(value, Mapping):
            # Application only reads flat keys, so a nested object is either a
            # smuggled window or dead weight. Refuse both.
            return True
        if key in _RELATIVE_SCOPE_KEYS and not _is_relative_scale(value):
            return True
        if key == "position":
            if not isinstance(value, str) or value not in _POSITION_WINDOW:
                return True
        if key == "beat_type" and not isinstance(value, str):
            return True
    return False


def _validate_predicate(predicate: Any, *, where: str) -> dict[str, Any]:
    """Return the predicate as plain JSON, or raise if it breaks the policy."""
    if not isinstance(predicate, Mapping):
        raise ValueError(f"{where}: predicate must be a mapping")
    if reject_absolute_time_predicate(predicate):
        raise ValueError(
            f"{where}: predicate is not content-relative (absolute seconds or an "
            f"unknown scope key): {_canonical(predicate)}"
        )
    cleaned = _json_safe(predicate)
    if not isinstance(cleaned, dict):  # pragma: no cover - defensive
        raise ValueError(f"{where}: predicate must be a JSON object")
    return cleaned


def _beat_of(event: Mapping[str, Any]) -> str | None:
    """The row's beat role, or None when the run supplied no beats."""
    beat = (event.get("scene_ref") or {}).get("beat_type")
    if not isinstance(beat, str):
        return None
    beat = beat.strip().lower()
    return None if not beat or beat == "any" else beat


def _banned_effect(event: Mapping[str, Any]) -> str | None:
    """The effect a row asked to remove, or None when it is not a removal."""
    after = event.get("after") or {}
    if after.get("enabled") is not False:
        return None
    if event.get("kind") == "zoom_toggle":
        return "punch_zoom"
    if event.get("kind") == "matte_disable":
        return "text_behind"
    return None


def _clip_duration(event: Mapping[str, Any]) -> float | None:
    """Clip duration stamped into ``scene_ref`` by the writer, if any."""
    scene_ref = event.get("scene_ref") or {}
    for key in ("duration", "clip_duration", "source_duration"):
        value = _num(scene_ref.get(key))
        if value is not None and value > 0:
            return value
    return None


def _position_band(event: Mapping[str, Any]) -> str:
    """Bucket a correction into a fraction-of-duration band.

    Absolute ``t_on_timeline`` is only ever divided by the clip duration to
    pick the band; the seconds themselves are never written into a rule.
    Without a duration there is nothing to divide by, so the correction is
    scoped to the whole clip instead of being guessed into a third.
    """
    duration = _clip_duration(event)
    moment = _num(event.get("t_on_timeline"))
    if duration is None or moment is None:
        return "whole_clip"
    fraction = _clamp(moment / duration, 0.0, 1.0)
    for name, low, high, _phrase in _POSITION_BANDS:
        if low <= fraction < high:
            return name
    return _POSITION_BANDS[-1][0]


# --------------------------------------------------------------------------- #
# extract_rules — repeated corrections → durable, inspectable predicates
# --------------------------------------------------------------------------- #


def _rule_id(creator_id: str, predicate: Mapping[str, Any]) -> str:
    digest = hashlib.sha256(f"{creator_id}:{_canonical(predicate)}".encode("utf-8")).hexdigest()
    return f"rule_{digest[:16]}"


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return _round(ordered[middle], 3)
    # Even count: the lower middle keeps the value always observed in data.
    return _round(ordered[middle - 1], 3)


def _band_for(y: float) -> str:
    for name, low, high in _Y_BANDS:
        if low <= y < high:
            return name
    return _Y_BANDS[-1][0]


def _rule(
    creator_id: str,
    predicate: dict[str, Any],
    *,
    basis: str,
    support_ratio: float,
    support: int,
    human_text: str,
) -> dict[str, Any]:
    """Build one rule, refusing a predicate that keys on absolute time.

    This is the enforcement point for charter §2.2: a rule that cannot transfer
    to the next upload is worse than no rule, so construction raises instead of
    emitting it. Nothing downstream has to remember to check.
    """
    if basis not in RULE_BASES:
        raise ValueError(f"rule basis must be one of {list(RULE_BASES)}")
    cleaned = _validate_predicate(predicate, where="rule.predicate")
    ratio = _round(_clamp(float(support_ratio), 0.0, 1.0), 4)
    return {
        "id": _rule_id(creator_id, cleaned),
        "creator_id": creator_id,
        "predicate": cleaned,
        "confidence": "low" if basis == "relative-window" else ratio,
        "support_ratio": ratio,
        "support": int(support),
        "basis": basis,
        "human_text": human_text,
        "version": RULE_VERSION,
    }


def extract_rules(
    events: Iterable[Mapping[str, Any]],
    creator_id: str,
    *,
    min_support: int = DEFAULT_MIN_SUPPORT,
) -> list[dict[str, Any]]:
    """Derive durable, transferable predicates from repeated corrections.

    Every rule is plain, versioned JSON, ordered deterministically, and carries:

    * ``predicate`` — the machine form ``apply_rules`` reads. It is scoped by
      beat role when the rows carry ``scene_ref.beat_type`` and otherwise by a
      band of the clip duration (``position`` + ``relative_window`` in 0..1).
      It never carries a second offset (charter §2.2).
    * ``basis`` — ``beat``, ``relative-window`` or ``global``;
    * ``support`` — how many independent corrections back it;
    * ``support_ratio`` — ``support`` over all corrections in that family;
    * ``confidence`` — the same ratio normally, and the literal ``"low"`` when
      the scope is only relative (no beats), as the charter requires;
    * ``human_text`` — the sentence shown to the creator ("we learned this from
      your last 6 edits", charter §2.2.2).

    A rule is only emitted once ``support >= min_support``: two identical
    corrections are a coincidence, not a taste.
    """
    if not isinstance(creator_id, str) or not creator_id.strip():
        raise ValueError("creator_id is required to attribute rules")
    creator_id = creator_id.strip()

    normalized: list[dict[str, Any]] = []
    for raw in events:
        if not isinstance(raw, Mapping):
            continue
        normalized.append(normalize_event(raw))

    rules: list[dict[str, Any]] = []

    # ---- 1. Preferred caption y band ------------------------------------- #
    caption_ys: list[float] = []
    for event in normalized:
        if event["kind"] != "caption_move":
            continue
        after = event["after"] or {}
        y = _num(after.get("y_pct"))
        if y is not None:
            caption_ys.append(y)
    if caption_ys:
        by_band: dict[str, list[float]] = {}
        for y in caption_ys:
            by_band.setdefault(_band_for(y), []).append(y)
        best_band = None
        for name, _low, _high in _Y_BANDS:
            values = by_band.get(name) or []
            if best_band is None or len(values) > len(by_band.get(best_band) or []):
                best_band = name
        values = by_band.get(best_band or "") or []
        if best_band is not None and len(values) >= min_support:
            predicate = {
                "type": "caption_y",
                "band": best_band,
                "y_pct": _median(values),
            }
            rules.append(
                _rule(
                    creator_id,
                    predicate,
                    basis="global",
                    support_ratio=len(values) / len(caption_ys),
                    support=len(values),
                    human_text=(
                        f"Captions sit in the {best_band} third "
                        f"(y≈{predicate['y_pct']:g}% of frame height); "
                        f"learned from {len(values)} move correction(s)."
                    ),
                )
            )

    # ---- 2. Banned effects, scoped by beat or by relative position -------- #
    # A removal (zoom off / matte off) is the only unambiguous "do not do this".
    # The scope is a beat role when the run had beats; otherwise it is a band of
    # the clip duration. Never the second at which it happened.
    blocked: dict[tuple[str, str, str], list[float]] = {}
    for event in normalized:
        effect = _banned_effect(event)
        if effect is None:
            continue
        beat = _beat_of(event)
        if beat is not None:
            blocked.setdefault((effect, beat, ""), []).append(event["t_on_timeline"])
        else:
            band = _position_band(event)
            blocked.setdefault((effect, "", band), []).append(event["t_on_timeline"])

    for (effect, beat, band), times in sorted(blocked.items()):
        if len(times) < min_support:
            continue
        total = sum(len(value) for key, value in blocked.items() if key[0] == effect)
        label = effect.replace("_", " ")
        if beat:
            predicate = {"type": "ban_fx", "fx": effect, "beat_type": beat}
            basis = "beat"
            where = f"on {beat} beats"
            note = ""
        else:
            predicate = {
                "type": "ban_fx",
                "fx": effect,
                "position": band,
                "relative_window": list(_POSITION_WINDOW[band]),
            }
            basis = "relative-window"
            where = _POSITION_TEXT[band]
            note = " Relative position only, so this rule is low confidence."
        rules.append(
            _rule(
                creator_id,
                predicate,
                basis=basis,
                support_ratio=len(times) / total if total else 0.0,
                support=len(times),
                human_text=(
                    f"No {label} {where} (you removed it {len(times)} time(s)).{note}"
                ),
            )
        )

    # ---- 3. Preferred transition at topic boundaries --------------------- #
    transition_votes: dict[tuple[str, str, str], list[float]] = {}
    transition_total = 0
    for event in normalized:
        if event["kind"] != "transition_swap":
            continue
        after = event["after"] or {}
        chosen = after.get("type")
        if not isinstance(chosen, str) or not chosen:
            continue
        transition_total += 1
        beat = _beat_of(event)
        if beat is not None:
            key = (chosen, beat, "")
        else:
            key = (chosen, "", _position_band(event))
        transition_votes.setdefault(key, []).append(event["t_on_timeline"])

    for (chosen, beat, band), times in sorted(transition_votes.items()):
        if len(times) < min_support:
            continue
        predicate: dict[str, Any] = {
            "type": "transition",
            "transition_context": "topic_boundary",
            "transition": chosen,
            "dur": 0.0 if chosen == "cut" else _TRANSITION_DEFAULT_DUR,
        }
        if beat:
            predicate["beat_type"] = beat
            basis = "beat"
            where = f"on {beat} beats"
            note = ""
        else:
            predicate["position"] = band
            predicate["relative_window"] = list(_POSITION_WINDOW[band])
            basis = "relative-window"
            where = _POSITION_TEXT[band]
            note = " Position only, so this rule is low confidence."
        rules.append(
            _rule(
                creator_id,
                predicate,
                basis=basis,
                support_ratio=len(times) / transition_total if transition_total else 0.0,
                support=len(times),
                human_text=(
                    f"Use a {chosen.replace('_', ' ')} at topic boundaries {where} "
                    f"(picked {len(times)} time(s)).{note}"
                ),
            )
        )

    # ---- 4. Caption look preference -------------------------------------- #
    style_votes: dict[tuple[str, str], list[float]] = {}
    style_total = 0
    for event in normalized:
        if event["kind"] != "caption_style":
            continue
        after = event["after"] or {}
        style_total += 1
        for field in ("style", "anim"):
            value = after.get(field)
            if isinstance(value, str) and value:
                style_votes.setdefault((field, value), []).append(event["t_on_timeline"])
                break

    for (field, value), times in sorted(style_votes.items()):
        if len(times) < min_support:
            continue
        predicate = {"type": "caption_style", "field": field, "value": value}
        rules.append(
            _rule(
                creator_id,
                predicate,
                basis="global",
                support_ratio=len(times) / style_total if style_total else 0.0,
                support=len(times),
                human_text=(
                    f"Captions use {value.replace('_', ' ')} "
                    f"(chosen {len(times)} time(s))."
                ),
            )
        )

    rules.sort(key=lambda rule: (rule["predicate"]["type"], _canonical(rule["predicate"])))
    return rules


# --------------------------------------------------------------------------- #
# apply_rules — predicates back onto a document, purely
# --------------------------------------------------------------------------- #


def _apply_caption_y(doc: dict[str, Any], predicate: Mapping[str, Any]) -> None:
    y = _num(predicate.get("y_pct"))
    if y is None:
        return
    y = _round(_clamp(y, CAPTION_Y_MIN, CAPTION_Y_MAX), 3)
    for caption in doc.get("captions") or []:
        if isinstance(caption, dict) and caption.get("y_pct") is None:
            caption["y_pct"] = y


def _predicate_window(predicate: Mapping[str, Any]) -> list[float] | None:
    """The 0..1 position window a predicate scopes itself to, if any."""
    raw = predicate.get("relative_window")
    if _is_relative_scale(raw):
        return [_round(_num(raw[0]) or 0.0, 3), _round(_num(raw[1]) or 0.0, 3)]
    position = predicate.get("position")
    if isinstance(position, str) and position in _POSITION_WINDOW:
        return list(_POSITION_WINDOW[position])
    return None


def _in_relative_window(
    moment: float | None, duration: float | None, window: list[float] | None
) -> bool:
    """Is ``moment`` inside ``window`` as a fraction of ``duration``?

    An unscoped predicate applies everywhere. A scoped one needs a duration to
    divide by; without one the moment cannot be placed, so it is left alone
    rather than guessed at.
    """
    if window is None:
        return True
    if moment is None or duration is None or duration <= 0:
        return False
    fraction = moment / duration
    return window[0] - 1e-9 <= fraction <= window[1] + 1e-9


def _apply_ban_fx(doc: dict[str, Any], predicate: Mapping[str, Any]) -> None:
    effect = predicate.get("fx")
    if not isinstance(effect, str) or not effect:
        return
    window = _predicate_window(predicate)
    duration = _num(doc.get("duration"))

    if effect == "punch_zoom":
        fx = doc.get("fx")
        if not isinstance(fx, list):
            return
        doc["fx"] = [
            entry
            for entry in fx
            if not (
                isinstance(entry, dict)
                and entry.get("type") == "punch_zoom"
                and _in_relative_window(_num(entry.get("t")), duration, window)
            )
        ]
    elif effect == "text_behind":
        for matte in doc.get("matte_ranges") or []:
            if not isinstance(matte, dict):
                continue
            if matte.get("enabled") and _in_relative_window(
                _num(matte.get("t0")), duration, window
            ):
                matte["enabled"] = False
        # V2 hero text is a scene node with no "disabled" flag (SceneNode uses
        # extra="forbid"), so it is left alone rather than written to invalid.


_CLOSED_ENUM_CACHE: dict[str, frozenset[str]] = {}


def _closed_enum(name: str) -> frozenset[str]:
    """Read a closed enum from the frozen contract without importing it eagerly.

    ``apply_rules`` must never write a value the renderer's schema rejects, so
    rule-supplied enums are checked against ``schemas/edit.py`` at apply time.
    The import is lazy so this module stays importable with stdlib only, and the
    lookup fails closed: if the contract cannot be read, an unknown value is
    skipped instead of guessed.
    """
    if name in _CLOSED_ENUM_CACHE:
        return _CLOSED_ENUM_CACHE[name]
    values: frozenset[str] = frozenset()
    try:  # pragma: no cover - depends on the caller's sys.path
        from schemas import edit as edit_contract

        mapping = {
            "caption_anim": edit_contract.CAPTION_ANIMS,
            "transition": edit_contract.TRANSITION_TYPES,
        }
        values = frozenset(mapping.get(name) or ())
    except Exception:
        values = frozenset()
    _CLOSED_ENUM_CACHE[name] = values
    return values


def _apply_transition(doc: dict[str, Any], predicate: Mapping[str, Any]) -> None:
    chosen = predicate.get("transition")
    if not isinstance(chosen, str) or not chosen:
        return
    if chosen not in _closed_enum("transition"):
        return
    duration = _num(predicate.get("dur"))
    if duration is None:
        duration = 0.0 if chosen == "cut" else _TRANSITION_DEFAULT_DUR
    window = _predicate_window(predicate)
    clip_duration = _num(doc.get("duration"))
    for transition in doc.get("transitions") or []:
        if not isinstance(transition, dict):
            continue
        if not _in_relative_window(_num(transition.get("t")), clip_duration, window):
            continue
        transition["type"] = chosen
        transition["dur"] = 0.0 if chosen == "cut" else _round(max(0.0, duration), 3)


def _apply_caption_style(doc: dict[str, Any], predicate: Mapping[str, Any]) -> None:
    value = predicate.get("value")
    field = predicate.get("field")
    if not isinstance(value, str) or not value or field not in ("style", "anim"):
        return
    if field == "anim" and value not in _closed_enum("caption_anim"):
        return
    for caption in doc.get("captions") or []:
        if isinstance(caption, dict) and caption.get(field) in (None, ""):
            caption[field] = value


def apply_rules(document: Mapping[str, Any], rules: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Return a new document with ``rules`` applied. The input is never mutated.

    Application is additive and idempotent: a rule fills a value only when the
    document has not already chosen one (``y_pct`` is ``None``, caption
    ``style`` is absent) or removes something a rule bans. Running the same
    rule set twice therefore produces the same bytes as running it once, which
    is what the replay eval compares against.

    Unknown predicate ``type`` values are skipped, so a rule written by a newer
    extractor degrades to a no-op instead of crashing an old renderer. A
    predicate that fails the content-relative policy is skipped too: a rule that
    cannot transfer was never a rule, and applying one would bake an upload's
    seconds into the next upload.
    """
    if not isinstance(document, Mapping):
        raise TypeError("apply_rules expects an edit document (mapping)")

    doc = _json_safe(document)
    if not isinstance(doc, dict):  # pragma: no cover - defensive
        raise TypeError("apply_rules expects a JSON object document")

    for rule in rules:
        if not isinstance(rule, Mapping):
            continue
        predicate = rule.get("predicate")
        if not isinstance(predicate, Mapping):
            continue
        if reject_absolute_time_predicate(predicate):
            continue
        kind = predicate.get("type")
        if kind == "caption_y":
            _apply_caption_y(doc, predicate)
        elif kind == "ban_fx":
            _apply_ban_fx(doc, predicate)
        elif kind == "transition":
            _apply_transition(doc, predicate)
        elif kind == "caption_style":
            _apply_caption_style(doc, predicate)

    return doc


# --------------------------------------------------------------------------- #
# Diffs and serialisation helpers used by the wiring layer
# --------------------------------------------------------------------------- #


def document_diff_events(
    before: Mapping[str, Any], after: Mapping[str, Any], **context: Any
) -> list[dict[str, Any]]:
    """``diff_documents`` plus per-event context (run id, creator, actor).

    Convenience for the router: one call turns "the creator saved an edit" into
    rows that are already normalised and ready to insert.
    """
    events: list[dict[str, Any]] = []
    for event in diff_documents(before, after):
        merged = dict(event)
        merged.update({key: value for key, value in context.items() if key in _KNOWN_EVENT_FIELDS})
        events.append(normalize_event(merged))
    return events


def rules_as_json(rules: Iterable[Mapping[str, Any]]) -> str:
    """Canonical JSON text for a rule set (stable across runs, for storage)."""
    return _canonical(list(rules))


#: Fields every stored rule must carry. ``version`` is required, not optional:
#: a rule the product cannot version is a rule it cannot show, and one it cannot
#: show is one the creator will not believe (charter §2.2.2).
REQUIRED_RULE_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "creator_id",
        "predicate",
        "confidence",
        "support_ratio",
        "support",
        "basis",
        "human_text",
        "version",
    }
)


def _validated_rule(raw: Any) -> dict[str, Any]:
    """Check one stored rule, returning it unchanged. Raises on anything unsafe."""
    if not isinstance(raw, Mapping):
        raise ValueError("rule must be a mapping")
    missing = sorted(REQUIRED_RULE_FIELDS - set(raw))
    if missing:
        raise ValueError(f"rule is missing required fields: {missing}")
    version = raw.get("version")
    if version != RULE_VERSION:
        raise ValueError(
            f"unsupported rule version {version!r}; this extractor writes {RULE_VERSION}"
        )
    basis = raw.get("basis")
    if basis not in RULE_BASES:
        raise ValueError(f"rule basis must be one of {list(RULE_BASES)}")
    _validate_predicate(raw.get("predicate"), where="rule.predicate")
    support = raw.get("support")
    if isinstance(support, bool) or not isinstance(support, int) or support < 0:
        raise ValueError("rule.support must be a non-negative integer")
    return dict(raw)


def rule_to_json(rule: Mapping[str, Any]) -> str:
    """Canonical JSON for one rule, ready for an ``edit_taste_rules`` row.

    Validated on the way out, so a rule that keys on absolute seconds cannot
    reach a table through this door either.
    """
    return _canonical(_validated_rule(rule))


def rules_from_json(payload: Any) -> list[dict[str, Any]]:
    """Decode stored rules (JSON text or already-decoded JSON) and validate them.

    Round-trips exactly what :func:`extract_rules` produced — the decode step
    never re-derives, re-orders or rewrites a field, it only refuses a row whose
    predicate is not content-relative or whose ``version`` this extractor does
    not understand.
    """
    if isinstance(payload, str):
        decoded: Any = json.loads(payload)
    else:
        decoded = payload
    if isinstance(decoded, Mapping):
        decoded = [decoded]
    if not isinstance(decoded, (list, tuple)):
        raise ValueError("rule JSON must be a rule object or a list of rules")
    return [_validated_rule(rule) for rule in decoded]


__all__ = [
    "ABSOLUTE_TIME_PREDICATE_KEYS",
    "ACTOR_KINDS",
    "CORRECTION_KINDS",
    "CORRECTION_KIND_SET",
    "DEFAULT_MIN_SUPPORT",
    "LEGAL_PREDICATE_KEYS",
    "REQUIRED_RULE_FIELDS",
    "RULE_BASES",
    "RULE_VERSION",
    "apply_rules",
    "diff_documents",
    "document_diff_events",
    "extract_rules",
    "normalize_event",
    "reject_absolute_time_predicate",
    "rule_to_json",
    "rules_as_json",
    "rules_from_json",
]
