"""Unit tests for Phase 11 style reference learning.

A profile must round-trip a ``templates/<name>/style.json`` preset, learn the
actual cut/caption/override language of an ``EditDocumentV2``, and apply that
language without mutating the input or breaking the frozen edit contract.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.pipeline.style_reference import (
    Grade,
    MotionPresets,
    Pacing,
    Palette,
    SafeZones,
    StyleProfile,
    StyleReferenceError,
    Typography,
    apply_style_profile,
    extract_style_profile,
)
from composer.style import available_styles
from schemas.edit import (
    EditDocument,
    EditDocumentV2,
    parse_edit_document,
    validate_edit_document,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
HASH = "a" * 64


def v1_document() -> dict:
    return {
        "style": "p1",
        "clip_id": "style_v1",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 4.0,
        "source": {"path": "/tmp/source.mp4", "sha256": HASH},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 4.0,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [
                            {"t": 0.0, "x": 0.2, "y": 0.0, "w": 0.5, "h": 1.0},
                            {"t": 4.0, "x": 0.2, "y": 0.0, "w": 0.5, "h": 1.0},
                        ],
                    }
                ],
            }
        ],
        "captions": [
            {
                "t0": 0.5,
                "t1": 2.0,
                "anim": "swipe_up",
                "emphasis": [0],
                "words": [
                    {"w": "BIG", "t0": 0.5, "t1": 1.0},
                    {"w": "IDEA", "t0": 1.0, "t1": 1.5},
                ],
            }
        ],
        "hero_text": [
            {
                "t0": 1.0,
                "t1": 2.0,
                "word": "BIG",
                "anim": "swipe_up",
                "color_idx": 0,
                "x_pct": 95.0,
                "y_pct": 35.0,
                "width_pct": 95.0,
            }
        ],
        "fx": [
            {"t": 0.5, "type": "shake", "intensity": 0.4, "dur": 0.3, "seed": 7},
            {"t": 2.0, "type": "punch_zoom", "intensity": 0.4, "dur": 0.2},
        ],
        "sfx": [],
        "meta": {},
    }


def v2_document() -> dict:
    return {
        "style": "p1",
        "clip_id": "style_v2",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 4.0,
        "source": {"path": "/tmp/source.mp4", "sha256": HASH},
        "scene": [
            {
                "id": "bg_video",
                "kind": "video",
                "t0": 0.0,
                "t1": 4.0,
                "src": "/tmp/source.mp4",
                "transform": {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0},
            },
            {
                "id": "title_text",
                "kind": "text",
                "t0": 0.0,
                "t1": 4.0,
                "text": "BIG IDEA",
                "transform": {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0, "z": 2},
            },
        ],
        "tracks": [
            {
                "id": "main_video",
                "kind": "video",
                "clips": [{"id": "c1", "t0": 0.0, "t1": 4.0, "node_ids": ["bg_video"]}],
            },
            {
                "id": "overlay_text",
                "kind": "text",
                "clips": [{"id": "c2", "t0": 0.0, "t1": 4.0, "node_ids": ["title_text"]}],
            },
        ],
        "transitions": [
            {
                "type": "fade_to_black",
                "t": 1.0,
                "dur": 0.2,
                "before_id": "c1",
                "after_id": "c1",
            },
            {
                "type": "fade_to_black",
                "t": 2.0,
                "dur": 0.2,
                "before_id": "c1",
                "after_id": "c1",
            },
            {
                "type": "fade_to_black",
                "t": 3.0,
                "dur": 0.2,
                "before_id": "c1",
                "after_id": "c1",
            },
        ],
        "audio_cues": [],
        "captions": [
            {
                "t0": 0.5,
                "t1": 2.0,
                "anim": "pop",
                "emphasis": [0],
                "words": [
                    {"w": "BIG", "t0": 0.5, "t1": 1.0},
                    {"w": "IDEA", "t0": 1.0, "t1": 1.5},
                ],
            }
        ],
        "fx": [{"t": 1.0, "type": "punch_zoom", "intensity": 0.5, "dur": 0.2}],
        "meta": {
            "schema_version": "2.0.0",
            "style_overrides": {
                "text_color": "#FFF7E8",
                "bg_color": "#101010",
                "accent_color": "#FFB000",
            },
        },
    }


# --------------------------------------------------------------------------- #
# Templates -> profile
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("name", available_styles())
def test_every_template_round_trips_by_name_and_path(name):
    by_name = extract_style_profile(name)
    by_path = extract_style_profile(REPO_ROOT / "templates" / name / "style.json")
    assert by_name == by_path
    assert by_name.name == name
    assert by_name.source == "template"
    assert by_name.canvas == [1080, 1920]
    # The profile is JSON-serialisable for caching/API payloads.
    assert json.loads(by_name.model_dump_json())["version"] == "1.0.0"


def test_hormozi_profile_learns_the_full_language():
    profile = extract_style_profile("hormozi")

    assert profile.typography.family == "Montserrat"
    assert profile.typography.size == 104.0
    assert profile.typography.uppercase is True
    assert profile.typography.fill == "#FFFFFF"
    assert profile.typography.stroke_width == 10.0
    assert profile.typography.emphasis_colors == ["#FFE600", "#00E676"]
    assert profile.palette.background == "#0D1018"
    assert profile.palette.accent == ["#FFE600", "#00E676"]
    assert profile.pacing.zoom_every_sec == [2.5, 4.5]
    assert profile.pacing.punch_scale == 1.08
    assert profile.pacing.shake_intensity == 0.5
    assert profile.pacing.words_per_group_max == 3
    assert profile.motion_presets.caption_in == "pop"
    assert profile.motion_presets.hero_in == "slam_scale"
    assert profile.motion_presets.transition == "crossfade"
    assert profile.safe_zones.bottom_pct == 22.0
    assert profile.safe_zones.y_center_pct == 62.0

    overrides = profile.to_style_overrides()
    assert overrides["font"]["family"] == "Montserrat"
    assert overrides["position"]["safe_bottom_pct"] == 22.0
    assert overrides["zoom"]["every_sec"] == [2.5, 4.5]
    assert overrides["text_color"] == "#FFFFFF"
    assert overrides["bg_color"] == "#0D1018"
    assert overrides["text_behind"]["entrance"] == "slam_scale"


def test_partial_template_merges_defaults_and_keeps_its_editorial_values():
    profile = extract_style_profile("p3")

    # p3 only overrides a handful of keys; everything else is the default look.
    assert profile.typography.family == "Montserrat"
    assert profile.typography.size == 64.0
    assert profile.typography.uppercase is False
    assert profile.typography.stroke_width == 0.0
    assert profile.typography.fill == "#F8F9FA"
    assert profile.pacing.zoom_enabled is False
    assert profile.pacing.zoom_every_sec == [5.0, 7.0]
    assert profile.pacing.shake_enabled is True
    assert profile.pacing.shake_intensity == 0.55
    assert profile.motion_presets.caption_in == "swipe_up"
    assert profile.safe_zones.y_center_pct == 72.0
    assert profile.grade.contrast == 1.06
    assert profile.grade.saturate == 0.96


def test_profile_mapping_round_trips_and_is_copied():
    profile = extract_style_profile("p1")
    again = extract_style_profile(profile)
    assert again == profile and again is not profile

    dumped = profile.model_dump(mode="json")
    assert extract_style_profile(dumped) == profile
    assert extract_style_profile(json.dumps(dumped)) == profile

    raw_style = json.loads(
        (REPO_ROOT / "templates" / "p1" / "style.json").read_text(encoding="utf-8")
    )
    assert extract_style_profile(raw_style) == profile


def test_custom_templates_dir_and_missing_source(tmp_path):
    (tmp_path / "custom").mkdir()
    (tmp_path / "custom" / "style.json").write_text(
        json.dumps(
            {
                "name": "custom",
                "font": {"family": "Barlow Condensed", "size": 96, "uppercase": True},
                "position": {"y_center_pct": 58, "safe_bottom_pct": 24},
            }
        ),
        encoding="utf-8",
    )
    profile = extract_style_profile("custom", templates_dir=tmp_path)
    assert profile.name == "custom"
    assert profile.typography.family == "Barlow Condensed"
    assert profile.typography.size == 96.0
    assert profile.safe_zones.bottom_pct == 24.0

    with pytest.raises(StyleReferenceError, match="not found"):
        extract_style_profile("does-not-exist")


def test_profile_models_are_strict_and_validate_ranges():
    profile = extract_style_profile("hormozi")
    data = profile.model_dump(mode="json")
    data["extra_key"] = "nope"
    with pytest.raises(ValidationError):
        StyleProfile.model_validate(data)

    with pytest.raises(ValidationError):
        SafeZones(top_pct=60.0, bottom_pct=50.0)
    with pytest.raises(ValidationError):
        Typography(fill="not-a-color")

    assert isinstance(profile.typography, Typography)
    assert isinstance(profile.palette, Palette)
    assert isinstance(profile.pacing, Pacing)
    assert isinstance(profile.motion_presets, MotionPresets)
    assert isinstance(profile.safe_zones, SafeZones)
    assert isinstance(profile.grade, Grade)


# --------------------------------------------------------------------------- #
# EditDocumentV2 -> profile
# --------------------------------------------------------------------------- #


def test_extract_from_v2_document_learns_cuts_captions_palette_and_fx():
    doc = v2_document()
    assert validate_edit_document(doc) == []

    profile = extract_style_profile(doc)
    assert profile.name == "p1"
    assert profile.source == "edit_document"
    # Caption entrance comes from the shipped captions, not the preset.
    assert profile.motion_presets.caption_in == "pop"
    # Three transitions over 4s learn a 1s cut rhythm.
    assert profile.pacing.cut_interval_s == 1.0
    assert profile.pacing.cuts_per_min == 60.0
    assert profile.pacing.zoom_every_sec == [1.0, 1.4]
    # The document's own overrides beat the preset palette.
    assert profile.palette.text == "#FFF7E8"
    assert profile.palette.background == "#101010"
    assert profile.palette.accent[0] == "#FFB000"
    # Only a punch zoom exists, so the learned shake layer is off.
    assert profile.pacing.zoom_enabled is True
    assert profile.pacing.shake_enabled is False
    assert profile.motion_presets.transition == "fade_to_black"

    parsed = parse_edit_document(doc)
    assert isinstance(parsed, EditDocumentV2)
    assert extract_style_profile(parsed) == profile


def test_extract_from_v1_document_reads_hero_entrance_and_layout_cadence():
    doc = v1_document()
    profile = extract_style_profile(doc)

    assert profile.name == "p1"
    assert profile.source == "edit_document"
    assert profile.motion_presets.caption_in == "swipe_up"
    assert profile.motion_presets.hero_in == "swipe_up"
    # One 4s layout segment: the cut cadence is the segment length.
    assert profile.pacing.cut_interval_s == 4.0
    assert profile.pacing.cuts_per_min == 15.0
    assert profile.pacing.shake_enabled is True
    assert profile.pacing.zoom_enabled is True


# --------------------------------------------------------------------------- #
# Apply profile -> document
# --------------------------------------------------------------------------- #


def test_apply_to_v2_normalises_motion_effects_and_safe_zones():
    doc = v2_document()
    snapshot = copy.deepcopy(doc)
    profile = extract_style_profile("p3")

    applied = apply_style_profile(doc, profile)

    assert doc == snapshot, "the input document must not be mutated"
    assert isinstance(applied, dict)
    assert applied["style"] == "p3"
    assert [caption["anim"] for caption in applied["captions"]] == ["swipe_up"]
    # The preset's crossfade language maps onto the V2 transition vocabulary.
    assert {item["type"] for item in applied["transitions"]} == {"cross_dissolve"}
    # p3 disables zoom, so the punch_zoom is removed rather than left stale.
    assert applied["fx"] == []
    # Text scene nodes are clamped into the profile's safe zone.
    transform = applied["scene"][1]["transform"]
    assert transform["x"] == pytest.approx(0.06)
    assert transform["y"] == pytest.approx(0.06)
    assert transform["w"] == pytest.approx(0.88)
    assert transform["h"] == pytest.approx(0.72)

    overrides = applied["meta"]["style_overrides"]
    assert overrides["font"]["size"] == 64.0
    assert overrides["font"]["uppercase"] is False
    assert overrides["anim"]["in"] == "swipe_up"
    assert overrides["zoom"]["enabled"] is False
    assert overrides["position"]["safe_bottom_pct"] == 22.0
    assert overrides["text_color"] == "#F8F9FA"
    assert applied["meta"]["style_reason"] == "style_reference:p3"

    assert validate_edit_document(applied) == []
    assert parse_edit_document(applied).style == "p3"

    # Applying the same profile again is idempotent.
    assert apply_style_profile(applied, profile) == applied


def test_apply_to_v1_model_retunes_fx_hero_and_caption_entrances():
    parsed = parse_edit_document(v1_document())
    assert isinstance(parsed, EditDocument)
    profile = extract_style_profile("hormozi")

    applied = apply_style_profile(parsed, profile)

    assert isinstance(applied, EditDocument)
    assert applied.style == "hormozi"
    assert applied.captions[0].anim == "pop"
    assert applied.hero_text[0].anim == "slam_scale"
    # Hero text is clamped inside the 6% side safe area and max width.
    assert applied.hero_text[0].x_pct == 94.0
    assert applied.hero_text[0].width_pct == 88.0

    by_type = {effect.type: effect for effect in applied.fx}
    assert by_type["shake"].intensity == pytest.approx(0.5)
    assert by_type["shake"].dur == pytest.approx(0.25)
    assert by_type["punch_zoom"].dur == pytest.approx(0.2)
    assert applied.meta.style_overrides["font"]["family"] == "Montserrat"
    assert applied.meta.style_overrides["text_behind"]["entrance"] == "slam_scale"

    # The source model stays untouched.
    assert parsed.style == "p1"
    assert parsed.captions[0].anim == "swipe_up"
    assert parsed.hero_text[0].anim == "swipe_up"

    assert validate_edit_document(applied.model_dump(mode="python")) == []


def test_apply_repairs_a_zero_shake_seed_and_can_disable_shake():
    doc = v1_document()
    doc["fx"] = [{"t": 0.5, "type": "shake", "intensity": 0.2, "dur": 0.3, "seed": 0}]

    repaired = apply_style_profile(doc, extract_style_profile("hormozi"))
    assert repaired["fx"][0]["seed"] != 0
    assert validate_edit_document(repaired) == []

    quiet = extract_style_profile("hormozi")
    quiet.pacing.shake_enabled = False
    silenced = apply_style_profile(doc, quiet)
    assert silenced["fx"] == []
    assert validate_edit_document(silenced) == []


def test_apply_preserves_existing_overrides_and_rejects_bad_input():
    doc = v2_document()
    doc["meta"]["style_overrides"]["project_note"] = "keep me"
    applied = apply_style_profile(doc, extract_style_profile("hormozi"))
    assert applied["meta"]["style_overrides"]["project_note"] == "keep me"
    assert applied["meta"]["style_overrides"]["font"]["family"] == "Montserrat"

    with pytest.raises(TypeError):
        apply_style_profile(doc, "hormozi")
    with pytest.raises(TypeError):
        apply_style_profile("not-a-document", extract_style_profile("hormozi"))
