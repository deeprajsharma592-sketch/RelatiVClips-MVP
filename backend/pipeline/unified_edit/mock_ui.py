"""Deterministic, phone-legible illustrative mock-UI variants for concept_diagram.

Two reusable variants designed for 1080x1920 vertical video (viewed ~1/3 scale on
phones) and matched 1:1 with `frontend-next/src/app/edit/talking-head/MockUi.tsx`:

  - ``state_rollback``: 2-state illustrative ``Broken [Roll back] -> Works`` card
    with moving pointer cursor, tactile button press, ripple, and clean confirmation.
  - ``setting_dialog``: Magnified single-setting control dialog (``toggle``,
    ``segmented``, or ``button``) over a quiet wireframe context sheet so one
    setting reads unmistakably on a phone screen.

Both variants are explicitly labeled ``ILLUSTRATIVE`` by default so viewers do not
mistake them for live screenshots or verified product claims. Uses only existing
Pillow/NumPy utilities and bundled static OFL fonts from ``unified_edit.surfaces``.
"""
from __future__ import annotations

from dataclasses import dataclass
import functools
import math
from typing import Any, Dict, List, Mapping, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .schema import Palette, Scene, UnifiedTimeline
from .surfaces import (
    FontBank,
    clamp01,
    draw_centered_text,
    ease_in_out_cubic,
    ease_out_cubic,
    fit_text_block,
    hex_to_rgb,
    make_textured_surface,
    surface_colors,
)

MOCK_UI_DIAGRAM_KINDS = frozenset({"state_rollback", "setting_dialog"})
VALID_CONTROL_KINDS = frozenset({"toggle", "segmented", "button"})

# Logical canvas baseline (scaled proportionally if timeline dimensions differ).
BASE_W = 1080.0
BASE_H = 1920.0

# Shared semantic colors (high contrast on light cards; >= 4.8:1 verified in tests).
BROKEN_FG = "#991B1B"
BROKEN_BG = "#FEE2E2"
BROKEN_BORDER = "#DC2626"
WORKS_FG = "#166534"
WORKS_BG = "#DCFCE7"
WORKS_BORDER = "#15803D"
MUTED_SLATE = "#475569"
TOGGLE_OFF_TRACK = "#475569"
TOGGLE_ON_TRACK = "#15803D"
WHITE = "#FFFFFF"
DARK_INK = "#141519"

# Canonical card geometry on 1080x1920 canvas (leaves room for header & bottom chrome).
ROLLBACK_CARD_W = 912.0
ROLLBACK_CARD_H = 620.0
DIALOG_CARD_W = 928.0
DIALOG_CARD_H = 560.0
CHROME_H = 84.0
DEFAULT_DIAGRAM_Y_NORM = 0.565

# Classic pointer polygon tip at (0, 0), normalized to ~66x90px on 1080x1920.
_CURSOR_POLY: Tuple[Tuple[float, float], ...] = (
    (0.0, 0.0),
    (0.0, 68.0),
    (16.0, 52.0),
    (28.0, 80.0),
    (39.0, 75.0),
    (27.0, 48.0),
    (49.0, 47.0),
)


def is_mock_ui_kind(diagram_kind: str) -> bool:
    """Return True if diagram_kind is handled by this module."""
    return str(diagram_kind).strip().lower() in MOCK_UI_DIAGRAM_KINDS


# ---------------------------------------------------------------------------
# Color & contrast helpers (mirrored in MockUi.tsx)
# ---------------------------------------------------------------------------


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def _mix_hex(hex_a: str, hex_b: str, t: float) -> str:
    w = clamp01(t)
    a = hex_to_rgb(hex_a)
    b = hex_to_rgb(hex_b)
    return _rgb_to_hex(
        (
            int(round(a[0] + (b[0] - a[0]) * w)),
            int(round(a[1] + (b[1] - a[1]) * w)),
            int(round(a[2] + (b[2] - a[2]) * w)),
        )
    )


def _linear_channel(val: int) -> float:
    c = val / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    return 0.2126 * _linear_channel(r) + 0.7152 * _linear_channel(g) + 0.0722 * _linear_channel(b)


def contrast_ratio(hex_a: str, hex_b: str) -> float:
    la = relative_luminance(hex_a)
    lb = relative_luminance(hex_b)
    hi = max(la, lb)
    lo = min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def pick_readable_text(bg_hex: str, dark_hex: str = DARK_INK, light_hex: str = WHITE) -> str:
    """Choose dark or light text with the stronger WCAG contrast ratio against bg_hex."""
    return dark_hex if contrast_ratio(bg_hex, dark_hex) >= contrast_ratio(bg_hex, light_hex) else light_hex


@dataclass(frozen=True)
class MockPalette:
    surface_bg: str
    card_bg: str
    chrome_bg: str
    card_border: str
    hairline: str
    ink: str
    muted_ink: str
    badge_bg: str
    badge_fg: str
    badge_border: str
    button_bg: str
    button_fg: str
    button_border: str
    button_pressed_bg: str
    ripple_color: str
    skeleton_bg: str
    skeleton_bar: str
    skeleton_border: str


def resolve_mock_palette(
    surface_key: str,
    pal: Palette,
    accent_override: Optional[str] = None,
) -> MockPalette:
    """Build a contrast-guaranteed palette for any ArtDirectionLock preset & surface."""
    bg_hex, _, default_accent = surface_colors(surface_key, pal)
    accent = accent_override or default_accent

    # Match existing unified_edit cards: elevated cream/white card pops on every surface.
    card_bg = WHITE if surface_key == "paper" else pal.paper
    ink = pal.ink
    muted_ink = MUTED_SLATE if contrast_ratio(card_bg, MUTED_SLATE) >= 4.5 else ink
    chrome_bg = _mix_hex(card_bg, ink, 0.045)
    hairline = _mix_hex(card_bg, ink, 0.16)
    card_border = _mix_hex(card_bg, ink, 0.30)

    badge_bg = _mix_hex(card_bg, ink, 0.09)
    badge_fg = pick_readable_text(badge_bg, ink, WHITE)
    badge_border = _mix_hex(card_bg, ink, 0.28)

    # Ensure primary button has strong fill contrast against card_bg AND text >= 4.5:1.
    button_bg = accent if contrast_ratio(card_bg, accent) >= 1.25 else pal.primary
    button_fg = pick_readable_text(button_bg, ink, WHITE)
    # Give bright accent fills (e.g. yellow #FFDA68) a crisp dark editorial outline.
    button_border = ink if relative_luminance(button_bg) > 0.45 else _mix_hex(button_bg, ink, 0.28)
    button_pressed_bg = _mix_hex(button_bg, ink, 0.18)

    ripple_color = accent if contrast_ratio(card_bg, accent) >= 2.0 else pal.primary

    skeleton_bg = _mix_hex(bg_hex, WHITE if relative_luminance(bg_hex) < 0.35 else ink, 0.10)
    skeleton_bar = _mix_hex(skeleton_bg, WHITE if relative_luminance(bg_hex) < 0.35 else ink, 0.20)
    skeleton_border = _mix_hex(skeleton_bg, WHITE if relative_luminance(bg_hex) < 0.35 else ink, 0.28)

    return MockPalette(
        surface_bg=bg_hex,
        card_bg=card_bg,
        chrome_bg=chrome_bg,
        card_border=card_border,
        hairline=hairline,
        ink=ink,
        muted_ink=muted_ink,
        badge_bg=badge_bg,
        badge_fg=badge_fg,
        badge_border=badge_border,
        button_bg=button_bg,
        button_fg=button_fg,
        button_border=button_border,
        button_pressed_bg=button_pressed_bg,
        ripple_color=ripple_color,
        skeleton_bg=skeleton_bg,
        skeleton_bar=skeleton_bar,
        skeleton_border=skeleton_border,
    )


# ---------------------------------------------------------------------------
# Validation (called by schema.py after patch is applied)
# ---------------------------------------------------------------------------


def validate_mock_ui_params(
    diagram_kind: str,
    params: Mapping[str, Any],
    duration_sec: float,
) -> List[str]:
    """Validate optional mock-UI parameters without mutating params."""
    errors: List[str] = []
    dkind = str(diagram_kind).strip().lower()
    if dkind not in MOCK_UI_DIAGRAM_KINDS:
        errors.append(f"Unknown mock_ui diagram_kind: {diagram_kind!r}")
        return errors

    if "illustrative" in params and not isinstance(params["illustrative"], bool):
        errors.append("illustrative must be a boolean")
    if "show_cursor" in params and not isinstance(params["show_cursor"], bool):
        errors.append("show_cursor must be a boolean")

    if "diagram_y_norm" in params:
        y_val = params["diagram_y_norm"]
        if isinstance(y_val, bool) or not isinstance(y_val, (int, float)) or not math.isfinite(y_val):
            errors.append("diagram_y_norm must be a finite number")
        elif not (0.38 <= float(y_val) <= 0.74):
            errors.append(f"diagram_y_norm out of safe range [0.38, 0.74]: {y_val}")

    if "click_at_rel" in params and params["click_at_rel"] is not None:
        c_val = params["click_at_rel"]
        if isinstance(c_val, bool) or not isinstance(c_val, (int, float)) or not math.isfinite(c_val):
            errors.append("click_at_rel must be a finite number")
        elif not (0.0 <= float(c_val) < float(duration_sec)):
            errors.append(
                f"click_at_rel ({c_val}) must satisfy 0 <= click_at_rel < scene duration ({duration_sec})"
            )

    if "cursor_start" in params and params["cursor_start"] is not None:
        cs = params["cursor_start"]
        if (
            not isinstance(cs, (list, tuple))
            or len(cs) != 2
            or not all(not isinstance(v, bool) and isinstance(v, (int, float)) and 0.0 <= float(v) <= 1.0 for v in cs)
        ):
            errors.append("cursor_start must be [x_norm, y_norm] within [0, 1]")

    if dkind == "setting_dialog":
        ctrl = str(params.get("control_kind", "toggle")).strip().lower()
        if ctrl not in VALID_CONTROL_KINDS:
            errors.append(f"Invalid control_kind: {ctrl!r}")
        for bkey in ("initial_on", "target_on"):
            if bkey in params and not isinstance(params[bkey], bool):
                errors.append(f"{bkey} must be a boolean")
        if "segmented_options" in params and params["segmented_options"] is not None:
            opts = params["segmented_options"]
            if (
                not isinstance(opts, (list, tuple))
                or len(opts) != 2
                or not all(str(item).strip() for item in opts)
            ):
                errors.append("segmented_options must contain exactly 2 non-empty labels")

    return errors


# ---------------------------------------------------------------------------
# Deterministic timing & cursor kinematics (mirrored 1:1 in MockUi.tsx)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MockTimingState:
    rel: float
    dur: float
    click_at: float
    move_start: float
    hover_start: float
    press_start: float
    ripple_dur: float
    transition_dur: float
    zoom_progress: float
    cursor_progress: float
    park_progress: float
    transition_progress: float
    ripple_progress: float
    ripple_active: bool
    is_hovered: bool
    is_pressed: bool
    is_after: bool


@dataclass(frozen=True)
class CursorState:
    x: float
    y: float
    scale: float
    opacity: float
    visible: bool
    pressed: bool


def compute_mock_timing(
    rel: float,
    dur: float,
    params: Mapping[str, Any],
) -> MockTimingState:
    """Compute exact deterministic interaction phases for a frame at rel seconds."""
    safe_dur = max(0.05, float(dur) if math.isfinite(dur) else 0.05)
    safe_rel = max(0.0, float(rel) if math.isfinite(rel) else 0.0)

    raw_click = params.get("click_at_rel")
    if raw_click is None or isinstance(raw_click, bool):
        click_at = safe_dur * 0.48
    else:
        cf = float(raw_click)
        click_at = max(0.0, min(safe_dur, cf if math.isfinite(cf) else safe_dur * 0.48))

    move_span = min(0.85, max(0.24, safe_dur * 0.32))
    move_start = max(0.0, click_at - move_span)
    press_span = min(0.12, max(0.04, safe_dur * 0.05))
    press_start = max(move_start, click_at - press_span)
    hover_span = min(0.16, max(0.06, safe_dur * 0.06))
    hover_start = max(move_start, press_start - hover_span)
    ripple_dur = min(0.48, max(0.20, safe_dur * 0.18))
    transition_dur = min(0.28, max(0.12, safe_dur * 0.11))
    zoom_dur = min(0.32, max(0.12, safe_dur * 0.14))

    zoom_progress = ease_out_cubic(safe_rel / zoom_dur)
    cursor_progress = (
        ease_in_out_cubic((safe_rel - move_start) / max(0.05, press_start - move_start))
        if safe_rel >= move_start
        else 0.0
    )
    park_dur = min(0.45, max(0.18, safe_dur * 0.18))
    park_progress = ease_out_cubic((safe_rel - click_at) / park_dur) if safe_rel >= click_at else 0.0

    is_hovered = hover_start <= safe_rel < click_at
    is_pressed = press_start <= safe_rel < click_at
    is_after = safe_rel >= click_at

    transition_progress = (
        ease_out_cubic((safe_rel - click_at) / transition_dur) if is_after else 0.0
    )
    ripple_active = click_at <= safe_rel < (click_at + ripple_dur)
    ripple_progress = (
        ease_out_cubic((safe_rel - click_at) / ripple_dur) if ripple_active else 0.0
    )

    return MockTimingState(
        rel=safe_rel,
        dur=safe_dur,
        click_at=click_at,
        move_start=move_start,
        hover_start=hover_start,
        press_start=press_start,
        ripple_dur=ripple_dur,
        transition_dur=transition_dur,
        zoom_progress=zoom_progress,
        cursor_progress=cursor_progress,
        park_progress=park_progress,
        transition_progress=transition_progress,
        ripple_progress=ripple_progress,
        ripple_active=ripple_active,
        is_hovered=is_hovered,
        is_pressed=is_pressed,
        is_after=is_after,
    )


def compute_cursor_point(
    timing: MockTimingState,
    start_xy: Tuple[float, float],
    target_xy: Tuple[float, float],
    park_xy: Tuple[float, float],
    *,
    show_cursor: bool = True,
) -> CursorState:
    """Compute exact pointer tip coordinates, press scale, and opacity."""
    if not show_cursor:
        return CursorState(x=target_xy[0], y=target_xy[1], scale=1.0, opacity=0.0, visible=False, pressed=False)

    if timing.is_after:
        x = target_xy[0] + (park_xy[0] - target_xy[0]) * timing.park_progress
        y = target_xy[1] + (park_xy[1] - target_xy[1]) * timing.park_progress
        scale = 0.88 + 0.12 * min(1.0, timing.park_progress * 2.5)
        opacity = 1.0 - 0.28 * timing.park_progress
        return CursorState(x=x, y=y, scale=scale, opacity=opacity, visible=True, pressed=False)

    x = start_xy[0] + (target_xy[0] - start_xy[0]) * timing.cursor_progress
    y = start_xy[1] + (target_xy[1] - start_xy[1]) * timing.cursor_progress
    if timing.is_pressed:
        return CursorState(x=x, y=y + 3.0, scale=0.88, opacity=1.0, visible=True, pressed=True)
    return CursorState(x=x, y=y, scale=1.0, opacity=1.0, visible=True, pressed=False)


# ---------------------------------------------------------------------------
# Shared geometry builders (scaled consistently against BASE_W / BASE_H)
# ---------------------------------------------------------------------------


def _clamp_y_norm(params: Mapping[str, Any]) -> float:
    raw = params.get("diagram_y_norm", DEFAULT_DIAGRAM_Y_NORM)
    try:
        val = float(raw)
    except (TypeError, ValueError):
        val = DEFAULT_DIAGRAM_Y_NORM
    if not math.isfinite(val):
        val = DEFAULT_DIAGRAM_Y_NORM
    return max(0.38, min(0.74, val))


def _resolve_badge(params: Mapping[str, Any]) -> str:
    illustrative = params.get("illustrative", True)
    if illustrative is False:
        return ""
    if "badge" in params and params["badge"] is not None:
        return str(params["badge"]).strip().upper()
    return "ILLUSTRATIVE"


def compute_state_rollback_layout(
    width: int,
    height: int,
    params: Mapping[str, Any],
) -> Dict[str, Any]:
    """Compute exact 1080x1920-proportional layout coordinates for state_rollback."""
    sx = width / BASE_W
    sy = height / BASE_H
    s = min(sx, sy)
    card_w = ROLLBACK_CARD_W * s
    card_h = ROLLBACK_CARD_H * s
    card_x = (width - card_w) / 2.0
    cy = height * _clamp_y_norm(params)
    card_y = cy - card_h / 2.0

    btn_w = 432.0 * s
    btn_h = 108.0 * s
    btn_x = card_x + (card_w - btn_w) / 2.0
    btn_y = card_y + 452.0 * s
    btn_cx = btn_x + btn_w / 2.0
    btn_cy = btn_y + btn_h / 2.0

    # Place click point inside the right side of the button so text stays unobstructed.
    target_xy = (btn_cx + 132.0 * s, btn_cy + 14.0 * s)
    raw_start = params.get("cursor_start")
    if isinstance(raw_start, (list, tuple)) and len(raw_start) == 2:
        start_xy = (float(raw_start[0]) * width, float(raw_start[1]) * height)
    else:
        start_xy = (min(width - 96.0 * s, card_x + card_w - 58.0 * s), card_y + card_h - 10.0 * s)
    park_xy = (
        min(width - 90.0 * s, target_xy[0] + 92.0 * s),
        min(height - 150.0 * s, target_xy[1] + 58.0 * s),
    )

    return {
        "s": s,
        "card": (card_x, card_y, card_x + card_w, card_y + card_h),
        "card_w": card_w,
        "card_h": card_h,
        "chrome_h": CHROME_H * s,
        "rail_y": card_y + 158.0 * s,
        "icon_cy": card_y + 292.0 * s,
        "icon_cx": card_x + 258.0 * s,
        "title_cx": card_x + 516.0 * s,
        "title_y": card_y + 292.0 * s,
        "detail_y": card_y + 382.0 * s,
        "btn": (btn_x, btn_y, btn_x + btn_w, btn_y + btn_h),
        "btn_w": btn_w,
        "btn_h": btn_h,
        "btn_cx": btn_cx,
        "btn_cy": btn_cy,
        "start_xy": start_xy,
        "target_xy": target_xy,
        "park_xy": park_xy,
    }


def compute_setting_dialog_layout(
    width: int,
    height: int,
    params: Mapping[str, Any],
) -> Dict[str, Any]:
    """Compute exact 1080x1920-proportional layout coordinates for setting_dialog."""
    sx = width / BASE_W
    sy = height / BASE_H
    s = min(sx, sy)
    card_w = DIALOG_CARD_W * s
    card_h = DIALOG_CARD_H * s
    card_x = (width - card_w) / 2.0
    cy = height * _clamp_y_norm(params)
    card_y = cy - card_h / 2.0

    ctrl = str(params.get("control_kind", "toggle")).strip().lower()
    if ctrl not in VALID_CONTROL_KINDS:
        ctrl = "toggle"
    initial_on = bool(params.get("initial_on", False))
    target_on = bool(params.get("target_on", True))

    # Control-specific target geometry.
    toggle_w = 236.0 * s
    toggle_h = 112.0 * s
    toggle_x = card_x + card_w - 64.0 * s - toggle_w
    toggle_y = card_y + 218.0 * s
    toggle_cy = toggle_y + toggle_h / 2.0

    seg_w = 800.0 * s
    seg_h = 108.0 * s
    seg_x = card_x + (card_w - seg_w) / 2.0
    seg_y = card_y + 292.0 * s
    seg_cy = seg_y + seg_h / 2.0

    btn_w = 460.0 * s
    btn_h = 104.0 * s
    btn_x = card_x + (card_w - btn_w) / 2.0
    btn_y = card_y + 296.0 * s
    btn_cy = btn_y + btn_h / 2.0

    if ctrl == "toggle":
        knob_on_x = toggle_x + toggle_w - toggle_h / 2.0
        knob_off_x = toggle_x + toggle_h / 2.0
        target_xy = (knob_on_x if target_on else knob_off_x, toggle_cy + 10.0 * s)
        park_xy = (
            min(width - 90.0 * s, target_xy[0] + 24.0 * s),
            min(height - 150.0 * s, toggle_y + toggle_h + 44.0 * s),
        )
    elif ctrl == "segmented":
        target_idx = 1 if target_on else 0
        opt_cx = seg_x + seg_w * (0.75 if target_idx == 1 else 0.25)
        target_xy = (opt_cx + 68.0 * s, seg_cy + 14.0 * s)
        park_xy = (
            min(width - 96.0 * s, card_x + card_w - 76.0 * s),
            min(height - 150.0 * s, card_y + card_h + 12.0 * s),
        )
    else:
        target_xy = (btn_x + btn_w / 2.0 + 132.0 * s, btn_cy + 14.0 * s)
        park_xy = (
            min(width - 96.0 * s, card_x + card_w - 76.0 * s),
            min(height - 150.0 * s, card_y + card_h + 12.0 * s),
        )

    raw_start = params.get("cursor_start")
    if isinstance(raw_start, (list, tuple)) and len(raw_start) == 2:
        start_xy = (float(raw_start[0]) * width, float(raw_start[1]) * height)
    else:
        start_xy = (min(width - 92.0 * s, card_x + card_w - 40.0 * s), min(height - 180.0 * s, card_y + card_h + 18.0 * s))

    return {
        "s": s,
        "ctrl": ctrl,
        "initial_on": initial_on,
        "target_on": target_on,
        "card": (card_x, card_y, card_x + card_w, card_y + card_h),
        "card_w": card_w,
        "card_h": card_h,
        "chrome_h": CHROME_H * s,
        "toggle": (toggle_x, toggle_y, toggle_x + toggle_w, toggle_y + toggle_h),
        "toggle_w": toggle_w,
        "toggle_h": toggle_h,
        "seg": (seg_x, seg_y, seg_x + seg_w, seg_y + seg_h),
        "seg_w": seg_w,
        "seg_h": seg_h,
        "btn": (btn_x, btn_y, btn_x + btn_w, btn_y + btn_h),
        "btn_w": btn_w,
        "btn_h": btn_h,
        "footer_y": card_y + 476.0 * s,
        "start_xy": start_xy,
        "target_xy": target_xy,
        "park_xy": park_xy,
    }


# ---------------------------------------------------------------------------
# Crisp vector rendering helpers (RGBA compositing + 2x supersampled sprites)
# ---------------------------------------------------------------------------


def _composite_rgba(dst: Image.Image, src: Image.Image, x: int, y: int) -> None:
    """Safely alpha-composite RGBA src onto RGB dst even when partially out of bounds."""
    if src.width <= 0 or src.height <= 0:
        return
    sx0 = max(0, -x)
    sy0 = max(0, -y)
    dx0 = max(0, x)
    dy0 = max(0, y)
    cw = min(src.width - sx0, dst.width - dx0)
    ch = min(src.height - sy0, dst.height - dy0)
    if cw <= 0 or ch <= 0:
        return
    crop_src = src.crop((sx0, sy0, sx0 + cw, sy0 + ch))
    if dst.mode == "RGBA":
        base = dst.crop((dx0, dy0, dx0 + cw, dy0 + ch))
        dst.paste(Image.alpha_composite(base, crop_src), (dx0, dy0))
    else:
        base = dst.crop((dx0, dy0, dx0 + cw, dy0 + ch)).convert("RGBA")
        dst.paste(Image.alpha_composite(base, crop_src).convert("RGB"), (dx0, dy0))


def _scale_patch_alpha(patch: Image.Image, alpha_mul: float) -> Image.Image:
    mul = clamp01(alpha_mul)
    if mul >= 0.999:
        return patch
    if mul <= 0.001:
        return Image.new("RGBA", patch.size, (0, 0, 0, 0))
    arr = np.array(patch, dtype=np.uint8, copy=True)
    arr[:, :, 3] = np.clip(arr[:, :, 3].astype(np.float32) * mul, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


@functools.lru_cache(maxsize=24)
def _make_shadow_patch(w: int, h: int, radius: int, blur: int, alpha: int) -> Image.Image:
    pad = blur * 2 + 8
    patch = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(patch).rounded_rectangle(
        (pad, pad, pad + w, pad + h),
        radius=radius,
        fill=(6, 10, 20, alpha),
    )
    return patch.filter(ImageFilter.GaussianBlur(radius=blur))


def _draw_card_shell(
    im: Image.Image,
    rect: Tuple[float, float, float, float],
    radius: float,
    chrome_h: float,
    mp: MockPalette,
    scale: float,
    *,
    shadow_alpha: int = 86,
    border_width: int = 4,
    border_color: Optional[str] = None,
) -> None:
    x0, y0, x1, y1 = (int(round(v)) for v in rect)
    w = max(8, x1 - x0)
    h = max(8, y1 - y0)
    rad = max(4, int(round(radius)))
    blur = max(6, int(round(18 * scale)))
    pad = blur * 2 + 8
    shadow = _make_shadow_patch(w, h, rad, blur, shadow_alpha)
    _composite_rgba(im, shadow, x0 - pad, y0 - pad + int(round(16 * scale)))

    # Card base & clipped chrome header strip.
    card_patch = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=rad, fill=255)
    body = Image.new("RGBA", (w, h), (*hex_to_rgb(mp.card_bg), 255))
    bd = ImageDraw.Draw(body)
    ch = max(4, int(round(chrome_h)))
    bd.rectangle((0, 0, w, ch), fill=(*hex_to_rgb(mp.chrome_bg), 255))
    bd.line((0, ch, w, ch), fill=(*hex_to_rgb(mp.hairline), 255), width=max(2, int(round(2 * scale))))
    card_patch.paste(body, (0, 0), mask)

    stroke_hex = border_color or mp.card_border
    ImageDraw.Draw(card_patch).rounded_rectangle(
        (0, 0, w - 1, h - 1),
        radius=rad,
        outline=(*hex_to_rgb(stroke_hex), 255),
        width=max(2, int(round(border_width * scale))),
    )
    _composite_rgba(im, card_patch, x0, y0)


@functools.lru_cache(maxsize=16)
def _make_cursor_sprite(scale_key: int) -> Tuple[Image.Image, int]:
    """Build a 2x-supersampled crisp RGBA arrow pointer with tip offset (pad, pad)."""
    s = scale_key / 100.0
    ss = 2
    pad = int(round(22 * s))
    w = int(round(88 * s)) + pad * 2
    h = int(round(112 * s)) + pad * 2
    hi = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hi)

    pts = [((pad + px * s) * ss, (pad + py * s) * ss) for px, py in _CURSOR_POLY]
    shadow_pts = [(px + 3 * s * ss, py + 6 * s * ss) for px, py in pts]
    hd.polygon(shadow_pts, fill=(5, 8, 16, 95))
    hi = hi.filter(ImageFilter.GaussianBlur(radius=3 * s))

    hd = ImageDraw.Draw(hi)
    hd.polygon(pts, fill=(18, 20, 26, 255), outline=(255, 255, 255, 255), width=max(2, int(round(4 * s * ss))))
    # Re-stroke cleanly with rounded-feeling thick white rim + inner dark fill.
    hd.line(pts + [pts[0]], fill=(255, 255, 255, 255), width=max(4, int(round(6 * s * ss))), joint="curve")
    hd.polygon(pts, fill=(18, 20, 26, 255))
    sprite = hi.resize((w, h), Image.Resampling.LANCZOS)
    return sprite, pad


def _draw_cursor_arrow(
    im: Image.Image,
    cursor: CursorState,
    scale: float,
) -> None:
    if not cursor.visible or cursor.opacity <= 0.01:
        return
    key = max(25, int(round(scale * cursor.scale * 100)))
    sprite, pad = _make_cursor_sprite(key)
    patch = _scale_patch_alpha(sprite, cursor.opacity)
    _composite_rgba(im, patch, int(round(cursor.x - pad)), int(round(cursor.y - pad)))


def _draw_ripple(
    im: Image.Image,
    center: Tuple[float, float],
    progress: float,
    color_hex: str,
    scale: float,
) -> None:
    p = clamp01(progress)
    if p <= 0.0 or p >= 1.0:
        return
    r = (26.0 + 108.0 * p) * scale
    stroke = max(2, int(round((9.0 - 6.5 * p) * scale)))
    alpha = int(round(220 * (1.0 - p)))
    pad = stroke + 8
    size = int(math.ceil(r * 2)) + pad * 2
    patch = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(patch)
    d.ellipse((pad, pad, size - pad, size - pad), outline=(*hex_to_rgb(color_hex), alpha), width=stroke)
    _composite_rgba(im, patch, int(round(center[0] - size / 2.0)), int(round(center[1] - size / 2.0)))


def _draw_status_badge(
    im: Image.Image,
    cx: float,
    cy: float,
    radius: float,
    kind: str,  # "x" | "check"
    fill_hex: str,
    fg_hex: str,
    border_hex: str,
    scale: float,
    draw_progress: float = 1.0,
) -> None:
    ss = 2
    r = max(10, int(round(radius)))
    pad = max(6, int(round(8 * scale)))
    size = (r + pad) * 2
    hi = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hi)
    c = (size * ss) / 2.0
    rr = r * ss
    hd.ellipse(
        (c - rr, c - rr, c + rr, c + rr),
        fill=(*hex_to_rgb(fill_hex), 255),
        outline=(*hex_to_rgb(border_hex), 255),
        width=max(2, int(round(5 * scale * ss))),
    )
    sw = max(3, int(round(9 * scale * ss)))
    fg = (*hex_to_rgb(fg_hex), 255)
    p = clamp01(draw_progress)
    if kind == "x":
        arm = r * 0.42 * ss
        hd.line((c - arm, c - arm, c + arm, c + arm), fill=fg, width=sw)
        hd.line((c + arm, c - arm, c - arm, c + arm), fill=fg, width=sw)
    else:
        p1 = (c - r * 0.42 * ss, c + r * 0.02 * ss)
        p2 = (c - r * 0.10 * ss, c + r * 0.34 * ss)
        p3 = (c + r * 0.44 * ss, c - r * 0.30 * ss)
        if p <= 0.45:
            q = clamp01(p / 0.45)
            mid = (p1[0] + (p2[0] - p1[0]) * q, p1[1] + (p2[1] - p1[1]) * q)
            hd.line((p1, mid), fill=fg, width=sw)
        else:
            q = clamp01((p - 0.45) / 0.55)
            end = (p2[0] + (p3[0] - p2[0]) * q, p2[1] + (p3[1] - p2[1]) * q)
            hd.line((p1, p2, end), fill=fg, width=sw, joint="curve")
    patch = hi.resize((size, size), Image.Resampling.LANCZOS)
    _composite_rgba(im, patch, int(round(cx - size / 2.0)), int(round(cy - size / 2.0)))


def _draw_arrow_right(
    im: Image.Image,
    cx: float,
    cy: float,
    length: float,
    color_hex: str,
    scale: float,
) -> None:
    d = ImageDraw.Draw(im)
    rgb = hex_to_rgb(color_hex)
    half = length / 2.0
    sw = max(2, int(round(5 * scale)))
    head = 12.0 * scale
    d.line((cx - half, cy, cx + half, cy), fill=rgb, width=sw)
    d.line((cx + half - head, cy - head, cx + half, cy), fill=rgb, width=sw)
    d.line((cx + half - head, cy + head, cx + half, cy), fill=rgb, width=sw)


def _draw_sliders_icon(
    im: Image.Image,
    cx: float,
    cy: float,
    size: float,
    color_hex: str,
    card_bg: str,
    scale: float,
) -> None:
    d = ImageDraw.Draw(im)
    rgb = hex_to_rgb(color_hex)
    bg = hex_to_rgb(card_bg)
    half = size / 2.0
    sw = max(2, int(round(4 * scale)))
    knob_r = max(3, int(round(5 * scale)))
    for dy, kx in ((-0.32, -0.22), (0.0, 0.25), (0.32, -0.05)):
        yy = cy + dy * size
        d.line((cx - half, yy, cx + half, yy), fill=rgb, width=sw)
        xx = cx + kx * size
        d.ellipse((xx - knob_r, yy - knob_r, xx + knob_r, yy + knob_r), fill=bg, outline=rgb, width=max(2, sw - 1))


def _draw_chrome_header(
    im: Image.Image,
    rect: Tuple[float, float, float, float],
    chrome_h: float,
    title: str,
    badge: str,
    fonts: FontBank,
    font_name: str,
    mp: MockPalette,
    scale: float,
    *,
    show_sliders: bool = False,
) -> None:
    x0, y0, x1, _ = rect
    cy = y0 + chrome_h / 2.0
    d = ImageDraw.Draw(im)

    if show_sliders:
        _draw_sliders_icon(im, x0 + 48 * scale, cy, 30 * scale, mp.ink, mp.chrome_bg, scale)
        title_left = x0 + 82 * scale
    else:
        dot_r = 7 * scale
        dot_colors = ("#EF4444", "#F59E0B", "#22C55E")
        for idx, col in enumerate(dot_colors):
            dx = x0 + (42 + idx * 24) * scale
            d.ellipse((dx - dot_r, cy - dot_r, dx + dot_r, cy + dot_r), fill=hex_to_rgb(col))
        title_left = x0 + 122 * scale

    badge_w = 0.0
    if badge:
        badge_font_sz = max(12, int(round(26 * scale)))
        plan = fit_text_block(
            fonts,
            badge,
            badge_font_sz,
            font_name,
            260 * scale,
            max_lines=1,
            min_size=max(12, int(round(20 * scale))),
            wrap=False,
        )
        text_w = max(plan.line_widths, default=80 * scale)
        badge_w = max(148 * scale, text_w + 36 * scale)
        badge_h = 42 * scale
        bx1 = x1 - 28 * scale
        bx0 = bx1 - badge_w
        by0 = cy - badge_h / 2.0
        by1 = cy + badge_h / 2.0
        d.rounded_rectangle(
            (bx0, by0, bx1, by1),
            radius=int(round(badge_h / 2.0)),
            fill=hex_to_rgb(mp.badge_bg),
            outline=hex_to_rgb(mp.badge_border),
            width=max(1, int(round(2 * scale))),
        )
        draw_centered_text(
            im,
            fonts,
            badge,
            y=cy,
            size=badge_font_sz,
            font_name=font_name,
            color=mp.badge_fg,
            x=(bx0 + bx1) / 2.0,
            max_width=badge_w - 22 * scale,
            max_lines=1,
            min_size=max(12, int(round(20 * scale))),
            wrap=False,
        )

    if title:
        right_edge = (x1 - 44 * scale - badge_w) if badge else (x1 - 36 * scale)
        avail_w = max(100 * scale, right_edge - title_left)
        _draw_left_aligned_text(
            im,
            fonts,
            title,
            left_x=title_left,
            y=cy,
            size=max(12, int(round(34 * scale))),
            font_name=font_name,
            color=mp.muted_ink,
            max_width=avail_w,
            max_lines=1,
            min_size=max(12, int(round(26 * scale))),
        )


def _draw_left_aligned_text(
    im: Image.Image,
    fonts: FontBank,
    text: str,
    left_x: float,
    y: float,
    size: int,
    font_name: str,
    color: str,
    max_width: float,
    *,
    max_lines: int = 2,
    min_size: int = 28,
) -> Tuple[int, int, int, int]:
    """Draw left-aligned adaptive text while reusing fit_text_block for width parity."""
    if not text or not text.strip():
        return (int(left_x), int(y), int(left_x), int(y))
    plan = fit_text_block(
        fonts,
        text,
        size,
        font_name,
        max_width,
        max_lines=max_lines,
        min_size=min_size,
        wrap=(max_lines > 1),
    )
    if not plan.lines:
        return (int(left_x), int(y), int(left_x), int(y))
    line_w = max(plan.line_widths, default=0.0)
    return draw_centered_text(
        im,
        fonts,
        text,
        y=y,
        size=size,
        font_name=font_name,
        color=color,
        x=left_x + line_w / 2.0,
        max_width=max_width,
        max_lines=max_lines,
        min_size=min_size,
        wrap=(max_lines > 1),
    )


def _draw_state_rail(
    im: Image.Image,
    card_rect: Tuple[float, float, float, float],
    rail_y: float,
    before_title: str,
    after_title: str,
    transition_progress: float,
    fonts: FontBank,
    font_name: str,
    mp: MockPalette,
    scale: float,
) -> None:
    x0, _, x1, _ = card_rect
    cx = (x0 + x1) / 2.0
    pill_w = 278 * scale
    pill_h = 68 * scale
    arrow_gap = 104 * scale
    d = ImageDraw.Draw(im)

    p = clamp01(transition_progress)
    left_x0 = cx - arrow_gap / 2.0 - pill_w
    right_x0 = cx + arrow_gap / 2.0
    py0 = rail_y - pill_h / 2.0
    py1 = rail_y + pill_h / 2.0

    # Broken pill (strong pre-click, muted post-click)
    l_bg = _mix_hex(BROKEN_BG, mp.chrome_bg, p)
    l_border = _mix_hex(BROKEN_BORDER, mp.hairline, p)
    l_fg = _mix_hex(BROKEN_FG, mp.muted_ink, p)
    d.rounded_rectangle(
        (left_x0, py0, left_x0 + pill_w, py1),
        radius=int(round(pill_h / 2.0)),
        fill=hex_to_rgb(l_bg),
        outline=hex_to_rgb(l_border),
        width=max(2, int(round((4 - p * 1.5) * scale))),
    )
    draw_centered_text(
        im,
        fonts,
        before_title,
        y=rail_y,
        size=max(12, int(round(36 * scale))),
        font_name=font_name,
        color=l_fg,
        x=left_x0 + pill_w / 2.0,
        max_width=pill_w - 40 * scale,
        max_lines=1,
        min_size=max(12, int(round(26 * scale))),
        wrap=False,
    )

    # Arrow between states
    arrow_col = _mix_hex(mp.muted_ink, WORKS_BORDER, p)
    _draw_arrow_right(im, cx, rail_y, 58 * scale, arrow_col, scale)

    # Works pill (muted pre-click, strong post-click)
    r_bg = _mix_hex(mp.chrome_bg, WORKS_BG, p)
    r_border = _mix_hex(mp.hairline, WORKS_BORDER, p)
    r_fg = _mix_hex(mp.muted_ink, WORKS_FG, p)
    d.rounded_rectangle(
        (right_x0, py0, right_x0 + pill_w, py1),
        radius=int(round(pill_h / 2.0)),
        fill=hex_to_rgb(r_bg),
        outline=hex_to_rgb(r_border),
        width=max(2, int(round((2.5 + p * 1.5) * scale))),
    )
    draw_centered_text(
        im,
        fonts,
        after_title,
        y=rail_y,
        size=max(12, int(round(36 * scale))),
        font_name=font_name,
        color=r_fg,
        x=right_x0 + pill_w / 2.0,
        max_width=pill_w - 40 * scale,
        max_lines=1,
        min_size=max(12, int(round(26 * scale))),
        wrap=False,
    )


# ---------------------------------------------------------------------------
# Variant 1: state_rollback (Broken [Roll back] -> Works)
# ---------------------------------------------------------------------------


def draw_state_rollback(
    im: Image.Image,
    tl: UnifiedTimeline,
    rel: float,
    dur: float,
    params: Mapping[str, Any],
    fonts: FontBank,
    text_hex: str,  # unused directly; derived via contrast-safe MockPalette
    accent_hex: str,
) -> None:
    """Draw the phone-legible 2-state Broken [Roll back] -> Works mock UI."""
    del text_hex
    pal = tl.art_direction.palette
    typ = tl.art_direction.typography
    surface_key = str(params.get("surface", "primary"))
    mp = resolve_mock_palette(surface_key, pal, accent_override=accent_hex)
    timing = compute_mock_timing(rel, dur, params)
    lay = compute_state_rollback_layout(im.width, im.height, params)
    s = lay["s"]

    before_title = str(params.get("before_title", "Broken"))
    before_detail = str(params.get("before_detail", "Export failed"))
    after_title = str(params.get("after_title", "Works"))
    after_detail = str(params.get("after_detail", "Restored cleanly"))
    button_label = str(params.get("button_label", "Roll back"))
    clicked_label = str(params.get("clicked_label", "Rolled back"))
    window_title = str(params.get("window_title", "Release status"))
    badge = _resolve_badge(params)

    card_rect = lay["card"]
    border_col = _mix_hex(mp.card_border, WORKS_BORDER, timing.transition_progress * 0.55)
    _draw_card_shell(
        im,
        card_rect,
        radius=36 * s,
        chrome_h=lay["chrome_h"],
        mp=mp,
        scale=s,
        border_width=4,
        border_color=border_col,
    )
    _draw_chrome_header(
        im,
        card_rect,
        lay["chrome_h"],
        window_title,
        badge,
        fonts,
        typ.sans_font,
        mp,
        s,
        show_sliders=False,
    )

    _draw_state_rail(
        im,
        card_rect,
        lay["rail_y"],
        before_title,
        after_title,
        timing.transition_progress,
        fonts,
        typ.sans_font,
        mp,
        s,
    )

    # Render state body onto a transparent local patch when crossfading.
    card_x0, card_y0, card_x1, card_y1 = card_rect
    panel_x0 = int(round(card_x0 + 24 * s))
    panel_y0 = int(round(card_y0 + 210 * s))
    panel_w = max(16, int(round(card_x1 - card_x0 - 48 * s)))
    panel_h = max(16, int(round(card_y1 - card_y0 - 228 * s)))

    def _draw_status_lockup(
        dst: Image.Image,
        ox: float,
        oy: float,
        kind: str,
        title: str,
        fill_hex: str,
        fg_hex: str,
        border_hex: str,
        check_p: float,
    ) -> None:
        card_cx = (card_x0 + card_x1) / 2.0
        badge_r = 48.0 * s
        gap = 28.0 * s
        max_title_w = panel_w - (badge_r * 2.0 + gap + 96.0 * s)
        t_size = max(12, int(round(76 * s)))
        t_min = max(12, int(round(48 * s)))
        plan = fit_text_block(
            fonts,
            title,
            t_size,
            typ.display_font,
            max_title_w,
            max_lines=1,
            min_size=t_min,
            wrap=False,
        )
        title_w = max(plan.line_widths, default=120.0 * s)
        group_w = badge_r * 2.0 + gap + title_w
        group_x0 = card_cx - group_w / 2.0
        _draw_status_badge(
            dst,
            (group_x0 + badge_r) - ox,
            lay["icon_cy"] - oy,
            badge_r,
            kind,
            fill_hex,
            fg_hex,
            border_hex,
            s,
            draw_progress=check_p,
        )
        _draw_left_aligned_text(
            dst,
            fonts,
            title,
            left_x=(group_x0 + badge_r * 2.0 + gap) - ox,
            y=lay["title_y"] - oy,
            size=t_size,
            font_name=typ.display_font,
            color=fg_hex,
            max_width=max_title_w,
            max_lines=1,
            min_size=t_min,
        )

    def _draw_broken_layer(dst: Image.Image, ox: float, oy: float) -> None:
        _draw_status_lockup(dst, ox, oy, "x", before_title, BROKEN_BG, BROKEN_FG, BROKEN_BORDER, 1.0)
        if before_detail:
            draw_centered_text(
                dst,
                fonts,
                before_detail,
                y=lay["detail_y"] - oy,
                size=max(12, int(round(40 * s))),
                font_name=typ.sans_font,
                color=mp.muted_ink,
                x=(card_x0 + card_x1) / 2.0 - ox,
                max_width=panel_w - 64 * s,
                max_lines=1,
                min_size=max(12, int(round(32 * s))),
                wrap=False,
            )

        bx0, by0, bx1, by1 = lay["btn"]
        btn_scale = 0.96 if timing.is_pressed else 1.0
        dy_press = 4.0 * s if timing.is_pressed else 0.0
        bw = (bx1 - bx0) * btn_scale
        bh = (by1 - by0) * btn_scale
        bcx = (bx0 + bx1) / 2.0 - ox
        bcy = (by0 + by1) / 2.0 - oy + dy_press
        rb = (bcx - bw / 2.0, bcy - bh / 2.0, bcx + bw / 2.0, bcy + bh / 2.0)

        bd = ImageDraw.Draw(dst)
        if timing.is_hovered or timing.is_pressed:
            halo = int(round(8 * s))
            bd.rounded_rectangle(
                (rb[0] - halo, rb[1] - halo, rb[2] + halo, rb[3] + halo),
                radius=int(round(28 * s)),
                outline=(*hex_to_rgb(mp.ripple_color), 190),
                width=max(2, int(round(5 * s))),
            )
        fill_hex = mp.button_pressed_bg if timing.is_pressed else mp.button_bg
        bd.rounded_rectangle(
            rb,
            radius=int(round(24 * s)),
            fill=(*hex_to_rgb(fill_hex), 255),
            outline=(*hex_to_rgb(mp.button_border), 255),
            width=max(2, int(round(4 * s))),
        )
        draw_centered_text(
            dst,
            fonts,
            button_label,
            y=bcy,
            size=max(12, int(round(44 * s))),
            font_name=typ.sans_font,
            color=mp.button_fg,
            x=bcx,
            max_width=bw - 44 * s,
            max_lines=1,
            min_size=max(12, int(round(32 * s))),
            wrap=False,
        )

    def _draw_works_layer(dst: Image.Image, ox: float, oy: float, check_p: float) -> None:
        _draw_status_lockup(dst, ox, oy, "check", after_title, WORKS_BG, WORKS_FG, WORKS_BORDER, check_p)
        if after_detail:
            draw_centered_text(
                dst,
                fonts,
                after_detail,
                y=lay["detail_y"] - oy,
                size=max(12, int(round(40 * s))),
                font_name=typ.sans_font,
                color=mp.muted_ink,
                x=(card_x0 + card_x1) / 2.0 - ox,
                max_width=panel_w - 64 * s,
                max_lines=1,
                min_size=max(12, int(round(32 * s))),
                wrap=False,
            )

        bx0, by0, bx1, by1 = lay["btn"]
        rb = (bx0 - ox, by0 - oy, bx1 - ox, by1 - oy)
        bd = ImageDraw.Draw(dst)
        bd.rounded_rectangle(
            rb,
            radius=int(round(24 * s)),
            fill=(*hex_to_rgb(WORKS_BG), 255),
            outline=(*hex_to_rgb(WORKS_BORDER), 255),
            width=max(2, int(round(4 * s))),
        )
        draw_centered_text(
            dst,
            fonts,
            clicked_label,
            y=(rb[1] + rb[3]) / 2.0,
            size=max(12, int(round(44 * s))),
            font_name=typ.sans_font,
            color=WORKS_FG,
            x=(rb[0] + rb[2]) / 2.0,
            max_width=(bx1 - bx0) - 44 * s,
            max_lines=1,
            min_size=max(12, int(round(32 * s))),
            wrap=False,
        )

    # Two-stage swap (fade Broken out over 0..0.42, fade Works in over 0.42..1.0)
    # so text never double-prints mid-transition.
    p = timing.transition_progress
    if p <= 0.001:
        _draw_broken_layer(im, 0.0, 0.0)
    elif p >= 0.999:
        _draw_works_layer(im, 0.0, 0.0, 1.0)
    elif p < 0.42:
        out_alpha = 1.0 - (p / 0.42)
        before_patch = Image.new("RGBA", (panel_w, panel_h), (0, 0, 0, 0))
        _draw_broken_layer(before_patch, panel_x0, panel_y0)
        lift_y = int(round(-10 * s * (p / 0.42)))
        _composite_rgba(im, _scale_patch_alpha(before_patch, out_alpha), panel_x0, panel_y0 + lift_y)
    else:
        in_p = clamp01((p - 0.42) / 0.58)
        after_patch = Image.new("RGBA", (panel_w, panel_h), (0, 0, 0, 0))
        slide_y = int(round(14 * s * (1.0 - in_p)))
        _draw_works_layer(after_patch, panel_x0, panel_y0, in_p)
        _composite_rgba(im, _scale_patch_alpha(after_patch, in_p), panel_x0, panel_y0 + slide_y)

    if timing.ripple_active:
        _draw_ripple(im, lay["target_xy"], timing.ripple_progress, mp.ripple_color, s)

    cursor = compute_cursor_point(
        timing,
        lay["start_xy"],
        lay["target_xy"],
        lay["park_xy"],
        show_cursor=bool(params.get("show_cursor", True)),
    )
    _draw_cursor_arrow(im, cursor, s)


# ---------------------------------------------------------------------------
# Variant 2: setting_dialog (Magnified single-setting control dialog)
# ---------------------------------------------------------------------------


def _draw_context_skeleton(
    im: Image.Image,
    card_rect: Tuple[float, float, float, float],
    mp: MockPalette,
    scale: float,
) -> None:
    """Draw quiet wireframe settings rows behind the dialog to signal magnification."""
    x0, y0, x1, y1 = card_rect
    sx0 = x0 + 36 * scale
    sx1 = x1 - 36 * scale
    sy0 = y0 - 82 * scale
    sy1 = y1 + 82 * scale
    w = max(16, int(round(sx1 - sx0)))
    h = max(16, int(round(sy1 - sy0)))
    patch = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(patch)
    d.rounded_rectangle(
        (0, 0, w - 1, h - 1),
        radius=int(round(32 * scale)),
        fill=(*hex_to_rgb(mp.skeleton_bg), 150),
        outline=(*hex_to_rgb(mp.skeleton_border), 175),
        width=max(2, int(round(2 * scale))),
    )
    bar_fill = (*hex_to_rgb(mp.skeleton_bar), 165)
    for row_y in (28 * scale, h - 54 * scale):
        d.rounded_rectangle((36 * scale, row_y, w * 0.44, row_y + 24 * scale), radius=12, fill=bar_fill)
        d.rounded_rectangle((w - 134 * scale, row_y - 4 * scale, w - 36 * scale, row_y + 28 * scale), radius=16, fill=bar_fill)
    _composite_rgba(im, patch, int(round(sx0)), int(round(sy0)))


def draw_setting_dialog(
    im: Image.Image,
    tl: UnifiedTimeline,
    rel: float,
    dur: float,
    params: Mapping[str, Any],
    fonts: FontBank,
    text_hex: str,
    accent_hex: str,
) -> None:
    """Draw a magnified single-setting control dialog with deterministic state flip."""
    del text_hex
    pal = tl.art_direction.palette
    typ = tl.art_direction.typography
    surface_key = str(params.get("surface", "primary"))
    mp = resolve_mock_palette(surface_key, pal, accent_override=accent_hex)
    timing = compute_mock_timing(rel, dur, params)
    lay = compute_setting_dialog_layout(im.width, im.height, params)
    s = lay["s"]
    ctrl = lay["ctrl"]
    initial_on = lay["initial_on"]
    target_on = lay["target_on"]

    dialog_title = str(params.get("dialog_title", "Setting"))
    setting_label = str(params.get("setting_label", "Auto-retry"))
    setting_hint = str(params.get("setting_hint", "Stops duplicate runs"))
    before_state = str(params.get("before_state", "On" if initial_on else "Off"))
    after_state = str(params.get("after_state", "On" if target_on else "Off"))
    impact_note = str(params.get("impact_note", ""))
    badge = _resolve_badge(params)

    card_rect = lay["card"]
    _draw_context_skeleton(im, card_rect, mp, s)

    # Render the magnified dialog on a padded RGBA canvas when zooming in (0.90 -> 1.00).
    zoom_scale = 0.90 + 0.10 * timing.zoom_progress
    card_x0, card_y0, card_x1, card_y1 = card_rect
    pad = int(round(64 * s))
    full_w = int(round(card_x1 - card_x0)) + pad * 2
    full_h = int(round(card_y1 - card_y0)) + pad * 2
    ox = card_x0 - pad
    oy = card_y0 - pad

    local_card = (pad, pad, pad + (card_x1 - card_x0), pad + (card_y1 - card_y0))
    dialog_layer = Image.new("RGBA", (full_w, full_h), (0, 0, 0, 0))

    # Active semantic color for the magnified control.
    is_now_on = target_on if timing.is_after else initial_on
    on_track_col = WORKS_BORDER if str(params.get("active_tone", "success")) == "success" else mp.button_bg
    p_trans = timing.transition_progress
    on_level = (1.0 if initial_on else 0.0) + ((1.0 if target_on else 0.0) - (1.0 if initial_on else 0.0)) * p_trans

    border_col = _mix_hex(mp.card_border, on_track_col, on_level * 0.6)
    _draw_card_shell(
        dialog_layer,
        local_card,
        radius=38 * s,
        chrome_h=lay["chrome_h"],
        mp=mp,
        scale=s,
        shadow_alpha=98,
        border_width=5,
        border_color=border_col,
    )
    _draw_chrome_header(
        dialog_layer,
        local_card,
        lay["chrome_h"],
        dialog_title,
        badge,
        fonts,
        typ.sans_font,
        mp,
        s,
        show_sliders=True,
    )

    ld = ImageDraw.Draw(dialog_layer)
    if ctrl == "toggle":
        tx0, ty0, tx1, ty1 = (v - (ox if idx % 2 == 0 else oy) for idx, v in enumerate(lay["toggle"]))
        label_left = local_card[0] + 54 * s
        label_max_w = max(200 * s, tx0 - label_left - 34 * s)
        _draw_left_aligned_text(
            dialog_layer,
            fonts,
            setting_label,
            left_x=label_left,
            y=local_card[1] + 240 * s,
            size=max(12, int(round(58 * s))),
            font_name=typ.display_font,
            color=mp.ink,
            max_width=label_max_w,
            max_lines=1,
            min_size=max(12, int(round(38 * s))),
        )
        if setting_hint:
            _draw_left_aligned_text(
                dialog_layer,
                fonts,
                setting_hint,
                left_x=label_left,
                y=local_card[1] + 318 * s,
                size=max(12, int(round(36 * s))),
                font_name=typ.sans_font,
                color=mp.muted_ink,
                max_width=label_max_w,
                max_lines=2,
                min_size=max(12, int(round(28 * s))),
            )

        # Toggle track + focus ring + sliding knob.
        t_rad = int(round((ty1 - ty0) / 2.0))
        if timing.is_hovered or timing.is_pressed:
            halo = int(round(9 * s))
            ld.rounded_rectangle(
                (tx0 - halo, ty0 - halo, tx1 + halo, ty1 + halo),
                radius=t_rad + halo,
                outline=(*hex_to_rgb(mp.ripple_color), 195),
                width=max(2, int(round(5 * s))),
            )
        track_col = _mix_hex(TOGGLE_OFF_TRACK, on_track_col, on_level)
        ld.rounded_rectangle(
            (tx0, ty0, tx1, ty1),
            radius=t_rad,
            fill=(*hex_to_rgb(track_col), 255),
            outline=(*hex_to_rgb(_mix_hex(mp.ink, on_track_col, on_level)), 255),
            width=max(2, int(round(3 * s))),
        )
        knob_pad = 12 * s
        knob_d = (ty1 - ty0) - knob_pad * 2
        kx_off = tx0 + knob_pad
        kx_on = tx1 - knob_pad - knob_d
        kx = kx_off + (kx_on - kx_off) * on_level
        ky = ty0 + knob_pad
        press_stretch = 8 * s if timing.is_pressed else 0.0
        knob_x0 = kx - (press_stretch if on_level > 0.5 else 0.0)
        knob_x1 = kx + knob_d + (press_stretch if on_level <= 0.5 else 0.0)
        ld.rounded_rectangle(
            (knob_x0, ky + 3 * s, knob_x1, ky + knob_d + 3 * s),
            radius=int(round(knob_d / 2.0)),
            fill=(10, 12, 18, 60),
        )
        ld.rounded_rectangle(
            (knob_x0, ky, knob_x1, ky + knob_d),
            radius=int(round(knob_d / 2.0)),
            fill=(255, 255, 255, 255),
        )

    elif ctrl == "segmented":
        opts_raw = params.get("segmented_options")
        opt0, opt1 = (str(opts_raw[0]), str(opts_raw[1])) if isinstance(opts_raw, (list, tuple)) and len(opts_raw) == 2 else (before_state, after_state)
        draw_centered_text(
            dialog_layer,
            fonts,
            setting_label,
            y=local_card[1] + 170 * s,
            size=max(12, int(round(56 * s))),
            font_name=typ.display_font,
            color=mp.ink,
            x=full_w / 2.0,
            max_width=lay["card_w"] - 96 * s,
            max_lines=1,
            min_size=max(12, int(round(38 * s))),
            wrap=False,
        )
        if setting_hint:
            draw_centered_text(
                dialog_layer,
                fonts,
                setting_hint,
                y=local_card[1] + 236 * s,
                size=max(12, int(round(36 * s))),
                font_name=typ.sans_font,
                color=mp.muted_ink,
                x=full_w / 2.0,
                max_width=lay["card_w"] - 96 * s,
                max_lines=1,
                min_size=max(12, int(round(28 * s))),
                wrap=False,
            )

        sx0, sy0, sx1, sy1 = (v - (ox if idx % 2 == 0 else oy) for idx, v in enumerate(lay["seg"]))
        sw = sx1 - sx0
        ld.rounded_rectangle(
            (sx0, sy0, sx1, sy1),
            radius=int(round(24 * s)),
            fill=(*hex_to_rgb(mp.chrome_bg), 255),
            outline=(*hex_to_rgb(mp.card_border), 255),
            width=max(2, int(round(3 * s))),
        )
        thumb_pad = 8 * s
        thumb_w = sw / 2.0 - thumb_pad * 1.5
        thumb_x = (sx0 + thumb_pad) + (sw / 2.0 - thumb_pad * 0.5) * on_level
        ld.rounded_rectangle(
            (thumb_x, sy0 + thumb_pad, thumb_x + thumb_w, sy1 - thumb_pad),
            radius=int(round(18 * s)),
            fill=(*hex_to_rgb(mp.button_bg), 255),
            outline=(*hex_to_rgb(mp.button_border), 255),
            width=max(2, int(round(3 * s))),
        )
        for idx, opt_text in enumerate((opt0, opt1)):
            opt_cx = sx0 + sw * (0.25 if idx == 0 else 0.75)
            active_w = on_level if idx == 1 else (1.0 - on_level)
            fg = mp.button_fg if active_w >= 0.5 else mp.ink
            draw_centered_text(
                dialog_layer,
                fonts,
                opt_text,
                y=(sy0 + sy1) / 2.0,
                size=max(12, int(round(40 * s))),
                font_name=typ.sans_font,
                color=fg,
                x=opt_cx,
                max_width=sw / 2.0 - 44 * s,
                max_lines=1,
                min_size=max(12, int(round(28 * s))),
                wrap=False,
            )

    else:  # button
        draw_centered_text(
            dialog_layer,
            fonts,
            setting_label,
            y=local_card[1] + 170 * s,
            size=max(12, int(round(56 * s))),
            font_name=typ.display_font,
            color=mp.ink,
            x=full_w / 2.0,
            max_width=lay["card_w"] - 96 * s,
            max_lines=1,
            min_size=max(12, int(round(38 * s))),
            wrap=False,
        )
        if setting_hint:
            draw_centered_text(
                dialog_layer,
                fonts,
                setting_hint,
                y=local_card[1] + 236 * s,
                size=max(12, int(round(36 * s))),
                font_name=typ.sans_font,
                color=mp.muted_ink,
                x=full_w / 2.0,
                max_width=lay["card_w"] - 96 * s,
                max_lines=1,
                min_size=max(12, int(round(28 * s))),
                wrap=False,
            )

        bx0, by0, bx1, by1 = (v - (ox if idx % 2 == 0 else oy) for idx, v in enumerate(lay["btn"]))
        btn_scale = 0.96 if timing.is_pressed else 1.0
        bw = (bx1 - bx0) * btn_scale
        bh = (by1 - by0) * btn_scale
        bcx = (bx0 + bx1) / 2.0
        bcy = (by0 + by1) / 2.0 + (4.0 * s if timing.is_pressed else 0.0)
        rb = (bcx - bw / 2.0, bcy - bh / 2.0, bcx + bw / 2.0, bcy + bh / 2.0)
        if timing.is_after:
            fill_hex, outline_hex, fg_hex, lbl = WORKS_BG, WORKS_BORDER, WORKS_FG, after_state
        else:
            fill_hex = mp.button_pressed_bg if timing.is_pressed else mp.button_bg
            outline_hex, fg_hex, lbl = mp.button_border, mp.button_fg, before_state
        ld.rounded_rectangle(
            rb,
            radius=int(round(24 * s)),
            fill=(*hex_to_rgb(fill_hex), 255),
            outline=(*hex_to_rgb(outline_hex), 255),
            width=max(2, int(round(4 * s))),
        )
        draw_centered_text(
            dialog_layer,
            fonts,
            lbl,
            y=bcy,
            size=max(12, int(round(42 * s))),
            font_name=typ.sans_font,
            color=fg_hex,
            x=bcx,
            max_width=bw - 44 * s,
            max_lines=1,
            min_size=max(12, int(round(30 * s))),
            wrap=False,
        )

    # Divider + Before -> After status footer inside magnified dialog.
    div_y = local_card[1] + 414 * s
    ld.line(
        (local_card[0] + 48 * s, div_y, local_card[2] - 48 * s, div_y),
        fill=(*hex_to_rgb(mp.hairline), 255),
        width=max(2, int(round(2 * s))),
    )
    footer_cy = lay["footer_y"] - oy
    chip_w = (186.0 if impact_note else 224.0) * s
    chip_h = 56.0 * s
    arrow_span = (150.0 if impact_note else 172.0) * s
    if impact_note:
        left_cx = local_card[0] + 180.0 * s
        arrow_cx = left_cx + arrow_span
        right_cx = arrow_cx + arrow_span
    else:
        arrow_cx = (local_card[0] + local_card[2]) / 2.0
        left_cx = arrow_cx - arrow_span
        right_cx = arrow_cx + arrow_span

    # Before chip
    b_bg = mp.chrome_bg if timing.is_after else BROKEN_BG
    b_fg = mp.muted_ink if timing.is_after else BROKEN_FG
    b_bd = mp.hairline if timing.is_after else BROKEN_BORDER
    if ctrl == "toggle" and initial_on:
        b_bg = mp.chrome_bg if timing.is_after else WORKS_BG
        b_fg = mp.muted_ink if timing.is_after else WORKS_FG
        b_bd = mp.hairline if timing.is_after else WORKS_BORDER
    ld.rounded_rectangle(
        (left_cx - chip_w / 2.0, footer_cy - chip_h / 2.0, left_cx + chip_w / 2.0, footer_cy + chip_h / 2.0),
        radius=int(round(chip_h / 2.0)),
        fill=(*hex_to_rgb(b_bg), 255),
        outline=(*hex_to_rgb(b_bd), 255),
        width=max(2, int(round(3 * s))),
    )
    draw_centered_text(
        dialog_layer,
        fonts,
        before_state,
        y=footer_cy,
        size=max(12, int(round(34 * s))),
        font_name=typ.sans_font,
        color=b_fg,
        x=left_cx,
        max_width=chip_w - 28 * s,
        max_lines=1,
        min_size=max(12, int(round(26 * s))),
        wrap=False,
    )

    _draw_arrow_right(
        dialog_layer,
        arrow_cx,
        footer_cy,
        52 * s,
        WORKS_BORDER if (timing.is_after and is_now_on) else (mp.ink if timing.is_after else mp.muted_ink),
        s,
    )

    # After chip
    a_tone_bg = WORKS_BG if target_on else BROKEN_BG
    a_tone_fg = WORKS_FG if target_on else BROKEN_FG
    a_tone_bd = WORKS_BORDER if target_on else BROKEN_BORDER
    a_bg = _mix_hex(mp.chrome_bg, a_tone_bg, p_trans)
    a_fg = _mix_hex(mp.muted_ink, a_tone_fg, p_trans)
    a_bd = _mix_hex(mp.hairline, a_tone_bd, p_trans)
    ld.rounded_rectangle(
        (right_cx - chip_w / 2.0, footer_cy - chip_h / 2.0, right_cx + chip_w / 2.0, footer_cy + chip_h / 2.0),
        radius=int(round(chip_h / 2.0)),
        fill=(*hex_to_rgb(a_bg), 255),
        outline=(*hex_to_rgb(a_bd), 255),
        width=max(2, int(round(3 * s))),
    )
    draw_centered_text(
        dialog_layer,
        fonts,
        after_state,
        y=footer_cy,
        size=max(12, int(round(34 * s))),
        font_name=typ.sans_font,
        color=a_fg,
        x=right_cx,
        max_width=chip_w - 28 * s,
        max_lines=1,
        min_size=max(12, int(round(26 * s))),
        wrap=False,
    )

    if impact_note:
        note_left = right_cx + chip_w / 2.0 + 26 * s
        note_w = max(120 * s, (local_card[2] - 48 * s) - note_left)
        draw_centered_text(
            dialog_layer,
            fonts,
            impact_note,
            y=footer_cy,
            size=max(12, int(round(32 * s))),
            font_name=typ.sans_font,
            color=mp.muted_ink,
            x=note_left + note_w / 2.0,
            max_width=note_w,
            max_lines=1,
            min_size=max(12, int(round(24 * s))),
            wrap=False,
        )

    if zoom_scale < 0.999:
        nw = max(16, int(round(full_w * zoom_scale)))
        nh = max(16, int(round(full_h * zoom_scale)))
        scaled = dialog_layer.resize((nw, nh), Image.Resampling.BICUBIC)
        cx = (card_x0 + card_x1) / 2.0
        cy = (card_y0 + card_y1) / 2.0
        _composite_rgba(im, scaled, int(round(cx - nw / 2.0)), int(round(cy - nh / 2.0)))
    else:
        _composite_rgba(im, dialog_layer, int(round(ox)), int(round(oy)))

    if timing.ripple_active:
        _draw_ripple(im, lay["target_xy"], timing.ripple_progress, mp.ripple_color, s)

    cursor = compute_cursor_point(
        timing,
        lay["start_xy"],
        lay["target_xy"],
        lay["park_xy"],
        show_cursor=bool(params.get("show_cursor", True)),
    )
    _draw_cursor_arrow(im, cursor, s)


# ---------------------------------------------------------------------------
# Public dispatch & standalone scene renderer
# ---------------------------------------------------------------------------


def draw_mock_ui(
    im: Image.Image,
    tl: UnifiedTimeline,
    rel: float,
    dur: float,
    params: Mapping[str, Any],
    fonts: FontBank,
    text_hex: str,
    accent_hex: str,
) -> None:
    """Dispatch concept_diagram rendering for state_rollback / setting_dialog."""
    dkind = str(params.get("diagram_kind", "")).strip().lower()
    if dkind == "state_rollback":
        draw_state_rollback(im, tl, rel, dur, params, fonts, text_hex, accent_hex)
        return
    if dkind == "setting_dialog":
        draw_setting_dialog(im, tl, rel, dur, params, fonts, text_hex, accent_hex)
        return
    raise ValueError(f"Unsupported mock_ui diagram_kind: {dkind!r}")


def render_mock_ui_scene(
    tl: UnifiedTimeline,
    t: float,
    scene: Scene,
    fonts: FontBank,
) -> Image.Image:
    """Standalone full-frame renderer matching render_concept_diagram in primitives.py.

    Useful for offline rendering and unit tests without modifying existing files.
    """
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
        )

    accent_override = pal.resolve(str(p.get("accent_color", accent_hex)))
    draw_mock_ui(im, tl, rel, dur, p, fonts, text_hex, accent_override)
    return im
