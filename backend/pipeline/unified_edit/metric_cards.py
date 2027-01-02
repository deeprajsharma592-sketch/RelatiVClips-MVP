"""Deterministic, mobile-legible preview/export metric cards for concept_diagram.

Three reusable variants sized for 1080x1920 vertical video (viewed at ~1/3 phone
scale) and mirrored 1:1 in `frontend-next/src/app/edit/talking-head/MetricCards.tsx`:

  - ``scoped_comparison``: Scope-labeled baseline vs candidate metric rows with
    zero-baseline proportional bars, derived deltas, and explicit provenance.
  - ``live_meter``: Timed live meter synchronized to the video clock with exact
    elapsed/target readout, optional checkpoints, and playback-rate disclosure.
  - ``stacked_ab_payoff``: Full-width vertical A/B payoff stack (top A baseline,
    center delta/payoff pill, bottom B payoff) built for narrow phone screens.

Honesty invariant: benchmark cards strictly require explicit ``workload``,
``hardware``, ``preset``, and ``evidence_kind`` (``"measured"`` or
``"illustrative"``). This module never invents data, placeholder metrics, or
silent provenance defaults; missing/invalid inputs fail validation explicitly.
"""
from __future__ import annotations

from dataclasses import dataclass
import functools
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .schema import Palette, Scene, UnifiedTimeline
from .surfaces import (
    FontBank,
    clamp01,
    draw_centered_text,
    ease_out_cubic,
    fit_text_block,
    hex_to_rgb,
    make_textured_surface,
    surface_colors,
)

METRIC_CARD_DIAGRAM_KINDS = frozenset({
    "scoped_comparison",
    "live_meter",
    "stacked_ab_payoff",
})
VALID_EVIDENCE_KINDS = frozenset({"measured", "illustrative"})
VALID_BETTER_DIRECTIONS = frozenset({"lower", "higher", "neutral"})
VALID_METER_MODES = frozenset({"elapsed", "target_bar"})
VALID_DELTA_FORMATS = frozenset({"auto", "percent", "absolute", "ratio"})

_TIME_UNITS = frozenset({"s", "sec", "secs", "second", "seconds", "ms", "min", "mins", "hr", "hrs"})
_ATTACH_SUFFIX_UNITS = frozenset({"%", "×", "x", "°"})
_CURRENCY_PREFIX_UNITS = frozenset({"$", "€", "£", "₹"})
_PLACEHOLDER_STRINGS = frozenset({
    "tbd",
    "todo",
    "unknown",
    "n/a",
    "na",
    "none",
    "null",
    "?",
    "-",
    "--",
    "...",
    "placeholder",
    "example",
    "sample",
})

# Logical canvas baseline (scaled proportionally if timeline dimensions differ).
BASE_W = 1080.0
BASE_H = 1920.0
CARD_W = 936.0
CHROME_H = 88.0
LEGEND_H = 54.0
PROV_H = 128.0
DEFAULT_SCOPED_Y_NORM = 0.575
DEFAULT_METER_Y_NORM = 0.575
DEFAULT_AB_Y_NORM = 0.580

# Shared semantic colors (WCAG contrast verified in unit tests).
WHITE = "#FFFFFF"
DARK_INK = "#141519"
MUTED_SLATE = "#475569"
LIGHT_SLATE = "#64748B"
TRACK_BG = "#E2E8F0"
HAIRLINE_LIGHT = "#CBD5E1"

MEASURED_FG = "#166534"
MEASURED_BG = "#DCFCE7"
MEASURED_BORDER = "#15803D"

ILLUSTRATIVE_FG = "#92400E"
ILLUSTRATIVE_BG = "#FEF3C7"
ILLUSTRATIVE_BORDER = "#D97706"

REGRESSED_FG = "#991B1B"
REGRESSED_BG = "#FEE2E2"
REGRESSED_BORDER = "#DC2626"

NEUTRAL_FG = "#334155"
NEUTRAL_BG = "#E2E8F0"
NEUTRAL_BORDER = "#94A3B8"

SCOPE_BG = "#EEF2FF"
SCOPE_FG = "#1E3A8A"
SCOPE_BORDER = "#C7D2FE"


def is_metric_card_kind(diagram_kind: str) -> bool:
    """Return True if diagram_kind is handled by this module."""
    return str(diagram_kind).strip().lower() in METRIC_CARD_DIAGRAM_KINDS


# ---------------------------------------------------------------------------
# Color & contrast helpers (mirrored in MetricCards.tsx)
# ---------------------------------------------------------------------------


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def _mix_hex(hex_a: str, hex_b: str, t: float) -> str:
    w = clamp01(t)
    a = hex_to_rgb(hex_a)
    b = hex_to_rgb(hex_b)
    return _rgb_to_hex((
        int(round(a[0] + (b[0] - a[0]) * w)),
        int(round(a[1] + (b[1] - a[1]) * w)),
        int(round(a[2] + (b[2] - a[2]) * w)),
    ))


def _linear_channel(val: int) -> float:
    c = val / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    return 0.2126 * _linear_channel(r) + 0.7152 * _linear_channel(g) + 0.0722 * _linear_channel(b)


def contrast_ratio(hex_a: str, hex_b: str) -> float:
    la = relative_luminance(hex_a)
    lb = relative_luminance(hex_b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def pick_readable_text(bg_hex: str, dark_hex: str = DARK_INK, light_hex: str = WHITE) -> str:
    """Choose dark or light text with stronger WCAG contrast against bg_hex."""
    return dark_hex if contrast_ratio(bg_hex, dark_hex) >= contrast_ratio(bg_hex, light_hex) else light_hex


def _ensure_contrast_against(
    fg_hex: str,
    bg_hex: str,
    min_ratio: float,
    fallback_hex: str = DARK_INK,
) -> str:
    if contrast_ratio(fg_hex, bg_hex) >= min_ratio:
        return fg_hex
    target = fallback_hex if contrast_ratio(fallback_hex, bg_hex) >= contrast_ratio(WHITE, bg_hex) else WHITE
    for step in range(1, 21):
        cand = _mix_hex(fg_hex, target, step / 20.0)
        if contrast_ratio(cand, bg_hex) >= min_ratio:
            return cand
    return target


@dataclass(frozen=True)
class MetricPalette:
    surface_bg: str
    card_bg: str
    chrome_bg: str
    subcard_bg: str
    footer_bg: str
    card_border: str
    hairline: str
    ink: str
    muted_ink: str
    accent_bar: str
    accent_text: str
    accent_fg: str
    baseline_bar: str
    track_bg: str
    highlight_bg: str
    highlight_border: str
    scope_bg: str
    scope_fg: str
    scope_border: str


def resolve_metric_palette(
    surface_key: str,
    pal: Palette,
    accent_override: Optional[str] = None,
) -> MetricPalette:
    """Resolve a contrast-guaranteed palette for any ArtDirectionLock preset & surface."""
    bg_hex, _, default_accent = surface_colors(surface_key, pal)
    raw_accent = accent_override or default_accent

    is_paper = surface_key.strip().lower() == "paper"
    card_bg = WHITE if is_paper else _mix_hex(pal.paper, WHITE, 0.72)
    chrome_bg = _mix_hex(pal.paper, card_bg, 0.45) if not is_paper else "#F4F1EA"
    subcard_bg = _mix_hex(card_bg, "#F1F5F9", 0.55)
    footer_bg = _mix_hex(pal.paper, "#E2E8F0", 0.42) if not is_paper else "#F8FAFC"
    card_border = HAIRLINE_LIGHT if is_paper else _mix_hex(pal.muted_text, pal.ink, 0.25)
    hairline = _mix_hex(card_bg, "#94A3B8", 0.38)
    ink = _ensure_contrast_against(pal.ink, card_bg, 7.0, DARK_INK)
    muted_ink = _ensure_contrast_against(MUTED_SLATE, card_bg, 5.2, DARK_INK)

    accent_bar = _ensure_contrast_against(raw_accent, card_bg, 3.2, pal.primary)
    accent_text = _ensure_contrast_against(raw_accent, card_bg, 4.8, pal.primary)
    accent_fg = pick_readable_text(accent_bar, DARK_INK, WHITE)

    highlight_bg = _mix_hex(accent_bar, WHITE, 0.91)
    highlight_border = accent_bar

    scope_bg = _mix_hex(pal.primary, WHITE, 0.90)
    scope_fg = _ensure_contrast_against(pal.primary, scope_bg, 5.2, SCOPE_FG)
    scope_border = _mix_hex(pal.primary, WHITE, 0.72)

    return MetricPalette(
        surface_bg=bg_hex,
        card_bg=card_bg,
        chrome_bg=chrome_bg,
        subcard_bg=subcard_bg,
        footer_bg=footer_bg,
        card_border=card_border,
        hairline=hairline,
        ink=ink,
        muted_ink=muted_ink,
        accent_bar=accent_bar,
        accent_text=accent_text,
        accent_fg=accent_fg,
        baseline_bar=LIGHT_SLATE,
        track_bg=TRACK_BG,
        highlight_bg=highlight_bg,
        highlight_border=highlight_border,
        scope_bg=scope_bg,
        scope_fg=scope_fg,
        scope_border=scope_border,
    )


# ---------------------------------------------------------------------------
# Strict validation (never invent data or provenance defaults!)
# ---------------------------------------------------------------------------


def _is_finite_number(val: Any) -> bool:
    return not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(float(val))


def _is_real_label(val: Any) -> bool:
    if not isinstance(val, str):
        return False
    stripped = val.strip()
    if not stripped:
        return False
    return stripped.casefold() not in _PLACEHOLDER_STRINGS


def _is_benchmark_required(diagram_kind: str, params: Mapping[str, Any]) -> bool:
    if "is_benchmark" in params:
        return bool(params["is_benchmark"])
    if diagram_kind in ("scoped_comparison", "live_meter"):
        return True
    # stacked_ab_payoff defaults to benchmark-enforced whenever numeric metrics are supplied.
    if params.get("delta_value") is not None:
        return True
    for key in ("panel_a", "panel_b"):
        panel = params.get(key)
        if isinstance(panel, Mapping) and panel.get("value") is not None:
            return True
    return False


def validate_benchmark_metadata(
    params: Mapping[str, Any],
    *,
    required: bool = True,
) -> List[str]:
    """Validate mandatory workload, hardware, preset, and evidence_kind labels."""
    errors: List[str] = []

    raw_ev = params.get("evidence_kind")
    if raw_ev is None or (isinstance(raw_ev, str) and not raw_ev.strip()):
        if required:
            errors.append("evidence_kind is required ('measured' or 'illustrative')")
    else:
        ev = str(raw_ev).strip().lower()
        if ev not in VALID_EVIDENCE_KINDS:
            errors.append(f"evidence_kind must be 'measured' or 'illustrative', got {raw_ev!r}")

    for field in ("workload", "hardware", "preset"):
        raw = params.get(field)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            if required:
                errors.append(f"{field} is required for benchmark numbers")
        elif not _is_real_label(raw):
            errors.append(f"{field} must be a concrete non-placeholder label, got {raw!r}")

    return errors


def _validate_decimals(val: Any, label: str, errors: List[str]) -> None:
    if val is None:
        return
    if isinstance(val, bool) or not isinstance(val, int) or not (0 <= val <= 3):
        errors.append(f"{label} must be an integer in [0, 3], got {val!r}")


def _validate_reveal_pair(times: Any, duration_sec: float, errors: List[str], count: int) -> None:
    if (
        not isinstance(times, (list, tuple))
        or len(times) != count
        or not all(_is_finite_number(t) and 0.0 <= float(t) < float(duration_sec) for t in times)
        or [float(t) for t in times] != sorted(float(t) for t in times)
    ):
        errors.append(
            f"reveal_sec must be {count} sorted finite timestamps in [0, {duration_sec})"
        )


def validate_metric_card_params(
    diagram_kind: str,
    params: Mapping[str, Any],
    duration_sec: float,
) -> List[str]:
    """Validate metric card params without mutating input or inventing defaults."""
    errors: List[str] = []
    dkind = str(diagram_kind).strip().lower()
    if dkind not in METRIC_CARD_DIAGRAM_KINDS:
        return [f"Unknown metric_cards diagram_kind: {diagram_kind!r}"]

    if not _is_finite_number(duration_sec) or float(duration_sec) <= 0.0:
        errors.append(f"scene duration_sec must be > 0, got {duration_sec!r}")
        return errors

    if "is_benchmark" in params and not isinstance(params["is_benchmark"], bool):
        errors.append("is_benchmark must be a boolean")

    if "diagram_y_norm" in params:
        y_val = params["diagram_y_norm"]
        if not _is_finite_number(y_val):
            errors.append("diagram_y_norm must be a finite number")
        elif not (0.40 <= float(y_val) <= 0.72):
            errors.append(f"diagram_y_norm out of safe range [0.40, 0.72]: {y_val}")

    if "better_direction" in params:
        bd = str(params["better_direction"]).strip().lower()
        if bd not in VALID_BETTER_DIRECTIONS:
            errors.append(f"Invalid better_direction: {params['better_direction']!r}")

    req_bench = _is_benchmark_required(dkind, params)
    errors.extend(validate_benchmark_metadata(params, required=req_bench))

    if dkind == "scoped_comparison":
        rows = params.get("rows")
        if not isinstance(rows, (list, tuple)) or len(rows) == 0:
            errors.append("scoped_comparison requires non-empty rows list (1 to 4 rows)")
            return errors
        if len(rows) > 4:
            errors.append(f"scoped_comparison supports at most 4 mobile-legible rows, got {len(rows)}")
        top_scope = params.get("scope")
        has_top_scope = _is_real_label(top_scope)
        for idx, row in enumerate(rows):
            if not isinstance(row, Mapping):
                errors.append(f"rows[{idx}] must be an object")
                continue
            if not _is_real_label(row.get("label")):
                errors.append(f"rows[{idx}].label is required")
            row_scope = row.get("scope")
            if not _is_real_label(row_scope) and not has_top_scope:
                errors.append(f"rows[{idx}].scope (or top-level scope) is required")
            bval = row.get("baseline_value")
            cval = row.get("candidate_value")
            if bval is not None and not _is_finite_number(bval):
                errors.append(f"rows[{idx}].baseline_value must be a finite number or null")
            if cval is not None and not _is_finite_number(cval):
                errors.append(f"rows[{idx}].candidate_value must be a finite number or null")
            if bval is None and cval is None:
                errors.append(f"rows[{idx}] requires at least one numeric baseline_value or candidate_value")
            allow_neg = bool(row.get("allow_negative", False))
            if not allow_neg:
                if _is_finite_number(bval) and float(bval) < 0.0:
                    errors.append(f"rows[{idx}].baseline_value must be >= 0 for zero-baseline bars")
                if _is_finite_number(cval) and float(cval) < 0.0:
                    errors.append(f"rows[{idx}].candidate_value must be >= 0 for zero-baseline bars")
            if "bar_max" in row and row["bar_max"] is not None:
                bm = row["bar_max"]
                if not _is_finite_number(bm) or float(bm) <= 0.0:
                    errors.append(f"rows[{idx}].bar_max must be > 0")
            if "better_direction" in row:
                rbd = str(row["better_direction"]).strip().lower()
                if rbd not in VALID_BETTER_DIRECTIONS:
                    errors.append(f"rows[{idx}].better_direction invalid: {row['better_direction']!r}")
            if "delta_format" in row:
                dfmt = str(row["delta_format"]).strip().lower()
                if dfmt not in VALID_DELTA_FORMATS:
                    errors.append(f"rows[{idx}].delta_format invalid: {row['delta_format']!r}")
            _validate_decimals(row.get("decimals"), f"rows[{idx}].decimals", errors)
        if "reveal_sec" in params and params["reveal_sec"] is not None:
            _validate_reveal_pair(params["reveal_sec"], float(duration_sec), errors, len(rows))

    elif dkind == "live_meter":
        if not _is_real_label(params.get("label")):
            errors.append("live_meter requires a non-empty label")
        if not _is_real_label(params.get("scope")):
            errors.append("live_meter requires a non-empty scope")
        if not _is_finite_number(params.get("end_value")):
            errors.append("live_meter requires a finite numeric end_value")
        start_v = params.get("start_value", 0.0)
        if not _is_finite_number(start_v):
            errors.append("live_meter start_value must be a finite number")
        mode = str(params.get("meter_mode", "elapsed")).strip().lower()
        if mode not in VALID_METER_MODES:
            errors.append(f"live_meter invalid meter_mode: {mode!r}")
        if "max_value" in params and params["max_value"] is not None:
            mv = params["max_value"]
            if not _is_finite_number(mv) or float(mv) <= 0.0:
                errors.append("live_meter max_value must be > 0")
        if "target_value" in params and params["target_value"] is not None:
            tv = params["target_value"]
            if not _is_finite_number(tv) or float(tv) < 0.0:
                errors.append("live_meter target_value must be a finite number >= 0")
        if "playback_rate" in params and params["playback_rate"] is not None:
            pr = params["playback_rate"]
            if not _is_finite_number(pr) or float(pr) <= 0.0:
                errors.append("live_meter playback_rate must be > 0")
        ms = params.get("meter_start_rel", 0.15)
        me = params.get("meter_end_rel", min(float(duration_sec) * 0.78, max(0.35, float(duration_sec) - 0.35)))
        if not _is_finite_number(ms) or float(ms) < 0.0 or float(ms) >= float(duration_sec):
            errors.append("live_meter meter_start_rel must satisfy 0 <= meter_start_rel < duration_sec")
        if not _is_finite_number(me) or float(me) <= float(ms if _is_finite_number(ms) else 0.0) or float(me) > float(duration_sec):
            errors.append("live_meter meter_end_rel must satisfy meter_start_rel < meter_end_rel <= duration_sec")
        _validate_decimals(params.get("decimals"), "decimals", errors)
        checkpoints = params.get("checkpoints")
        if checkpoints is not None:
            if not isinstance(checkpoints, (list, tuple)) or len(checkpoints) > 4:
                errors.append("live_meter checkpoints must be a list of at most 4 items")
            else:
                for i, cp in enumerate(checkpoints):
                    if not isinstance(cp, Mapping) or not _is_finite_number(cp.get("value")) or not _is_real_label(cp.get("label")):
                        errors.append(f"checkpoints[{i}] requires numeric value and non-empty label")

    elif dkind == "stacked_ab_payoff":
        for pkey in ("panel_a", "panel_b"):
            panel = params.get(pkey)
            if not isinstance(panel, Mapping):
                errors.append(f"stacked_ab_payoff requires object {pkey}")
                continue
            if not _is_real_label(panel.get("title")):
                errors.append(f"{pkey}.title is required")
            if panel.get("value") is not None and not _is_finite_number(panel.get("value")):
                errors.append(f"{pkey}.value must be a finite number or null")
            _validate_decimals(panel.get("decimals"), f"{pkey}.decimals", errors)
        if params.get("delta_value") is not None and not _is_finite_number(params.get("delta_value")):
            errors.append("delta_value must be a finite number or null")
        if req_bench and not _is_real_label(params.get("scope")):
            pa_scope = params.get("panel_a", {}).get("scope") if isinstance(params.get("panel_a"), Mapping) else None
            pb_scope = params.get("panel_b", {}).get("scope") if isinstance(params.get("panel_b"), Mapping) else None
            if not (_is_real_label(pa_scope) or _is_real_label(pb_scope)):
                errors.append("stacked_ab_payoff with benchmark numbers requires a non-empty scope")
        if "reveal_sec" in params and params["reveal_sec"] is not None:
            _validate_reveal_pair(params["reveal_sec"], float(duration_sec), errors, 2)

    return errors


# ---------------------------------------------------------------------------
# Formatting & delta helpers (mirrored 1:1 in MetricCards.tsx)
# ---------------------------------------------------------------------------


def _infer_decimals(value: float, unit: str, explicit: Optional[int]) -> int:
    if explicit is not None:
        return max(0, min(3, int(explicit)))
    if abs(value - round(value)) < 1e-9:
        return 0
    if unit in _CURRENCY_PREFIX_UNITS or unit.upper() == "USD":
        return 2
    return 1


def format_metric_value(
    value: Optional[float],
    unit: str = "",
    decimals: Optional[int] = None,
) -> str:
    """Format a numeric metric honestly without inventing values for None/NaN."""
    if value is None or not _is_finite_number(value):
        return "N/A"
    num = float(value)
    if abs(num) < 1e-9:
        num = 0.0
    u = str(unit or "").strip()
    d = _infer_decimals(num, u, decimals)
    if abs(round(num, d)) < 1e-9:
        num = 0.0
    formatted = f"{num:,.{d}f}"
    if not u:
        return formatted
    if u in _CURRENCY_PREFIX_UNITS:
        if formatted.startswith("-"):
            return f"−{u}{formatted[1:]}"
        return f"{u}{formatted}"
    if formatted.startswith("-"):
        formatted = f"−{formatted[1:]}"
    if u in _ATTACH_SUFFIX_UNITS:
        return f"{formatted}{u}"
    return f"{formatted} {u}"


def _signed_abs_delta(diff: float, unit: str, decimals: Optional[int]) -> str:
    sign = "+" if diff > 0 else ("−" if diff < 0 else "")
    u = str(unit or "").strip()
    if u == "%":
        d = _infer_decimals(abs(diff), "", decimals)
        return f"{sign}{abs(diff):,.{d}f} pp"
    mag = format_metric_value(abs(diff), u, decimals)
    return f"{sign}{mag}"


def compute_metric_delta(
    baseline: Optional[float],
    candidate: Optional[float],
    *,
    unit: str = "",
    better_direction: str = "neutral",
    decimals: Optional[int] = None,
    delta_format: str = "auto",
) -> Dict[str, Any]:
    """Derive delta text and polarity strictly from supplied baseline & candidate."""
    if baseline is None or candidate is None or not _is_finite_number(baseline) or not _is_finite_number(candidate):
        return {
            "text": "Unmeasured",
            "tone": "neutral",
            "diff": None,
            "pct": None,
            "ratio": None,
        }

    b = float(baseline)
    c = float(candidate)
    diff = c - b
    if abs(diff) < 1e-9:
        diff = 0.0
    direction = str(better_direction or "neutral").strip().lower()
    if diff == 0.0 or direction == "neutral":
        tone = "neutral"
    elif direction == "lower":
        tone = "improved" if diff < 0.0 else "regressed"
    else:
        tone = "improved" if diff > 0.0 else "regressed"

    pct: Optional[float] = ((c - b) / b * 100.0) if abs(b) > 1e-9 else None
    ratio: Optional[float] = (c / b) if (b > 0.0 and c > 0.0) else None
    fmt = str(delta_format or "auto").strip().lower()
    u = str(unit or "").strip()

    if diff == 0.0:
        text = "No change"
    elif fmt == "ratio" and b > 0.0 and c > 0.0:
        is_time = u.casefold() in _TIME_UNITS
        if direction == "lower" and c < b:
            text = f"{b / c:.2f}× {'faster' if is_time else 'lower'}"
        elif direction == "lower" and c > b:
            text = f"{c / b:.2f}× {'slower' if is_time else 'higher'}"
        elif direction == "higher" and c > b:
            text = f"{c / b:.2f}× higher"
        elif direction == "higher" and c < b:
            text = f"{b / c:.2f}× lower"
        else:
            text = f"{c / b:.2f}×"
    elif fmt == "percent" and pct is not None:
        pd = 0 if abs(pct) >= 10.0 or abs(pct - round(pct)) < 1e-6 else 1
        sign = "+" if pct > 0 else "−"
        text = f"{sign}{abs(pct):.{pd}f}%"
    else:
        text = _signed_abs_delta(diff, u, decimals)

    return {
        "text": text,
        "tone": tone,
        "diff": diff,
        "pct": pct,
        "ratio": ratio,
    }


def _delta_colors(tone: str) -> Tuple[str, str, str]:
    """Return (bg_hex, fg_hex, border_hex) for delta tone."""
    if tone == "improved":
        return (MEASURED_BG, MEASURED_FG, MEASURED_BORDER)
    if tone == "regressed":
        return (REGRESSED_BG, REGRESSED_FG, REGRESSED_BORDER)
    return (NEUTRAL_BG, NEUTRAL_FG, NEUTRAL_BORDER)


def _evidence_colors(evidence_kind: Optional[str]) -> Optional[Tuple[str, str, str, str]]:
    """Return (label, bg_hex, fg_hex, border_hex) for evidence badge."""
    if not evidence_kind:
        return None
    ev = str(evidence_kind).strip().lower()
    if ev == "measured":
        return ("MEASURED", MEASURED_BG, MEASURED_FG, MEASURED_BORDER)
    if ev == "illustrative":
        return ("ILLUSTRATIVE", ILLUSTRATIVE_BG, ILLUSTRATIVE_FG, ILLUSTRATIVE_BORDER)
    return None


def _provenance_fields(params: Mapping[str, Any]) -> List[Tuple[str, str]]:
    fields: List[Tuple[str, str]] = []
    for key, label in (("workload", "WORKLOAD"), ("hardware", "HARDWARE"), ("preset", "PRESET")):
        raw = params.get(key)
        if _is_real_label(raw):
            fields.append((label, str(raw).strip()))
    return fields


# ---------------------------------------------------------------------------
# Pure layout & animation state calculators (mirrored 1:1 in MetricCards.tsx)
# ---------------------------------------------------------------------------


def _card_frame(width: float, height: float, card_h_base: float, y_norm: float) -> Dict[str, float]:
    s = min(width / BASE_W, height / BASE_H)
    cw = CARD_W * s
    ch = card_h_base * s
    x0 = (width - cw) / 2.0
    cy = height * y_norm
    y0 = max(24.0 * s, min(height - ch - 24.0 * s, cy - ch / 2.0))
    return {"s": s, "x0": x0, "y0": y0, "x1": x0 + cw, "y1": y0 + ch, "w": cw, "h": ch}


def compute_scoped_comparison_state(
    width: float,
    height: float,
    rel: float,
    dur: float,
    params: Mapping[str, Any],
) -> Dict[str, Any]:
    """Compute exact geometry, values, deltas, and reveal states for scoped_comparison."""
    rows_raw = list(params.get("rows") or [])
    n_rows = max(1, min(4, len(rows_raw)))
    prov = _provenance_fields(params)
    has_prov = len(prov) > 0

    row_h_base = {1: 186.0, 2: 164.0, 3: 142.0, 4: 122.0}[n_rows]
    pad_y_base = 16.0
    gap_base = 14.0
    prov_h_base = PROV_H if has_prov else 0.0
    card_h_base = CHROME_H + LEGEND_H + pad_y_base * 2 + n_rows * row_h_base + max(0, n_rows - 1) * gap_base + prov_h_base
    y_norm = float(params.get("diagram_y_norm", DEFAULT_SCOPED_Y_NORM))
    frame = _card_frame(width, height, card_h_base, y_norm)
    s = frame["s"]

    safe_dur = max(0.05, float(dur))
    safe_rel = max(0.0, float(rel))
    raw_reveals = params.get("reveal_sec")
    if isinstance(raw_reveals, (list, tuple)) and len(raw_reveals) == len(rows_raw):
        reveals = [float(t) for t in raw_reveals]
    else:
        step = min(0.32, (safe_dur * 0.42) / max(1, n_rows))
        reveals = [round(0.06 + i * step, 4) for i in range(n_rows)]

    top_scope = str(params.get("scope") or "").strip()
    top_better = str(params.get("better_direction") or "neutral").strip().lower()
    rows: List[Dict[str, Any]] = []
    for idx, raw in enumerate(rows_raw[:4]):
        appear_at = reveals[idx]
        visible = safe_rel >= appear_at
        anim_prog = ease_out_cubic((safe_rel - appear_at) / 0.42) if visible else 0.0
        unit = str(raw.get("unit") or "").strip()
        decimals = raw.get("decimals")
        better = str(raw.get("better_direction") or top_better).strip().lower()
        dfmt = str(raw.get("delta_format") or "auto").strip().lower()
        bval = float(raw["baseline_value"]) if _is_finite_number(raw.get("baseline_value")) else None
        cval = float(raw["candidate_value"]) if _is_finite_number(raw.get("candidate_value")) else None
        vals = [v for v in (bval, cval) if v is not None]
        explicit_max = float(raw["bar_max"]) if _is_finite_number(raw.get("bar_max")) else None
        axis_max = explicit_max if (explicit_max is not None and explicit_max > 0.0) else (max(vals) if vals else 1.0)
        if axis_max <= 0.0:
            axis_max = 1.0
        b_frac = clamp01((bval / axis_max) * anim_prog) if bval is not None else None
        c_frac = clamp01((cval / axis_max) * anim_prog) if cval is not None else None
        delta = compute_metric_delta(
            bval,
            cval,
            unit=unit,
            better_direction=better,
            decimals=decimals,
            delta_format=dfmt,
        )
        rows.append({
            "index": idx,
            "label": str(raw.get("label") or "").strip(),
            "scope": str(raw.get("scope") or top_scope).strip(),
            "baseline_value": bval,
            "candidate_value": cval,
            "baseline_text": format_metric_value(bval, unit, decimals) if bval is not None else "N/A",
            "candidate_text": format_metric_value(cval, unit, decimals) if cval is not None else "N/A",
            "baseline_frac": b_frac,
            "candidate_frac": c_frac,
            "delta": delta,
            "visible": visible,
            "progress": anim_prog,
            "slide_px": int(round(18.0 * s * (1.0 - anim_prog))),
            "y0": frame["y0"] + (CHROME_H + LEGEND_H + pad_y_base + idx * (row_h_base + gap_base)) * s,
            "h": row_h_base * s,
        })

    return {
        "frame": frame,
        "chrome_h": CHROME_H * s,
        "legend_h": LEGEND_H * s,
        "footer_h": prov_h_base * s,
        "title": str(params.get("title") or "").strip(),
        "scope": top_scope,
        "evidence_kind": str(params.get("evidence_kind") or "").strip().lower() or None,
        "baseline_label": str(params.get("baseline_label") or "BEFORE").strip().upper(),
        "candidate_label": str(params.get("candidate_label") or "AFTER").strip().upper(),
        "provenance": prov,
        "rows": rows,
        "source_note": str(params.get("source_note") or "").strip(),
    }


def compute_live_meter_state(
    width: float,
    height: float,
    rel: float,
    dur: float,
    params: Mapping[str, Any],
) -> Dict[str, Any]:
    """Compute exact progress, numeric readout, ticks, and timing disclosure for live_meter."""
    prov = _provenance_fields(params)
    has_prov = len(prov) > 0
    body_h_base = 428.0
    prov_h_base = PROV_H if has_prov else 0.0
    card_h_base = CHROME_H + body_h_base + prov_h_base
    y_norm = float(params.get("diagram_y_norm", DEFAULT_METER_Y_NORM))
    frame = _card_frame(width, height, card_h_base, y_norm)
    s = frame["s"]

    safe_dur = max(0.05, float(dur))
    safe_rel = max(0.0, float(rel))
    start_v = float(params.get("start_value", 0.0))
    end_v = float(params["end_value"])
    unit = str(params.get("unit") or "").strip()
    decimals = params.get("decimals")
    mode = str(params.get("meter_mode") or "elapsed").strip().lower()
    target_v = float(params["target_value"]) if _is_finite_number(params.get("target_value")) else None

    m_start = float(params.get("meter_start_rel", 0.15))
    default_end = min(safe_dur * 0.78, max(0.35, safe_dur - 0.35))
    m_end = float(params.get("meter_end_rel", max(m_start + 0.1, default_end)))
    window = max(0.05, m_end - m_start)
    raw_prog = clamp01((safe_rel - m_start) / window)
    # Linear progression for true timed meters so elapsed time matches the video clock.
    current_v = start_v + (end_v - start_v) * raw_prog

    explicit_max = float(params["max_value"]) if _is_finite_number(params.get("max_value")) else None
    axis_min = 0.0 if min(start_v, end_v) >= 0.0 else min(start_v, end_v)
    axis_max = explicit_max if (explicit_max is not None and explicit_max > axis_min) else max(
        end_v, start_v, target_v if target_v is not None else axis_min
    )
    if axis_max <= axis_min:
        axis_max = axis_min + 1.0
    fill_frac = clamp01((current_v - axis_min) / (axis_max - axis_min))
    target_frac = clamp01((target_v - axis_min) / (axis_max - axis_min)) if target_v is not None else None

    playback_rate = float(params["playback_rate"]) if _is_finite_number(params.get("playback_rate")) else None
    if playback_rate is not None:
        if abs(playback_rate - 1.0) <= 1e-3:
            rate_label = "REAL-TIME 1×"
            rate_warn = False
        else:
            rate_label = f"{playback_rate:g}× SPEED"
            rate_warn = True
    else:
        rate_label = f"{window:.1f} s WINDOW"
        rate_warn = False

    checkpoints: List[Dict[str, Any]] = []
    for cp in list(params.get("checkpoints") or [])[:4]:
        cv = float(cp["value"])
        cfrac = clamp01((cv - axis_min) / (axis_max - axis_min))
        reached = (current_v >= cv - 1e-6) if end_v >= start_v else (current_v <= cv + 1e-6)
        checkpoints.append({
            "value": cv,
            "label": str(cp["label"]).strip(),
            "frac": cfrac,
            "reached": reached,
        })

    return {
        "frame": frame,
        "chrome_h": CHROME_H * s,
        "body_h": body_h_base * s,
        "footer_h": prov_h_base * s,
        "label": str(params.get("label") or "").strip(),
        "scope": str(params.get("scope") or "").strip(),
        "evidence_kind": str(params.get("evidence_kind") or "").strip().lower() or None,
        "meter_mode": mode,
        "start_value": start_v,
        "end_value": end_v,
        "current_value": current_v,
        "current_text": format_metric_value(current_v, unit, decimals),
        "start_text": format_metric_value(axis_min, unit, decimals),
        "end_text": format_metric_value(axis_max, unit, decimals),
        "target_value": target_v,
        "target_label": str(params.get("target_label") or "").strip(),
        "target_frac": target_frac,
        "fill_frac": fill_frac,
        "raw_progress": raw_prog,
        "settled": safe_rel >= m_end - 1e-6,
        "rate_label": rate_label,
        "rate_warn": rate_warn,
        "comparison_note": str(params.get("comparison_note") or "").strip(),
        "checkpoints": checkpoints,
        "provenance": prov,
    }


def compute_stacked_ab_payoff_state(
    width: float,
    height: float,
    rel: float,
    dur: float,
    params: Mapping[str, Any],
) -> Dict[str, Any]:
    """Compute vertical A -> payoff -> B layout and reveal state for stacked_ab_payoff."""
    prov = _provenance_fields(params)
    has_prov = len(prov) > 0
    pad_base = 20.0
    a_h_base = 236.0 if has_prov else 250.0
    conn_h_base = 84.0 if has_prov else 88.0
    b_h_base = 252.0 if has_prov else 268.0
    prov_h_base = PROV_H if has_prov else 0.0
    card_h_base = CHROME_H + pad_base + a_h_base + conn_h_base + b_h_base + pad_base + prov_h_base
    y_norm = float(params.get("diagram_y_norm", DEFAULT_AB_Y_NORM))
    frame = _card_frame(width, height, card_h_base, y_norm)
    s = frame["s"]

    safe_dur = max(0.05, float(dur))
    safe_rel = max(0.0, float(rel))
    raw_reveals = params.get("reveal_sec")
    if isinstance(raw_reveals, (list, tuple)) and len(raw_reveals) == 2:
        t_a, t_b = float(raw_reveals[0]), float(raw_reveals[1])
    else:
        t_a = 0.05
        t_b = min(0.85, safe_dur * 0.34)

    pa = dict(params.get("panel_a") or {})
    pb = dict(params.get("panel_b") or {})
    better = str(params.get("better_direction") or "neutral").strip().lower()

    a_val = float(pa["value"]) if _is_finite_number(pa.get("value")) else None
    b_val = float(pb["value"]) if _is_finite_number(pb.get("value")) else None
    a_unit = str(pa.get("unit") or "").strip()
    b_unit = str(pb.get("unit") or a_unit).strip()
    a_text = format_metric_value(a_val, a_unit, pa.get("decimals")) if a_val is not None else ""
    b_text = format_metric_value(b_val, b_unit, pb.get("decimals")) if b_val is not None else ""

    explicit_payoff = str(params.get("payoff_label") or "").strip()
    delta = compute_metric_delta(
        a_val,
        b_val,
        unit=a_unit if a_unit == b_unit else "",
        better_direction=better,
        decimals=pb.get("decimals", pa.get("decimals")),
    )
    if explicit_payoff:
        payoff_label = explicit_payoff
        payoff_tone = delta["tone"] if (a_val is not None and b_val is not None) else "accent"
    elif a_val is not None and b_val is not None and a_unit == b_unit:
        payoff_label = delta["text"]
        payoff_tone = delta["tone"]
    else:
        payoff_label = ""
        payoff_tone = "neutral"

    a_visible = safe_rel >= t_a
    b_visible = safe_rel >= t_b
    a_prog = ease_out_cubic((safe_rel - t_a) / 0.32) if a_visible else 0.0
    b_prog = ease_out_cubic((safe_rel - t_b) / 0.36) if b_visible else 0.0
    payoff_at = t_b + 0.18
    payoff_prog = ease_out_cubic((safe_rel - payoff_at) / 0.28) if safe_rel >= payoff_at else 0.0

    y_a0 = frame["y0"] + (CHROME_H + pad_base) * s
    y_conn0 = y_a0 + a_h_base * s
    y_b0 = y_conn0 + conn_h_base * s

    return {
        "frame": frame,
        "chrome_h": CHROME_H * s,
        "footer_h": prov_h_base * s,
        "scope": str(params.get("scope") or "").strip(),
        "evidence_kind": str(params.get("evidence_kind") or "").strip().lower() or None,
        "provenance": prov,
        "payoff_label": payoff_label,
        "payoff_tone": payoff_tone,
        "payoff_note": str(params.get("payoff_note") or "").strip(),
        "payoff_visible": b_visible,
        "payoff_prog": payoff_prog,
        "panel_a": {
            "badge": str(pa.get("badge") or "A").strip(),
            "label": str(pa.get("label") or "BEFORE").strip().upper(),
            "title": str(pa.get("title") or "").strip(),
            "detail": str(pa.get("detail") or "").strip(),
            "scope": str(pa.get("scope") or "").strip(),
            "metric_text": a_text,
            "visible": a_visible,
            "prog": a_prog,
            "slide_px": int(round(20.0 * s * (1.0 - a_prog))),
            "y0": y_a0,
            "h": a_h_base * s,
        },
        "connector": {
            "y0": y_conn0,
            "h": conn_h_base * s,
        },
        "panel_b": {
            "badge": str(pb.get("badge") or "B").strip(),
            "label": str(pb.get("label") or "AFTER").strip().upper(),
            "title": str(pb.get("title") or "").strip(),
            "detail": str(pb.get("detail") or "").strip(),
            "scope": str(pb.get("scope") or "").strip(),
            "metric_text": b_text,
            "visible": b_visible,
            "prog": b_prog,
            "slide_px": int(round(22.0 * s * (1.0 - b_prog))),
            "y0": y_b0,
            "h": b_h_base * s,
        },
    }


# ---------------------------------------------------------------------------
# Shared Pillow drawing primitives
# ---------------------------------------------------------------------------


@functools.lru_cache(maxsize=16)
def _cached_card_shadow(w: int, h: int, radius: int, blur: int, alpha: int) -> Image.Image:
    pad = blur * 2 + 12
    canvas = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle(
        (pad, pad, pad + w, pad + h),
        radius=radius,
        fill=(10, 14, 24, alpha),
    )
    return canvas.filter(ImageFilter.GaussianBlur(radius=blur))


def _paste_shadow(im: Image.Image, x0: float, y0: float, w: float, h: float, radius: float, s: float) -> None:
    iw = max(8, int(round(w)))
    ih = max(8, int(round(h)))
    blur = max(4, int(round(22 * s)))
    rad = max(4, int(round(radius)))
    shadow = _cached_card_shadow(iw, ih, rad, blur, 64)
    pad = blur * 2 + 12
    ox = int(round(x0 - pad))
    oy = int(round(y0 - pad + 14 * s))
    im.paste(shadow, (ox, oy), shadow)


def _measure_pill_width(
    fonts: FontBank,
    text: str,
    font_size: int,
    font_name: str,
    pad_x: float,
    max_width: float,
    min_size: int = 18,
) -> float:
    inner_max = max(24.0, max_width - pad_x * 2.0)
    plan = fit_text_block(
        fonts,
        text,
        font_size,
        font_name,
        inner_max,
        max_lines=1,
        min_size=min_size,
        wrap=False,
    )
    tw = max(plan.line_widths, default=0.0)
    return min(max_width, tw + pad_x * 2.0)


def _draw_left_text(
    im: Image.Image,
    fonts: FontBank,
    text: str,
    *,
    x_left: float,
    cy: float,
    size: int,
    font_name: str,
    color: str,
    max_width: float,
    max_lines: int = 1,
    max_height: Optional[float] = None,
    min_size: int = 18,
    wrap: bool = True,
) -> float:
    """Draw flush-left text fitted within max_width and return widest line width."""
    if not text or not text.strip():
        return 0.0
    plan = fit_text_block(
        fonts,
        text,
        size,
        font_name,
        max_width,
        max_lines=max_lines,
        max_height=max_height,
        min_size=min_size,
        wrap=wrap,
    )
    if not plan.lines:
        return 0.0
    step = plan.font_size * plan.line_height
    first_y = cy - ((len(plan.lines) - 1) * step) / 2.0
    for idx, (line, line_w) in enumerate(zip(plan.lines, plan.line_widths)):
        draw_centered_text(
            im,
            fonts,
            line,
            y=first_y + idx * step,
            size=plan.font_size,
            font_name=font_name,
            color=color,
            x=x_left + line_w / 2.0,
            max_width=max_width,
            max_lines=1,
            min_size=min_size,
            wrap=False,
        )
    return max(plan.line_widths, default=0.0)


def _draw_right_text(
    im: Image.Image,
    fonts: FontBank,
    text: str,
    *,
    x_right: float,
    cy: float,
    size: int,
    font_name: str,
    color: str,
    max_width: float,
    max_lines: int = 1,
    min_size: int = 18,
) -> float:
    if not text or not text.strip():
        return 0.0
    plan = fit_text_block(
        fonts,
        text,
        size,
        font_name,
        max_width,
        max_lines=max_lines,
        min_size=min_size,
        wrap=False,
    )
    if not plan.lines:
        return 0.0
    w = max(plan.line_widths, default=0.0)
    draw_centered_text(
        im,
        fonts,
        text,
        y=cy,
        size=plan.font_size,
        font_name=font_name,
        color=color,
        x=x_right - w / 2.0,
        max_width=max_width,
        max_lines=max_lines,
        min_size=min_size,
        wrap=False,
    )
    return w


def _draw_pill(
    im: Image.Image,
    fonts: FontBank,
    text: str,
    *,
    cx: float,
    cy: float,
    height: float,
    bg_hex: str,
    fg_hex: str,
    border_hex: str,
    font_size: int,
    font_name: str,
    pad_x: float,
    max_width: float,
    border_width: int = 2,
    min_size: int = 18,
) -> float:
    """Draw a rounded pill fitted around text; returns rendered pill width."""
    inner_max = max(24.0, max_width - pad_x * 2.0)
    plan = fit_text_block(
        fonts,
        text,
        font_size,
        font_name,
        inner_max,
        max_lines=1,
        min_size=min_size,
        wrap=False,
    )
    tw = max(plan.line_widths, default=0.0)
    pw = min(max_width, tw + pad_x * 2.0)
    x0 = cx - pw / 2.0
    y0 = cy - height / 2.0
    d = ImageDraw.Draw(im)
    d.rounded_rectangle(
        (int(round(x0)), int(round(y0)), int(round(x0 + pw)), int(round(y0 + height))),
        radius=max(6, int(round(height / 2.0))),
        fill=hex_to_rgb(bg_hex),
        outline=hex_to_rgb(border_hex),
        width=max(1, border_width),
    )
    draw_centered_text(
        im,
        fonts,
        text,
        y=cy,
        size=plan.font_size,
        font_name=font_name,
        color=fg_hex,
        x=cx,
        max_width=inner_max,
        max_lines=1,
        min_size=min_size,
        wrap=False,
    )
    return pw


def _draw_card_shell_and_chrome(
    im: Image.Image,
    fonts: FontBank,
    frame: Mapping[str, float],
    chrome_h: float,
    mp: MetricPalette,
    *,
    scope_text: str,
    title_text: str,
    evidence_kind: Optional[str],
    sans_font: str,
    extrabold_font: str,
) -> None:
    s = frame["s"]
    x0, y0, x1, y1 = frame["x0"], frame["y0"], frame["x1"], frame["y1"]
    rad = 30.0 * s
    _paste_shadow(im, x0, y0, frame["w"], frame["h"], rad, s)

    d = ImageDraw.Draw(im)
    d.rounded_rectangle(
        (int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))),
        radius=int(round(rad)),
        fill=hex_to_rgb(mp.card_bg),
        outline=hex_to_rgb(mp.card_border),
        width=max(2, int(round(3 * s))),
    )

    # Top chrome band clipped to top rounded corners.
    band = Image.new("RGBA", (int(round(frame["w"])), int(round(chrome_h))), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    bd.rounded_rectangle(
        (0, 0, band.width - 1, int(round(band.height + rad))),
        radius=int(round(rad)),
        fill=hex_to_rgb(mp.chrome_bg) + (255,),
    )
    im.paste(band, (int(round(x0)), int(round(y0))), band)
    d = ImageDraw.Draw(im)
    d.line(
        [(x0 + 2 * s, y0 + chrome_h), (x1 - 2 * s, y0 + chrome_h)],
        fill=hex_to_rgb(mp.hairline),
        width=max(1, int(round(2 * s))),
    )

    cy = y0 + chrome_h / 2.0
    ev = _evidence_colors(evidence_kind)
    badge_w = 0.0
    if ev is not None:
        ev_label, ev_bg, ev_fg, ev_border = ev
        max_bw = 260.0 * s
        badge_w = _measure_pill_width(
            fonts,
            ev_label,
            max(12, int(round(26 * s))),
            extrabold_font,
            20 * s,
            max_bw,
            min_size=max(12, int(round(18 * s))),
        )
        _draw_pill(
            im,
            fonts,
            ev_label,
            cx=x1 - 28 * s - badge_w / 2.0,
            cy=cy,
            height=48 * s,
            bg_hex=ev_bg,
            fg_hex=ev_fg,
            border_hex=ev_border,
            font_size=max(12, int(round(26 * s))),
            font_name=extrabold_font,
            pad_x=20 * s,
            max_width=badge_w,
            border_width=max(1, int(round(2 * s))),
            min_size=max(12, int(round(18 * s))),
        )

    avail_left = frame["w"] - 56 * s - (badge_w + 20 * s if badge_w > 0 else 0.0)
    left_x = x0 + 30 * s
    if scope_text:
        scope_upper = scope_text.upper()
        scope_max = avail_left * (0.52 if title_text else 1.0)
        pw = _measure_pill_width(
            fonts,
            scope_upper,
            max(12, int(round(24 * s))),
            extrabold_font,
            18 * s,
            scope_max,
            min_size=max(12, int(round(18 * s))),
        )
        _draw_pill(
            im,
            fonts,
            scope_upper,
            cx=left_x + pw / 2.0,
            cy=cy,
            height=46 * s,
            bg_hex=mp.scope_bg,
            fg_hex=mp.scope_fg,
            border_hex=mp.scope_border,
            font_size=max(12, int(round(24 * s))),
            font_name=extrabold_font,
            pad_x=18 * s,
            max_width=scope_max,
            border_width=max(1, int(round(2 * s))),
            min_size=max(12, int(round(18 * s))),
        )
        if title_text:
            _draw_left_text(
                im,
                fonts,
                title_text,
                x_left=left_x + pw + 16 * s,
                cy=cy,
                size=max(12, int(round(30 * s))),
                font_name=sans_font,
                color=mp.ink,
                max_width=max(40.0 * s, avail_left - pw - 16 * s),
                max_lines=1,
                min_size=max(12, int(round(20 * s))),
                wrap=False,
            )
    elif title_text:
        _draw_left_text(
            im,
            fonts,
            title_text,
            x_left=left_x,
            cy=cy,
            size=max(12, int(round(32 * s))),
            font_name=extrabold_font,
            color=mp.ink,
            max_width=avail_left,
            max_lines=1,
            min_size=max(12, int(round(22 * s))),
            wrap=False,
        )


def _draw_provenance_footer(
    im: Image.Image,
    fonts: FontBank,
    frame: Mapping[str, float],
    footer_h: float,
    mp: MetricPalette,
    provenance: Sequence[Tuple[str, str]],
    sans_font: str,
    extrabold_font: str,
) -> None:
    if not provenance or footer_h <= 0:
        return
    s = frame["s"]
    x0, x1, y1 = frame["x0"], frame["x1"], frame["y1"]
    fy0 = y1 - footer_h
    rad = 30.0 * s

    band = Image.new("RGBA", (int(round(frame["w"])), int(round(footer_h))), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    bd.rounded_rectangle(
        (0, -int(round(rad)), band.width - 1, band.height - 1),
        radius=int(round(rad)),
        fill=hex_to_rgb(mp.footer_bg) + (255,),
    )
    im.paste(band, (int(round(x0)), int(round(fy0))), band)

    d = ImageDraw.Draw(im)
    d.line(
        [(x0 + 2 * s, fy0), (x1 - 2 * s, fy0)],
        fill=hex_to_rgb(mp.hairline),
        width=max(1, int(round(2 * s))),
    )
    # Re-stroke bottom outline cleanly over pasted footer.
    d.rounded_rectangle(
        (int(round(x0)), int(round(frame["y0"])), int(round(x1)), int(round(y1))),
        radius=int(round(rad)),
        outline=hex_to_rgb(mp.card_border),
        width=max(2, int(round(3 * s))),
    )

    n = len(provenance)
    pad_x = 28.0 * s
    col_w = (frame["w"] - pad_x * 2.0) / max(1, n)
    for i, (k_label, v_text) in enumerate(provenance):
        cx0 = x0 + pad_x + i * col_w
        if i > 0:
            d.line(
                [(cx0 - 6 * s, fy0 + 22 * s), (cx0 - 6 * s, y1 - 22 * s)],
                fill=hex_to_rgb(mp.hairline),
                width=max(1, int(round(2 * s))),
            )
        _draw_left_text(
            im,
            fonts,
            k_label,
            x_left=cx0 + (10 * s if i > 0 else 0.0),
            cy=fy0 + 30 * s,
            size=max(12, int(round(22 * s))),
            font_name=extrabold_font,
            color=mp.muted_ink,
            max_width=col_w - 22 * s,
            max_lines=1,
            min_size=max(12, int(round(16 * s))),
            wrap=False,
        )
        _draw_left_text(
            im,
            fonts,
            v_text,
            x_left=cx0 + (10 * s if i > 0 else 0.0),
            cy=fy0 + 78 * s,
            size=max(12, int(round(28 * s))),
            font_name=sans_font,
            color=mp.ink,
            max_width=col_w - 22 * s,
            max_lines=2,
            max_height=68 * s,
            min_size=max(12, int(round(18 * s))),
            wrap=True,
        )


# ---------------------------------------------------------------------------
# Variant 1: scoped_comparison
# ---------------------------------------------------------------------------


def draw_scoped_comparison(
    im: Image.Image,
    tl: UnifiedTimeline,
    rel: float,
    dur: float,
    params: Mapping[str, Any],
    fonts: FontBank,
    text_hex: str,
    accent_hex: str,
) -> None:
    del text_hex
    errs = validate_metric_card_params("scoped_comparison", params, dur)
    if errs:
        raise ValueError("Invalid scoped_comparison params: " + "; ".join(errs))

    art = tl.art_direction
    typ = art.typography
    surface_key = str(params.get("surface", "primary"))
    mp = resolve_metric_palette(surface_key, art.palette, accent_override=accent_hex)
    st = compute_scoped_comparison_state(tl.width, tl.height, rel, dur, params)
    frame = st["frame"]
    s = frame["s"]

    _draw_card_shell_and_chrome(
        im,
        fonts,
        frame,
        st["chrome_h"],
        mp,
        scope_text=st["scope"] or "COMPARISON",
        title_text=st["title"],
        evidence_kind=st["evidence_kind"],
        sans_font=typ.sans_font,
        extrabold_font="Inter-ExtraBold",
    )

    d = ImageDraw.Draw(im)
    x0, x1 = frame["x0"], frame["x1"]
    leg_y = frame["y0"] + st["chrome_h"] + st["legend_h"] / 2.0
    # Legend swatches on left/right inside sub-header
    sw_size = 16.0 * s
    lx = x0 + 30 * s
    d.rounded_rectangle(
        (int(round(lx)), int(round(leg_y - sw_size / 2)), int(round(lx + sw_size)), int(round(leg_y + sw_size / 2))),
        radius=max(2, int(round(4 * s))),
        fill=hex_to_rgb(mp.baseline_bar),
    )
    lw = _draw_left_text(
        im,
        fonts,
        st["baseline_label"],
        x_left=lx + sw_size + 10 * s,
        cy=leg_y,
        size=max(12, int(round(24 * s))),
        font_name="Inter-ExtraBold",
        color=mp.muted_ink,
        max_width=240 * s,
        max_lines=1,
        min_size=max(12, int(round(18 * s))),
        wrap=False,
    )
    cx_leg = lx + sw_size + 10 * s + lw + 32 * s
    d.rounded_rectangle(
        (int(round(cx_leg)), int(round(leg_y - sw_size / 2)), int(round(cx_leg + sw_size)), int(round(leg_y + sw_size / 2))),
        radius=max(2, int(round(4 * s))),
        fill=hex_to_rgb(mp.accent_bar),
    )
    _draw_left_text(
        im,
        fonts,
        st["candidate_label"],
        x_left=cx_leg + sw_size + 10 * s,
        cy=leg_y,
        size=max(12, int(round(24 * s))),
        font_name="Inter-ExtraBold",
        color=mp.accent_text,
        max_width=240 * s,
        max_lines=1,
        min_size=max(12, int(round(18 * s))),
        wrap=False,
    )
    if st["source_note"]:
        _draw_right_text(
            im,
            fonts,
            st["source_note"],
            x_right=x1 - 30 * s,
            cy=leg_y,
            size=max(12, int(round(22 * s))),
            font_name=typ.sans_font,
            color=mp.muted_ink,
            max_width=320 * s,
            max_lines=1,
            min_size=max(12, int(round(16 * s))),
        )
    d = ImageDraw.Draw(im)
    d.line(
        [(x0 + 26 * s, frame["y0"] + st["chrome_h"] + st["legend_h"]), (x1 - 26 * s, frame["y0"] + st["chrome_h"] + st["legend_h"])],
        fill=hex_to_rgb(mp.hairline),
        width=max(1, int(round(1.5 * s))),
    )

    row_x0 = x0 + 26 * s
    row_w = frame["w"] - 52 * s
    for row in st["rows"]:
        if not row["visible"]:
            continue
        ry0 = row["y0"] + row["slide_px"]
        rh = row["h"]
        d = ImageDraw.Draw(im)
        d.rounded_rectangle(
            (int(round(row_x0)), int(round(ry0)), int(round(row_x0 + row_w)), int(round(ry0 + rh))),
            radius=int(round(18 * s)),
            fill=hex_to_rgb(mp.subcard_bg),
            outline=hex_to_rgb(mp.hairline),
            width=max(1, int(round(2 * s))),
        )

        # Row top line: metric label + row scope tag + delta pill on right
        top_cy = ry0 + rh * 0.28
        dbg, dfg, dborder = _delta_colors(row["delta"]["tone"])
        delta_text = row["delta"]["text"]
        dp_max = 220 * s
        dplan = fit_text_block(fonts, delta_text, int(round(26 * s)), "Inter-ExtraBold", dp_max - 32 * s, max_lines=1, min_size=max(12, int(round(18 * s))), wrap=False)
        dp_w = min(dp_max, max(dplan.line_widths, default=0.0) + 34 * s)
        _draw_pill(
            im,
            fonts,
            delta_text,
            cx=row_x0 + row_w - 18 * s - dp_w / 2.0,
            cy=top_cy,
            height=40 * s,
            bg_hex=dbg,
            fg_hex=dfg,
            border_hex=dborder,
            font_size=max(12, int(round(26 * s))),
            font_name="Inter-ExtraBold",
            pad_x=16 * s,
            max_width=dp_w,
            border_width=max(1, int(round(2 * s))),
            min_size=max(12, int(round(18 * s))),
        )

        label_max = max(120 * s, row_w - dp_w - 56 * s)
        label_str = row["label"]
        if row["scope"] and row["scope"].casefold() != st["scope"].casefold():
            label_str = f"{label_str}  ·  {row['scope']}"
        _draw_left_text(
            im,
            fonts,
            label_str,
            x_left=row_x0 + 20 * s,
            cy=top_cy,
            size=max(12, int(round(32 * s))),
            font_name="Inter-ExtraBold",
            color=mp.ink,
            max_width=label_max,
            max_lines=1,
            min_size=max(12, int(round(20 * s))),
            wrap=False,
        )

        # Dual zero-baseline bars (top = baseline, bottom = candidate) with exact numeric values
        bar_x0 = row_x0 + 20 * s
        val_col_w = 176 * s
        track_w = row_w - 40 * s - val_col_w - 16 * s
        bar_h = max(10.0 * s, min(20.0 * s, rh * 0.145))
        b_cy = ry0 + rh * 0.58
        c_cy = ry0 + rh * 0.80

        for frac, cy, fill_col, txt, txt_col in (
            (row["baseline_frac"], b_cy, mp.baseline_bar, row["baseline_text"], mp.muted_ink),
            (row["candidate_frac"], c_cy, mp.accent_bar, row["candidate_text"], mp.ink),
        ):
            d = ImageDraw.Draw(im)
            ty0 = cy - bar_h / 2.0
            ty1 = cy + bar_h / 2.0
            d.rounded_rectangle(
                (int(round(bar_x0)), int(round(ty0)), int(round(bar_x0 + track_w)), int(round(ty1))),
                radius=max(3, int(round(bar_h / 2.0))),
                fill=hex_to_rgb(mp.track_bg),
            )
            if frac is not None and frac > 0.002:
                fw = max(bar_h, track_w * frac)
                d.rounded_rectangle(
                    (int(round(bar_x0)), int(round(ty0)), int(round(bar_x0 + min(track_w, fw))), int(round(ty1))),
                    radius=max(3, int(round(bar_h / 2.0))),
                    fill=hex_to_rgb(fill_col),
                )
            elif frac is not None:
                # Measured zero marker: hairline tick at zero origin, never a fake bar.
                d.line(
                    [(bar_x0 + 2 * s, ty0), (bar_x0 + 2 * s, ty1)],
                    fill=hex_to_rgb(fill_col),
                    width=max(2, int(round(3 * s))),
                )
            _draw_right_text(
                im,
                fonts,
                txt,
                x_right=row_x0 + row_w - 20 * s,
                cy=cy,
                size=max(12, int(round(30 * s))),
                font_name="Inter-ExtraBold" if fill_col == mp.accent_bar else typ.sans_font,
                color=txt_col,
                max_width=val_col_w,
                max_lines=1,
                min_size=max(12, int(round(20 * s))),
            )

    _draw_provenance_footer(
        im,
        fonts,
        frame,
        st["footer_h"],
        mp,
        st["provenance"],
        typ.sans_font,
        "Inter-ExtraBold",
    )


# ---------------------------------------------------------------------------
# Variant 2: live_meter
# ---------------------------------------------------------------------------


def draw_live_meter(
    im: Image.Image,
    tl: UnifiedTimeline,
    rel: float,
    dur: float,
    params: Mapping[str, Any],
    fonts: FontBank,
    text_hex: str,
    accent_hex: str,
) -> None:
    del text_hex
    errs = validate_metric_card_params("live_meter", params, dur)
    if errs:
        raise ValueError("Invalid live_meter params: " + "; ".join(errs))

    art = tl.art_direction
    typ = art.typography
    surface_key = str(params.get("surface", "primary"))
    mp = resolve_metric_palette(surface_key, art.palette, accent_override=accent_hex)
    st = compute_live_meter_state(tl.width, tl.height, rel, dur, params)
    frame = st["frame"]
    s = frame["s"]

    _draw_card_shell_and_chrome(
        im,
        fonts,
        frame,
        st["chrome_h"],
        mp,
        scope_text=st["scope"],
        title_text="",
        evidence_kind=st["evidence_kind"],
        sans_font=typ.sans_font,
        extrabold_font="Inter-ExtraBold",
    )

    x0, y0, x1 = frame["x0"], frame["y0"], frame["x1"]
    by0 = y0 + st["chrome_h"]
    cx = (x0 + x1) / 2.0

    # Rate / window disclosure pill centered above main metric readout
    rate_bg = ILLUSTRATIVE_BG if st["rate_warn"] else mp.subcard_bg
    rate_fg = ILLUSTRATIVE_FG if st["rate_warn"] else mp.muted_ink
    rate_border = ILLUSTRATIVE_BORDER if st["rate_warn"] else mp.hairline
    _draw_pill(
        im,
        fonts,
        st["rate_label"],
        cx=cx,
        cy=by0 + 54 * s,
        height=40 * s,
        bg_hex=rate_bg,
        fg_hex=rate_fg,
        border_hex=rate_border,
        font_size=max(12, int(round(22 * s))),
        font_name="Inter-ExtraBold",
        pad_x=18 * s,
        max_width=320 * s,
        border_width=max(1, int(round(2 * s))),
        min_size=max(12, int(round(16 * s))),
    )

    # Hero live readout
    draw_centered_text(
        im,
        fonts,
        st["current_text"],
        y=by0 + 150 * s,
        size=max(24, int(round(118 * s))),
        font_name="Inter-ExtraBold",
        color=mp.accent_text,
        x=cx,
        max_width=frame["w"] - 72 * s,
        max_lines=1,
        min_size=max(18, int(round(64 * s))),
        wrap=False,
    )

    # Meter label + optional comparison note
    draw_centered_text(
        im,
        fonts,
        st["label"],
        y=by0 + 234 * s,
        size=max(14, int(round(38 * s))),
        font_name=typ.sans_font,
        color=mp.ink,
        x=cx,
        max_width=frame["w"] - 84 * s,
        max_lines=1,
        min_size=max(12, int(round(24 * s))),
        wrap=False,
    )
    if st["comparison_note"]:
        draw_centered_text(
            im,
            fonts,
            st["comparison_note"],
            y=by0 + 276 * s,
            size=max(12, int(round(26 * s))),
            font_name=typ.sans_font,
            color=mp.muted_ink,
            x=cx,
            max_width=frame["w"] - 84 * s,
            max_lines=1,
            min_size=max(12, int(round(18 * s))),
            wrap=False,
        )

    # Horizontal precision meter bar (zero-based)
    tx0 = x0 + 48 * s
    tw = frame["w"] - 96 * s
    bar_cy = by0 + 332 * s
    bar_h = 34 * s
    ty0 = bar_cy - bar_h / 2.0
    ty1 = bar_cy + bar_h / 2.0

    d = ImageDraw.Draw(im)
    d.rounded_rectangle(
        (int(round(tx0)), int(round(ty0)), int(round(tx0 + tw)), int(round(ty1))),
        radius=int(round(bar_h / 2.0)),
        fill=hex_to_rgb(mp.track_bg),
        outline=hex_to_rgb(mp.hairline),
        width=max(1, int(round(2 * s))),
    )
    if st["fill_frac"] > 0.002:
        fw = max(bar_h, tw * st["fill_frac"])
        d.rounded_rectangle(
            (int(round(tx0)), int(round(ty0)), int(round(tx0 + min(tw, fw))), int(round(ty1))),
            radius=int(round(bar_h / 2.0)),
            fill=hex_to_rgb(mp.accent_bar),
        )
        # Active leading dot marker
        head_x = tx0 + min(tw, fw) - bar_h / 2.0
        dot_r = 9 * s
        d.ellipse(
            (head_x - dot_r, bar_cy - dot_r, head_x + dot_r, bar_cy + dot_r),
            fill=hex_to_rgb(WHITE),
        )

    # Target marker tick if provided
    if st["target_frac"] is not None:
        mx = tx0 + tw * st["target_frac"]
        d.line(
            [(mx, ty0 - 10 * s), (mx, ty1 + 10 * s)],
            fill=hex_to_rgb(mp.ink),
            width=max(2, int(round(4 * s))),
        )
        if st["target_label"]:
            target_rx = max(tx0 + 240 * s, min(x1 - 48 * s, mx + (8 * s if st["target_frac"] > 0.65 else 120 * s)))
            _draw_right_text(
                im,
                fonts,
                st["target_label"],
                x_right=target_rx,
                cy=ty0 - 22 * s,
                size=max(12, int(round(22 * s))),
                font_name="Inter-ExtraBold",
                color=mp.ink,
                max_width=240 * s,
                max_lines=1,
                min_size=max(12, int(round(16 * s))),
            )

    # Optional checkpoints
    for cp in st["checkpoints"]:
        px = tx0 + tw * cp["frac"]
        d = ImageDraw.Draw(im)
        col = mp.ink if cp["reached"] else mp.muted_ink
        d.ellipse(
            (px - 6 * s, ty1 + 10 * s, px + 6 * s, ty1 + 22 * s),
            fill=hex_to_rgb(mp.accent_bar if cp["reached"] else mp.hairline),
        )
        draw_centered_text(
            im,
            fonts,
            cp["label"],
            y=ty1 + 42 * s,
            size=max(12, int(round(22 * s))),
            font_name=typ.sans_font,
            color=col,
            x=max(tx0 + 52 * s, min(tx0 + tw - 52 * s, px)),
            max_width=140 * s,
            max_lines=1,
            min_size=max(12, int(round(16 * s))),
            wrap=False,
        )

    # Axis min / max labels (pushed slightly lower when checkpoints exist)
    scale_y = by0 + (396 * s if not st["checkpoints"] else 404 * s)
    if not st["checkpoints"]:
        _draw_left_text(
            im,
            fonts,
            st["start_text"],
            x_left=tx0,
            cy=scale_y,
            size=max(12, int(round(26 * s))),
            font_name=typ.sans_font,
            color=mp.muted_ink,
            max_width=200 * s,
            max_lines=1,
            min_size=max(12, int(round(18 * s))),
            wrap=False,
        )
        _draw_right_text(
            im,
            fonts,
            st["end_text"],
            x_right=tx0 + tw,
            cy=scale_y,
            size=max(12, int(round(26 * s))),
            font_name=typ.sans_font,
            color=mp.muted_ink,
            max_width=200 * s,
            max_lines=1,
            min_size=max(12, int(round(18 * s))),
        )

    _draw_provenance_footer(
        im,
        fonts,
        frame,
        st["footer_h"],
        mp,
        st["provenance"],
        typ.sans_font,
        "Inter-ExtraBold",
    )


# ---------------------------------------------------------------------------
# Variant 3: stacked_ab_payoff
# ---------------------------------------------------------------------------


def _draw_ab_panel(
    im: Image.Image,
    fonts: FontBank,
    panel: Mapping[str, Any],
    *,
    x0: float,
    w: float,
    s: float,
    mp: MetricPalette,
    is_payoff: bool,
    sans_font: str,
    extrabold_font: str,
    payoff_note: str = "",
) -> None:
    if not panel["visible"]:
        return
    y0 = panel["y0"] + panel["slide_px"]
    h = panel["h"]
    y1 = y0 + h
    rad = 22.0 * s

    bg = mp.highlight_bg if is_payoff else mp.subcard_bg
    border = mp.highlight_border if is_payoff else mp.hairline
    bw = max(2, int(round((4 if is_payoff else 2) * s)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle(
        (int(round(x0)), int(round(y0)), int(round(x0 + w)), int(round(y1))),
        radius=int(round(rad)),
        fill=hex_to_rgb(bg),
        outline=hex_to_rgb(border),
        width=bw,
    )

    # Top row inside panel: circular A/B badge + uppercase label + optional metric value on right
    top_cy = y0 + 46 * s
    br = 22.0 * s
    bx = x0 + 28 * s + br
    d.ellipse(
        (bx - br, top_cy - br, bx + br, top_cy + br),
        fill=hex_to_rgb(mp.accent_bar if is_payoff else mp.baseline_bar),
    )
    draw_centered_text(
        im,
        fonts,
        panel["badge"],
        y=top_cy,
        size=max(12, int(round(26 * s))),
        font_name=extrabold_font,
        color=mp.accent_fg if is_payoff else WHITE,
        x=bx,
        max_width=br * 1.8,
        max_lines=1,
        min_size=max(12, int(round(16 * s))),
        wrap=False,
    )

    label_text = panel["label"]
    if panel["scope"]:
        label_text = f"{label_text}  ·  {panel['scope'].upper()}"
    _draw_left_text(
        im,
        fonts,
        label_text,
        x_left=bx + br + 14 * s,
        cy=top_cy,
        size=max(12, int(round(26 * s))),
        font_name=extrabold_font,
        color=mp.accent_text if is_payoff else mp.muted_ink,
        max_width=w - 110 * s,
        max_lines=1,
        min_size=max(12, int(round(18 * s))),
        wrap=False,
    )

    metric_text = panel["metric_text"]
    title_max_w = w - 60 * s
    if metric_text:
        mv_w = 240 * s
        _draw_right_text(
            im,
            fonts,
            metric_text,
            x_right=x0 + w - 28 * s,
            cy=y0 + h * (0.50 if not payoff_note else 0.46),
            size=max(18, int(round((62 if is_payoff else 54) * s))),
            font_name=extrabold_font,
            color=mp.accent_text if is_payoff else mp.ink,
            max_width=mv_w,
            max_lines=1,
            min_size=max(14, int(round(34 * s))),
        )
        title_max_w = w - mv_w - 82 * s

    # Main headline title (full readable phone scale!)
    title_cy = y0 + h * (0.50 if (not panel["detail"] and not payoff_note) else (0.46 if not payoff_note else 0.42))
    _draw_left_text(
        im,
        fonts,
        panel["title"],
        x_left=x0 + 28 * s,
        cy=title_cy,
        size=max(18, int(round((54 if is_payoff else 48) * s))),
        font_name=extrabold_font,
        color=mp.ink,
        max_width=title_max_w,
        max_lines=2,
        max_height=h * 0.42,
        min_size=max(14, int(round(30 * s))),
        wrap=True,
    )

    sub_text = panel["detail"]
    if sub_text:
        _draw_left_text(
            im,
            fonts,
            sub_text,
            x_left=x0 + 28 * s,
            cy=y0 + h * (0.76 if not payoff_note else 0.69),
            size=max(12, int(round(32 * s))),
            font_name=sans_font,
            color=mp.muted_ink,
            max_width=w - 56 * s,
            max_lines=1,
            min_size=max(12, int(round(20 * s))),
            wrap=False,
        )

    if is_payoff and payoff_note:
        _draw_left_text(
            im,
            fonts,
            payoff_note,
            x_left=x0 + 28 * s,
            cy=y1 - 30 * s,
            size=max(12, int(round(26 * s))),
            font_name=extrabold_font,
            color=mp.accent_text,
            max_width=w - 56 * s,
            max_lines=1,
            min_size=max(12, int(round(18 * s))),
            wrap=False,
        )


def draw_stacked_ab_payoff(
    im: Image.Image,
    tl: UnifiedTimeline,
    rel: float,
    dur: float,
    params: Mapping[str, Any],
    fonts: FontBank,
    text_hex: str,
    accent_hex: str,
) -> None:
    del text_hex
    errs = validate_metric_card_params("stacked_ab_payoff", params, dur)
    if errs:
        raise ValueError("Invalid stacked_ab_payoff params: " + "; ".join(errs))

    art = tl.art_direction
    typ = art.typography
    surface_key = str(params.get("surface", "primary"))
    mp = resolve_metric_palette(surface_key, art.palette, accent_override=accent_hex)
    st = compute_stacked_ab_payoff_state(tl.width, tl.height, rel, dur, params)
    frame = st["frame"]
    s = frame["s"]

    _draw_card_shell_and_chrome(
        im,
        fonts,
        frame,
        st["chrome_h"],
        mp,
        scope_text=st["scope"],
        title_text="" if st["scope"] else "COMPARISON",
        evidence_kind=st["evidence_kind"],
        sans_font=typ.sans_font,
        extrabold_font="Inter-ExtraBold",
    )

    px0 = frame["x0"] + 28 * s
    pw = frame["w"] - 56 * s
    _draw_ab_panel(
        im,
        fonts,
        st["panel_a"],
        x0=px0,
        w=pw,
        s=s,
        mp=mp,
        is_payoff=False,
        sans_font=typ.sans_font,
        extrabold_font="Inter-ExtraBold",
    )

    # Center downward connector + optional payoff delta pill
    conn_y0 = st["connector"]["y0"]
    conn_h = st["connector"]["h"]
    conn_cy = conn_y0 + conn_h / 2.0
    cx = frame["x0"] + frame["w"] / 2.0
    if st["payoff_visible"]:
        d = ImageDraw.Draw(im)
        line_col = hex_to_rgb(mp.accent_bar)
        d.line([(cx, conn_y0 + 4 * s), (cx, conn_y0 + conn_h - 14 * s)], fill=line_col, width=max(2, int(round(4 * s))))
        # Downward arrowhead
        ah = 11 * s
        ay = conn_y0 + conn_h - 6 * s
        d.polygon([(cx - ah, ay - ah), (cx + ah, ay - ah), (cx, ay)], fill=line_col)

        if st["payoff_label"]:
            tone = st["payoff_tone"]
            if tone == "accent":
                p_bg, p_fg, p_border = (mp.accent_bar, mp.accent_fg, mp.accent_bar)
            else:
                p_bg, p_fg, p_border = _delta_colors(tone)
            _draw_pill(
                im,
                fonts,
                st["payoff_label"],
                cx=cx,
                cy=conn_cy - 3 * s,
                height=52 * s,
                bg_hex=p_bg,
                fg_hex=p_fg,
                border_hex=p_border,
                font_size=max(12, int(round(28 * s))),
                font_name="Inter-ExtraBold",
                pad_x=24 * s,
                max_width=pw * 0.72,
                border_width=max(2, int(round(3 * s))),
                min_size=max(12, int(round(20 * s))),
            )

    _draw_ab_panel(
        im,
        fonts,
        st["panel_b"],
        x0=px0,
        w=pw,
        s=s,
        mp=mp,
        is_payoff=True,
        sans_font=typ.sans_font,
        extrabold_font="Inter-ExtraBold",
        payoff_note=st["payoff_note"],
    )

    _draw_provenance_footer(
        im,
        fonts,
        frame,
        st["footer_h"],
        mp,
        st["provenance"],
        typ.sans_font,
        "Inter-ExtraBold",
    )


# ---------------------------------------------------------------------------
# Public dispatch & standalone scene renderer
# ---------------------------------------------------------------------------


def draw_metric_card(
    im: Image.Image,
    tl: UnifiedTimeline,
    rel: float,
    dur: float,
    params: Mapping[str, Any],
    fonts: FontBank,
    text_hex: str,
    accent_hex: str,
) -> None:
    """Dispatch concept_diagram rendering for metric card variants."""
    dkind = str(params.get("diagram_kind", "")).strip().lower()
    if dkind == "scoped_comparison":
        draw_scoped_comparison(im, tl, rel, dur, params, fonts, text_hex, accent_hex)
        return
    if dkind == "live_meter":
        draw_live_meter(im, tl, rel, dur, params, fonts, text_hex, accent_hex)
        return
    if dkind == "stacked_ab_payoff":
        draw_stacked_ab_payoff(im, tl, rel, dur, params, fonts, text_hex, accent_hex)
        return
    raise ValueError(f"Unsupported metric_cards diagram_kind: {dkind!r}")


def render_metric_card_scene(
    tl: UnifiedTimeline,
    t: float,
    scene: Scene,
    fonts: FontBank,
) -> Image.Image:
    """Standalone full-frame renderer matching render_concept_diagram in primitives.py."""
    art = tl.art_direction
    pal = art.palette
    typ = art.typography
    p = scene.params
    rel = max(0.0, t - scene.start)
    dur = max(0.001, scene.end - scene.start)

    surface_key = str(p.get("surface", "primary"))
    bg_hex, text_hex, accent_hex = surface_colors(surface_key, pal)
    im = make_textured_surface(
        tl.width,
        tl.height,
        bg_hex,
        art.texture.grain_strength,
        art.texture.vignette_strength,
    ).copy()

    kicker = str(p.get("kicker", ""))
    hero = str(p.get("hero", ""))
    hero_size = int(p.get("hero_size", 168))
    for ph in list(p.get("header_phases") or []):
        if rel >= float(ph.get("at_rel", 0.0)):
            kicker = str(ph.get("kicker", kicker))
            hero = str(ph.get("hero", hero))
            hero_size = int(ph.get("hero_size", hero_size))

    if kicker:
        draw_centered_text(
            im,
            fonts,
            kicker,
            y=tl.height * float(p.get("kicker_y_norm", 0.205)),
            size=int(round(50 * typ.caption_scale)),
            font_name=typ.sans_font,
            color=text_hex,
            x=tl.width * 0.49,
            max_width=tl.width * 0.80,
            max_lines=2,
        )
    if hero:
        draw_centered_text(
            im,
            fonts,
            hero,
            y=tl.height * float(p.get("hero_y_norm", 0.290)),
            size=int(round(hero_size * typ.hero_scale)),
            font_name=typ.serif_italic_font,
            color=text_hex,
            x=tl.width * 0.49,
            max_width=tl.width * 0.82,
            max_lines=2,
            max_height=tl.height * 0.16,
        )

    accent_override = pal.resolve(str(p.get("accent_color", accent_hex)))
    draw_metric_card(im, tl, rel, dur, p, fonts, text_hex, accent_override)
    return im
