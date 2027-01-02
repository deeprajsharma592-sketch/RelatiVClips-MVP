"""Offline tests for mobile-legible preview/export metric_cards variants."""
from __future__ import annotations

import numpy as np
import pytest

from backend.pipeline.unified_edit import metric_cards
from backend.pipeline.unified_edit.schema import ART_DIRECTION_PRESETS, Scene, UnifiedTimeline
from backend.pipeline.unified_edit.surfaces import FontBank


def _make_timeline(
    params: dict,
    *,
    preset: str = "minimal_editorial",
    duration: float = 4.0,
    width: int = 1080,
    height: int = 1920,
) -> tuple[UnifiedTimeline, Scene]:
    scene = Scene(
        id="metric_s1",
        primitive="concept_diagram",
        start=0.0,
        end=duration,
        params=params,
    )
    tl = UnifiedTimeline(
        title="Metric Cards Test",
        width=width,
        height=height,
        fps=30,
        duration=duration,
        art_direction=ART_DIRECTION_PRESETS[preset],
        scenes=[scene],
    )
    return tl, scene


def _base_provenance(**overrides) -> dict:
    data = {
        "evidence_kind": "illustrative",
        "workload": "Example 30s 1080p talking-head clip (synthetic)",
        "hardware": "Reference laptop CPU (synthetic)",
        "preset": "1080x1920 30fps preview",
    }
    data.update(overrides)
    return data


def _mean_abs_diff(a, b) -> float:
    return float(np.mean(np.abs(np.asarray(a, dtype=np.float32) - np.asarray(b, dtype=np.float32))))


def test_kind_detection_and_mandatory_benchmark_metadata():
    for kind in ("scoped_comparison", "LIVE_METER", "stacked_ab_payoff"):
        assert metric_cards.is_metric_card_kind(kind)
    assert not metric_cards.is_metric_card_kind("arc_flow")
    assert not metric_cards.is_metric_card_kind("state_rollback")

    valid_scoped = {
        "diagram_kind": "scoped_comparison",
        "scope": "Export stage",
        **_base_provenance(),
        "rows": [
            {
                "label": "Render time",
                "baseline_value": 12.0,
                "candidate_value": 8.0,
                "unit": "s",
                "better_direction": "lower",
            }
        ],
    }
    assert metric_cards.validate_metric_card_params("scoped_comparison", valid_scoped, 4.0) == []

    # Missing each required provenance field must fail validation explicitly.
    for missing_field in ("evidence_kind", "workload", "hardware", "preset"):
        bad = dict(valid_scoped)
        del bad[missing_field]
        errs = metric_cards.validate_metric_card_params("scoped_comparison", bad, 4.0)
        assert any(missing_field in e for e in errs), f"Expected error for missing {missing_field}: {errs}"

    # Placeholder labels and ambiguous evidence kinds must be rejected.
    for bad_ev in ("real", "estimated", "approx", "", "measured-ish"):
        bad = {**valid_scoped, "evidence_kind": bad_ev}
        assert metric_cards.validate_metric_card_params("scoped_comparison", bad, 4.0)

    for placeholder in ("", "   ", "TBD", "todo", "unknown", "N/A", "?", "placeholder", "example", "sample"):
        for field in ("workload", "hardware", "preset"):
            bad = {**valid_scoped, field: placeholder}
            errs = metric_cards.validate_metric_card_params("scoped_comparison", bad, 4.0)
            assert errs, f"Expected placeholder rejection for {field}={placeholder!r}"

    # Invalid row shapes, negative values for zero-baseline bars, >4 rows, both null.
    assert metric_cards.validate_metric_card_params(
        "scoped_comparison", {**valid_scoped, "rows": []}, 4.0
    )
    assert metric_cards.validate_metric_card_params(
        "scoped_comparison",
        {**valid_scoped, "rows": valid_scoped["rows"] * 5},
        4.0,
    )
    assert metric_cards.validate_metric_card_params(
        "scoped_comparison",
        {
            **valid_scoped,
            "rows": [{"label": "Bad", "scope": "Export", "baseline_value": -1.0, "candidate_value": 2.0}],
        },
        4.0,
    )
    assert metric_cards.validate_metric_card_params(
        "scoped_comparison",
        {
            **valid_scoped,
            "rows": [{"label": "Empty", "scope": "Export", "baseline_value": None, "candidate_value": None}],
        },
        4.0,
    )
    assert metric_cards.validate_metric_card_params(
        "scoped_comparison",
        {
            **valid_scoped,
            "scope": "",
            "rows": [{"label": "No scope", "baseline_value": 2.0, "candidate_value": 1.0}],
        },
        4.0,
    )


def test_numeric_formatting_and_honest_delta_derivation():
    assert metric_cards.format_metric_value(None, "s") == "N/A"
    assert metric_cards.format_metric_value(float("nan"), "s") == "N/A"
    assert metric_cards.format_metric_value(-0.0, "s") == "0 s"
    assert metric_cards.format_metric_value(4.2, "s") == "4.2 s"
    assert metric_cards.format_metric_value(75, "%") == "75%"
    assert metric_cards.format_metric_value(0.07, "$") == "$0.07"
    assert metric_cards.format_metric_value(1200, "ms") == "1,200 ms"

    # Unmeasured side never fabricates zero or percent speedup.
    d_un = metric_cards.compute_metric_delta(10.0, None, unit="s", better_direction="lower")
    assert d_un == {"text": "Unmeasured", "tone": "neutral", "diff": None, "pct": None, "ratio": None}

    # Lower-is-better time delta & ratio semantics.
    d_imp = metric_cards.compute_metric_delta(10.0, 5.0, unit="s", better_direction="lower")
    assert d_imp["tone"] == "improved" and d_imp["text"] == "−5 s"
    d_ratio_time = metric_cards.compute_metric_delta(10.0, 5.0, unit="s", better_direction="lower", delta_format="ratio")
    assert d_ratio_time["text"] == "2.00× faster"
    d_ratio_cost = metric_cards.compute_metric_delta(0.10, 0.05, unit="$", better_direction="lower", delta_format="ratio")
    assert d_ratio_cost["text"] == "2.00× lower"

    # Percentage-point delta prevents confusing % change vs pp.
    d_pp = metric_cards.compute_metric_delta(80.0, 92.0, unit="%", better_direction="higher")
    assert d_pp["tone"] == "improved" and d_pp["text"] == "+12 pp"

    # Regression clearly flagged.
    d_reg = metric_cards.compute_metric_delta(10.0, 14.0, unit="ms", better_direction="lower")
    assert d_reg["tone"] == "regressed" and d_reg["text"] == "+4 ms"

    # Zero baseline avoids division-by-zero in percent format.
    d_zero = metric_cards.compute_metric_delta(0.0, 5.0, unit="ms", better_direction="lower", delta_format="percent")
    assert d_zero["pct"] is None and d_zero["text"] == "+5 ms"


def test_contrast_guarantees_across_all_presets_and_surfaces():
    for preset_name, lock in ART_DIRECTION_PRESETS.items():
        for surface in ("primary", "paper", "dark"):
            mp = metric_cards.resolve_metric_palette(surface, lock.palette)
            assert metric_cards.contrast_ratio(mp.ink, mp.card_bg) >= 7.0, (preset_name, surface)
            assert metric_cards.contrast_ratio(mp.muted_ink, mp.card_bg) >= 4.8, (preset_name, surface)
            assert metric_cards.contrast_ratio(mp.accent_text, mp.card_bg) >= 4.5, (preset_name, surface)
            assert metric_cards.contrast_ratio(mp.accent_bar, mp.card_bg) >= 3.0, (preset_name, surface)
            assert metric_cards.contrast_ratio(mp.accent_fg, mp.accent_bar) >= 4.5, (preset_name, surface)
            assert metric_cards.contrast_ratio(mp.scope_fg, mp.scope_bg) >= 4.8, (preset_name, surface)

    assert metric_cards.contrast_ratio(metric_cards.MEASURED_FG, metric_cards.MEASURED_BG) >= 5.0
    assert metric_cards.contrast_ratio(metric_cards.ILLUSTRATIVE_FG, metric_cards.ILLUSTRATIVE_BG) >= 5.0
    assert metric_cards.contrast_ratio(metric_cards.REGRESSED_FG, metric_cards.REGRESSED_BG) >= 5.0


def test_live_meter_validation_progression_and_speed_disclosure():
    base = {
        "diagram_kind": "live_meter",
        "surface": "dark",
        "scope": "Export stage",
        "label": "Elapsed render time",
        "start_value": 0.0,
        "end_value": 4.0,
        "unit": "s",
        "meter_start_rel": 0.5,
        "meter_end_rel": 2.5,
        "playback_rate": 2.0,
        "target_value": 3.0,
        "target_label": "Target 3 s",
        "checkpoints": [{"value": 1.0, "label": "Prep"}, {"value": 3.0, "label": "Encode"}],
        **_base_provenance(evidence_kind="measured"),
    }
    assert metric_cards.validate_metric_card_params("live_meter", base, 4.0) == []

    # Missing benchmark metadata fails closed even in render_metric_card_scene.
    missing = {k: v for k, v in base.items() if k != "hardware"}
    assert metric_cards.validate_metric_card_params("live_meter", missing, 4.0)
    fonts = FontBank()
    tl_bad, sc_bad = _make_timeline(missing)
    with pytest.raises(ValueError, match="hardware"):
        metric_cards.render_metric_card_scene(tl_bad, 1.0, sc_bad, fonts)

    # Linear progression synced with meter window + explicit non-1x disclosure.
    st_pre = metric_cards.compute_live_meter_state(1080, 1920, 0.2, 4.0, base)
    st_mid = metric_cards.compute_live_meter_state(1080, 1920, 1.5, 4.0, base)
    st_end = metric_cards.compute_live_meter_state(1080, 1920, 3.0, 4.0, base)
    assert st_pre["current_value"] == pytest.approx(0.0)
    assert st_mid["current_value"] == pytest.approx(2.0)
    assert st_end["current_value"] == pytest.approx(4.0)
    assert st_mid["rate_warn"] is True and st_mid["rate_label"] == "2× SPEED"
    assert st_mid["checkpoints"][0]["reached"] is True
    assert st_mid["checkpoints"][1]["reached"] is False
    assert st_end["checkpoints"][1]["reached"] is True

    # Real-time 1x explicitly marked without warning tone.
    rt = {**base, "playback_rate": 1.0}
    assert metric_cards.compute_live_meter_state(1080, 1920, 1.5, 4.0, rt)["rate_label"] == "REAL-TIME 1×"
    assert metric_cards.compute_live_meter_state(1080, 1920, 1.5, 4.0, rt)["rate_warn"] is False

    # Rendered frames differ across time and are byte-for-byte deterministic.
    tl, sc = _make_timeline(base, duration=4.0)
    f_mid_1 = metric_cards.render_metric_card_scene(tl, 1.5, sc, fonts)
    f_mid_2 = metric_cards.render_metric_card_scene(tl, 1.5, sc, fonts)
    f_end = metric_cards.render_metric_card_scene(tl, 3.0, sc, fonts)
    assert f_mid_1.size == (1080, 1920)
    assert f_mid_1.tobytes() == f_mid_2.tobytes()
    assert _mean_abs_diff(f_mid_1, f_end) > 0.25


def test_stacked_ab_payoff_qualitative_vs_benchmark_enforcement():
    # Qualitative A/B without numeric values does NOT require benchmark hardware/workload.
    qual = {
        "diagram_kind": "stacked_ab_payoff",
        "surface": "primary",
        "scope": "Hook framing",
        "panel_a": {"label": "Raw cut", "title": "Starts with dead air"},
        "panel_b": {"label": "Edited cut", "title": "Opens on the payoff"},
        "payoff_label": "Tighter opening",
    }
    assert metric_cards.validate_metric_card_params("stacked_ab_payoff", qual, 4.0) == []

    # Numeric A/B automatically enforces benchmark metadata!
    num_missing = {
        "diagram_kind": "stacked_ab_payoff",
        "scope": "Export stage",
        "panel_a": {"label": "Before", "title": "Full render", "value": 18.0, "unit": "s"},
        "panel_b": {"label": "After", "title": "Pickup splice", "value": 6.0, "unit": "s"},
        "better_direction": "lower",
    }
    errs = metric_cards.validate_metric_card_params("stacked_ab_payoff", num_missing, 4.0)
    assert any("workload" in e for e in errs)
    assert any("hardware" in e for e in errs)
    assert any("preset" in e for e in errs)
    assert any("evidence_kind" in e for e in errs)

    num_valid = {**num_missing, **_base_provenance(evidence_kind="illustrative")}
    assert metric_cards.validate_metric_card_params("stacked_ab_payoff", num_valid, 4.0) == []

    # Derived payoff pill and staggered panel reveal.
    st_early = metric_cards.compute_stacked_ab_payoff_state(1080, 1920, 0.2, 4.0, num_valid)
    st_late = metric_cards.compute_stacked_ab_payoff_state(1080, 1920, 2.0, 4.0, num_valid)
    assert st_early["panel_a"]["visible"] is True
    assert st_early["panel_b"]["visible"] is False
    assert st_late["panel_b"]["visible"] is True
    assert st_late["payoff_label"] == "−12 s"
    assert st_late["payoff_tone"] == "improved"

    # Vertical stack: panel B sits strictly below panel A and connector.
    assert st_late["panel_b"]["y0"] >= st_late["panel_a"]["y0"] + st_late["panel_a"]["h"] + st_late["connector"]["h"] - 1e-6

    fonts = FontBank()
    tl, sc = _make_timeline(num_valid, duration=4.0)
    f_early = metric_cards.render_metric_card_scene(tl, 0.2, sc, fonts)
    f_late = metric_cards.render_metric_card_scene(tl, 2.0, sc, fonts)
    f_late_2 = metric_cards.render_metric_card_scene(tl, 2.0, sc, fonts)
    assert f_late.tobytes() == f_late_2.tobytes()
    assert _mean_abs_diff(f_early, f_late) > 1.0


def test_scoped_comparison_renders_unmeasured_honestly_and_stays_in_safe_zone():
    params = {
        "diagram_kind": "scoped_comparison",
        "surface": "paper",
        "scope": "Pipeline run",
        "title": "Before vs after",
        "baseline_label": "v1 baseline",
        "candidate_label": "v2 candidate",
        "source_note": "Illustrative schema demo",
        **_base_provenance(evidence_kind="illustrative"),
        "rows": [
            {
                "label": "Plan stage",
                "scope": "LLM only",
                "baseline_value": 10.0,
                "candidate_value": 7.5,
                "unit": "s",
                "better_direction": "lower",
            },
            {
                "label": "Export stage",
                "scope": "FFmpeg only",
                "baseline_value": 24.0,
                "candidate_value": 16.0,
                "unit": "s",
                "better_direction": "lower",
            },
            {
                "label": "Cold start",
                "scope": "First run",
                "baseline_value": 4.2,
                "candidate_value": None,
                "unit": "s",
                "better_direction": "lower",
            },
            {
                "label": "Zero drops",
                "scope": "Frame check",
                "baseline_value": 0.0,
                "candidate_value": 0.0,
                "unit": "",
                "better_direction": "lower",
            },
        ],
    }
    assert metric_cards.validate_metric_card_params("scoped_comparison", params, 4.0) == []

    st = metric_cards.compute_scoped_comparison_state(1080, 1920, 2.5, 4.0, params)
    # Entire 4-row card with provenance stays cleanly inside mobile Reels safe band.
    assert st["frame"]["y0"] >= 620
    assert st["frame"]["y1"] <= 1560
    # Unmeasured candidate stays N/A with None bar fraction (never zero!).
    assert st["rows"][2]["candidate_text"] == "N/A"
    assert st["rows"][2]["candidate_frac"] is None
    assert st["rows"][2]["delta"]["text"] == "Unmeasured"

    fonts = FontBank()
    tl, sc = _make_timeline(params, preset="warm_documentary", duration=4.0)
    im1 = metric_cards.render_metric_card_scene(tl, 2.5, sc, fonts)
    im2 = metric_cards.render_metric_card_scene(tl, 2.5, sc, fonts)
    assert im1.size == (1080, 1920)
    assert im1.tobytes() == im2.tobytes()
    # Non-default dimensions scale proportionally without error.
    tl_small, sc_small = _make_timeline(params, width=540, height=960, duration=4.0)
    im_small = metric_cards.render_metric_card_scene(tl_small, 2.5, sc_small, fonts)
    assert im_small.size == (540, 960)


def test_devanagari_and_hinglish_text_renders_cleanly():
    params = {
        "diagram_kind": "stacked_ab_payoff",
        "surface": "dark",
        "scope": "ऑडियो चेक",
        "panel_a": {"label": "पहले", "title": "धीमी शुरुआत", "detail": "Viewer waits too long"},
        "panel_b": {"label": "अब", "title": "सीधा payoff", "detail": "Crisp hook in 1 second"},
        "payoff_label": "तेज़ शुरुआत",
    }
    assert metric_cards.validate_metric_card_params("stacked_ab_payoff", params, 4.0) == []
    tl, sc = _make_timeline(params, duration=4.0)
    fonts = FontBank()
    im = metric_cards.render_metric_card_scene(tl, 2.0, sc, fonts)
    assert im.size == (1080, 1920)
