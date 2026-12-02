"""Contract tests for the frozen ``FormatBlueprint`` schema (T0)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from schemas.format_blueprint import (
    FormatBlueprint,
    GradeTokens,
    PacingMetrics,
    StyleOverride,
)


def _grade(**overrides) -> GradeTokens:
    values = dict(
        sat=0.32,
        contrast=0.21,
        black=4.0,
        white=92.0,
        mean_l=48.0,
        mean_b=6.0,
        look="natural (close to the original colours)",
        tone="neutral",
    )
    values.update(overrides)
    return GradeTokens(**values)


def _pacing(**overrides) -> PacingMetrics:
    values = dict(
        cuts_per_min=9.0,
        median_shot_s=2.4,
        shot_count=8,
        transition_mix={"cut": 6, "jump": 1, "fade": 1, "dissolve": 0},
        motion_events_per_s=0.4,
        cont_layer_share=0.05,
    )
    values.update(overrides)
    return PacingMetrics(**values)


def _blueprint(**overrides) -> FormatBlueprint:
    values = dict(
        duration_s=42.0,
        width=1080,
        height=1920,
        fps=30.0,
        pacing=_pacing(),
        grade=_grade(),
        recommended_style="p2",
        match_reason="steady cadence matches a clean captioned edit",
        style_overrides=StyleOverride(style="p2", punch_scale=1.04, caption_anim="swipe_up"),
    )
    values.update(overrides)
    return FormatBlueprint(**values)


def test_blueprint_round_trips_json():
    blueprint = _blueprint()
    restored = FormatBlueprint.model_validate_json(blueprint.model_dump_json())
    assert restored == blueprint
    assert restored.version == "1.0.0"


def test_grade_css_defaults_are_neutral():
    grade = _grade()
    assert grade.css_brightness == 1.0
    assert grade.css_contrast == 1.0
    assert grade.css_saturate == 1.0


def test_grade_css_tokens_survive_round_trip():
    grade = _grade(css_brightness=0.9, css_contrast=1.1, css_saturate=1.2)
    restored = FormatBlueprint.model_validate(
        _blueprint(grade=grade).model_dump(mode="json")
    )
    assert restored.grade.css_saturate == 1.2


def test_extra_fields_are_rejected_everywhere():
    with pytest.raises(ValidationError):
        _blueprint(unexpected="nope")
    with pytest.raises(ValidationError):
        _grade(extra_metric=1)
    with pytest.raises(ValidationError):
        _pacing(unknown=1)
    with pytest.raises(ValidationError):
        StyleOverride(style="p2", surprise=1)


def test_style_is_limited_to_the_three_presets():
    with pytest.raises(ValidationError):
        _blueprint(recommended_style="p4")
    with pytest.raises(ValidationError):
        StyleOverride(style="hormozi")


def test_pacing_accepts_measured_transition_mix():
    pacing = _pacing(transition_mix={"cut": 3})
    assert pacing.transition_mix == {"cut": 3}
    assert pacing.shot_count == 8


def test_style_override_optional_knobs_default_to_none():
    override = StyleOverride(style="p1")
    assert override.zoom_every_sec is None
    assert override.punch_scale is None
    assert override.caption_anim is None
    assert override.grade is None


def test_tone_is_a_plain_string_per_contract():
    assert _grade(tone="warm").tone == "warm"
    assert _grade(tone="neutral").tone == "neutral"
