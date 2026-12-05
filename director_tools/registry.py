"""Tool registry: JSON schemas + dispatch for the director's editing tools.

The schemas are provider-neutral and rendered into both wire formats:

* ``openai_tools()``    -> ``{"type": "function", "function": {name, description, parameters}}``
* ``anthropic_tools()`` -> ``{"name", "description", "input_schema"}``

``dispatch_tool(name, args)`` routes one call to its implementation. Tools
never raise across the boundary: every failure comes back as
``{"ok": false, "error": "..."}`` so a model turn can read and repair it.
"""

from __future__ import annotations

import json
from typing import Any, Callable, Mapping

from director_tools import (
    analysis_tools,
    asset_tools,
    composition_tools,
    rendering_tools,
    revision_tools,
    timeline_tools,
)

# --------------------------------------------------------------------------- #
# Schema fragments
# --------------------------------------------------------------------------- #

_DOCUMENT = {
    "type": "object",
    "description": "The EditDocumentV2 (JSON object) being edited. Never mutated; the updated copy is returned.",
}

_WORD_TIMINGS = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "w": {"type": "string", "description": "The word."},
            "t0": {"type": "number", "description": "Word start (s)."},
            "t1": {"type": "number", "description": "Word end (s)."},
        },
        "required": ["w"],
    },
}

_TRANSFORM = {
    "type": "object",
    "description": "Normalised canvas placement (0..1, origin top-left).",
    "properties": {
        "x": {"type": "number"},
        "y": {"type": "number"},
        "w": {"type": "number"},
        "h": {"type": "number"},
        "rotation": {"type": "number", "description": "Degrees, clockwise."},
        "opacity": {"type": "number"},
        "z": {"type": "integer", "description": "Draw order; higher on top."},
    },
}


def _obj(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


def _tool(name: str, group: str, description: str, parameters: dict[str, Any]) -> dict[str, Any]:
    return {"name": name, "group": group, "description": description, "parameters": parameters}


# --------------------------------------------------------------------------- #
# Tool specs
# --------------------------------------------------------------------------- #

TOOL_SPECS: list[dict[str, Any]] = [
    # -- analysis -----------------------------------------------------------
    _tool(
        "inspect_source", "analysis",
        "Probe a source clip: duration, dimensions, fps, codecs, audio presence and size.",
        _obj(
            {
                "video_path": {"type": "string", "description": "Path to the video/audio file."},
                "include_sha256": {"type": "boolean", "description": "Also hash the file (slow on big files)."},
            },
            ["video_path"],
        ),
    ),
    _tool(
        "find_beats", "analysis",
        "Detect energy onsets (beats) in a clip's audio. Returns candidate times (s) with 0..1 strength, min-gap separated, strongest first. Use for cut points, impact timing and hook placement.",
        _obj(
            {
                "path": {"type": "string", "description": "Video or audio file path."},
                "max_beats": {"type": "integer", "description": "Cap on returned beats (default 24)."},
                "min_gap_s": {"type": "number", "description": "Minimum spacing between beats (default 0.25)."},
                "threshold": {"type": "number", "description": "0..1 onset-strength threshold (default 0.25)."},
                "include_energy": {"type": "boolean", "description": "Include a downsampled energy curve."},
                "energy_bucket_s": {"type": "number", "description": "Energy bucket size when include_energy (default 0.5)."},
            },
            ["path"],
        ),
    ),
    _tool(
        "extract_frame", "analysis",
        "Extract a still frame at time t (s) as an image so it can be looked at.",
        _obj(
            {
                "video_path": {"type": "string"},
                "t": {"type": "number", "description": "Time in seconds (>= 0)."},
                "out_path": {"type": "string", "description": "Optional output image path (default under data/renders/director_frames)."},
                "width": {"type": "integer", "description": "Output width in px (default 720)."},
            },
            ["video_path", "t"],
        ),
    ),
    _tool(
        "audio_overview", "analysis",
        "Summarise audio: presence, integrated LUFS and an energy curve bucketed over time.",
        _obj(
            {
                "path": {"type": "string"},
                "bucket_s": {"type": "number", "description": "Energy bucket size (default 1.0)."},
            },
            ["path"],
        ),
    ),
    # -- assets -------------------------------------------------------------
    _tool(
        "search_assets", "assets",
        "Search the registered asset library (SFX, popups, stock media) by query, type and tags.",
        _obj(
            {
                "query": {"type": "string", "description": "Free text matched against id, description and tags."},
                "type": {"type": "string", "description": "Filter: sfx | popup | video | image | music."},
                "tags": {"type": "array", "items": {"type": "string"}, "description": "All tags must match."},
            },
        ),
    ),
    _tool(
        "register_asset", "assets",
        "Register a local media file in the asset library: copies it in and appends a manifest row with a licence note. Search first; register only new files.",
        _obj(
            {
                "path": {"type": "string", "description": "Local file to register."},
                "asset_id": {"type": "string", "description": "New unique id, e.g. 'whoosh_soft_2'."},
                "type": {"type": "string", "description": "sfx | popup | video | image | music."},
                "tags": {"type": "array", "items": {"type": "string"}},
                "license": {"type": "string", "description": "Required licence note, e.g. 'CC0' or 'stock:storyblocks'."},
                "description": {"type": "string"},
                "overwrite": {"type": "boolean", "description": "Replace an existing row with the same id."},
            },
            ["path", "asset_id", "type", "license"],
        ),
    ),
    # -- composition ----------------------------------------------------------
    _tool(
        "create_document", "composition",
        "Create a minimal valid EditDocumentV2 for a source clip: hashes the source, probes duration, seeds one single_face layout segment plus a visible video track covering [0, duration].",
        _obj(
            {
                "clip_id": {"type": "string"},
                "source_path": {"type": "string", "description": "Local source video path."},
                "fps": {"type": "integer", "description": "Default 30."},
                "duration_s": {"type": "number", "description": "Override the probed duration (snapped to the fps grid)."},
                "size": {"type": "array", "items": {"type": "integer"}, "description": "Must be [1080, 1920]."},
                "style": {"type": "string", "description": "p1 | p2 | p3 | hormozi | clean | karaoke | text-behind."},
            },
            ["clip_id", "source_path"],
        ),
    ),
    _tool(
        "add_scene_node", "composition",
        "Append a scene node (video/image/text/shape/group) with canvas placement. Timing comes from the track clips that reference the node id.",
        _obj(
            {
                "document": _DOCUMENT,
                "node": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "description": "Unique node id [A-Za-z0-9_.-]."},
                        "kind": {"type": "string", "description": "video | image | text | shape | group."},
                        "t0": {"type": "number", "description": "Visible from (s, fps-grid aligned)."},
                        "t1": {"type": "number", "description": "Visible until (s, fps-grid aligned)."},
                        "src": {"type": "string", "description": "Asset path (video/image)."},
                        "text": {"type": "string", "description": "Copy (text nodes)."},
                        "transform": _TRANSFORM,
                        "children": {"type": "array", "items": {"type": "object"}, "description": "Nested group children."},
                    },
                    "required": ["id", "kind", "t0", "t1"],
                },
            },
            ["document", "node"],
        ),
    ),
    _tool(
        "update_scene_node", "composition",
        "Update one scene node found anywhere in the graph by id. Fields merge; transform merges key-wise; replace: true swaps the whole node (id preserved).",
        _obj(
            {
                "document": _DOCUMENT,
                "node_id": {"type": "string"},
                "updates": {"type": "object", "description": "Fields to merge into the node."},
                "replace": {"type": "boolean", "description": "Swap the whole node instead of merging."},
            },
            ["document", "node_id", "updates"],
        ),
    ),
    _tool(
        "remove_scene_node", "composition",
        "Remove a scene node by id (anywhere in the graph) and strip its references from track clips.",
        _obj(
            {
                "document": _DOCUMENT,
                "node_id": {"type": "string"},
            },
            ["document", "node_id"],
        ),
    ),
    _tool(
        "add_caption", "composition",
        "Append a word-level caption group. words may be plain strings (auto-timed evenly across the window) or {w, t0, t1} objects.",
        _obj(
            {
                "document": _DOCUMENT,
                "t0": {"type": "number"},
                "t1": {"type": "number", "description": "Must stay on screen >= 0.25s."},
                "words": {"type": "array", "items": {}, "description": "Strings or {w, t0, t1} objects."},
                "emphasis": {"type": "array", "items": {"type": "integer"}, "description": "0-based word indexes to highlight."},
                "anim": {"type": "string", "description": "pop | swipe_up/down/left/right | bounce_scale | blur_scale."},
            },
            ["document", "t0", "t1", "words"],
        ),
    ),
    _tool(
        "add_track", "composition",
        "Add a timeline track (video | overlay | text | audio). List order is draw order: index 0 renders first.",
        _obj(
            {
                "document": _DOCUMENT,
                "track_id": {"type": "string"},
                "kind": {"type": "string"},
                "name": {"type": "string"},
                "clips": {"type": "array", "items": {"type": "object"}, "description": "Optional seed clips ({clip_id, t0, t1, node_ids})."},
            },
            ["document", "track_id", "kind"],
        ),
    ),
    _tool(
        "add_track_clip", "composition",
        "Add a clip to a track. node_ids must reference existing scene nodes; times snap to the fps grid.",
        _obj(
            {
                "document": _DOCUMENT,
                "track_id": {"type": "string"},
                "clip_id": {"type": "string"},
                "t0": {"type": "number"},
                "t1": {"type": "number"},
                "node_ids": {"type": "array", "items": {"type": "string"}},
                "snap": {"type": "boolean", "description": "Snap to the fps frame grid (default true)."},
            },
            ["document", "track_id", "clip_id", "t0", "t1"],
        ),
    ),
    # -- timeline -------------------------------------------------------------
    _tool(
        "move_clip", "timeline",
        "Move a track clip along its timeline keeping its length. Pass new_t0 (absolute) or delta_s (shift); clamped to [0, duration] and snapped to the fps grid.",
        _obj(
            {
                "document": _DOCUMENT,
                "clip_id": {"type": "string"},
                "new_t0": {"type": "number", "description": "Absolute new start (s)."},
                "delta_s": {"type": "number", "description": "Relative shift (s)."},
                "snap": {"type": "boolean", "description": "Snap to the fps frame grid (default true)."},
            },
            ["document", "clip_id"],
        ),
    ),
    _tool(
        "resize_clip", "timeline",
        "Trim or extend a track clip by setting new bounds; clamped to [0, duration] and snapped to the fps grid.",
        _obj(
            {
                "document": _DOCUMENT,
                "clip_id": {"type": "string"},
                "new_t0": {"type": "number"},
                "new_t1": {"type": "number"},
                "snap": {"type": "boolean", "description": "Snap to the fps frame grid (default true)."},
            },
            ["document", "clip_id"],
        ),
    ),
    _tool(
        "add_transition", "timeline",
        "Insert a transition centred on time t between two clips (cut requires dur 0; other types require dur > 0).",
        _obj(
            {
                "document": _DOCUMENT,
                "type": {"type": "string", "description": "cut | cross_dissolve | fade_to_black | wipe_left | wipe_right | slide_up | slide_down | blur_dissolve."},
                "t": {"type": "number", "description": "Boundary time (s); the dur spans [t - dur/2, t + dur/2]."},
                "dur": {"type": "number", "description": "Transition length (s); 0 only for cut."},
                "easing": {"type": "string", "description": "linear | ease_in | ease_out | ease_in_out | hold."},
                "before_id": {"type": "string", "description": "Track clip id before the boundary."},
                "after_id": {"type": "string", "description": "Track clip id after the boundary."},
                "snap": {"type": "boolean", "description": "Snap t and dur to the fps frame grid (default true)."},
            },
            ["document", "type", "t"],
        ),
    ),
    _tool(
        "remove_transition", "timeline",
        "Remove a transition by list index, or by boundary time (optionally narrowed by type).",
        _obj(
            {
                "document": _DOCUMENT,
                "index": {"type": "integer"},
                "t": {"type": "number", "description": "Boundary time to match."},
                "type": {"type": "string", "description": "Optional type filter when removing by t."},
            },
            ["document"],
        ),
    ),
    _tool(
        "add_audio_cue", "timeline",
        "Add a ranged audio event (sfx | music | voiceover) with gain and fades; list stays ordered by start time.",
        _obj(
            {
                "document": _DOCUMENT,
                "id": {"type": "string", "description": "Unique cue id."},
                "kind": {"type": "string", "description": "sfx | music | voiceover."},
                "t0": {"type": "number", "description": "Start (s, fps-grid aligned)."},
                "dur": {"type": "number", "description": "Length (s, fps-grid aligned); fade_in + fade_out must be <= dur."},
                "src": {"type": "string", "description": "Audio asset path."},
                "lufs": {"type": "number", "description": "Target loudness, -60..0 (default -16)."},
                "fade_in": {"type": "number"},
                "fade_out": {"type": "number"},
                "loop": {"type": "boolean"},
                "snap": {"type": "boolean", "description": "Snap to the fps frame grid (default true)."},
            },
            ["document", "id", "kind", "t0", "dur"],
        ),
    ),
    _tool(
        "remove_audio_cue", "timeline",
        "Remove an audio cue by id.",
        _obj(
            {
                "document": _DOCUMENT,
                "id": {"type": "string"},
            },
            ["document", "id"],
        ),
    ),
    # -- rendering ------------------------------------------------------------
    _tool(
        "build_project", "rendering",
        "Compile an edit document into a renderable HyperFrames project directory (layout_segments, captions, fx, sfx surfaces).",
        _obj(
            {
                "document": _DOCUMENT,
                "out_dir": {"type": "string", "description": "Optional project directory (default under the renders dir)."},
                "style": {"type": "string", "description": "Override the document's style."},
            },
            ["document"],
        ),
    ),
    _tool(
        "lint_project", "rendering",
        "Static-check a HyperFrames project directory (no browser, no render).",
        _obj(
            {
                "project_dir": {"type": "string"},
                "timeout": {"type": "number", "description": "Seconds (default 180)."},
            },
            ["project_dir"],
        ),
    ),
    _tool(
        "preview_frames", "rendering",
        "Capture still preview PNGs of a project: exact times via at, or evenly spaced via frames.",
        _obj(
            {
                "project_dir": {"type": "string"},
                "at": {"type": "array", "items": {"type": "number"}, "description": "Exact times (s) to capture."},
                "frames": {"type": "integer", "description": "Evenly spaced count when at is absent (default 4, max 32)."},
                "out_dir": {"type": "string", "description": "Output directory (default under the renders dir)."},
                "timeout": {"type": "number", "description": "Seconds (default 180)."},
            },
            ["project_dir"],
        ),
    ),
    _tool(
        "render_project", "rendering",
        "Render a project directory to MP4 (lint first unless run_lint is false). Quality: draft | standard | looks | high | delivery.",
        _obj(
            {
                "project_dir": {"type": "string"},
                "out_path": {"type": "string", "description": "Output MP4 path (default derived from the project)."},
                "quality": {"type": "string", "description": "Default draft."},
                "fps": {"type": "integer"},
                "start": {"type": "number", "description": "Render from (s) for a range preview."},
                "end": {"type": "number", "description": "Render until (s) for a range preview."},
                "run_lint": {"type": "boolean", "description": "Lint before rendering (default true)."},
                "timeout": {"type": "number", "description": "Seconds (default 1200)."},
            },
            ["project_dir"],
        ),
    ),
    # -- revision ---------------------------------------------------------------
    _tool(
        "validate_document", "revision",
        "Validate an edit document (structure + semantics) and return the repair-ready error list.",
        _obj(
            {
                "document": _DOCUMENT,
            },
            ["document"],
        ),
    ),
    _tool(
        "read_document", "revision",
        "Read the document, or the value at a $-path (same syntax the validator uses, e.g. $.scene[0].transform.x).",
        _obj(
            {
                "document": _DOCUMENT,
                "path": {"type": "string", "description": "Default '$' (the whole document)."},
            },
            ["document"],
        ),
    ),
    _tool(
        "apply_patch", "revision",
        "Patch the document with $-path ops taken from validator messages: {op: set|append|remove, path, value?}. Returns the patched document plus validation errors.",
        _obj(
            {
                "document": _DOCUMENT,
                "ops": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "op": {"type": "string", "description": "set | append | remove."},
                            "path": {"type": "string", "description": "$-path, e.g. $.audio_cues[1].t0."},
                            "value": {"description": "New value for set/append."},
                        },
                        "required": ["op", "path"],
                    },
                },
            },
            ["document", "ops"],
        ),
    ),
]

_SPEC_BY_NAME: dict[str, dict[str, Any]] = {spec["name"]: spec for spec in TOOL_SPECS}

_IMPLEMENTATIONS: dict[str, Callable[..., dict[str, Any]]] = {
    # analysis
    "inspect_source": analysis_tools.inspect_source,
    "find_beats": analysis_tools.find_beats,
    "extract_frame": analysis_tools.extract_frame,
    "audio_overview": analysis_tools.audio_overview,
    # assets
    "search_assets": asset_tools.search_assets,
    "register_asset": asset_tools.register_asset,
    # composition
    "create_document": composition_tools.create_document,
    "add_scene_node": composition_tools.add_scene_node,
    "update_scene_node": composition_tools.update_scene_node,
    "remove_scene_node": composition_tools.remove_scene_node,
    "add_caption": composition_tools.add_caption,
    "add_track": composition_tools.add_track,
    "add_track_clip": composition_tools.add_track_clip,
    # timeline
    "move_clip": timeline_tools.move_clip,
    "resize_clip": timeline_tools.resize_clip,
    "add_transition": timeline_tools.add_transition,
    "remove_transition": timeline_tools.remove_transition,
    "add_audio_cue": timeline_tools.add_audio_cue,
    "remove_audio_cue": timeline_tools.remove_audio_cue,
    # rendering
    "build_project": rendering_tools.build_project,
    "lint_project": rendering_tools.lint_project,
    "preview_frames": rendering_tools.preview_frames,
    "render_project": rendering_tools.render_project,
    # revision
    "validate_document": revision_tools.validate_document,
    "read_document": revision_tools.read_document,
    "apply_patch": revision_tools.apply_patch,
}


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #


def tool_names() -> list[str]:
    """Every registered tool name."""
    return [spec["name"] for spec in TOOL_SPECS]


def openai_tools() -> list[dict[str, Any]]:
    """Tool definitions in OpenAI chat-completions function-calling format."""
    return [
        {
            "type": "function",
            "function": {
                "name": spec["name"],
                "description": spec["description"],
                "parameters": spec["parameters"],
            },
        }
        for spec in TOOL_SPECS
    ]


def anthropic_tools() -> list[dict[str, Any]]:
    """Tool definitions in Anthropic tool-use format."""
    return [
        {
            "name": spec["name"],
            "description": spec["description"],
            "input_schema": spec["parameters"],
        }
        for spec in TOOL_SPECS
    ]


def dispatch_tool(name: str, arguments: Mapping[str, Any] | str | None = None) -> dict[str, Any]:
    """Run one tool by name; returns ``{"ok": ...}`` and never raises.

    ``arguments`` may be a mapping or a JSON string (as models sometimes emit).
    Unknown tools and unexpected exceptions both become ``{"ok": false}``.
    """
    implementation = _IMPLEMENTATIONS.get(str(name or "").strip())
    if implementation is None:
        return {
            "ok": False,
            "error": f"unknown tool '{name}'; known tools: {', '.join(tool_names())}",
        }
    if isinstance(arguments, str):
        try:
            args = json.loads(arguments or "{}")
        except json.JSONDecodeError as error:
            return {"ok": False, "error": f"arguments are not valid JSON: {error}"}
        if not isinstance(args, dict):
            return {"ok": False, "error": "arguments must decode to a JSON object"}
    else:
        args = dict(arguments or {})

    try:
        result = implementation(**args)
    except TypeError as error:
        return {"ok": False, "error": f"bad arguments for '{name}': {error}"}
    except Exception as error:  # a tool failure is data, not a crash
        return {"ok": False, "error": f"{type(error).__name__}: {error}"}

    if not isinstance(result, dict):
        return {"ok": True, "result": result}
    return result


__all__ = [
    "TOOL_SPECS",
    "anthropic_tools",
    "dispatch_tool",
    "openai_tools",
    "tool_names",
]
