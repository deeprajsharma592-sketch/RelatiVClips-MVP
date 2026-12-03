"""Phase 10: Visual feedback and bounded refinement for EditDocumentV2.

Combines four deterministic visual/technical checks with a pluggable Haiku
visual critique callback and targeted JSON-patch application in a bounded
refinement loop:

1. **Deterministic visual checks**
   - Safe-zone bounds (``director_skills.shared_design``)
   - WCAG 2.1 color contrast (``director_skills.shared_design``)
   - Text / subject bounding-box overlap (against ``CreativeContextPacket`` or
     explicit subject boxes)
   - Duration / FPS frame-grid alignment (``1 / fps`` determinism)
2. **Structured critique models**
   - :class:`CritiqueIssue` & :class:`StructuredCritique` (Pydantic v2)
3. **Bounded refinement loop**
   - :func:`run_bounded_refinement` (``max_iterations`` bounded) merging
     deterministic checks + pluggable Haiku visual critique + targeted
     ``director_tools.revision_tools.apply_patch`` ops.
"""

from __future__ import annotations

import copy
import json
import math
import re
from typing import Any, Callable, Dict, Iterable, List, Literal, Mapping, Optional, Sequence

from pydantic import BaseModel, ConfigDict, Field

from director_skills.shared_design import (
    SafeZoneSpec,
    clamp_to_safe_zone,
    contrast_ratio,
    get_safe_zone,
    is_within_safe_zone,
    meets_wcag_aa,
    pick_accessible_text_color,
)
from director_tools.revision_tools import apply_patch
from schemas.edit import DEFAULT_FPS, EPS, validate_edit_document
from schemas.media_context import CreativeContextPacket

# --------------------------------------------------------------------------- #
# Types & Constants
# --------------------------------------------------------------------------- #

CritiqueSeverity = Literal["blocker", "warning", "info"]
CritiqueCategory = Literal[
    "safe_zone",
    "contrast",
    "overlap",
    "timing",
    "framing",
    "typography",
    "pacing",
    "audio",
    "other",
]
CritiqueSource = Literal["deterministic", "haiku"]

DEFAULT_MAX_ITERATIONS = 3
DEFAULT_MIN_SCORE = 8.0
DEFAULT_OVERLAP_THRESHOLD = 0.10

_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)

# Standard foreground/background key pairs inspected in meta.style_overrides
_CONTRAST_KEY_PAIRS: tuple[tuple[str, tuple[str, ...], bool], ...] = (
    ("text_color", ("bg_color", "background_color", "surface_color"), False),
    ("fg_color", ("bg_color", "background_color", "surface_color"), False),
    ("foreground_color", ("bg_color", "background_color", "surface_color"), False),
    ("caption_color", ("caption_bg", "caption_bg_color", "bg_color", "background_color"), False),
    ("accent_color", ("bg_color", "background_color", "surface_color"), True),
)


# --------------------------------------------------------------------------- #
# Pydantic Critique Models
# --------------------------------------------------------------------------- #


class _FeedbackModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class CritiqueIssue(_FeedbackModel):
    """One actionable visual or timing defect discovered during critique."""

    issue_id: str = Field(default="", description="Stable identifier for deduplication.")
    category: CritiqueCategory
    severity: CritiqueSeverity = "blocker"
    source: CritiqueSource = "deterministic"
    path: Optional[str] = Field(
        default=None,
        description="$-path in the edit document (e.g. '$.scene[0].transform').",
    )
    t0: Optional[float] = Field(default=None, ge=0.0)
    t1: Optional[float] = Field(default=None, ge=0.0)
    message: str = Field(min_length=1)
    suggested_patches: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Targeted apply_patch ops to resolve this issue.",
    )


class StructuredCritique(_FeedbackModel):
    """Structured output from deterministic checks, Haiku critique, or both."""

    approved: bool = False
    score: float = Field(default=10.0, ge=0.0, le=10.0)
    summary: str = ""
    issues: List[CritiqueIssue] = Field(default_factory=list)
    patch_ops: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Top-level targeted apply_patch ops.",
    )

    @property
    def has_blockers(self) -> bool:
        return any(issue.severity == "blocker" for issue in self.issues)

    @property
    def blocker_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity == "blocker")

    @property
    def warning_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity == "warning")

    def all_patch_ops(self) -> List[Dict[str, Any]]:
        """Collect all patch ops from issues and top-level ``patch_ops`` in order."""
        collected: List[Dict[str, Any]] = []
        seen: set[str] = set()
        sources: List[Dict[str, Any]] = []
        for issue in self.issues:
            sources.extend(issue.suggested_patches)
        sources.extend(self.patch_ops)
        for op in sources:
            key = json.dumps(op, sort_keys=True, default=str)
            if key not in seen:
                seen.add(key)
                collected.append(copy.deepcopy(op))
        return collected


class RefinementStep(_FeedbackModel):
    """Record of a single iteration inside :func:`run_bounded_refinement`."""

    iteration: int = Field(ge=1)
    critique: StructuredCritique
    applied_ops: List[Dict[str, Any]] = Field(default_factory=list)
    patch_applied: bool = False
    patch_error: Optional[str] = None
    validation_errors: List[str] = Field(default_factory=list)


class RefinementResult(_FeedbackModel):
    """Final output returned by :func:`run_bounded_refinement`."""

    approved: bool
    document: Dict[str, Any]
    iterations_run: int = Field(ge=1)
    max_iterations: int = Field(ge=1)
    stopped_reason: Literal[
        "approved",
        "max_iterations",
        "no_patches",
        "patch_failed",
        "validation_failed",
    ]
    final_critique: StructuredCritique
    history: List[RefinementStep] = Field(default_factory=list)


CritiqueCallback = Callable[
    [Dict[str, Any], int, List[CritiqueIssue]],
    StructuredCritique | Mapping[str, Any],
]


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _as_doc_dict(document: BaseModel | Mapping[str, Any]) -> Dict[str, Any]:
    if isinstance(document, BaseModel):
        return document.model_dump(mode="json")
    if isinstance(document, Mapping):
        return copy.deepcopy(dict(document))
    raise TypeError(f"Expected a mapping or Pydantic model, got {type(document).__name__}")


def _infer_platform(doc: Mapping[str, Any], platform: Optional[str]) -> str:
    if platform:
        return platform
    size = doc.get("size")
    if isinstance(size, Sequence) and len(size) == 2:
        try:
            w, h = float(size[0]), float(size[1])
            if w > h:
                return "landscape_16_9"
        except (TypeError, ValueError):
            pass
    return "vertical_9_16"


def _doc_fps(doc: Mapping[str, Any]) -> int:
    fps = doc.get("fps", DEFAULT_FPS)
    if isinstance(fps, int) and not isinstance(fps, bool) and fps >= 1:
        return fps
    return DEFAULT_FPS


def _snap_to_frame(value: float, fps: int) -> float:
    return round(value * fps) / fps


def _is_frame_aligned(value: float, fps: int) -> bool:
    if fps <= 0:
        return True
    frames = value * fps
    return abs(frames - round(frames)) <= EPS


def _is_valid_hex(color: Any) -> bool:
    return isinstance(color, str) and bool(_HEX_COLOR_RE.match(color.strip()))


def _iter_scene_nodes(
    nodes: Sequence[Any],
    prefix: str = "$.scene",
) -> Iterable[tuple[str, Mapping[str, Any]]]:
    for idx, node in enumerate(nodes):
        if not isinstance(node, Mapping):
            continue
        path = f"{prefix}[{idx}]"
        yield path, node
        children = node.get("children")
        if isinstance(children, Sequence) and not isinstance(children, (str, bytes)):
            yield from _iter_scene_nodes(children, f"{path}.children")


def _rect_intersection_area(
    ax: float,
    ay: float,
    aw: float,
    ah: float,
    bx: float,
    by: float,
    bw: float,
    bh: float,
) -> float:
    ix0 = max(ax, bx)
    iy0 = max(ay, by)
    ix1 = min(ax + aw, bx + bw)
    iy1 = min(ay + ah, by + bh)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    return (ix1 - ix0) * (iy1 - iy0)


def _time_overlaps(a0: float, a1: float, b0: float, b1: float) -> bool:
    return min(a1, b1) - max(a0, b0) > EPS


def _normalized_safe_bounds(zone: SafeZoneSpec) -> tuple[float, float, float, float]:
    """Return ``(left, top, right, bottom)`` normalized to ``[0, 1]``."""
    cw = float(zone.canvas_width)
    ch = float(zone.canvas_height)
    return (
        zone.left / cw,
        zone.top / ch,
        zone.right / cw,
        zone.bottom / ch,
    )


def _clamp_norm_box_to_safe_zone(
    x: float,
    y: float,
    w: float,
    h: float,
    platform: str,
) -> tuple[float, float, float, float]:
    """Clamp a normalized ``[0..1]`` box so it sits strictly inside ``platform``'s safe zone."""
    zone = get_safe_zone(platform)
    cw = float(zone.canvas_width)
    ch = float(zone.canvas_height)

    pw = min(max(0.0, w * cw), float(zone.width))
    ph = min(max(0.0, h * ch), float(zone.height))
    px, py = clamp_to_safe_zone(x * cw, y * ch, pw, ph, platform=platform)

    # Round to 6 decimals and ensure integer pixel bounds stay inside safe zone.
    nx = round(px / cw, 6)
    ny = round(py / ch, 6)
    nw = round(pw / cw, 6)
    nh = round(ph / ch, 6)

    if nx * cw < zone.left:
        nx = math.ceil((zone.left / cw) * 1e6) / 1e6
    if ny * ch < zone.top:
        ny = math.ceil((zone.top / ch) * 1e6) / 1e6
    if (nx + nw) * cw > zone.right:
        nx = max(nx, 0.0)
        nw = math.floor(((zone.right / cw) - nx) * 1e6) / 1e6
    if (ny + nh) * ch > zone.bottom:
        ny = max(ny, 0.0)
        nh = math.floor(((zone.bottom / ch) - ny) * 1e6) / 1e6

    return nx, ny, max(nw, 1e-4), max(nh, 1e-4)


# --------------------------------------------------------------------------- #
# 1. Deterministic Visual Checks
# --------------------------------------------------------------------------- #


def check_safe_zones(
    doc: Mapping[str, Any],
    *,
    platform: Optional[str] = None,
) -> List[CritiqueIssue]:
    """Verify overlay/text scene nodes and hero_text sit within platform safe zones."""
    resolved_platform = _infer_platform(doc, platform)
    zone = get_safe_zone(resolved_platform)
    cw = float(zone.canvas_width)
    ch = float(zone.canvas_height)
    issues: List[CritiqueIssue] = []

    scene = doc.get("scene")
    if isinstance(scene, Sequence) and not isinstance(scene, (str, bytes)):
        for node_path, node in _iter_scene_nodes(scene):
            kind = node.get("kind")
            if kind not in ("text", "image", "shape"):
                continue
            transform = node.get("transform")
            if not isinstance(transform, Mapping):
                continue
            try:
                x = float(transform.get("x", 0.0))
                y = float(transform.get("y", 0.0))
                w = float(transform.get("w", 1.0))
                h = float(transform.get("h", 1.0))
            except (TypeError, ValueError):
                continue

            # Full-bleed background images/shapes are intentional; text must always fit safe zone.
            if kind in ("image", "shape") and x <= EPS and y <= EPS and w >= 1.0 - EPS and h >= 1.0 - EPS:
                continue

            px, py, pw, ph = x * cw, y * ch, w * cw, h * ch
            if not is_within_safe_zone(px, py, pw, ph, platform=resolved_platform):
                cx, cy, cw_norm, ch_norm = _clamp_norm_box_to_safe_zone(
                    x, y, w, h, resolved_platform
                )
                patches: List[Dict[str, Any]] = []
                if abs(cx - x) > EPS:
                    patches.append({"op": "set", "path": f"{node_path}.transform.x", "value": cx})
                if abs(cy - y) > EPS:
                    patches.append({"op": "set", "path": f"{node_path}.transform.y", "value": cy})
                if abs(cw_norm - w) > EPS:
                    patches.append({"op": "set", "path": f"{node_path}.transform.w", "value": cw_norm})
                if abs(ch_norm - h) > EPS:
                    patches.append({"op": "set", "path": f"{node_path}.transform.h", "value": ch_norm})

                node_id = node.get("id", node_path)
                issues.append(
                    CritiqueIssue(
                        issue_id=f"safe_zone:{node_id}",
                        category="safe_zone",
                        severity="blocker" if kind == "text" else "warning",
                        source="deterministic",
                        path=f"{node_path}.transform",
                        t0=node.get("t0"),
                        t1=node.get("t1"),
                        message=(
                            f"Scene node {node_id!r} ({kind}) extends outside "
                            f"{resolved_platform} safe zone "
                            f"(box=[{x:.3f},{y:.3f},{w:.3f},{h:.3f}])."
                        ),
                        suggested_patches=patches,
                    )
                )

    hero_text = doc.get("hero_text")
    if isinstance(hero_text, Sequence) and not isinstance(hero_text, (str, bytes)):
        min_x_pct = zone.left_pct
        max_x_pct = 100.0 - zone.right_pct
        min_y_pct = zone.top_pct
        max_y_pct = 100.0 - zone.bottom_pct
        for idx, item in enumerate(hero_text):
            if not isinstance(item, Mapping) or not item.get("enabled", True):
                continue
            try:
                x_pct = float(item.get("x_pct", 50.0))
                y_pct = float(item.get("y_pct", 35.0))
            except (TypeError, ValueError):
                continue
            if not (min_x_pct <= x_pct <= max_x_pct and min_y_pct <= y_pct <= max_y_pct):
                clamped_x = round(min(max(x_pct, min_x_pct), max_x_pct), 2)
                clamped_y = round(min(max(y_pct, min_y_pct), max_y_pct), 2)
                patches = []
                if abs(clamped_x - x_pct) > EPS:
                    patches.append({"op": "set", "path": f"$.hero_text[{idx}].x_pct", "value": clamped_x})
                if abs(clamped_y - y_pct) > EPS:
                    patches.append({"op": "set", "path": f"$.hero_text[{idx}].y_pct", "value": clamped_y})
                issues.append(
                    CritiqueIssue(
                        issue_id=f"safe_zone:hero_text[{idx}]",
                        category="safe_zone",
                        severity="warning",
                        source="deterministic",
                        path=f"$.hero_text[{idx}]",
                        t0=item.get("t0"),
                        t1=item.get("t1"),
                        message=(
                            f"hero_text[{idx}] anchor ({x_pct}%, {y_pct}%) is outside "
                            f"{resolved_platform} safe zone."
                        ),
                        suggested_patches=patches,
                    )
                )

    return issues


def check_wcag_contrast(
    doc: Mapping[str, Any],
    *,
    color_pairs: Optional[Sequence[Mapping[str, Any]]] = None,
) -> List[CritiqueIssue]:
    """Verify WCAG 2.1 AA contrast for style_overrides and explicit color pairs."""
    issues: List[CritiqueIssue] = []
    meta = doc.get("meta")
    overrides = meta.get("style_overrides") if isinstance(meta, Mapping) else None

    if isinstance(overrides, Mapping):
        for fg_key, bg_candidates, large_text in _CONTRAST_KEY_PAIRS:
            fg = overrides.get(fg_key)
            if not _is_valid_hex(fg):
                continue
            bg_key = next((k for k in bg_candidates if _is_valid_hex(overrides.get(k))), None)
            if bg_key is None:
                continue
            bg = str(overrides[bg_key])
            fg_str = str(fg)
            if not meets_wcag_aa(fg_str, bg, large_text=large_text):
                ratio = contrast_ratio(fg_str, bg)
                required = 3.0 if large_text else 4.5
                replacement = pick_accessible_text_color(bg)
                issues.append(
                    CritiqueIssue(
                        issue_id=f"contrast:{fg_key}_on_{bg_key}",
                        category="contrast",
                        severity="blocker",
                        source="deterministic",
                        path=f"$.meta.style_overrides.{fg_key}",
                        message=(
                            f"Color pair {fg_key}={fg_str} on {bg_key}={bg} has "
                            f"WCAG contrast {ratio:.2f}:1 (requires >= {required:.1f}:1)."
                        ),
                        suggested_patches=[
                            {
                                "op": "set",
                                "path": f"$.meta.style_overrides.{fg_key}",
                                "value": replacement,
                            }
                        ],
                    )
                )

    for idx, pair in enumerate(color_pairs or ()):
        if not isinstance(pair, Mapping):
            continue
        fg = pair.get("fg")
        bg = pair.get("bg")
        if not (_is_valid_hex(fg) and _is_valid_hex(bg)):
            continue
        large_text = bool(pair.get("large_text", False))
        if not meets_wcag_aa(str(fg), str(bg), large_text=large_text):
            ratio = contrast_ratio(str(fg), str(bg))
            required = 3.0 if large_text else 4.5
            path = pair.get("path")
            replacement = pick_accessible_text_color(str(bg))
            patches = (
                [{"op": "set", "path": str(path), "value": replacement}]
                if path
                else []
            )
            issues.append(
                CritiqueIssue(
                    issue_id=f"contrast:pair[{idx}]",
                    category="contrast",
                    severity="blocker",
                    source="deterministic",
                    path=str(path) if path else None,
                    message=(
                        f"Color pair {fg} on {bg} has WCAG contrast {ratio:.2f}:1 "
                        f"(requires >= {required:.1f}:1)."
                    ),
                    suggested_patches=patches,
                )
            )

    return issues


def _extract_subject_boxes(
    context_packet: Optional[CreativeContextPacket | Mapping[str, Any]],
    subject_boxes: Optional[Sequence[Mapping[str, Any]]],
    duration: float,
) -> List[Dict[str, float]]:
    boxes: List[Dict[str, float]] = []

    if context_packet is not None:
        packet_dict = (
            context_packet.model_dump(mode="json")
            if isinstance(context_packet, CreativeContextPacket)
            else dict(context_packet)
        )
        for track in packet_dict.get("subjects") or ():
            if not isinstance(track, Mapping):
                continue
            t0 = float(track.get("t0", 0.0))
            t1 = float(track.get("t1", duration))
            track_boxes = track.get("boxes") or []
            if track_boxes:
                for b in track_boxes:
                    if not isinstance(b, Mapping):
                        continue
                    bt = float(b.get("t", t0))
                    boxes.append(
                        {
                            "t0": max(t0, bt - 0.25),
                            "t1": min(t1, bt + 0.25),
                            "x": float(b["x"]),
                            "y": float(b["y"]),
                            "w": float(b["w"]),
                            "h": float(b["h"]),
                        }
                    )
            elif isinstance(track.get("mean_box"), Mapping):
                mb = track["mean_box"]
                boxes.append(
                    {
                        "t0": t0,
                        "t1": t1,
                        "x": float(mb["x"]),
                        "y": float(mb["y"]),
                        "w": float(mb["w"]),
                        "h": float(mb["h"]),
                    }
                )

    for b in subject_boxes or ():
        if not isinstance(b, Mapping):
            continue
        if "t0" in b and "t1" in b:
            bt0, bt1 = float(b["t0"]), float(b["t1"])
        elif "t" in b:
            bt = float(b["t"])
            bt0, bt1 = max(0.0, bt - 0.25), min(duration, bt + 0.25)
        else:
            bt0, bt1 = 0.0, duration
        boxes.append(
            {
                "t0": bt0,
                "t1": bt1,
                "x": float(b["x"]),
                "y": float(b["y"]),
                "w": float(b["w"]),
                "h": float(b["h"]),
            }
        )

    return boxes


def _suggest_non_overlapping_y(
    nx: float,
    ny: float,
    nw: float,
    nh: float,
    subj: Mapping[str, float],
    platform: str,
) -> Optional[float]:
    """Find a safe-zone ``y`` that avoids ``subj`` while preserving height ``nh``."""
    zone = get_safe_zone(platform)
    _, safe_top, _, safe_bottom = _normalized_safe_bounds(zone)
    margin = 0.02

    below_y = subj["y"] + subj["h"] + margin
    if below_y + nh <= safe_bottom + EPS:
        return round(below_y, 6)

    above_y = subj["y"] - nh - margin
    if above_y >= safe_top - EPS:
        return round(above_y, 6)

    # Fallback: pick whichever safe-zone edge is farther from the subject center.
    subj_cy = subj["y"] + subj["h"] / 2.0
    if subj_cy < (safe_top + safe_bottom) / 2.0 and safe_bottom - nh >= safe_top:
        return round(safe_bottom - nh, 6)
    if safe_top + nh <= safe_bottom:
        return round(safe_top, 6)
    return None


def check_text_subject_overlap(
    doc: Mapping[str, Any],
    *,
    context_packet: Optional[CreativeContextPacket | Mapping[str, Any]] = None,
    subject_boxes: Optional[Sequence[Mapping[str, Any]]] = None,
    platform: Optional[str] = None,
    overlap_threshold: float = DEFAULT_OVERLAP_THRESHOLD,
) -> List[CritiqueIssue]:
    """Detect text scene nodes that overlap tracked subject bounding boxes."""
    duration = float(doc.get("duration") or 0.0)
    boxes = _extract_subject_boxes(context_packet, subject_boxes, max(duration, 1e-6))
    if not boxes:
        return []

    resolved_platform = _infer_platform(doc, platform)
    issues: List[CritiqueIssue] = []
    scene = doc.get("scene")
    if not isinstance(scene, Sequence) or isinstance(scene, (str, bytes)):
        return issues

    for node_path, node in _iter_scene_nodes(scene):
        if node.get("kind") != "text":
            continue
        transform = node.get("transform")
        if not isinstance(transform, Mapping):
            continue
        try:
            nt0 = float(node.get("t0", 0.0))
            nt1 = float(node.get("t1", duration))
            nx = float(transform.get("x", 0.0))
            ny = float(transform.get("y", 0.0))
            nw = float(transform.get("w", 1.0))
            nh = float(transform.get("h", 0.1))
        except (TypeError, ValueError):
            continue

        node_area = nw * nh
        if node_area <= 0:
            continue

        worst_ratio = 0.0
        worst_box: Optional[Dict[str, float]] = None
        for box in boxes:
            if not _time_overlaps(nt0, nt1, box["t0"], box["t1"]):
                continue
            inter = _rect_intersection_area(
                nx, ny, nw, nh, box["x"], box["y"], box["w"], box["h"]
            )
            ratio = inter / node_area
            if ratio > worst_ratio:
                worst_ratio = ratio
                worst_box = box

        if worst_box is not None and worst_ratio > overlap_threshold:
            patches: List[Dict[str, Any]] = []
            new_y = _suggest_non_overlapping_y(nx, ny, nw, nh, worst_box, resolved_platform)
            if new_y is not None and abs(new_y - ny) > EPS:
                patches.append({"op": "set", "path": f"{node_path}.transform.y", "value": new_y})
            node_id = node.get("id", node_path)
            issues.append(
                CritiqueIssue(
                    issue_id=f"overlap:{node_id}",
                    category="overlap",
                    severity="blocker",
                    source="deterministic",
                    path=f"{node_path}.transform",
                    t0=nt0,
                    t1=nt1,
                    message=(
                        f"Text node {node_id!r} overlaps subject bounding box by "
                        f"{worst_ratio * 100:.1f}% (threshold {overlap_threshold * 100:.1f}%)."
                    ),
                    suggested_patches=patches,
                )
            )

    return issues


def check_duration_fps_alignment(doc: Mapping[str, Any]) -> List[CritiqueIssue]:
    """Verify duration and V2 timestamps sit on the ``1/fps`` frame grid and within bounds."""
    issues: List[CritiqueIssue] = []
    raw_fps = doc.get("fps")
    if raw_fps is not None and (
        not isinstance(raw_fps, int) or isinstance(raw_fps, bool) or raw_fps < 1
    ):
        issues.append(
            CritiqueIssue(
                issue_id="timing:fps_invalid",
                category="timing",
                severity="blocker",
                source="deterministic",
                path="$.fps",
                message=f"fps must be a positive integer (got {raw_fps!r}).",
                suggested_patches=[{"op": "set", "path": "$.fps", "value": DEFAULT_FPS}],
            )
        )
    fps = _doc_fps(doc)

    raw_dur = doc.get("duration")
    duration: Optional[float] = None
    if isinstance(raw_dur, (int, float)) and not isinstance(raw_dur, bool):
        duration = float(raw_dur)
        if duration <= 0:
            issues.append(
                CritiqueIssue(
                    issue_id="timing:duration_non_positive",
                    category="timing",
                    severity="blocker",
                    source="deterministic",
                    path="$.duration",
                    message=f"duration must be > 0 (got {duration}).",
                )
            )
        elif not _is_frame_aligned(duration, fps):
            snapped = _snap_to_frame(duration, fps)
            issues.append(
                CritiqueIssue(
                    issue_id="timing:duration_grid",
                    category="timing",
                    severity="blocker",
                    source="deterministic",
                    path="$.duration",
                    message=f"duration {duration}s is not aligned to the {fps}fps frame grid.",
                    suggested_patches=[{"op": "set", "path": "$.duration", "value": snapped}],
                )
            )

    def _check_time(path: str, val: Any, label: str) -> None:
        if not isinstance(val, (int, float)) or isinstance(val, bool):
            return
        num = float(val)
        if not _is_frame_aligned(num, fps):
            snapped = _snap_to_frame(num, fps)
            issues.append(
                CritiqueIssue(
                    issue_id=f"timing:grid:{path}",
                    category="timing",
                    severity="blocker",
                    source="deterministic",
                    path=path,
                    t0=num,
                    message=f"{label} ({num}s) is not aligned to the {fps}fps frame grid.",
                    suggested_patches=[{"op": "set", "path": path, "value": snapped}],
                )
            )

    def _check_span_bounds(path: str, t0_val: Any, t1_val: Any) -> None:
        if not (
            isinstance(t0_val, (int, float))
            and isinstance(t1_val, (int, float))
            and not isinstance(t0_val, bool)
            and not isinstance(t1_val, bool)
        ):
            return
        t0_f, t1_f = float(t0_val), float(t1_val)
        if t1_f <= t0_f:
            issues.append(
                CritiqueIssue(
                    issue_id=f"timing:order:{path}",
                    category="timing",
                    severity="blocker",
                    source="deterministic",
                    path=path,
                    t0=t0_f,
                    t1=t1_f,
                    message=f"{path}: t1 ({t1_f}s) must be greater than t0 ({t0_f}s).",
                )
            )
        if duration is not None and duration > 0 and t1_f > duration + EPS:
            snapped_end = _snap_to_frame(duration, fps)
            issues.append(
                CritiqueIssue(
                    issue_id=f"timing:exceeds_duration:{path}",
                    category="timing",
                    severity="blocker",
                    source="deterministic",
                    path=f"{path}.t1",
                    t0=t0_f,
                    t1=t1_f,
                    message=f"{path}.t1 ({t1_f}s) exceeds clip duration ({duration}s).",
                    suggested_patches=[
                        {"op": "set", "path": f"{path}.t1", "value": snapped_end}
                    ],
                )
            )

    scene = doc.get("scene")
    if isinstance(scene, Sequence) and not isinstance(scene, (str, bytes)):
        for node_path, node in _iter_scene_nodes(scene):
            _check_time(f"{node_path}.t0", node.get("t0"), f"{node_path}.t0")
            _check_time(f"{node_path}.t1", node.get("t1"), f"{node_path}.t1")
            _check_span_bounds(node_path, node.get("t0"), node.get("t1"))

    tracks = doc.get("tracks")
    if isinstance(tracks, Sequence) and not isinstance(tracks, (str, bytes)):
        for t_idx, track in enumerate(tracks):
            if not isinstance(track, Mapping):
                continue
            clips = track.get("clips") or ()
            for c_idx, clip in enumerate(clips):
                if not isinstance(clip, Mapping):
                    continue
                c_path = f"$.tracks[{t_idx}].clips[{c_idx}]"
                _check_time(f"{c_path}.t0", clip.get("t0"), f"{c_path}.t0")
                _check_time(f"{c_path}.t1", clip.get("t1"), f"{c_path}.t1")
                _check_span_bounds(c_path, clip.get("t0"), clip.get("t1"))

    transitions = doc.get("transitions")
    if isinstance(transitions, Sequence) and not isinstance(transitions, (str, bytes)):
        for idx, tr in enumerate(transitions):
            if not isinstance(tr, Mapping):
                continue
            _check_time(f"$.transitions[{idx}].t", tr.get("t"), f"$.transitions[{idx}].t")
            _check_time(f"$.transitions[{idx}].dur", tr.get("dur"), f"$.transitions[{idx}].dur")

    audio_cues = doc.get("audio_cues")
    if isinstance(audio_cues, Sequence) and not isinstance(audio_cues, (str, bytes)):
        for idx, cue in enumerate(audio_cues):
            if not isinstance(cue, Mapping):
                continue
            c_path = f"$.audio_cues[{idx}]"
            _check_time(f"{c_path}.t0", cue.get("t0"), f"{c_path}.t0")
            _check_time(f"{c_path}.dur", cue.get("dur"), f"{c_path}.dur")

    return issues


def run_deterministic_checks(
    document: BaseModel | Mapping[str, Any],
    *,
    context_packet: Optional[CreativeContextPacket | Mapping[str, Any]] = None,
    subject_boxes: Optional[Sequence[Mapping[str, Any]]] = None,
    color_pairs: Optional[Sequence[Mapping[str, Any]]] = None,
    platform: Optional[str] = None,
    overlap_threshold: float = DEFAULT_OVERLAP_THRESHOLD,
) -> List[CritiqueIssue]:
    """Run all deterministic visual & timing checks on an edit document."""
    doc = _as_doc_dict(document)
    issues: List[CritiqueIssue] = []
    issues.extend(check_safe_zones(doc, platform=platform))
    issues.extend(check_wcag_contrast(doc, color_pairs=color_pairs))
    issues.extend(
        check_text_subject_overlap(
            doc,
            context_packet=context_packet,
            subject_boxes=subject_boxes,
            platform=platform,
            overlap_threshold=overlap_threshold,
        )
    )
    issues.extend(check_duration_fps_alignment(doc))
    return issues


# --------------------------------------------------------------------------- #
# 2. Pluggable Haiku Visual Critique Callback
# --------------------------------------------------------------------------- #


def _extract_json_object(text: str) -> Dict[str, Any]:
    cleaned = _JSON_FENCE_RE.sub("", text.strip()).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(cleaned[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("Model response did not contain a valid JSON object")


def make_haiku_critique_callback(
    gateway: Optional[Any] = None,
    *,
    frame_urls: Optional[Sequence[str]] = None,
    system_prompt: Optional[str] = None,
) -> CritiqueCallback:
    """Build a pluggable Haiku visual critique callback backed by ``DirectorModelGateway``."""
    if gateway is None:
        from backend.pipeline.creative_director import (
            DirectorModelConfig,
            DirectorModelGateway,
            HAIKU_MODEL,
        )

        gateway = DirectorModelGateway(
            DirectorModelConfig.claude_haiku(
                model=HAIKU_MODEL,
                temperature=0.0,
                max_tokens=1536,
            )
        )

    prompt = system_prompt or (
        "You are RelatiV's visual quality critic for short-form vertical video edits. "
        "Inspect the EditDocumentV2 JSON and deterministic findings. Return ONLY a JSON "
        "object matching StructuredCritique: "
        '{"approved": bool, "score": float (0..10), "summary": str, '
        '"issues": [{"issue_id": str, "category": str, "severity": "blocker"|"warning"|"info", '
        '"path": str|null, "t0": float|null, "t1": float|null, "message": str, '
        '"suggested_patches": [{"op": "set"|"append"|"remove", "path": str, "value": any}]}], '
        '"patch_ops": [...]}.'
    )

    def _callback(
        doc: Dict[str, Any],
        iteration: int,
        deterministic_issues: List[CritiqueIssue],
    ) -> StructuredCritique:
        payload = {
            "iteration": iteration,
            "document": doc,
            "deterministic_issues": [i.model_dump(mode="json") for i in deterministic_issues],
        }
        content: Any
        if frame_urls:
            content = [{"type": "text", "text": json.dumps(payload, default=str)}]
            for url in frame_urls:
                content.append({"type": "image_url", "image_url": {"url": url}})
        else:
            content = json.dumps(payload, default=str)

        response = gateway.complete(
            [{"role": "user", "content": content}],
            system=prompt,
            temperature=0.0,
        )
        raw = _extract_json_object(response.text)
        raw_issues = []
        for item in raw.get("issues") or []:
            if isinstance(item, Mapping):
                item_copy = dict(item)
                item_copy.setdefault("source", "haiku")
                raw_issues.append(item_copy)
        raw["issues"] = raw_issues
        return StructuredCritique.model_validate(raw)

    return _callback


# --------------------------------------------------------------------------- #
# 3. Bounded Refinement Loop
# --------------------------------------------------------------------------- #


def _coerce_critique(result: StructuredCritique | Mapping[str, Any]) -> StructuredCritique:
    if isinstance(result, StructuredCritique):
        return result
    if isinstance(result, Mapping):
        return StructuredCritique.model_validate(dict(result))
    raise TypeError(
        f"critique_fn must return StructuredCritique or Mapping, got {type(result).__name__}"
    )


def _deterministic_score(issues: Sequence[CritiqueIssue]) -> float:
    score = 10.0
    for issue in issues:
        if issue.severity == "blocker":
            score -= 2.5
        elif issue.severity == "warning":
            score -= 0.75
        else:
            score -= 0.1
    return round(max(0.0, min(10.0, score)), 2)


def _merge_critiques(
    det_issues: List[CritiqueIssue],
    haiku_critique: Optional[StructuredCritique],
    *,
    min_score: float,
) -> StructuredCritique:
    if haiku_critique is None:
        score = _deterministic_score(det_issues)
        has_blockers = any(i.severity == "blocker" for i in det_issues)
        approved = (not has_blockers) and (score >= min_score)
        summary = (
            "All deterministic visual checks passed."
            if approved
            else f"Found {len(det_issues)} deterministic issue(s)."
        )
        return StructuredCritique(
            approved=approved,
            score=score,
            summary=summary,
            issues=det_issues,
            patch_ops=[],
        )

    combined_issues = list(det_issues) + list(haiku_critique.issues)
    has_blockers = any(i.severity == "blocker" for i in combined_issues)
    det_score = _deterministic_score(det_issues)
    effective_score = min(float(haiku_critique.score), det_score) if det_issues else float(haiku_critique.score)
    approved = bool(haiku_critique.approved) and (not has_blockers) and (effective_score >= min_score)
    return StructuredCritique(
        approved=approved,
        score=round(effective_score, 2),
        summary=haiku_critique.summary or f"Merged {len(combined_issues)} issue(s).",
        issues=combined_issues,
        patch_ops=list(haiku_critique.patch_ops),
    )


def run_bounded_refinement(
    document: BaseModel | Mapping[str, Any],
    *,
    critique_fn: Optional[CritiqueCallback] = None,
    context_packet: Optional[CreativeContextPacket | Mapping[str, Any]] = None,
    subject_boxes: Optional[Sequence[Mapping[str, Any]]] = None,
    color_pairs: Optional[Sequence[Mapping[str, Any]]] = None,
    platform: Optional[str] = None,
    overlap_threshold: float = DEFAULT_OVERLAP_THRESHOLD,
    max_iterations: int = DEFAULT_MAX_ITERATIONS,
    min_score: float = DEFAULT_MIN_SCORE,
    validate_after_patch: bool = True,
) -> RefinementResult:
    """Run a ``max_iterations``-bounded visual critique & patch refinement loop."""
    if max_iterations < 1:
        raise ValueError(f"max_iterations must be >= 1 (got {max_iterations})")

    current_doc = _as_doc_dict(document)
    history: List[RefinementStep] = []
    final_critique: Optional[StructuredCritique] = None
    stopped_reason: Literal[
        "approved",
        "max_iterations",
        "no_patches",
        "patch_failed",
        "validation_failed",
    ] = "max_iterations"

    for iteration in range(1, max_iterations + 1):
        det_issues = run_deterministic_checks(
            current_doc,
            context_packet=context_packet,
            subject_boxes=subject_boxes,
            color_pairs=color_pairs,
            platform=platform,
            overlap_threshold=overlap_threshold,
        )
        haiku_critique = (
            _coerce_critique(critique_fn(copy.deepcopy(current_doc), iteration, det_issues))
            if critique_fn is not None
            else None
        )
        merged = _merge_critiques(det_issues, haiku_critique, min_score=min_score)
        final_critique = merged

        if merged.approved and not merged.has_blockers:
            history.append(RefinementStep(iteration=iteration, critique=merged))
            stopped_reason = "approved"
            break

        if iteration == max_iterations:
            history.append(RefinementStep(iteration=iteration, critique=merged))
            stopped_reason = "max_iterations"
            break

        ops = merged.all_patch_ops()
        if not ops:
            history.append(RefinementStep(iteration=iteration, critique=merged))
            stopped_reason = "no_patches"
            break

        patch_result = apply_patch(current_doc, ops)
        if not patch_result.get("ok"):
            history.append(
                RefinementStep(
                    iteration=iteration,
                    critique=merged,
                    applied_ops=ops,
                    patch_applied=False,
                    patch_error=str(patch_result.get("error") or "apply_patch failed"),
                )
            )
            stopped_reason = "patch_failed"
            break

        patched_doc = patch_result["document"]
        if validate_after_patch:
            val_errors = list(validate_edit_document(patched_doc))
            if val_errors:
                history.append(
                    RefinementStep(
                        iteration=iteration,
                        critique=merged,
                        applied_ops=ops,
                        patch_applied=False,
                        validation_errors=val_errors,
                    )
                )
                stopped_reason = "validation_failed"
                break

        current_doc = patched_doc
        history.append(
            RefinementStep(
                iteration=iteration,
                critique=merged,
                applied_ops=ops,
                patch_applied=True,
            )
        )

    assert final_critique is not None
    return RefinementResult(
        approved=stopped_reason == "approved",
        document=current_doc,
        iterations_run=len(history),
        max_iterations=max_iterations,
        stopped_reason=stopped_reason,
        final_critique=final_critique,
        history=history,
    )


__all__ = [
    "CritiqueCallback",
    "CritiqueCategory",
    "CritiqueIssue",
    "CritiqueSeverity",
    "CritiqueSource",
    "DEFAULT_MAX_ITERATIONS",
    "DEFAULT_MIN_SCORE",
    "DEFAULT_OVERLAP_THRESHOLD",
    "RefinementResult",
    "RefinementStep",
    "StructuredCritique",
    "check_duration_fps_alignment",
    "check_safe_zones",
    "check_text_subject_overlap",
    "check_wcag_contrast",
    "make_haiku_critique_callback",
    "run_bounded_refinement",
    "run_deterministic_checks",
]
