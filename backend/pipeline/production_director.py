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
from schemas.edit import parse_edit_document, validate_edit_document


CREATIVE_DIRECTOR_ROLE = "LLM2_Creative_Director"
DEFAULT_CREATIVE_DIRECTOR_MODEL = "claude-haiku-5-5"

AUTHORING_TOOLS = (
    "add_scene_node", "update_scene_node", "remove_scene_node",
    "add_track", "add_track_clip", "add_transition", "remove_transition",
    "add_audio_cue", "remove_audio_cue", "validate_document", "read_document",
    "apply_patch", "search_assets",
    "request_clip_context", "list_editing_skills", "select_editing_skills",
)

# V2 is a superset of V1 (docs/EDIT-PIVOT.md §3.2): matte cutouts and hero
# words travel with the measured base. Only V1 layout diagnostics have no V2
# counterpart and are dropped.
_V2_BASE_FIELDS = (
    "style", "clip_id", "fps", "size", "duration", "source",
    "layout_segments", "captions", "matte_ranges", "hero_text", "fx", "sfx",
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


def _snap_seconds(value: Any, fps: int) -> float:
    """Snap a V2-owned timestamp to the frame grid."""
    return round(float(value) * fps) / fps


def _snap_range(item: Any, fps: int, duration: float) -> None:
    """Snap a ``t0``/``t1`` pair in place, keeping a positive span."""
    if not isinstance(item, dict):
        return
    frame = 1.0 / fps
    t0 = min(duration, max(0.0, _snap_seconds(item.get("t0", 0.0), fps)))
    t1 = min(duration, max(0.0, _snap_seconds(item.get("t1", t0), fps)))
    if t1 <= t0:
        t1 = min(duration, t0 + frame)
    item["t0"] = round(t0, 6)
    item["t1"] = round(t1, 6)


def _snap_v2_times(document: dict[str, Any], fps: int) -> None:
    """Frame-align every V2-owned timestamp before strict validation.

    ``edit_stages`` operates on source timestamps that are not guaranteed to
    land on the output fps grid (e.g. 47.49s at 30fps). V2 deliberately rejects
    those, so the adapter snaps the measured base and any director-authored
    additions instead of failing the whole creative pass.
    """
    duration = float(document.get("duration") or 0.0)
    if duration <= 0:
        return
    for track in document.get("tracks") or []:
        for clip in (track or {}).get("clips") or []:
            _snap_range(clip, fps, duration)
    for node in document.get("scene") or []:
        _snap_scene_node(node, fps, duration)
    for transition in document.get("transitions") or []:
        if not isinstance(transition, dict):
            continue
        transition["t"] = round(min(duration, max(0.0, _snap_seconds(transition.get("t", 0.0), fps))), 6)
        raw_dur = float(transition.get("dur", 0.0) or 0.0)
        transition["dur"] = 0.0 if transition.get("type") == "cut" else round(
            max(1.0 / fps, _snap_seconds(raw_dur, fps)), 6
        )
    for cue in document.get("audio_cues") or []:
        if not isinstance(cue, dict):
            continue
        t0 = min(duration, max(0.0, _snap_seconds(cue.get("t0", 0.0), fps)))
        dur = max(1.0 / fps, _snap_seconds(cue.get("dur", 1.0 / fps), fps))
        if t0 + dur > duration:
            dur = max(1.0 / fps, duration - t0)
        cue["t0"] = round(t0, 6)
        cue["dur"] = round(dur, 6)


def _snap_scene_node(node: Any, fps: int, duration: float) -> None:
    if not isinstance(node, dict):
        return
    _snap_range(node, fps, duration)
    for child in node.get("children") or []:
        _snap_scene_node(child, fps, duration)


class _CaptionLockedAgent(CreativeDirectorAgent):
    """Director that may add motion/scene work but never rewrites measured media."""

    def __init__(
        self,
        *args: Any,
        locked_fields: Mapping[str, Any] | None = None,
        fps: int = 30,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._locked_fields = copy.deepcopy(dict(locked_fields or {}))
        self._fps = int(fps or 30)

    def _execute_tool(self, call: Any, document: Any) -> Any:
        result = super()._execute_tool(call, document)
        if isinstance(result, Mapping) and isinstance(result.get("document"), Mapping):
            updated = dict(result)
            merged = dict(result["document"])
            for field, value in self._locked_fields.items():
                merged[field] = copy.deepcopy(value)
            _snap_v2_times(merged, self._fps)
            updated["document"] = merged
            return updated
        return result

    def run(self, *args: Any, **kwargs: Any) -> Any:
        result = super().run(*args, **kwargs)
        if isinstance(result.document, Mapping):
            document = dict(result.document)
            for field, value in self._locked_fields.items():
                document[field] = copy.deepcopy(value)
            _snap_v2_times(document, self._fps)
            result.document = document
            errors = list(validate_edit_document(document))
            if not errors:
                result.ok = True
                result.errors = []
                result.stop_reason = "final"
                try:
                    result.document_model = parse_edit_document(document)
                except Exception:
                    pass
        return result


def _to_v2_base(document: Mapping[str, Any]) -> dict[str, Any]:
    """Promote a real edit_stages document onto the V2 scene-graph contract.

    V2 carries the V1 superset unchanged, including the measured text-behind
    fields (``matte_ranges`` and ``hero_text``). Diagnostics without a V2
    contract (``layout_diagnostics``) are dropped.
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
    fps = int(promoted.get("fps") or 30)
    promoted["duration"] = round(_snap_seconds(promoted.get("duration", 0.0), fps), 6)
    segments = promoted.get("layout_segments") or []
    if segments and isinstance(segments[-1], dict):
        segments[-1]["t1"] = promoted["duration"]
    # Keep carried V1 text-behind ranges inside a snapped-down duration without
    # snapping their own (V1, non-grid) timestamps.
    for item in promoted.get("matte_ranges") or []:
        if isinstance(item, dict) and isinstance(item.get("t1"), (int, float)):
            item["t1"] = min(item["t1"], promoted["duration"])
    for item in promoted.get("hero_text") or []:
        if isinstance(item, dict) and isinstance(item.get("t1"), (int, float)):
            item["t1"] = min(item["t1"], promoted["duration"])
    _snap_v2_times(promoted, fps)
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
    locked_fields = {
        field: copy.deepcopy(document.get(field))
        for field in ("source", "duration", "fps", "size", "clip_id", "layout_segments", "captions")
    }
    resolved_gateway = gateway
    if resolved_gateway is None:
        brief = clip_context.get("brief")
        if isinstance(brief, Mapping) and brief.get("tier"):
            from .edit_profiles import resolve_profile

            profile = resolve_profile(
                str(brief.get("tier") or ""),
                str(brief.get("effort") or "medium"),
            )
            if profile.available:
                resolved_gateway = profile.gateway()
        if resolved_gateway is None:
            resolved_gateway = build_creative_director_gateway()
    agent = _CaptionLockedAgent(
        gateway=resolved_gateway,
        max_steps=max_steps, tool_names=AUTHORING_TOOLS, clip_context=context,
        locked_fields=locked_fields, fps=int(document.get("fps") or 30),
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
    # Spoken captions belong to the transcript, not the creative director.
    authored["captions"] = copy.deepcopy(document.get("captions") or [])
    visual_fields = ("scene", "fx", "hero_text", "captions", "transitions", "audio_cues", "sfx")
    authored_changes = not all(authored.get(field) == document.get(field) for field in visual_fields)
    _snap_v2_times(authored, int(authored.get("fps") or document.get("fps") or 30))
    authored = parse_edit_document(authored).model_dump(mode="json")
    director = result.director_result
    receipt = {
        "role": CREATIVE_DIRECTOR_ROLE,
        "model": agent.gateway.config.model,
        "authored": authored_changes,
        "skills": list(director.skill_names),
        "steps": len(director.steps),
        "stop_reason": director.stop_reason,
        "storyboard": director.storyboard.to_dict(),
    }
    return authored, receipt
