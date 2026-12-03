"""Composition tools: create and update an ``EditDocumentV2``.

These tools author document *structure*: the document skeleton, the scene
graph (nodes with canvas placement), captions, and the tracks and clips that
reference scene nodes. Timing adjustments to existing clips, transitions and
audio cues live in :mod:`director_tools.timeline_tools`.

Every document-mutating tool takes the document as a ``document`` argument,
returns a fresh copy (the input is never mutated) and attaches
``validation_errors`` from :func:`schemas.edit.validate_edit_document` so the
agent sees the consequence of the edit immediately.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Mapping

from schemas.edit import (
    SCENE_NODE_KINDS,
    TRACK_KINDS,
    validate_edit_document,
)

from director_tools.revision_tools import validation_feedback


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #


def snap_to_grid(value: float, fps: int) -> float:
    """Snap to the fps frame grid so V2 determinism checks always pass."""
    return round(float(value) * fps) / fps


_grid = snap_to_grid  # internal alias


def _ok(updated: Mapping[str, Any], **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"ok": True, **extra}
    payload["validation_errors"] = validation_feedback(updated)
    return payload


def _fail(error: str) -> dict[str, Any]:
    return {"ok": False, "error": error}


def _unique_node_id(document: Mapping[str, Any], node_id: str) -> bool:
    stack = list(document.get("scene") or [])
    while stack:
        node = stack.pop()
        if not isinstance(node, Mapping):
            continue
        if node.get("id") == node_id:
            return False
        stack.extend(node.get("children") or [])
    return True


def _find_node(nodes: Any, node_id: str) -> dict[str, Any] | None:
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        if node.get("id") == node_id:
            return node
        found = _find_node(node.get("children"), node_id)
        if found is not None:
            return found
    return None


def _validate_node_payload(node: Mapping[str, Any]) -> str | None:
    node_id = str(node.get("id") or "").strip()
    if not node_id:
        return "id is required"
    kind = str(node.get("kind") or "").strip()
    if kind not in SCENE_NODE_KINDS:
        return f"kind must be one of {list(SCENE_NODE_KINDS)} (got {kind!r})"
    t0, t1 = node.get("t0"), node.get("t1")
    if not isinstance(t0, (int, float)) or not isinstance(t1, (int, float)):
        return "t0 and t1 (seconds) are required numbers"
    if t1 <= t0:
        return f"t1 must be greater than t0 (got {t0:g}..{t1:g})"
    if kind == "text" and not str(node.get("text") or "").strip():
        return "kind 'text' requires text"
    if kind in {"video", "image"} and not str(node.get("src") or "").strip():
        return f"kind '{kind}' requires src"
    return None


# --------------------------------------------------------------------------- #
# create_document
# --------------------------------------------------------------------------- #


def create_document(
    clip_id: str,
    source_path: str,
    *,
    fps: int = 30,
    duration_s: float | None = None,
    size: list[int] | None = None,
    style: str | None = None,
) -> dict[str, Any]:
    """Create a minimal valid ``EditDocumentV2`` skeleton for a source clip.

    Hashes the source file (the schema requires its sha256), probes its
    duration when ``duration_s`` is omitted, and seeds one ``single_face``
    layout segment plus a visible video track covering ``[0, duration]`` so the
    document validates and renders before any scene work.
    """
    clip_id = str(clip_id or "").strip()
    if not clip_id:
        return _fail("clip_id is required")
    source = Path(str(source_path or "")).expanduser()
    if not source.is_file():
        return _fail(f"source file not found: {source}")
    fps = max(1, min(240, int(fps or 30)))

    from composer import media

    try:
        probed_duration = media.duration_s(source)
    except media.MediaError as exc:
        return _fail(f"could not probe source: {exc}")
    duration = float(duration_s) if duration_s else probed_duration
    if duration <= 0:
        return _fail(f"no usable duration (probed {probed_duration:.3f}s); pass duration_s")
    duration = _grid(duration, fps)

    import hashlib

    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    canvas = [int(value) for value in (size or [1080, 1920])]
    if canvas != [1080, 1920]:
        return _fail(f"size must be [1080, 1920] (this product only renders 9:16); got {canvas}")

    document: dict[str, Any] = {
        "style": style,
        "clip_id": clip_id,
        "fps": fps,
        "size": canvas,
        "duration": duration,
        "source": {"path": str(source), "sha256": digest},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": duration,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}],
                    }
                ],
            }
        ],
        "tracks": [
            {
                "id": "v1",
                "kind": "video",
                "name": "A-roll",
                "clips": [{"id": "c1", "t0": 0.0, "t1": duration, "node_ids": []}],
            }
        ],
        "scene": [],
        "transitions": [],
        "audio_cues": [],
        "captions": [],
        "fx": [],
        "sfx": [],
        "meta": {"schema_version": "2.0.0"},
    }
    if not style:
        document.pop("style")
    result = _ok(document, document=document)
    return result


# --------------------------------------------------------------------------- #
# Scene nodes
# --------------------------------------------------------------------------- #


def add_scene_node(document: Mapping[str, Any], node: Mapping[str, Any]) -> dict[str, Any]:
    """Append a scene node (validated) to ``$.scene``."""
    doc = copy.deepcopy(dict(document))
    candidate = copy.deepcopy(dict(node or {}))
    problem = _validate_node_payload(candidate)
    if problem:
        return _fail(f"scene node: {problem}")
    if not _unique_node_id(doc, str(candidate["id"])):
        return _fail(f"scene node id '{candidate['id']}' already exists; ids must be unique")
    doc.setdefault("scene", []).append(candidate)
    return _ok(doc, document=doc, node_id=str(candidate["id"]))


def update_scene_node(
    document: Mapping[str, Any],
    node_id: str,
    updates: Mapping[str, Any],
    *,
    replace: bool = False,
) -> dict[str, Any]:
    """Update one scene node found anywhere in the graph by ``node_id``.

    ``updates`` are merged field-by-field (``transform`` merges key-wise);
    ``replace: true`` swaps the whole node instead (the id is preserved).
    """
    doc = copy.deepcopy(dict(document))
    target = _find_node(doc.get("scene"), str(node_id))
    if target is None:
        return _fail(f"scene node '{node_id}' not found")
    incoming = copy.deepcopy(dict(updates or {}))
    if replace:
        incoming.pop("id", None)
        replacement = {**copy.deepcopy(incoming), "id": target["id"]}
        problem = _validate_node_payload(replacement)
        if problem:
            return _fail(f"scene node '{node_id}': {problem}")
        target.clear()
        target.update(replacement)
    else:
        if "id" in incoming and str(incoming["id"]) != str(node_id):
            return _fail("updates cannot change a node's id; remove and re-add instead")
        transform = incoming.pop("transform", None)
        if isinstance(transform, Mapping) and isinstance(target.get("transform"), dict):
            target["transform"].update(copy.deepcopy(dict(transform)))
        elif isinstance(transform, Mapping):
            target["transform"] = copy.deepcopy(dict(transform))
        elif transform is not None:
            return _fail("transform must be an object")
        target.update(copy.deepcopy(incoming))
        problem = _validate_node_payload(target)
        if problem:
            return _fail(f"scene node '{node_id}': {problem}")
    return _ok(doc, document=doc, node_id=str(node_id))


def remove_scene_node(document: Mapping[str, Any], node_id: str) -> dict[str, Any]:
    """Remove a scene node by id (anywhere in the graph) and strip clip references."""

    def prune(nodes: list[Any]) -> tuple[list[Any], bool]:
        kept: list[Any] = []
        removed = False
        for node in nodes:
            if isinstance(node, dict):
                if node.get("id") == node_id:
                    removed = True
                    continue
                if isinstance(node.get("children"), list):
                    children, child_removed = prune(node["children"])
                    node["children"] = children
                    removed = removed or child_removed
            kept.append(node)
        return kept, removed

    doc = copy.deepcopy(dict(document))
    scene, removed = prune(list(doc.get("scene") or []))
    if not removed:
        return _fail(f"scene node '{node_id}' not found")
    doc["scene"] = scene
    stripped = 0
    for track in doc.get("tracks") or []:
        for clip in (track or {}).get("clips") or []:
            refs = [ref for ref in (clip.get("node_ids") or []) if ref != node_id]
            stripped += len(clip.get("node_ids") or []) - len(refs)
            clip["node_ids"] = refs
    return _ok(doc, document=doc, node_id=str(node_id), stripped_references=stripped)


# --------------------------------------------------------------------------- #
# Captions
# --------------------------------------------------------------------------- #


def add_caption(
    document: Mapping[str, Any],
    *,
    t0: float,
    t1: float,
    words: list[Any],
    emphasis: list[int] | None = None,
    anim: str = "pop",
) -> dict[str, Any]:
    """Append one caption group; ``words`` may be strings (auto-timed evenly).

    Passing ``[{w, t0, t1}]`` dicts keeps exact word timings; strings are spread
    evenly across ``[t0, t1]``, which is the right shape for a quick hook line.
    """
    doc = copy.deepcopy(dict(document))
    t0, t1 = float(t0), float(t1)
    if t1 <= t0:
        return _fail(f"caption t1 must be greater than t0 (got {t0:g}..{t1:g})")
    if not words:
        return _fail("caption needs at least one word")

    if all(isinstance(word, Mapping) for word in words):
        timed = [
            {
                "w": str(word.get("w") or "").strip(),
                "t0": float(word.get("t0") or t0),
                "t1": float(word.get("t1") or t1),
            }
            for word in words
        ]
    else:
        count = len(words)
        span = (t1 - t0) / count
        timed = [
            {
                "w": str(word).strip(),
                "t0": round(t0 + index * span, 3),
                "t1": round(t0 + (index + 1) * span, 3),
            }
            for index, word in enumerate(words)
        ]
    timed = [word for word in timed if word["w"]]
    if not timed:
        return _fail("caption has no non-empty words")

    caption: dict[str, Any] = {
        "t0": t0,
        "t1": t1,
        "words": timed,
        "emphasis": [int(i) for i in (emphasis or [])],
        "anim": str(anim or "pop"),
    }
    doc.setdefault("captions", []).append(caption)
    doc["captions"].sort(key=lambda cap: cap["t0"])
    return _ok(doc, document=doc, caption_index=len(doc["captions"]) - 1)


# --------------------------------------------------------------------------- #
# Tracks and clips
# --------------------------------------------------------------------------- #


def add_track(
    document: Mapping[str, Any],
    *,
    track_id: str,
    kind: str,
    name: str | None = None,
    clips: list[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Add an empty (or clip-seeded) timeline track. List order is draw order."""
    doc = copy.deepcopy(dict(document))
    track_id = str(track_id or "").strip()
    kind = str(kind or "").strip()
    if not track_id:
        return _fail("track_id is required")
    if kind not in TRACK_KINDS:
        return _fail(f"kind must be one of {list(TRACK_KINDS)} (got {kind!r})")
    if any(track.get("id") == track_id for track in doc.get("tracks") or []):
        return _fail(f"track id '{track_id}' already exists")

    track: dict[str, Any] = {"id": track_id, "kind": kind, "clips": []}
    if name:
        track["name"] = str(name)
    doc.setdefault("tracks", []).append(track)

    added: list[str] = []
    for position, clip in enumerate(clips or []):
        if not isinstance(clip, Mapping):
            return _fail(f"clips[{position}] must be an object")
        try:
            result = add_track_clip(doc, track_id=track_id, **dict(clip))
        except TypeError as error:
            return _fail(
                f"clips[{position}] has unsupported fields (want clip_id, t0, t1, node_ids): {error}"
            )
        if not result.get("ok"):
            return result
        doc = result["document"]  # the nested tool returns a fresh copy
        added.append(str(result.get("clip_id")))
    return _ok(doc, document=doc, track_id=track_id, added_clips=added)


def add_track_clip(
    document: Mapping[str, Any],
    *,
    track_id: str,
    clip_id: str,
    t0: float,
    t1: float,
    node_ids: list[str] | None = None,
    snap: bool = True,
) -> dict[str, Any]:
    """Add a clip to a track; ``node_ids`` must reference existing scene nodes."""
    doc = copy.deepcopy(dict(document))
    track_id = str(track_id or "").strip()
    clip_id = str(clip_id or "").strip()
    track = next((t for t in doc.get("tracks") or [] if t.get("id") == track_id), None)
    if track is None:
        known = ", ".join(str(t.get("id")) for t in doc.get("tracks") or []) or "(none)"
        return _fail(f"track '{track_id}' not found; known tracks: {known}")
    if not clip_id:
        return _fail("clip_id is required")
    if any(
        clip.get("id") == clip_id for t in doc.get("tracks") or [] for clip in t.get("clips") or []
    ):
        return _fail(f"clip id '{clip_id}' already exists; clip ids must be unique")

    fps = int(doc.get("fps") or 30)
    start, end = float(t0), float(t1)
    if snap:
        start, end = _grid(start, fps), _grid(end, fps)
    if end <= start:
        return _fail(f"clip t1 must be greater than t0 (got {start:g}..{end:g})")
    duration = doc.get("duration")
    if isinstance(duration, (int, float)):
        if start < 0 or end > duration + 1e-6:
            return _fail(f"clip must sit inside [0, {duration:g}] (got {start:g}..{end:g})")

    known_nodes = set()
    stack = list(doc.get("scene") or [])
    while stack:
        node = stack.pop()
        if isinstance(node, Mapping):
            known_nodes.add(str(node.get("id")))
            stack.extend(node.get("children") or [])
    refs = [str(ref) for ref in (node_ids or [])]
    missing = [ref for ref in refs if ref not in known_nodes]
    if missing:
        return _fail(f"node_ids references unknown scene nodes: {missing}")

    track.setdefault("clips", []).append(
        {"id": clip_id, "t0": start, "t1": end, "node_ids": refs}
    )
    track["clips"].sort(key=lambda clip: clip["t0"])
    return _ok(doc, document=doc, track_id=track_id, clip_id=clip_id)
