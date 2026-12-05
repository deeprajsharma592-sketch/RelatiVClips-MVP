"""Phase 7 Motion Graphics Component Library for HyperFrames.

Provides reusable HTML/CSS/GSAP/SVG components across five categories:

* Typography: :func:`kinetic_title`, :func:`callout_pill`
* Graphics: :func:`stat_counter`, :func:`progress_bar`, :func:`badge`
* Image compositions: :func:`collage_card`, :func:`split_frame`
* Backgrounds: :func:`gradient_mesh`, :func:`subtle_grid`
* Motion presets: :func:`spring_pop`, :func:`slide_reveal`, :func:`camera_push`

Every component returns a :class:`MotionSnippet` whose ``gsap`` block
registers/appends tweens on ``window.__timelines["main"]``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from motion_library.backgrounds import gradient_mesh, subtle_grid
from motion_library.base import (
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    CATEGORIES,
    DEFAULT_FPS,
    DEFAULT_GSAP_SRC,
    MotionSnippet,
    to_html_document,
)
from motion_library.graphics import badge, progress_bar, stat_counter
from motion_library.image_compositions import collage_card, split_frame
from motion_library.motion_presets import camera_push, slide_reveal, spring_pop
from motion_library.typography import callout_pill, kinetic_title


@dataclass(frozen=True)
class ComponentSpec:
    """Metadata entry for a registered motion library component."""

    name: str
    category: str
    builder: Callable[..., MotionSnippet]
    description: str


COMPONENT_REGISTRY: dict[str, ComponentSpec] = {
    "kinetic_title": ComponentSpec(
        name="kinetic_title",
        category="typography",
        builder=kinetic_title,
        description="Staggered word-by-word kinetic title with optional accent word & subtitle.",
    ),
    "callout_pill": ComponentSpec(
        name="callout_pill",
        category="typography",
        builder=callout_pill,
        description="Compact floating callout pill with inline SVG indicator.",
    ),
    "stat_counter": ComponentSpec(
        name="stat_counter",
        category="graphics",
        builder=stat_counter,
        description="Animated numeric stat counter with deterministic GSAP proxy tween.",
    ),
    "progress_bar": ComponentSpec(
        name="progress_bar",
        category="graphics",
        builder=progress_bar,
        description="GPU-accelerated scaleX progress bar with optional percentage.",
    ),
    "badge": ComponentSpec(
        name="badge",
        category="graphics",
        builder=badge,
        description="Crisp status/topic badge with inline SVG icon and spring entrance.",
    ),
    "collage_card": ComponentSpec(
        name="collage_card",
        category="image_compositions",
        builder=collage_card,
        description="Fanned multi-photo collage card with staggered entrance.",
    ),
    "split_frame": ComponentSpec(
        name="split_frame",
        category="image_compositions",
        builder=split_frame,
        description="Two-pane vertical or horizontal split-frame comparison.",
    ),
    "gradient_mesh": ComponentSpec(
        name="gradient_mesh",
        category="backgrounds",
        builder=gradient_mesh,
        description="Deterministic animated multi-blob gradient mesh background.",
    ),
    "subtle_grid": ComponentSpec(
        name="subtle_grid",
        category="backgrounds",
        builder=subtle_grid,
        description="Inline SVG pattern grid background with subtle deterministic drift.",
    ),
    "spring_pop": ComponentSpec(
        name="spring_pop",
        category="motion_presets",
        builder=spring_pop,
        description="Reusable spring-pop entrance GSAP preset.",
    ),
    "slide_reveal": ComponentSpec(
        name="slide_reveal",
        category="motion_presets",
        builder=slide_reveal,
        description="Directional slide-reveal GSAP preset with optional clip-path mask.",
    ),
    "camera_push": ComponentSpec(
        name="camera_push",
        category="motion_presets",
        builder=camera_push,
        description="Smooth Ken Burns / camera push-in GSAP preset.",
    ),
}


def list_components(category: str | None = None) -> list[ComponentSpec]:
    """List registered motion components, optionally filtered by category."""
    if category is not None and category not in CATEGORIES:
        raise ValueError(f"Unknown category {category!r}; expected one of {CATEGORIES}")
    specs = list(COMPONENT_REGISTRY.values())
    if category is not None:
        specs = [s for s in specs if s.category == category]
    return specs


def get_component(name: str) -> ComponentSpec:
    """Return a registered :class:`ComponentSpec` by name."""
    key = str(name or "").strip()
    if key not in COMPONENT_REGISTRY:
        raise KeyError(f"Unknown motion component {name!r}")
    return COMPONENT_REGISTRY[key]


def build_component(name: str, *args: Any, **kwargs: Any) -> MotionSnippet:
    """Invoke a registered component builder by name."""
    return get_component(name).builder(*args, **kwargs)


__all__ = [
    "CANVAS_HEIGHT",
    "CANVAS_WIDTH",
    "CATEGORIES",
    "COMPONENT_REGISTRY",
    "ComponentSpec",
    "DEFAULT_FPS",
    "DEFAULT_GSAP_SRC",
    "MotionSnippet",
    "badge",
    "build_component",
    "callout_pill",
    "camera_push",
    "collage_card",
    "get_component",
    "gradient_mesh",
    "kinetic_title",
    "list_components",
    "progress_bar",
    "slide_reveal",
    "split_frame",
    "spring_pop",
    "stat_counter",
    "subtle_grid",
    "to_html_document",
]
