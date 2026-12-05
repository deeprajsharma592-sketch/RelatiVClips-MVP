"""LLM2_Creative_Director adapter used by the normal YouTube renderer.

The local stages supply measured layout and timed captions. The creative
director (Claude Haiku 5.5 by default) owns the creative additions; the
composer owns executable HTML/GSAP and rendering.

Set ``CREATIVE_DIRECTOR_PROVIDER=jarvislabs`` to route the same loop through
DeepSeek V4.1 Flash instead. ``CREATIVE_DIRECTOR_MODEL`` and
``CREATIVE_DIRECTOR_BASE_URL`` override the selected endpoint.
"""
from __future__ import annotations

import copy
import os
from typing import Any, Mapping

from .creative_director import CreativeDirectorAgent, DirectorModelGateway
from .director_pipeline import run_director_edit_for_clip
from schemas.edit import parse_edit_document


CREATIVE_DIRECTOR_ROLE = "LLM2_Creative_Director"
DEFAULT_CREATIVE_DIRECTOR_MODEL = "claude-haiku-5-5"

AUTHORING_TOOLS = (
    "add_scene_node", "update_scene_node", "remove_scene_node", "add_caption",
    "add_track", "add_track_clip", "add_transition", "remove_transition",
    "add_audio_cue", "remove_audio_cue", "validate_document", "read_document",
    "apply_patch", "search_assets",
    "request_clip_context", "list_editing_skills", "select_editing_skills",
)

# V2 owns the render contract; V1-only additions (matte cutouts, hero words,
# layout diagnostics) are intentionally dropped when an auto-curated document
# moves onto the scene-graph contract.
_V2_BASE_FIELDS = (
    "style", "clip_id", "fps", "size", "duration", "source",
    "layout_segments", "captions", "fx", "sfx",
)
_V2_META_FIELDS = (
    "hashes", "niche", "style_reason", "style_overrides", "producer", "source_size",
)


def build_creative_director_gateway() -> DirectorModelGateway:
    """Return the configured ``LLM2_Creative_Director`` endpoint.

    Claude Haiku 5.5 is the production default because the director needs
    strong tool-call and motion-design judgment. ``CREATIVE_DIRECTOR_PROVIDER``
    can opt into Jarvislabs' OpenAI-compatible DeepSeek endpoint for
    benchmarks; that path resolves ``JARVISLABS_API_KEY`` first and falls back
    to ``EDIT_LLM_API_KEY``.
    """
    provider = (os.getenv("CREATIVE_DIRECTOR_PROVIDER") or "anthropic").strip().lower()
    model = (os.getenv("CREATIVE_DIRECTOR_MODEL") or "").strip()
    base_url = (os.getenv("CREATIVE_DIRECTOR_BASE_URL") or "").strip()
    kwargs: dict[str, Any] = {"max_tokens": 8192, "timeout": 90}
    if model:
        kwargs["model"] = model
    if base_url:
        kwargs["base_url"] = base_url
    if provider in {"anthropic", "claude", "haiku"}:
        kwargs.setdefault("model", DEFAULT_CREATIVE_DIRECTOR_MODEL)
        return DirectorModelGateway.claude_haiku(**kwargs)
    return DirectorModelGateway.jarvislabs(**kwargs)


def _to_v2_base(document: Mapping[str, Any]) -> dict[str, Any]:
    """Promote a real edit_stages document onto the V2 scene-graph contract.

    ``edit_stages`` still emits V1 text-behind fields (``matte_ranges`` and
    ``hero_text``); the strict V2 model rejects them. Keep every field the V2
    render contract understands and drop the rest rather than leaking legacy
    keys into a validated document.
    """
    promoted = {
        key: copy.deepcopy(document[key])
        for key in _V2_BASE_FIELDS
        if key in document
    }
    meta = document.get("meta") if isinstance(document.get("meta"), Mapping) else {}
    promoted["meta"] = {
        key: copy.deepcopy(meta[key])
        for key in _V2_META_FIELDS
        if key in meta
    }
    promoted["meta"]["schema_version"] = "2.0.0"
    # A V2 capability field must exist or the dispatcher treats the document as
    # V1 and rejects the 2.0.0 stamp.
    for field in ("tracks", "scene", "transitions", "audio_cues", "layout_segments", "captions", "fx", "sfx"):
        promoted.setdefault(field, [])
    return promoted


def direct_production_edit(
    base: Mapping[str, Any], *, clip_context: Mapping[str, Any],
    transcript: Mapping[str, Any], gateway: DirectorModelGateway | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return a validated, authored document or fail explicitly (no silent downgrade)."""
    document = _to_v2_base(base)
    document = parse_edit_document(document).model_dump(mode="json")
    context = {**dict(clip_context), "transcript": dict(transcript)}
    context["authoring_contract"] = (
        "Choose niche skills with select_editing_skills, request context when needed, "
        "then author meaningful source-grounded motion graphics. Keep source, duration, "
        "fps, size, clip_id and measured layout_segments unchanged. Preserve spoken "
        "words and caption timing. Use scene text nodes for animated titles/callouts, "
        "fx for supported motion, and registered assets only. Do not merely approve "
        "the base. Respect all disabled recipe options. The composer writes HTML/GSAP."
    )
    max_steps = max(2, min(12, int(os.getenv("CREATIVE_DIRECTOR_MAX_STEPS", "8"))))
    agent = CreativeDirectorAgent(
        gateway=gateway or build_creative_director_gateway(),
        max_steps=max_steps, tool_names=AUTHORING_TOOLS, clip_context=context,
    )
    words = transcript.get("words") or [
        word for segment in transcript.get("segments", [])
        for word in segment.get("words", [])
    ]
    result = run_director_edit_for_clip(
        str(document["clip_id"]), source_path=document["source"]["path"],
        words=words, duration_s=float(document["duration"]),
        framing_data=clip_context.get("framing_qa"), clip_context=context,
        agent=agent, base_document=document, max_director_steps=max_steps,
        max_refinement_iterations=0, render=False,
    )
    if not result.ok or not result.document:
        raise RuntimeError("Creative director failed: " + "; ".join(result.errors))
    authored = result.document
    for field in ("source", "duration", "fps", "size", "clip_id", "layout_segments"):
        if authored.get(field) != document.get(field):
            raise RuntimeError(f"Creative director changed protected media field: {field}")
    visual_fields = ("scene", "fx", "hero_text", "captions", "transitions", "audio_cues", "sfx")
    if all(authored.get(field) == document.get(field) for field in visual_fields):
        raise RuntimeError("Creative director returned the base edit without authoring any changes")
    authored = parse_edit_document(authored).model_dump(mode="json")
    director = result.director_result
    receipt = {
        "role": CREATIVE_DIRECTOR_ROLE,
        "model": agent.gateway.config.model,
        "skills": list(director.skill_names),
        "steps": len(director.steps),
        "stop_reason": director.stop_reason,
        "storyboard": director.storyboard.to_dict(),
    }
    return authored, receipt
