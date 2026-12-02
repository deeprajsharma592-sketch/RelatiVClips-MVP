"""Deterministic reference-format blueprint ("Next Step: Copy Video Format").

These models are the frozen contract between the pure-CV analyser
(:mod:`backend.pipeline.format_extractor`) and the format API.  Everything in
here is measured, never guessed: no ML, no LLM, no model downloads.

``recommended_style`` selects one of the three caption/zoom presets the edit
renderer already understands (``p1`` / ``p2`` / ``p3``).  ``style_overrides``
carries the measured grade tokens plus the preset knobs that should follow the
reference clip.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _FrozenModel(BaseModel):
    """Strict base: unknown keys are rejected so a typo cannot reach a render."""

    model_config = ConfigDict(extra="forbid")


class GradeTokens(_FrozenModel):
    """Measured grade of the reference, in renderer-consumable units.

    ``sat``/``contrast`` are 0..1 measurements; ``black``/``white``/``mean_l``
    are L* percentiles / means (0..100); ``mean_b`` is the Lab b* mean.
    The ``css_*`` values are deterministic filters the preview can apply to a
    thumbnail (1.0 = unchanged).
    """

    sat: float
    contrast: float
    black: float
    white: float
    mean_l: float
    mean_b: float
    look: str
    tone: str
    css_brightness: float = 1.0
    css_contrast: float = 1.0
    css_saturate: float = 1.0


class PacingMetrics(_FrozenModel):
    """Cut, shot and motion statistics measured on the first 60 seconds."""

    cuts_per_min: float
    median_shot_s: float
    shot_count: int
    transition_mix: dict[str, int]
    motion_events_per_s: float
    cont_layer_share: float


class StyleOverride(_FrozenModel):
    """Renderer knobs that make an existing edit follow the reference format."""

    style: Literal["p1", "p2", "p3"]
    zoom_every_sec: list[float] | None = None
    punch_scale: float | None = None
    caption_anim: str | None = None
    grade: GradeTokens | None = None


class FormatBlueprint(_FrozenModel):
    """One reference clip's measured format, ready to apply to an edit run."""

    version: Literal["1.0.0"] = "1.0.0"
    duration_s: float
    width: int
    height: int
    fps: float
    pacing: PacingMetrics
    grade: GradeTokens
    recommended_style: Literal["p1", "p2", "p3"]
    match_reason: str
    style_overrides: StyleOverride


__all__ = ["FormatBlueprint", "GradeTokens", "PacingMetrics", "StyleOverride"]
