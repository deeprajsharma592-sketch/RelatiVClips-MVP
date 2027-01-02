"""Offline tests for deterministic phone-legible mock_ui concept_diagram variants."""
from __future__ import annotations

import numpy as np
import pytest

from backend.pipeline.unified_edit import mock_ui
from backend.pipeline.unified_edit.schema import ART_DIRECTION_PRESETS, Scene, UnifiedTimeline
from backend.pipeline.unified_edit.surfaces import FontBank


def _make_timeline(
    params: dict,
    *,
    preset: str = "minimal_editorial",
    duration: float = 3.0,
    width: int = 1080,
    height: int = 1920,
) -> tuple[UnifiedTimeline, Scene]:
    scene = Scene(
        id="mock_s1",
        primitive="concept_diagram",
        start=0.0,
        end=duration,
        params=params,
    )
    tl = UnifiedTimeline(
        title="Mock UI Test",
        width=width,
        height=height,
        fps=30,
        duration=duration,
        art_direction=ART_DIRECTION_PRESETS[preset],
        scenes=[scene],
    )
    return tl, scene


def _mean_abs_diff(a, b) -> float:
    arr_a = np.asarray(a, dtype=np.float32)
    arr_b = np.asarray(b, dtype=np.float32)
    return float(np.mean(np.abs(arr_a - arr_b)))


def test_kind_detection_and_validation_rules():
    assert mock_ui.is_mock_ui_kind("state_rollback")
    assert mock_ui.is_mock_ui_kind("SETTING_DIALOG")
    assert not mock_ui.is_mock_ui_kind("arc_flow")

    assert mock_ui.validate_mock_ui_params("state_rollback", {}, 3.0) == []
    assert mock_ui.validate_mock_ui_params(
        "state_rollback",
        {"click_at_rel": 1.4, "diagram_y_norm": 0.56, "cursor_start": [0.8, 0.72], "illustrative": True},
        3.0,
    ) == []
    assert mock_ui.validate_mock_ui_params(
        "setting_dialog",
        {"control_kind": "segmented", "segmented_options": ["Manual", "Auto"], "initial_on": False, "target_on": True},
        3.0,
    ) == []

    # Invalid cases
    assert mock_ui.validate_mock_ui_params("arc_flow", {}, 3.0)
    assert mock_ui.validate_mock_ui_params("state_rollback", {"illustrative": "yes"}, 3.0)
    assert mock_ui.validate_mock_ui_params("state_rollback", {"show_cursor": 1}, 3.0)
    assert mock_ui.validate_mock_ui_params("state_rollback", {"diagram_y_norm": 0.15}, 3.0)
    assert mock_ui.validate_mock_ui_params("state_rollback", {"diagram_y_norm": True}, 3.0)
    assert mock_ui.validate_mock_ui_params("state_rollback", {"click_at_rel": 3.0}, 3.0)
    assert mock_ui.validate_mock_ui_params("state_rollback", {"click_at_rel": -0.1}, 3.0)
    assert mock_ui.validate_mock_ui_params("state_rollback", {"cursor_start": [1.5, 0.5]}, 3.0)
    assert mock_ui.validate_mock_ui_params("setting_dialog", {"control_kind": "dial"}, 3.0)
    assert mock_ui.validate_mock_ui_params("setting_dialog", {"segmented_options": ["Only one"]}, 3.0)
    assert mock_ui.validate_mock_ui_params("setting_dialog", {"initial_on": "false"}, 3.0)


def test_deterministic_pixel_output_both_variants():
    fonts = FontBank()
    for params in (
        {"diagram_kind": "state_rollback", "surface": "primary", "kicker": "ONE CLICK", "hero": "Recovery"},
        {"diagram_kind": "setting_dialog", "surface": "dark", "kicker": "ONE TOGGLE", "hero": "Control"},
    ):
        tl, sc = _make_timeline(params)
        f1 = mock_ui.render_mock_ui_scene(tl, 1.50, sc, fonts)
        f2 = mock_ui.render_mock_ui_scene(tl, 1.50, sc, fonts)
        assert f1.size == (1080, 1920)
        assert f1.tobytes() == f2.tobytes()


def test_state_rollback_cursor_click_ripple_and_flip_boundary():
    fonts = FontBank()
    params = {
        "diagram_kind": "state_rollback",
        "surface": "primary",
        "kicker": "INSTANT RECOVERY",
        "hero": "One click",
        "click_at_rel": 1.5,
    }
    tl, sc = _make_timeline(params, duration=3.0)
    lay = mock_ui.compute_state_rollback_layout(1080, 1920, params)

    # Cursor moves monotonically toward the button target before clicking and parks after.
    t_early = mock_ui.compute_mock_timing(0.2, 3.0, params)
    t_mid = mock_ui.compute_mock_timing(1.1, 3.0, params)
    t_press = mock_ui.compute_mock_timing(1.45, 3.0, params)
    t_flip = mock_ui.compute_mock_timing(1.52, 3.0, params)
    t_settled = mock_ui.compute_mock_timing(2.6, 3.0, params)

    assert not t_early.is_after
    assert not t_press.is_after and t_press.is_pressed
    assert t_flip.is_after and t_flip.ripple_active
    assert t_settled.is_after and not t_settled.ripple_active

    c_early = mock_ui.compute_cursor_point(t_early, lay["start_xy"], lay["target_xy"], lay["park_xy"])
    c_mid = mock_ui.compute_cursor_point(t_mid, lay["start_xy"], lay["target_xy"], lay["park_xy"])
    c_press = mock_ui.compute_cursor_point(t_press, lay["start_xy"], lay["target_xy"], lay["park_xy"])
    c_settled = mock_ui.compute_cursor_point(t_settled, lay["start_xy"], lay["target_xy"], lay["park_xy"])

    def dist(a, b):
        return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5

    assert dist((c_mid.x, c_mid.y), lay["target_xy"]) < dist((c_early.x, c_early.y), lay["target_xy"])
    assert dist((c_press.x, c_press.y), lay["target_xy"]) <= 4.0
    assert c_press.scale < 1.0 and c_press.pressed
    assert dist((c_settled.x, c_settled.y), lay["park_xy"]) < 1.0
    assert c_settled.opacity < 1.0

    # Rendered frames differ visibly across phases.
    f_before = mock_ui.render_mock_ui_scene(tl, 0.2, sc, fonts)
    f_press = mock_ui.render_mock_ui_scene(tl, 1.45, sc, fonts)
    f_ripple = mock_ui.render_mock_ui_scene(tl, 1.56, sc, fonts)
    f_after = mock_ui.render_mock_ui_scene(tl, 2.6, sc, fonts)
    assert _mean_abs_diff(f_before, f_press) > 0.2
    assert _mean_abs_diff(f_press, f_ripple) > 1.0
    assert _mean_abs_diff(f_ripple, f_after) > 0.5


def test_setting_dialog_controls_and_reverse_toggle():
    fonts = FontBank()
    for params in (
        {"diagram_kind": "setting_dialog", "control_kind": "toggle", "initial_on": False, "target_on": True, "click_at_rel": 1.4},
        {"diagram_kind": "setting_dialog", "control_kind": "toggle", "initial_on": True, "target_on": False, "before_state": "On", "after_state": "Off", "click_at_rel": 1.4},
        {"diagram_kind": "setting_dialog", "control_kind": "segmented", "segmented_options": ["Manual", "Auto"], "before_state": "Manual", "after_state": "Auto", "click_at_rel": 1.4},
        {"diagram_kind": "setting_dialog", "control_kind": "button", "setting_label": "Cache", "before_state": "Clear cache", "after_state": "Cleared", "click_at_rel": 1.4},
    ):
        tl, sc = _make_timeline(params, duration=3.0)
        f_zoom = mock_ui.render_mock_ui_scene(tl, 0.05, sc, fonts)
        f_before = mock_ui.render_mock_ui_scene(tl, 0.8, sc, fonts)
        f_after = mock_ui.render_mock_ui_scene(tl, 2.4, sc, fonts)
        assert _mean_abs_diff(f_zoom, f_before) > 1.0
        assert _mean_abs_diff(f_before, f_after) > 0.5


def test_illustrative_badge_and_phone_legibility_safe_zones(monkeypatch):
    recorded: list[tuple[str, int, tuple[int, int, int, int], tuple[int, int]]] = []
    orig_draw = mock_ui.draw_centered_text

    def spy(*args, **kwargs):
        im = args[0]
        box = orig_draw(*args, **kwargs)
        text = str(args[2])
        size = int(kwargs.get("size", args[4] if len(args) > 4 else 0))
        recorded.append((text, size, box, im.size))
        return box

    monkeypatch.setattr(mock_ui, "draw_centered_text", spy)
    fonts = FontBank()

    for params in (
        {"diagram_kind": "state_rollback", "click_at_rel": 1.2},
        {"diagram_kind": "setting_dialog", "control_kind": "toggle", "impact_note": "Safe default", "click_at_rel": 1.2},
        {"diagram_kind": "setting_dialog", "control_kind": "segmented", "segmented_options": ["Manual", "Auto"], "click_at_rel": 1.2},
        {"diagram_kind": "setting_dialog", "control_kind": "button", "before_state": "Reset", "after_state": "Done", "click_at_rel": 1.2},
    ):
        tl, sc = _make_timeline(params, duration=3.0)
        for sample_t in (0.6, 2.4):
            recorded.clear()
            mock_ui.render_mock_ui_scene(tl, sample_t, sc, fonts)
            texts = [t for t, _, _, _ in recorded]
            assert "ILLUSTRATIVE" in texts
            for text, size, (x0, y0, x1, y1), (cw, ch) in recorded:
                # Phone-legibility minimum at 1080x1920 (~1/3 scale on phones).
                min_ok = 26 if text == "ILLUSTRATIVE" else 32
                assert size >= min_ok, f"{text!r} too small ({size}px < {min_ok}px)"
                if (cw, ch) == (1080, 1920):
                    # Safe horizontal & vertical margins (clearing bottom Shorts/Reels chrome).
                    assert x0 >= 40 and x1 <= 1040, f"{text!r} escaped horizontal safe zone: {(x0, x1)}"
                    assert y0 >= 120 and y1 <= 1600, f"{text!r} escaped vertical safe zone: {(y0, y1)}"
                else:
                    # Local RGBA dialog/transition patch must not clip drawn text.
                    assert x0 >= 0 and x1 <= cw, f"{text!r} clipped horizontally in patch {cw}x{ch}: {(x0, x1)}"
                    assert y0 >= 0 and y1 <= ch, f"{text!r} clipped vertically in patch {cw}x{ch}: {(y0, y1)}"

    # Opt-out hides the badge; custom badge overrides it.
    tl_off, sc_off = _make_timeline({"diagram_kind": "state_rollback", "illustrative": False})
    recorded.clear()
    mock_ui.render_mock_ui_scene(tl_off, 0.5, sc_off, fonts)
    assert "ILLUSTRATIVE" not in [t for t, _, _, _ in recorded]

    tl_custom, sc_custom = _make_timeline({"diagram_kind": "state_rollback", "badge": "Concept mock"})
    recorded.clear()
    mock_ui.render_mock_ui_scene(tl_custom, 0.5, sc_custom, fonts)
    assert "CONCEPT MOCK" in [t for t, _, _, _ in recorded]


@pytest.mark.parametrize("preset_name", sorted(ART_DIRECTION_PRESETS.keys()))
@pytest.mark.parametrize("surface", ["primary", "paper", "dark"])
def test_all_presets_and_surfaces_meet_contrast_and_render(preset_name: str, surface: str):
    art = ART_DIRECTION_PRESETS[preset_name]
    mp = mock_ui.resolve_mock_palette(surface, art.palette)
    assert mock_ui.contrast_ratio(mp.card_bg, mp.ink) >= 4.5
    assert mock_ui.contrast_ratio(mp.card_bg, mp.muted_ink) >= 4.5
    assert mock_ui.contrast_ratio(mp.badge_bg, mp.badge_fg) >= 4.5
    assert mock_ui.contrast_ratio(mp.button_bg, mp.button_fg) >= 4.5
    assert mock_ui.contrast_ratio(mock_ui.BROKEN_BG, mock_ui.BROKEN_FG) >= 4.5
    assert mock_ui.contrast_ratio(mock_ui.WORKS_BG, mock_ui.WORKS_FG) >= 4.5

    fonts = FontBank()
    for dkind in ("state_rollback", "setting_dialog"):
        tl, sc = _make_timeline(
            {"diagram_kind": dkind, "surface": surface, "kicker": "PREVIEW", "hero": "State change"},
            preset=preset_name,
        )
        img = mock_ui.render_mock_ui_scene(tl, 1.8, sc, fonts)
        assert img.size == (1080, 1920)


def test_long_strings_and_hide_cursor_stay_bounded():
    fonts = FontBank()
    tl, sc = _make_timeline(
        {
            "diagram_kind": "state_rollback",
            "before_title": "Broken state",
            "before_detail": "Unexpected rendering timeout during export step",
            "after_title": "Working again",
            "after_detail": "Previous approved timeline version restored safely",
            "button_label": "Roll back immediately",
            "clicked_label": "Successfully restored",
            "window_title": "Production deployment status panel",
            "show_cursor": False,
        }
    )
    img = mock_ui.render_mock_ui_scene(tl, 0.8, sc, fonts)
    assert img.size == (1080, 1920)
    t_mid = mock_ui.compute_mock_timing(0.8, 3.0, sc.params)
    lay = mock_ui.compute_state_rollback_layout(1080, 1920, sc.params)
    cur = mock_ui.compute_cursor_point(t_mid, lay["start_xy"], lay["target_xy"], lay["park_xy"], show_cursor=False)
    assert not cur.visible and cur.opacity == 0.0


def test_canonical_timing_vectors_match_tsx_contract():
    params = {"diagram_kind": "state_rollback", "click_at_rel": 1.5}
    t_press = mock_ui.compute_mock_timing(1.45, 3.0, params)
    assert round(t_press.click_at, 4) == 1.5
    assert round(t_press.move_start, 4) == 0.65
    assert round(t_press.press_start, 4) == 1.38
    assert t_press.is_hovered and t_press.is_pressed and not t_press.is_after
    assert t_press.transition_progress == 0.0

    t_flip = mock_ui.compute_mock_timing(1.64, 3.0, params)
    assert t_flip.is_after and t_flip.ripple_active
    assert 0.85 <= t_flip.transition_progress <= 0.90
    assert 0.55 <= t_flip.ripple_progress <= 0.65

    with pytest.raises(ValueError, match="Unsupported mock_ui diagram_kind"):
        tl, sc = _make_timeline({"diagram_kind": "unknown_kind"})
        mock_ui.draw_mock_ui(
            mock_ui.Image.new("RGB", (1080, 1920)), tl, 0.5, 3.0, sc.params, FontBank(), "#FFFFFF", "#2546D8"
        )
