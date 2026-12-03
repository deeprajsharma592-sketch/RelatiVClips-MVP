"""Phase 12 production integration: end-to-end Creative Director pipeline.

Chains the five RelatiV_Piv stages for a single clip:
1. ``media_understanding`` -> :class:`CreativeContextPacket`
2. ``creative_director`` -> initial :class:`EditDocumentV2`
3. ``asset_intelligence`` -> subject-safe B-roll placements
4. ``visual_feedback`` -> bounded deterministic/critique refinement
5. ``HyperFramesRenderer`` -> composed HyperFrames project & MP4 render
"""

from __future__ import annotations

import copy
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from composer.edit_document import build_edit_project
from composer.renderer_base import HyperFramesRenderer, RenderResult, Renderer
from schemas.media_context import CreativeContextPacket
from schemas.edit import validate_edit_document

from .asset_intelligence import AssetMetadata, BrollPacingConfig, BrollPlacement, plan_broll_placements
from .creative_director import (
    CreativeDirectorAgent,
    DirectorModelGateway,
    DirectorResult,
    StoryboardPlan,
    ToolDispatcher,
)
from .media_understanding import build_creative_context_packet
from .visual_feedback import CritiqueCallback, RefinementResult, run_bounded_refinement


@dataclass
class DirectorPipelineResult:
    """Structured outcome of ``run_director_edit_for_clip``."""

    ok: bool
    clip_id: str
    context_packet: Optional[CreativeContextPacket] = None
    director_result: Optional[DirectorResult] = None
    broll_placements: list[BrollPlacement] = field(default_factory=list)
    refinement_result: Optional[RefinementResult] = None
    document: Optional[dict[str, Any]] = None
    project_dir: Optional[Path] = None
    render_result: Optional[RenderResult] = None
    output_path: Optional[Path] = None
    stages_completed: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "clip_id": self.clip_id,
            "stages_completed": list(self.stages_completed),
            "broll_count": len(self.broll_placements),
            "refinement_approved": (
                self.refinement_result.approved if self.refinement_result is not None else None
            ),
            "document": self.document,
            "project_dir": str(self.project_dir) if self.project_dir else None,
            "output_path": str(self.output_path) if self.output_path else None,
            "errors": list(self.errors),
        }


def _snap_frame(value: float, fps: int) -> float:
    return round(round(float(value) * fps) / fps, 6)


def _safe_id(raw: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("_")
    return (cleaned or fallback)[:64]


def _attach_broll_placements(
    document: Mapping[str, Any],
    placements: Sequence[BrollPlacement],
) -> dict[str, Any]:
    """Merge ``BrollPlacement`` entries into a V2 document's scene and tracks."""
    if not placements:
        return copy.deepcopy(dict(document))

    updated = copy.deepcopy(dict(document))
    fps = int(updated.get("fps") or 30)
    duration = float(updated.get("duration") or 0.0)
    scene = list(updated.get("scene") or [])
    tracks = list(updated.get("tracks") or [])
    existing_node_ids = {str(node.get("id")) for node in scene if isinstance(node, Mapping)}

    broll_clips: list[dict[str, Any]] = []
    for index, placement in enumerate(placements):
        t0 = max(0.0, _snap_frame(placement.t0, fps))
        t1 = _snap_frame(placement.t1, fps)
        if duration > 0.0:
            t1 = min(t1, _snap_frame(duration, fps))
        if t1 <= t0:
            continue

        node_id = _safe_id(f"broll_{placement.placement_id}_{index}", f"broll_node_{index}")
        if node_id in existing_node_ids:
            node_id = _safe_id(f"{node_id}_{index}", f"broll_node_{index}")
        existing_node_ids.add(node_id)

        box = placement.box
        scene.append(
            {
                "id": node_id,
                "kind": "video" if placement.src else "rect",
                "t0": t0,
                "t1": t1,
                "src": placement.src,
                "transform": {
                    "x": round(float(box.x), 4),
                    "y": round(float(box.y), 4),
                    "w": round(float(box.w), 4),
                    "h": round(float(box.h), 4),
                    "rotation": 0.0,
                    "opacity": 1.0,
                    "z": 5,
                },
                "children": [],
            }
        )
        broll_clips.append(
            {
                "id": _safe_id(f"broll_clip_{placement.placement_id}_{index}", f"broll_clip_{index}"),
                "t0": t0,
                "t1": t1,
                "node_ids": [node_id],
            }
        )

    if not broll_clips:
        return updated

    updated["scene"] = scene
    tracks.append(
        {
            "id": _safe_id("track_broll_ai", "track_broll_ai"),
            "kind": "overlay",
            "name": "AI B-Roll",
            "hidden": False,
            "muted": False,
            "clips": broll_clips,
        }
    )
    updated["tracks"] = tracks
    if validate_edit_document(updated):
        return copy.deepcopy(dict(document))
    return updated


def run_director_edit_for_clip(
    clip_id: str,
    *,
    source_path: str | Path | None = None,
    words: Any = None,
    framing_data: Any = None,
    audio_data: Optional[Mapping[str, Any]] = None,
    ffmpeg_meta: Optional[Mapping[str, Any]] = None,
    duration_s: Optional[float] = None,
    context_packet: Optional[CreativeContextPacket] = None,
    gateway: Optional[DirectorModelGateway] = None,
    agent: Optional[CreativeDirectorAgent] = None,
    tool_dispatch: Optional[ToolDispatcher] = None,
    skills_dir: Any = None,
    base_document: Optional[Mapping[str, Any]] = None,
    storyboard: Optional[StoryboardPlan] = None,
    max_director_steps: int = 8,
    assets: Optional[Sequence[AssetMetadata]] = None,
    broll_config: Optional[BrollPacingConfig] = None,
    critique_fn: Optional[CritiqueCallback] = None,
    platform: Optional[str] = None,
    max_refinement_iterations: int = 3,
    min_refinement_score: float = 0.85,
    renderer: Optional[Renderer] = None,
    render: bool = True,
    project_dir: str | Path | None = None,
    output_path: str | Path | None = None,
    style: Mapping[str, Any] | str | None = None,
    quality: str = "looks",
) -> DirectorPipelineResult:
    """Run the full Phase 12 Creative Director pipeline for a single clip."""
    stages: list[str] = []

    # 1. Media understanding -> CreativeContextPacket
    packet = context_packet or build_creative_context_packet(
        clip_id=clip_id,
        words=words,
        framing_data=framing_data,
        audio_data=audio_data,
        ffmpeg_meta=ffmpeg_meta,
        duration_s=duration_s,
    )
    stages.append("media_understanding")

    # 2. Creative director -> EditDocumentV2
    director = agent or CreativeDirectorAgent(
        gateway=gateway or DirectorModelGateway(),
        max_steps=max_director_steps,
        skills_dir=skills_dir,
        tool_dispatch=tool_dispatch,
    )
    director_result = director.run(
        packet,
        base_document=base_document,
        storyboard=storyboard,
        max_steps=max_director_steps,
    )
    if not director_result.ok or director_result.document is None:
        return DirectorPipelineResult(
            ok=False,
            clip_id=clip_id,
            context_packet=packet,
            director_result=director_result,
            stages_completed=stages,
            errors=list(director_result.errors) or ["creative_director produced no document"],
        )
    stages.append("creative_director")

    # 3. Asset intelligence -> subject-safe B-roll placements
    asset_list = list(assets or [])
    placements = plan_broll_placements(packet, asset_list, config=broll_config) if asset_list else []
    document_with_broll = _attach_broll_placements(director_result.document, placements)
    stages.append("asset_intelligence")

    # 4. Visual feedback -> bounded refinement loop
    refinement_result = run_bounded_refinement(
        document_with_broll,
        critique_fn=critique_fn,
        context_packet=packet,
        platform=platform,
        max_iterations=max_refinement_iterations,
        min_score=min_refinement_score,
    )
    refined_doc = copy.deepcopy(refinement_result.document)
    if source_path is not None:
        source_block = dict(refined_doc.get("source") or {})
        source_block["path"] = str(source_path)
        refined_doc["source"] = source_block
    stages.append("visual_feedback")

    if not render:
        return DirectorPipelineResult(
            ok=True,
            clip_id=clip_id,
            context_packet=packet,
            director_result=director_result,
            broll_placements=placements,
            refinement_result=refinement_result,
            document=refined_doc,
            stages_completed=stages,
        )

    # 5. HyperFramesRenderer -> compose project & render MP4
    resolved_project_dir = (
        Path(project_dir)
        if project_dir is not None
        else Path(tempfile.mkdtemp(prefix=f"director_{_safe_id(clip_id, 'clip')}_"))
    )
    built = build_edit_project(
        refined_doc,
        style=style,
        video_path=source_path,
        out_dir=resolved_project_dir,
        fps=int(refined_doc.get("fps") or 30),
        duration_s=float(refined_doc.get("duration") or packet.media.duration_s or 0.0) or None,
    )
    if not built.ok:
        return DirectorPipelineResult(
            ok=False,
            clip_id=clip_id,
            context_packet=packet,
            director_result=director_result,
            broll_placements=placements,
            refinement_result=refinement_result,
            document=refined_doc,
            project_dir=resolved_project_dir,
            stages_completed=stages,
            errors=["HyperFrames compose failed: " + "; ".join(built.errors)],
        )

    active_renderer = renderer or HyperFramesRenderer()
    render_result = active_renderer.render_composed(
        built,
        out_path=output_path,
        quality=quality,
    )
    stages.append("hyperframes_render")

    rendered_out = getattr(render_result, "mp4_path", None) or (
        Path(output_path) if output_path is not None and render_result.ok else None
    )
    errors = [] if render_result.ok else [str(getattr(render_result, "error", None) or "render failed")]
    return DirectorPipelineResult(
        ok=bool(render_result.ok),
        clip_id=clip_id,
        context_packet=packet,
        director_result=director_result,
        broll_placements=placements,
        refinement_result=refinement_result,
        document=refined_doc,
        project_dir=Path(built.project_dir) if built.project_dir else resolved_project_dir,
        render_result=render_result,
        output_path=Path(rendered_out) if rendered_out is not None else None,
        stages_completed=stages,
        errors=errors,
    )


__all__ = [
    "DirectorPipelineResult",
    "run_director_edit_for_clip",
]
