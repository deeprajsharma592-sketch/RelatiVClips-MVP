"""Timeline tools: adjust timing, transitions and audio cues in place.

These are the fine-cut controls an agent uses after the document exists:
nudge or resize a track clip, place a transition on a boundary, lay an audio
cue. Everything snaps to the document's fps frame grid (``snap: true`` by
default) because V2 timestamps must be frame-aligned for deterministic
renders. Structure edits (adding tracks, scene nodes) live in
:mod:`director_tools.composition_tools`.
"""

from __future__ import annotations

import copy
from typing import Any, Mapping

from director_tools.composition_tools import snap_to_grid as _grid
from director_tools.revision_tools import validation_feedback

TRANSITION_TYPES: tuple[str, ...] = (
    "cut",
    "cross_dissolve",
    "fade_to_black",
    "wipe_left",
    "wipe_right",
    "slide_up",
    "slide_down",
    "blur_dissolve",
)
AUDIO_CUE_KINDS: tuple[str, ...] = ("sfx", "music", "voiceover")


def _ok(updated: Mapping[str, Any], **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"ok": True, **extra}
    payload["validation_errors"] = validation_feedback(updated)
    return payload


def _fail(error: str) -> dict[str, Any]:
    return {"ok": False, "error": error}


def _find_clip(document: Mapping[str, Any], clip_id: str) -> tuple[dict[str, Any], str] | None:
    """Locate a clip by id across all tracks; returns (clip, track_id)."""
    for track in document.get("tracks") or []:
        for clip in (track or {}).get("clips") or []:
            if clip.get("id") == clip_id:
                return clip, str(track.get("id"))
    return None


# --------------------------------------------------------------------------- #
# Clip timing
# --------------------------------------------------------------------------- #


def move_clip(
    document: Mapping[str, Any],
    *,
    clip_id: str,
    new_t0: float | None = None,
    delta_s: float | None = None,
    snap: bool = True,
) -> dict[str, Any]:
    """Move a clip along its track, keeping its length.

    Give ``new_t0`` (absolute start) or ``delta_s`` (shift). The clip is
    clamped to ``[0, duration]``.
    """
    doc = copy.deepcopy(dict(document))
    found = _find_clip(doc, str(clip_id))
    if found is None:
        return _fail(f"clip '{clip_id}' not found on any track")
    clip, track_id = found
    if (new_t0 is None) == (delta_s is None):
        return _fail("pass exactly one of new_t0 or delta_s")

    fps = int(doc.get("fps") or 30)
    length = float(clip["t1"]) - float(clip["t0"])
    base = float(clip["t0"]) + float(delta_s) if delta_s is not None else float(new_t0)
    if snap:
        base = _grid(base, fps)
    duration = doc.get("duration")
    if isinstance(duration, (int, float)):
        base = max(0.0, min(float(duration) - length, base))
        if snap:
            base = _grid(base, fps)
    if base + length <= base:
        return _fail("clip length is not positive")
    clip["t0"] = base
    clip["t1"] = base + length
    return _ok(doc, document=doc, clip_id=str(clip_id), track_id=track_id,
               t0=clip["t0"], t1=clip["t1"])


def resize_clip(
    document: Mapping[str, Any],
    *,
    clip_id: str,
    new_t0: float | None = None,
    new_t1: float | None = None,
    snap: bool = True,
) -> dict[str, Any]:
    """Trim or extend a clip by setting new bounds; clamped to ``[0, duration]``."""
    doc = copy.deepcopy(dict(document))
    found = _find_clip(doc, str(clip_id))
    if found is None:
        return _fail(f"clip '{clip_id}' not found on any track")
    clip, track_id = found

    fps = int(doc.get("fps") or 30)
    start = float(new_t0) if new_t0 is not None else float(clip["t0"])
    end = float(new_t1) if new_t1 is not None else float(clip["t1"])
    duration = doc.get("duration")
    if isinstance(duration, (int, float)):
        start = max(0.0, min(start, float(duration)))
        end = max(0.0, min(end, float(duration)))
    if snap:
        start, end = _grid(start, fps), _grid(end, fps)
    if end <= start:
        return _fail(f"new bounds must keep t1 > t0 (got {start:g}..{end:g})")
    clip["t0"], clip["t1"] = start, end
    return _ok(doc, document=doc, clip_id=str(clip_id), track_id=track_id,
               t0=start, t1=end, length_s=round(end - start, 6))


# --------------------------------------------------------------------------- #
# Transitions
# --------------------------------------------------------------------------- #


def add_transition(
    document: Mapping[str, Any],
    *,
    type: str,
    t: float,
    dur: float = 0.0,
    easing: str = "ease_in_out",
    before_id: str | None = None,
    after_id: str | None = None,
    snap: bool = True,
) -> dict[str, Any]:
    """Insert a transition centred on time ``t`` (list stays ordered by time)."""
    doc = copy.deepcopy(dict(document))
    kind = str(type or "").strip()
    if kind not in TRANSITION_TYPES:
        return _fail(f"type must be one of {list(TRANSITION_TYPES)} (got {kind!r})")

    fps = int(doc.get("fps") or 30)
    time_s, length = float(t), float(dur or 0.0)
    if snap:
        time_s, length = _grid(time_s, fps), _grid(length, fps)
    if kind == "cut" and length > 0:
        return _fail("cut transitions must have dur 0")
    if kind != "cut" and length <= 0:
        return _fail(f"{kind} transitions need a duration > 0")

    transition: dict[str, Any] = {
        "type": kind,
        "t": time_s,
        "dur": length,
        "easing": str(easing or "ease_in_out"),
    }
    if before_id:
        transition["before_id"] = str(before_id)
    if after_id:
        transition["after_id"] = str(after_id)

    doc.setdefault("transitions", []).append(transition)
    doc["transitions"].sort(key=lambda item: float(item.get("t") or 0.0))
    return _ok(doc, document=doc, transition_t=time_s)


def remove_transition(
    document: Mapping[str, Any],
    *,
    index: int | None = None,
    t: float | None = None,
    type: str | None = None,
) -> dict[str, Any]:
    """Remove a transition by list index, or by time (optionally narrowed to a type)."""
    doc = copy.deepcopy(dict(document))
    transitions = doc.get("transitions") or []
    if index is not None:
        position = int(index)
        if not 0 <= position < len(transitions):
            return _fail(f"transition index {position} out of range (0..{len(transitions) - 1})")
        removed = transitions.pop(position)
        return _ok(doc, document=doc, removed=removed)

    if t is None:
        return _fail("pass index or t to identify the transition")
    time_s = float(t)
    for position, transition in enumerate(transitions):
        same_time = abs(float(transition.get("t") or 0.0) - time_s) < 1e-6
        same_type = type is None or transition.get("type") == str(type)
        if same_time and same_type:
            removed = transitions.pop(position)
            return _ok(doc, document=doc, removed=removed)
    return _fail(f"no transition at t={time_s:g}" + (f" of type '{type}'" if type else ""))


# --------------------------------------------------------------------------- #
# Audio cues
# --------------------------------------------------------------------------- #


def add_audio_cue(
    document: Mapping[str, Any],
    *,
    id: str,
    kind: str,
    t0: float,
    dur: float,
    src: str | None = None,
    lufs: float = -16.0,
    fade_in: float = 0.0,
    fade_out: float = 0.0,
    loop: bool = False,
    snap: bool = True,
) -> dict[str, Any]:
    """Add one ranged audio event (sfx / music / voiceover); list stays t0-ordered."""
    doc = copy.deepcopy(dict(document))
    cue_id = str(id or "").strip()
    kind_value = str(kind or "").strip()
    if not cue_id:
        return _fail("id is required")
    if kind_value not in AUDIO_CUE_KINDS:
        return _fail(f"kind must be one of {list(AUDIO_CUE_KINDS)} (got {kind_value!r})")
    if any(cue.get("id") == cue_id for cue in doc.get("audio_cues") or []):
        return _fail(f"audio cue id '{cue_id}' is duplicated; ids must be unique")

    fps = int(doc.get("fps") or 30)
    start, length = float(t0), float(dur)
    if snap:
        start, length = _grid(start, fps), _grid(length, fps)
    if length <= 0:
        return _fail(f"dur must be > 0 (got {length:g})")
    if float(fade_in) + float(fade_out) > length + 1e-6:
        return _fail(
            f"fade_in + fade_out ({float(fade_in) + float(fade_out):g}) must be <= dur ({length:g})"
        )

    cue: dict[str, Any] = {
        "id": cue_id,
        "kind": kind_value,
        "t0": start,
        "dur": length,
        "lufs": float(lufs),
        "fade_in": float(fade_in),
        "fade_out": float(fade_out),
        "loop": bool(loop),
    }
    if src:
        cue["src"] = str(src)

    doc.setdefault("audio_cues", []).append(cue)
    doc["audio_cues"].sort(key=lambda item: float(item.get("t0") or 0.0))
    return _ok(doc, document=doc, cue_id=cue_id)


def remove_audio_cue(document: Mapping[str, Any], *, id: str) -> dict[str, Any]:
    """Remove an audio cue by id."""
    doc = copy.deepcopy(dict(document))
    cue_id = str(id or "").strip()
    cues = doc.get("audio_cues") or []
    for position, cue in enumerate(cues):
        if cue.get("id") == cue_id:
            removed = cues.pop(position)
            return _ok(doc, document=doc, removed=removed)
    return _fail(f"audio cue '{cue_id}' not found")
