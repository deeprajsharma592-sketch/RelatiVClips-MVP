"""Slice 3 Part B + Slice 4 foundation: matte gating, keyframe QA, blueprint.

Deterministic, offline tests only. No renderer, model or media probe required.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from backend.pipeline.matte_gating import (
    apply_matte_gate,
    evaluate_matte_qc,
    gate_backdrop,
)
from backend.pipeline.render_qc import (
    keyframe_sample_plan,
    validate_rendered_keyframes,
)
from backend.pipeline.style_blueprint import (
    SCHEMA_TYPE,
    STYLE_BLUEPRINT_KEY,
    StyleBlueprint,
    StyleBlueprintError,
    apply_blueprint,
    blueprint_from_document,
    direction_constraints,
    load_blueprint,
    merge_blueprints,
    record_decision,
    save_blueprint,
)


# --------------------------------------------------------------------------- #
# Matte-gated backdrops
# --------------------------------------------------------------------------- #


def good_qc(**overrides):
    qc = {
        "accepted": True,
        "reason": "ok",
        "mean_iou": 0.92,
        "min_iou": 0.84,
        "mean_area_ratio": 0.22,
        "edge_touch_ratio": 0.12,
        "side_top_edge_ratio": 0.08,
        "sampled_frames": 30,
        "processing_seconds": 0.4,
    }
    qc.update(overrides)
    return qc


def matte_range(**overrides):
    item = {"t0": 0.5, "t1": 2.5, "enabled": True, "qc": good_qc()}
    item.update(overrides)
    return item


def test_matte_gate_accepts_healthy_range_and_keeps_backdrop():
    ranges = [matte_range()]
    cue = {
        "id": "gfx_0",
        "spec_id": "bd_word_behind",
        "kind": "backdrop",
        "t0": 0.8,
        "t1": 2.0,
        "slots": {"word": "DISTRIBUTION"},
        "motion": {"in_ms": 520, "out_ms": 400},
    }
    before = copy.deepcopy(cue)
    gate = gate_backdrop(
        "bd_word_behind", t0=cue["t0"], t1=cue["t1"], matte_ranges=ranges
    )
    assert gate["allowed"] is True
    assert gate["reason"] == "ok"
    assert gate["kind"] == "backdrop"
    assert gate["matte_index"] == 0

    result = apply_matte_gate([cue], ranges)
    assert cue == before, "input cue must not be mutated"
    assert result["blocked"] == []
    assert len(result["cues"]) == 1
    assert result["cues"][0]["spec_id"] == "bd_word_behind"
    assert result["cues"][0]["matte_gate"]["allowed"] is True


@pytest.mark.parametrize(
    "bad_range, expected_reason",
    [
        (matte_range(qc=good_qc(accepted=False)), "matte_qc_not_accepted"),
        (matte_range(qc=good_qc(accepted="true")), "matte_qc_not_accepted"),
        (matte_range(qc=good_qc(mean_iou=0.50)), "temporal_iou_below_threshold"),
        (matte_range(qc=good_qc(min_iou=0.20)), "temporal_iou_below_threshold"),
        (matte_range(qc=good_qc(mean_area_ratio=0.01)), "mask_area_out_of_range"),
        (matte_range(qc=good_qc(mean_area_ratio=0.95)), "mask_area_out_of_range"),
        (matte_range(qc=good_qc(edge_touch_ratio=0.95)), "edge_contact_too_high"),
        (matte_range(qc=good_qc(side_top_edge_ratio=0.80)), "edge_contact_too_high"),
        (matte_range(qc=good_qc(mean_iou=None)), "matte_qc_metrics_missing"),
        (matte_range(enabled=False), "matte_range_disabled"),
        (matte_range(t0=3.0, t1=4.0), "no_matching_matte_range"),
    ],
)
def test_matte_gate_falls_back_to_foreground_typography(bad_range, expected_reason):
    cue = {
        "id": "gfx_0",
        "spec_id": "bd_word_behind",
        "kind": "backdrop",
        "t0": 0.8,
        "t1": 2.0,
        "slots": {"word": "DISTRIBUTION"},
        "anchor": "bottom",
        "box": {"x": 0.06, "y": 0.62, "w": 0.88, "h": 0.24},
        "motion": {"in_ms": 520, "out_ms": 400},
    }
    original = copy.deepcopy(cue)
    result = apply_matte_gate([cue], [bad_range])
    assert cue == original
    assert len(result["blocked"]) == 1
    assert result["blocked"][0]["reason"] == expected_reason
    assert result["blocked"][0]["fallback_spec_id"] == "gfx_quote_card"

    fallback = result["cues"][0]
    assert fallback["spec_id"] == "gfx_quote_card"
    assert fallback["kind"] == "overlay"
    assert fallback["slots"] == {"quote": "DISTRIBUTION"}
    assert fallback["fallback_for"] == "bd_word_behind"
    assert fallback["fallback_reason"] == expected_reason
    assert fallback["matte_gate"]["allowed"] is False
    # Catalog placement replaces the backdrop's bottom copy band.
    assert "anchor" in fallback and "box" in fallback


def test_focus_dim_falls_back_to_lower_third_overlay():
    result = apply_matte_gate(
        [
            {
                "id": "gfx_1",
                "spec_id": "bd_focus_dim",
                "kind": "backdrop",
                "t0": 1.0,
                "t1": 2.0,
                "slots": {"label": "THE REAL PROBLEM"},
            }
        ],
        [],
    )
    assert result["cues"][0]["spec_id"] == "gfx_lower_third"
    assert result["cues"][0]["kind"] == "overlay"
    assert result["cues"][0]["slots"] == {"name": "THE REAL PROBLEM"}
    assert result["cues"][0]["fallback_for"] == "bd_focus_dim"


def test_evaluate_matte_qc_reports_all_reasons_and_fails_closed():
    verdict = evaluate_matte_qc(
        {
            "accepted": True,
            "mean_iou": 0.2,
            "min_iou": 0.1,
            "mean_area_ratio": 0.99,
            "edge_touch_ratio": 0.99,
            "side_top_edge_ratio": 0.99,
        }
    )
    assert verdict["accepted"] is False
    assert verdict["reason"] == "temporal_iou_below_threshold"
    assert {
        "temporal_iou_below_threshold",
        "mask_area_out_of_range",
        "edge_contact_too_high",
    } <= set(verdict["reasons"])

    assert evaluate_matte_qc(None)["reason"] == "matte_qc_missing"
    assert evaluate_matte_qc({"accepted": True})["reason"] == "matte_qc_metrics_missing"


def test_non_gated_graphic_passes_through():
    gate = gate_backdrop("gfx_list_reveal", t0=0, t1=1, matte_ranges=[])
    assert gate["allowed"] is True
    assert gate["reason"] == "not_matte_gated"
    assert gate_backdrop("gfx_made_up", t0=0, t1=1, matte_ranges=[])["reason"] == "unknown_graphic"


# --------------------------------------------------------------------------- #
# Rendered-keyframe QA
# --------------------------------------------------------------------------- #


def keyframe_doc():
    return {
        "clip_id": "keyframe_fixture",
        "fps": 30,
        "duration": 4.0,
        "meta": {
            "style_overrides": {
                "graphics": [
                    {
                        "id": "gfx_0",
                        "spec_id": "gfx_list_reveal",
                        "kind": "overlay",
                        "t0": 1.0,
                        "t1": 3.0,
                        "motion": {"in_ms": 240, "out_ms": 180, "settle_s": 0.6},
                    }
                ]
            }
        },
    }


def make_keyframes(plan=None, *, contrast=6.4, graphic_rect=None, caption_rect=None):
    doc = keyframe_doc()
    plan = plan if plan is not None else keyframe_sample_plan(doc)
    frames = []
    for entry in plan:
        frames.append(
            {
                "id": f"{entry['cue_id']}:{entry['phase']}",
                "t": entry["t"],
                "phase": entry["phase"],
                "cue_id": entry["cue_id"],
                "boxes": [
                    {
                        "id": "captions[0]",
                        "kind": "caption",
                        "rect": caption_rect or [0.2, 0.68, 0.6, 0.07],
                    },
                    {
                        "id": "gfx_0",
                        "kind": "graphic",
                        "rect": graphic_rect or [0.08, 0.12, 0.40, 0.10],
                    },
                    {
                        "id": "face:1",
                        "kind": "face",
                        "rect": [0.35, 0.25, 0.30, 0.40],
                    },
                ],
                "contrast": [
                    {"id": "captions[0]", "ratio": contrast},
                    {"id": "gfx_0", "ratio": contrast},
                ],
            }
        )
    return frames


def test_keyframe_plan_covers_entrance_settle_exit_and_passes_clean_frames():
    doc = keyframe_doc()
    plan = keyframe_sample_plan(doc)
    assert [entry["phase"] for entry in plan] == ["entrance", "settle", "exit"]
    assert plan[0]["t"] < plan[1]["t"] < plan[2]["t"]
    assert all(1.0 <= entry["t"] <= 3.0 for entry in plan)

    result = validate_rendered_keyframes(doc, make_keyframes(plan))
    assert result["passed"] is True
    assert all(check["passed"] for check in result["checks"])


def test_keyframe_qa_blocks_caption_graphic_collision():
    frames = make_keyframes()
    frames[1]["boxes"][1]["rect"] = [0.25, 0.66, 0.40, 0.10]  # overlaps caption band
    result = validate_rendered_keyframes(keyframe_doc(), frames)
    assert result["passed"] is False
    failed = {check["check"]: check for check in result["checks"] if not check["passed"]}
    assert "keyframe_caption_graphic_collision" in failed
    assert failed["keyframe_caption_graphic_collision"]["reason"] == "caption_graphic_collision"
    assert "captions[0]" in failed["keyframe_caption_graphic_collision"]["ids"]
    assert "gfx_0" in failed["keyframe_caption_graphic_collision"]["ids"]


def test_keyframe_qa_blocks_face_occlusion_during_motion():
    frames = make_keyframes()
    for frame in frames:
        if frame["phase"] == "entrance":
            frame["boxes"][1]["rect"] = [0.35, 0.30, 0.30, 0.10]
    result = validate_rendered_keyframes(keyframe_doc(), frames)
    assert result["passed"] is False
    failed = {check["check"]: check for check in result["checks"] if not check["passed"]}
    assert "keyframe_face_occlusion" in failed
    assert failed["keyframe_face_occlusion"]["reason"] == "face_occlusion_during_motion"
    assert set(failed["keyframe_face_occlusion"]["ids"]) == {"face:1", "gfx_0"}


def test_keyframe_qa_blocks_bad_contrast_safe_zone_and_missing_evidence():
    low = make_keyframes(contrast=2.1)
    result = validate_rendered_keyframes(keyframe_doc(), low)
    assert result["passed"] is False
    failed = {check["check"]: check for check in result["checks"] if not check["passed"]}
    assert failed["keyframe_contrast"]["reason"] == "contrast_below_threshold"

    # Missing contrast metadata fails closed per frame.
    no_contrast = make_keyframes()
    for frame in no_contrast:
        frame.pop("contrast")
    missing_contrast = validate_rendered_keyframes(keyframe_doc(), no_contrast)
    assert missing_contrast["passed"] is False
    assert any(
        check["reason"] == "contrast_measurement_missing"
        for check in missing_contrast["checks"]
        if not check["passed"]
    )

    off_safe = make_keyframes(graphic_rect=[0.01, 0.12, 0.30, 0.10])
    result = validate_rendered_keyframes(keyframe_doc(), off_safe)
    assert result["passed"] is False
    failed = {check["check"]: check for check in result["checks"] if not check["passed"]}
    assert failed["keyframe_safe_zones"]["reason"] == "safe_zone_violation"

    empty = validate_rendered_keyframes(keyframe_doc(), [])
    assert empty["passed"] is False
    assert empty["checks"][0]["reason"] == "keyframe_evidence_missing"


def test_keyframe_qa_requires_entrance_settle_exit_coverage():
    frames = make_keyframes()
    partial = [frame for frame in frames if frame["phase"] != "exit"]
    result = validate_rendered_keyframes(keyframe_doc(), partial)
    assert result["passed"] is False
    failed = {check["check"]: check for check in result["checks"] if not check["passed"]}
    assert failed["keyframe_coverage"]["reason"] == "keyframe_coverage_missing"
    assert any(part.endswith(":exit") for part in failed["keyframe_coverage"]["ids"])


# --------------------------------------------------------------------------- #
# STYLE_BLUEPRINT: reduced motion / SFX mute / persistence
# --------------------------------------------------------------------------- #


def style_doc():
    return {
        "clip_id": "style_fixture",
        "fps": 30,
        "duration": 4.0,
        "fx": [
            {"t": 1.0, "type": "punch_zoom", "intensity": 0.35, "dur": 0.2, "seed": 0},
            {"t": 1.5, "type": "shake", "intensity": 0.4, "dur": 0.3, "seed": 7},
        ],
        "sfx": [{"t": 1.0, "id": "whoosh", "lufs": -22}],
        "audio_cues": [
            {"id": "sfx_1", "kind": "sfx", "t0": 1.0, "dur": 0.2, "src": "whoosh.wav"},
            {"id": "music_1", "kind": "music", "t0": 0.0, "dur": 4.0, "src": "bed.mp3"},
            {"id": "vo_1", "kind": "voiceover", "t0": 0.0, "dur": 4.0, "src": "vo.wav"},
        ],
        "transitions": [{"type": "fade_to_black", "t": 1.0, "dur": 0.4}],
        "meta": {
            "edit_taste_rules": [{"id": "rule_1", "predicate": {"type": "caption_move"}}],
            "style_overrides": {
                "anim": {"in": "pop", "in_dur": 0.18},
                "text_behind": {"entrance": "slam_scale", "in_dur": 0.32, "exit_dur": 0.16},
                "graphics": [
                    {
                        "id": "gfx_0",
                        "spec_id": "bd_word_behind",
                        "kind": "backdrop",
                        "t0": 1.0,
                        "t1": 3.0,
                        "slots": {"word": "DISTRIBUTION"},
                        "motion": {
                            "in": "type_on",
                            "in_ms": 320,
                            "out": "swipe_up",
                            "out_ms": 240,
                            "stagger_ms": 100,
                            "settle_s": 0.5,
                        },
                    }
                ],
            },
        },
    }


def test_reduced_motion_look_strips_camera_punches_and_shortens_entrances():
    doc = style_doc()
    snapshot = copy.deepcopy(doc)
    blueprint = StyleBlueprint(look_preset="reduced_motion")
    assert blueprint.reduced_motion is True

    applied = apply_blueprint(doc, blueprint)
    assert doc == snapshot, "input document must not be mutated"

    # Camera punches are stripped; unrelated FX remain.
    assert [fx["type"] for fx in applied["fx"]] == ["shake"]
    overrides = applied["meta"]["style_overrides"]
    assert overrides["zoom"]["enabled"] is False
    assert overrides["motion"]["reduced"] is True
    assert overrides["motion"]["entrance_scale"] == 0.5
    assert overrides["motion"]["camera_punches"] is False

    # Entrances are shorter on graphics, captions and hero text.
    cue = overrides["graphics"][0]
    assert cue["motion"]["in_ms"] == 160
    assert cue["motion"]["out_ms"] == 120
    assert cue["motion"]["stagger_ms"] == 50
    assert overrides["anim"]["in_dur"] == pytest.approx(0.09)
    assert overrides["text_behind"]["in_dur"] == pytest.approx(0.16)
    assert overrides["text_behind"]["exit_dur"] == pytest.approx(0.08)
    assert applied["transitions"][0]["dur"] == pytest.approx(0.2)
    assert overrides["reduced_motion"] is True

    # Decorative SFX mute is independent and stays off by default.
    assert applied["sfx"] == doc["sfx"]
    assert len(applied["audio_cues"]) == 3
    assert overrides["mute_decorative_sfx"] is False

    # Applying the same look again is idempotent.
    assert apply_blueprint(applied, blueprint) == applied


def test_mute_decorative_sfx_is_independent_from_reduced_motion():
    doc = style_doc()
    blueprint = StyleBlueprint(mute_decorative_sfx=True)
    applied = apply_blueprint(doc, blueprint)

    assert [fx["type"] for fx in applied["fx"]] == ["punch_zoom", "shake"]
    assert applied["sfx"] == []
    assert [cue["kind"] for cue in applied["audio_cues"]] == ["music", "voiceover"]
    overrides = applied["meta"]["style_overrides"]
    assert overrides["mute_decorative_sfx"] is True
    assert overrides["reduced_motion"] is False
    # Entrances are untouched without the reduced-motion preset.
    assert overrides["graphics"][0]["motion"]["in_ms"] == 320
    assert overrides["anim"]["in_dur"] == pytest.approx(0.18)


def test_style_blueprint_save_load_apply_keeps_explicit_choices_separate(tmp_path: Path):
    blueprint = StyleBlueprint(
        look={
            "text_color": "#FFF7E8",
            "bg_color": "#101010",
            "font": {"family": "Montserrat", "size": 96},
        },
        density=0.4,
        accepted_graphics=["gfx_list_reveal"],
        rejected_graphics=["gfx_hook_card"],
        mute_decorative_sfx=True,
    )

    # One-off rejection never enters the durable blueprint.
    assert record_decision(blueprint, "gfx_kinetic_stat", accept=False, explicit=False) == blueprint
    explicit = record_decision(blueprint, "gfx_kinetic_stat", accept=False, explicit=True)
    assert "gfx_kinetic_stat" in explicit.rejected_graphics
    assert "gfx_kinetic_stat" not in blueprint.rejected_graphics

    path = save_blueprint(blueprint, path=tmp_path / "creator.style_blueprint.json")
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["schema_type"] == SCHEMA_TYPE
    assert raw["density"] == pytest.approx(0.4)
    assert load_blueprint(path) == blueprint
    assert load_blueprint(tmp_path / "missing.json") == StyleBlueprint()
    assert load_blueprint(tmp_path / "missing.json", default=blueprint) == blueprint

    merged = merge_blueprints(
        blueprint,
        {
            "density": 0.25,
            "rejected_graphics": ["gfx_lower_third"],
            "look": {"font": {"size": 88}},
            "one_off_rejections": ["gfx_end_card"],
            "edit_taste_rules": [{"id": "rule_from_ledger"}],
        },
    )
    assert merged.density == pytest.approx(0.25)
    assert merged.accepted_graphics == ["gfx_list_reveal"]
    assert merged.rejected_graphics == ["gfx_hook_card", "gfx_lower_third"]
    assert merged.look["text_color"] == "#FFF7E8"
    assert merged.look["font"] == {"family": "Montserrat", "size": 88}
    assert "gfx_end_card" not in merged.rejected_graphics
    assert "edit_taste_rules" not in merged.model_dump()

    doc = style_doc()
    overrides = doc["meta"]["style_overrides"]
    overrides["graphics"] = [
        {"id": "g0", "spec_id": "gfx_list_reveal", "kind": "overlay", "t0": 0.0, "t1": 2.0, "motion": {"in_ms": 240}},
        {"id": "g1", "spec_id": "gfx_hook_card", "kind": "overlay", "t0": 2.0, "t1": 3.0, "motion": {"in_ms": 240}},
        {"id": "g2", "spec_id": "gfx_lower_third", "kind": "overlay", "t0": 3.0, "t1": 4.0, "motion": {"in_ms": 240}},
    ]
    # A one-off rejection stored on the document must not leak into the blueprint.
    overrides["rejected_graphics"] = ["gfx_lower_third"]

    applied = apply_blueprint(doc, blueprint)
    assert applied["meta"]["style_overrides"]["graphics_density"] == pytest.approx(0.4)
    assert applied["meta"]["style_overrides"]["text_color"] == "#FFF7E8"
    assert applied["meta"]["style_overrides"]["font"] == {
        "family": "Montserrat",
        "size": 96,
    }
    kept = [cue["spec_id"] for cue in applied["meta"]["style_overrides"]["graphics"]]
    assert kept == ["gfx_list_reveal", "gfx_lower_third"]

    embedded = applied["meta"]["style_overrides"][STYLE_BLUEPRINT_KEY]
    assert embedded["rejected_graphics"] == ["gfx_hook_card"]
    assert blueprint_from_document(applied) == blueprint
    assert blueprint_from_document({"meta": {"edit_taste_rules": [{"id": "r"}]}}) == StyleBlueprint()

    # Run-scoped rejection filters this output only, never the embedded blueprint.
    one_off = apply_blueprint(doc, blueprint, one_off_rejections=["gfx_lower_third"])
    assert [
        cue["spec_id"] for cue in one_off["meta"]["style_overrides"]["graphics"]
    ] == ["gfx_list_reveal"]
    assert blueprint_from_document(one_off) == blueprint

    constraints = direction_constraints(blueprint)
    assert constraints["density"] == pytest.approx(0.4)
    assert "gfx_hook_card" not in constraints["allowed_specs"]
    assert "gfx_list_reveal" in constraints["allowed_specs"]
    assert constraints["mute_decorative_sfx"] is True
    assert constraints["reduced_motion"] is False


def test_style_blueprint_rejects_conflicting_or_malformed_state():
    with pytest.raises(Exception):
        StyleBlueprint(accepted_graphics=["gfx_hook_card"], rejected_graphics=["gfx_hook_card"])
    with pytest.raises(Exception):
        StyleBlueprint(density=1.5)
    with pytest.raises(Exception):
        StyleBlueprint(density=True)
    with pytest.raises(Exception):
        StyleBlueprint(rejected_graphics=["bad id!"])
    with pytest.raises(Exception):
        StyleBlueprint(unknown_field=1)
    with pytest.raises(StyleBlueprintError):
        merge_blueprints(StyleBlueprint(), {"schema_type": "NOT_A_BLUEPRINT"})
