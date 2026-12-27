"""Slice 3 explanation primitives: catalog, placement and HyperFrames parity."""

from __future__ import annotations

from pathlib import Path

from backend.pipeline.graphics_catalog import (
    OVERLAY_KIND,
    load_catalog,
    resolve_spec,
    spec_ids,
    validate_graphic_choice,
    validate_snapshot,
)
from composer.edit_document import build_edit_project

NEW_IDS = (
    "gfx_two_state_compare",
    "gfx_path_steps",
    "gfx_screen_magnifier",
)

SAFE = (0.06, 0.10, 0.88, 0.80)
FACE = (0.12, 0.16, 0.76, 0.66)


def test_catalog_ships_explanation_primitives_with_both_treatments():
    snapshot = load_catalog()
    assert validate_snapshot(snapshot) == []
    overlay = snapshot["classes"][OVERLAY_KIND]
    assert overlay["count"] == 15
    assert len(spec_ids(snapshot)) == 21
    for spec_id in NEW_IDS:
        assert spec_id in overlay["ids"]
        entry = resolve_spec(spec_id, snapshot)
        assert entry["kind"] == OVERLAY_KIND
        spec = entry["spec"]
        assert spec["durationSec"]["minSec"] > 0
        assert spec["durationSec"]["maxSec"] >= spec["durationSec"]["minSec"]
        assert spec["slots"], spec_id
        assert spec["placement"]["avoidMouthBox"] is True
        assert spec["placement"]["respectSafeArea"] is True
        treatments = spec["treatments"]
        assert set(treatments) >= {"quiet", "expressive"}
        for treatment in ("quiet", "expressive"):
            motion = treatments[treatment]["motion"]
            assert motion["in"]["anim"] in {
                "fade_in", "swipe_up", "swipe_down", "swipe_left",
                "swipe_right", "pop", "bounce_scale", "blur_scale",
                "type_scale", "type_on", "wipe_reveal",
            } or motion["in"]["durationMs"] > 0
            assert motion["in"]["durationMs"] > 0
            assert motion["out"]["durationMs"] >= 0
        assert treatments["quiet"]["emphasis"] < treatments["expressive"]["emphasis"]


def test_new_primitives_pass_the_mouth_box_and_safe_area_gate():
    for spec_id in NEW_IDS:
        ok, reason = validate_graphic_choice(
            spec_id, OVERLAY_KIND, FACE, SAFE, None
        )
        assert (ok, reason) == (True, None), spec_id


def _document_with_cues(cues: list[dict]) -> dict:
    layout = [
        {
            "t0": 0.0,
            "t1": 12.0,
            "type": "single_face",
            "crops": [
                {
                    "track_id": 1,
                    "keyframes": [{"t": 0.0, "x": 0.3, "y": 0.1, "w": 0.4, "h": 0.7}],
                }
            ],
        }
    ]
    return {
        "clip_id": "slice3_primitives",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 12.0,
        "style": "p3",
        "source": {"path": "", "sha256": "0" * 64},
        "layout_segments": layout,
        "captions": [],
        "meta": {
            "schema_version": "1.0.0",
            "style_overrides": {"graphics": cues},
        },
    }


def _cues() -> list[dict]:
    return [
        {
            "id": "gfx_0",
            "spec_id": "gfx_two_state_compare",
            "kind": "overlay",
            "intent": "callout",
            "treatment": "expressive",
            "t0": 0.5,
            "t1": 3.5,
            "anchor": "center",
            "box": {"x": 0.06, "y": 0.2, "w": 0.88, "h": 0.32},
            "slots": {
                "title": "Before vs after",
                "left_label": "Before",
                "left_value": "guessing at clips",
                "right_label": "After",
                "right_value": "one clear hook",
            },
            "reveals": [{"slot": "right_label", "word_id": "w4", "t": 1.8}],
            "motion": {"in_ms": 260, "out_ms": 180, "gsap_ease": "power3.out", "stagger_ms": 120},
        },
        {
            "id": "gfx_1",
            "spec_id": "gfx_path_steps",
            "kind": "overlay",
            "intent": "list",
            "treatment": "quiet",
            "t0": 4.0,
            "t1": 7.0,
            "anchor": "top",
            "box": {"x": 0.06, "y": 0.12, "w": 0.86, "h": 0.36},
            "slots": {
                "title": "The path",
                "item_1": "pick the moment",
                "item_2": "cut the filler",
                "item_3": "publish the clip",
            },
            "reveals": [
                {"slot": "item_1", "word_id": "w1", "t": 4.0},
                {"slot": "item_2", "word_id": "w3", "t": 5.0},
                {"slot": "item_3", "word_id": "w5", "t": 6.0},
            ],
            "motion": {"in_ms": 180, "out_ms": 160, "gsap_ease": "power2.out"},
        },
        {
            "id": "gfx_2",
            "spec_id": "gfx_screen_magnifier",
            "kind": "overlay",
            "intent": "callout",
            "treatment": "expressive",
            "t0": 7.5,
            "t1": 10.5,
            "anchor": "center",
            "box": {"x": 0.3, "y": 0.3, "w": 0.56, "h": 0.24},
            "control": {"x": 0.36, "y": 0.36, "w": 0.3, "h": 0.12},
            "region": {"x": 0.3, "y": 0.3, "w": 0.4, "h": 0.3},
            "asset": "/api/v1/edit/broll/ast_shot",
            "slots": {
                "label": "the publish button",
                "detail": "stays visible in the corner",
            },
            "reveals": [],
            "motion": {"in_ms": 260, "out_ms": 180, "gsap_ease": "power3.out", "stagger_ms": 90},
        },
    ]


def test_hyperframes_emits_compare_path_and_magnifier(tmp_path: Path):
    out = tmp_path / "hf_slice3"
    built = build_edit_project(_document_with_cues(_cues()), style="p3", out_dir=out)
    assert built.ok, built.errors
    html = (out / "index.html").read_text(encoding="utf-8")

    # Two-state compare: opposing panels, word-anchored right state.
    assert 'data-spec="gfx_two_state_compare"' in html
    assert 'data-treatment="expressive"' in html
    assert 'id="gfx-0-left"' in html and 'id="gfx-0-right"' in html
    assert "guessing at clips" in html and "one clear hook" in html
    right_line = next(
        line for line in html.splitlines() if "tl.fromTo('#gfx-0-right'" in line
    )
    assert ", 1.8);" in right_line

    # Stepped path: quiet treatment, word-anchored step reveals.
    assert 'data-spec="gfx_path_steps"' in html
    assert 'data-treatment="quiet"' in html
    assert "hf-gfx-card hf-gfx-quiet" in html
    for index, reveal in enumerate((4.0, 5.0, 6.0), start=1):
        line = next(
            line
            for line in html.splitlines()
            if f"tl.fromTo('#gfx-1-item-{index}'" in line
        )
        expected = str(int(reveal)) if reveal == int(reveal) else str(reveal)
        assert line.rstrip().endswith(f", {expected});")
    # Quiet treatment uses the in-place fade offset, not the expressive slide.
    assert "x:0, y:6, scale:1" in next(
        line for line in html.splitlines() if "tl.fromTo('#gfx-1-item-1'" in line
    )

    # Screen magnifier: lens frame with screenshot region and control avoidance.
    assert 'data-spec="gfx_screen_magnifier"' in html
    assert 'id="gfx-2-lens"' in html
    assert 'data-avoids-control="true"' in html
    assert "/api/v1/edit/broll/ast_shot" in html
    assert "the publish button" in html and "stays visible in the corner" in html
    assert "top:211px" in html  # shifted up away from the control box
    assert any("tl.fromTo('#gfx-2-lens'" in line for line in html.splitlines())


def test_hyperframes_quiet_compare_uses_in_place_treatment(tmp_path: Path):
    cue = _cues()[0]
    cue["treatment"] = "quiet"
    cue.pop("reveals", None)
    out = tmp_path / "hf_slice3_quiet"
    built = build_edit_project(_document_with_cues([cue]), style="p3", out_dir=out)
    assert built.ok, built.errors
    html = (out / "index.html").read_text(encoding="utf-8")
    left_line = next(
        line for line in html.splitlines() if "tl.fromTo('#gfx-0-left'" in line
    )
    right_line = next(
        line for line in html.splitlines() if "tl.fromTo('#gfx-0-right'" in line
    )
    assert "x:-8" in left_line
    assert "x:8" in right_line
    assert "→" not in html
