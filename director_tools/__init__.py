"""Director tools: the editing agent's function-calling tool layer (RelatiV_Piv phase 5).

Each module owns one tool group over the ``EditDocumentV2`` pipeline:

* :mod:`analysis_tools`    — inspect beats / frames / audio of the source clip
* :mod:`asset_tools`       — search and register library (stock) assets
* :mod:`composition_tools` — create the document and author scenes / nodes
* :mod:`timeline_tools`    — adjust clip timing, transitions and audio cues
* :mod:`rendering_tools`   — build / lint / preview / render via HyperFrames
* :mod:`revision_tools`    — patch ($-paths) and validate the document
* :mod:`registry`          — JSON schemas, wire formats and ``dispatch_tool``

Wire formats and dispatch::

    from director_tools import openai_tools, anthropic_tools, dispatch_tool

    tools = openai_tools()        # OpenAI chat-completions function format
    tools = anthropic_tools()     # Anthropic tool-use format

    result = dispatch_tool("create_document", {
        "clip_id": "demo", "source_path": "data/fixtures/sample_5s.mp4",
    })
    document = result["document"]

    result = dispatch_tool("apply_patch", {
        "document": document,
        "ops": [{"op": "set", "path": "$.duration", "value": 8.0}],
    })

Every tool returns a JSON-serialisable dict with an ``ok`` key and never
raises across the dispatch boundary. Document-mutating tools take ``document``
as an argument, never mutate it, and return ``{"ok": True, "document": <new>,
"validation_errors": [...]}`` so the agent sees each edit's consequences.
"""

from __future__ import annotations

from director_tools.analysis_tools import (
    audio_overview,
    extract_frame,
    find_beats,
    inspect_source,
)
from director_tools.asset_tools import register_asset, search_assets
from director_tools.composition_tools import (
    add_caption,
    add_scene_node,
    add_track,
    add_track_clip,
    create_document,
    remove_scene_node,
    snap_to_grid,
    update_scene_node,
)
from director_tools.registry import (
    TOOL_SPECS,
    anthropic_tools,
    dispatch_tool,
    openai_tools,
    tool_names,
)
from director_tools.rendering_tools import (
    build_project,
    lint_project,
    preview_frames,
    render_project,
)
from director_tools.revision_tools import (
    apply_patch,
    parse_path,
    read_document,
    validate_document,
    validation_feedback,
)
from director_tools.timeline_tools import (
    add_audio_cue,
    add_transition,
    move_clip,
    remove_audio_cue,
    remove_transition,
    resize_clip,
)

__version__ = "0.1.0"

__all__ = [
    "TOOL_SPECS",
    "__version__",
    "add_audio_cue",
    "add_caption",
    "add_scene_node",
    "add_track",
    "add_track_clip",
    "add_transition",
    "anthropic_tools",
    "apply_patch",
    "audio_overview",
    "build_project",
    "create_document",
    "dispatch_tool",
    "extract_frame",
    "find_beats",
    "inspect_source",
    "lint_project",
    "move_clip",
    "openai_tools",
    "parse_path",
    "preview_frames",
    "read_document",
    "register_asset",
    "remove_audio_cue",
    "remove_scene_node",
    "remove_transition",
    "render_project",
    "resize_clip",
    "search_assets",
    "snap_to_grid",
    "tool_names",
    "update_scene_node",
    "validate_document",
    "validation_feedback",
]
