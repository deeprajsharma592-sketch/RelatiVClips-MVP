"""Deterministic speaker layout presets for RelatiV's unified edit engine (Step 11c).

Supports cohesive, phone-legible 9:16 layouts mirrored 1:1 with
``frontend-next/src/lib/speaker-layouts.ts`` so browser preview and Pillow/FFmpeg
export agree on exact geometry, crop windows, timing curves, fallbacks, chapter
tabs, and recap reading time:

  - ``anchored_screen_steps``: Anchored speaker band plus supplied screen steps
    with eased close-up payoff crop on the final/payoff step.
  - ``presenter_inset``: Full visual stage with framed speaker inset card
    (``rounded`` | ``portrait`` | ``circle``) in a safe corner.
  - ``divider``: Two-band split (``vertical`` or ``horizontal``) with crisp accent
    divider rule (supports legacy ``top_visual_bottom_speaker`` /
    ``top_speaker_bottom_visual`` aliases).
  - ``pip``: Full-bleed speaker with floating secondary Picture-in-Picture asset.
  - ``masked_keyword``: Large keyword behind the speaker ONLY when an explicit,
    verified foreground matte/mask asset is supplied. Never runs automatic
    segmentation, chroma-keying, flood-fill, or ML cutout estimation.
  - ``recap``: Clean takeaway card (optional anchored speaker behind) with
    deterministic reading-time calculation and progressive bullet reveal.

Composable overlay:
  - ``chapter_tabs``: Top safe-area chapter pill bar with active progress fill.

Limitations (explicit):
  - ``masked_keyword`` accepts a static supplied matte image (or a caller-provided
    per-frame mask image). A single static mask only aligns cleanly with static
    speaker framing; moving subjects require a per-frame mask sequence supplied
    by an upstream pipeline.
  - Preview/export geometry and state math match identically, while final font
    rasterization differs slightly between browser HarfBuzz/CSS and Pillow.
  - Offline layout presets never download, generate, or synthesize missing visual
    assets or masks; every missing/invalid asset triggers a deterministic fallback.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
import unicodedata

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .schema import ArtDirectionLock, AssetRef, CameraSegment, CaptionBeat, Scene, UnifiedTimeline
from .surfaces import (
    AssetCache,
    FontBank,
    apply_shade,
    clamp01,
    draw_centered_text,
    ease_in_out_cubic,
    ease_out_cubic,
    fit_text_block,
    hex_to_rgb,
    make_textured_surface,
    split_clusters,
    surface_colors,
)

BASE_WIDTH = 1080
BASE_HEIGHT = 1920

SPEAKER_LAYOUT_PRESETS = frozenset({
    "anchored_screen_steps",
    "presenter_inset",
    "divider",
    "pip",
    "masked_keyword",
    "recap",
})

LEGACY_SPLIT_ALIASES: Dict[str, str] = {
    "top_visual_bottom_speaker": "divider",
    "top_speaker_bottom_visual": "divider",
    "split_divider": "divider",
    "visual_speaker_divider": "divider",
    "screen_steps": "anchored_screen_steps",
    "anchored_speaker_steps": "anchored_screen_steps",
    "anchored_speaker": "anchored_screen_steps",
    "picture_in_picture": "pip",
    "speaker_pip": "pip",
    "inset_presenter": "presenter_inset",
    "speaker_inset": "presenter_inset",
    "behind_speaker_keyword": "masked_keyword",
    "keyword_behind_speaker": "masked_keyword",
    "recap_card": "recap",
    "summary_recap": "recap",
}

VALID_CORNERS = frozenset({"top_left", "top_right", "bottom_left", "bottom_right"})
VALID_INSET_SHAPES = frozenset({"rounded", "portrait", "circle"})
VALID_DIVIDER_ORIENTATIONS = frozenset({"vertical", "horizontal"})
VALID_DIVIDER_ORDERS = frozenset({"visual_first", "speaker_first"})
VALID_MASK_SPACES = frozenset({"source", "canvas"})

DEFAULT_CLOSEUP_BOX: Tuple[float, float, float, float] = (0.15, 0.18, 0.85, 0.82)
DEFAULT_WPM = 180.0
DEFAULT_RECAP_BASE_SEC = 1.2
DEFAULT_RECAP_ITEM_PAUSE_SEC = 0.35
DEFAULT_RECAP_MIN_SEC = 2.5
DEFAULT_RECAP_MAX_SEC = 12.0
DEFAULT_MAX_RECAP_ITEMS = 6
DEFAULT_MAX_CHAPTER_TABS = 5

MIN_MASK_DIM = 16
MIN_MASK_FG_FRACTION = 0.01
MAX_MASK_FG_FRACTION = 0.99
MAX_RGB_MATTE_CHANNEL_DIFF = 4

DARK_FALLBACK_HEX = "#141519"
LIGHT_FALLBACK_HEX = "#F8F7F4"


# ---------------------------------------------------------------------------
# Deterministic numeric, rounding & color helpers (mirrored in TS)
# ---------------------------------------------------------------------------


def round_half_up(value: float) -> int:
    """Round half toward +inf identically to JS ``Math.floor(x + 0.5)``."""
    if not math.isfinite(value):
        return 0
    return int(math.floor(value + 0.5))


def _clamp(value: float, lo: float, hi: float) -> float:
    if not math.isfinite(value):
        return lo
    return lo if value < lo else (hi if value > hi else value)


def _safe_float(value: Any, default: float) -> float:
    if isinstance(value, bool):
        return default
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _safe_int(value: Any, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return round_half_up(out) if math.isfinite(out) else default


def _round_dec(value: float, digits: int = 6) -> float:
    if not math.isfinite(value):
        return 0.0
    factor = float(10 ** digits)
    return round_half_up(value * factor) / factor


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


def pick_readable_text(
    bg_hex: str,
    dark_hex: str = DARK_FALLBACK_HEX,
    light_hex: str = LIGHT_FALLBACK_HEX,
) -> str:
    return dark_hex if contrast_ratio(bg_hex, dark_hex) >= contrast_ratio(bg_hex, light_hex) else light_hex


def _mix_hex(hex_a: str, hex_b: str, weight: float) -> str:
    w = clamp01(weight)
    a = hex_to_rgb(hex_a)
    b = hex_to_rgb(hex_b)
    return f"#{round_half_up(a[0] + (b[0] - a[0]) * w):02X}{round_half_up(a[1] + (b[1] - a[1]) * w):02X}{round_half_up(a[2] + (b[2] - a[2]) * w):02X}"


def _valid_hex(value: Any, fallback: str) -> str:
    if isinstance(value, str):
        s = value.strip()
        if len(s) == 7 and s.startswith("#"):
            try:
                int(s[1:], 16)
                return s.upper()
            except ValueError:
                pass
    return fallback


# ---------------------------------------------------------------------------
# Dataclasses (serialized identically to TS interfaces)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LayoutRect:
    x: int
    y: int
    w: int
    h: int
    x_norm: float
    y_norm: float
    w_norm: float
    h_norm: float
    radius: int = 0


@dataclass(frozen=True)
class CropWindow:
    x: float
    y: float
    w: float
    h: float
    top: float = 0.0
    height: float = 1.0
    flip: bool = False


@dataclass(frozen=True)
class ResolvedColors:
    bg: str
    text: str
    accent: str
    muted: str
    border: str
    divider: str
    panel_bg: str
    panel_text: str


@dataclass(frozen=True)
class NormalizedBox:
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass(frozen=True)
class ScreenStepItemState:
    index: int
    asset_id: str
    label: str
    caption: str
    start_rel: float
    end_rel: float
    is_payoff: bool
    fit_mode: str
    focus_box: Optional[NormalizedBox]
    closeup_box: Optional[NormalizedBox]


@dataclass(frozen=True)
class ScreenStepState:
    total_steps: int
    active_index: int
    active_step: ScreenStepItemState
    step_progress: float
    in_payoff: bool
    payoff_progress: float
    payoff_label: str
    payoff_box: Optional[NormalizedBox]
    skipped_asset_ids: Tuple[str, ...]
    steps: Tuple[ScreenStepItemState, ...]
    progress_bar_rect: LayoutRect
    step_crop: CropWindow
    active_focus_rect: Optional[LayoutRect]


@dataclass(frozen=True)
class MaskedKeywordState:
    keyword: str
    mask_asset_id: Optional[str]
    mask_applied: bool
    mask_space: str
    mask_reason: Optional[str]
    keyword_y_norm: float
    keyword_size_px: int
    keyword_color: str
    scrim_alpha: float
    fallback_policy: str


@dataclass(frozen=True)
class ChapterTabItem:
    index: int
    tab_id: str
    label: str
    display_label: str
    start: float
    end: float
    active: bool
    completed: bool
    progress: float
    rect: LayoutRect


@dataclass(frozen=True)
class ChapterTabsState:
    y_norm: float
    bar_rect: LayoutRect
    active_index: int
    total_chapters: int
    tabs: Tuple[ChapterTabItem, ...]
    active_bg: str
    active_text: str
    inactive_bg: str
    inactive_text: str
    progress_fill: str


@dataclass(frozen=True)
class RecapBulletState:
    index: int
    text: str
    appear_at_rel: float
    visible: bool
    slide_px: int
    opacity: float


@dataclass(frozen=True)
class RecapState:
    title: str
    kicker: str
    cta: str
    word_count: int
    wpm: float
    raw_reading_sec: float
    recommended_duration_sec: float
    scene_duration_sec: float
    sufficient_reading_time: bool
    deficit_sec: float
    reading_time_label: str
    reading_progress: float
    truncated_items: int
    show_speaker: bool
    card_rect: LayoutRect
    bullets: Tuple[RecapBulletState, ...]


@dataclass(frozen=True)
class ResolvedSpeakerLayout:
    preset: str
    requested_preset: str
    render_mode: str
    frame_width: int
    frame_height: int
    fallback_applied: bool
    fallback_reason: Optional[str]
    assets_used: Tuple[str, ...]
    assets_missing: Tuple[str, ...]
    mask_applied: bool
    mask_space: Optional[str]
    mask_reason: Optional[str]
    layer_order: Tuple[str, ...]
    speaker_rect: Optional[LayoutRect]
    speaker_crop: Optional[CropWindow]
    visual_rect: Optional[LayoutRect]
    visual_crop: Optional[CropWindow]
    divider_rect: Optional[LayoutRect]
    inset_shape: Optional[str]
    inset_border_px: int
    entry_slide_px: int
    entry_opacity: float
    pip_label: str
    visual_kicker: str
    visual_hero: str
    speaker_label: str
    visual_label: str
    step_state: Optional[ScreenStepState]
    keyword_state: Optional[MaskedKeywordState]
    chapter_bar: Optional[ChapterTabsState]
    recap_state: Optional[RecapState]
    caption_y_norm: float
    hide_captions: bool
    colors: ResolvedColors

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class MaskValidationResult:
    valid: bool
    reason: Optional[str]
    foreground_fraction: float
    width: int
    height: int
    mode: str
    alpha_mask: Optional[Image.Image] = None


# ---------------------------------------------------------------------------
# Normalization & Rect Helpers
# ---------------------------------------------------------------------------


def make_rect(
    x: float,
    y: float,
    w: float,
    h: float,
    frame_w: int,
    frame_h: int,
    radius: int = 0,
) -> LayoutRect:
    fw = max(1, int(frame_w))
    fh = max(1, int(frame_h))
    ix = round_half_up(x)
    iy = round_half_up(y)
    iw = max(1, round_half_up(w))
    ih = max(1, round_half_up(h))
    return LayoutRect(
        x=ix,
        y=iy,
        w=iw,
        h=ih,
        x_norm=_round_dec(ix / fw),
        y_norm=_round_dec(iy / fh),
        w_norm=_round_dec(iw / fw),
        h_norm=_round_dec(ih / fh),
        radius=max(0, int(radius)),
    )


def normalize_speaker_layout_preset(raw: Any) -> str:
    """Return canonical preset id, or ``'divider'``/``'speaker_camera'`` for unknown names."""
    key = str(raw or "").strip().lower()
    if key in SPEAKER_LAYOUT_PRESETS:
        return key
    if key in LEGACY_SPLIT_ALIASES:
        return LEGACY_SPLIT_ALIASES[key]
    return key or "divider"


def is_speaker_layout_preset(raw: Any) -> bool:
    """Return True if ``raw`` maps to a preset handled by this module."""
    return normalize_speaker_layout_preset(raw) in SPEAKER_LAYOUT_PRESETS


def parse_normalized_box(raw: Any) -> Optional[NormalizedBox]:
    """Validate a ``[x0, y0, x1, y1]`` box in ``[0, 1]`` with non-zero area."""
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        coords = (raw.get("x0"), raw.get("y0"), raw.get("x1"), raw.get("y1"))
    elif isinstance(raw, (list, tuple)) and len(raw) == 4:
        coords = tuple(raw)
    else:
        return None
    try:
        x0, y0, x1, y1 = (float(c) for c in coords)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
        return None
    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
        return None
    if (x1 - x0) < 0.05 or (y1 - y0) < 0.05:
        return None
    return NormalizedBox(
        x0=_round_dec(x0),
        y0=_round_dec(y0),
        x1=_round_dec(x1),
        y1=_round_dec(y1),
    )


def count_unicode_words(text: str) -> int:
    """Count words consistently across Python & TS for Latin, Devanagari, and Hinglish."""
    norm = unicodedata.normalize("NFC", text or "").strip()
    if not norm:
        return 0
    strip_chars = ".,!?;:'\"()[]{}—–-।॥/\\|•·"
    count = 0
    for tok in norm.split():
        cleaned = tok.strip(strip_chars)
        if cleaned:
            count += 1
    return count


def shorten_label_to_fit(
    label: str,
    max_chars: int,
) -> str:
    """Cluster-safe label truncation (never splits Devanagari matras or conjuncts)."""
    norm = unicodedata.normalize("NFC", label or "").strip()
    if not norm:
        return ""
    clusters = split_clusters(norm)
    cap = max(2, int(max_chars))
    if len(clusters) <= cap:
        return norm
    return "".join(clusters[: max(1, cap - 1)]).rstrip() + "…"


# ---------------------------------------------------------------------------
# Crop window math (mirrors unified-preview-math.ts & primitives.py)
# ---------------------------------------------------------------------------


def compute_speaker_crop_window(
    source_aspect: float,
    target_aspect: float,
    params: Mapping[str, Any],
    progress: float,
) -> CropWindow:
    """Normalized source crop window matching ``primitives._crop_speaker_frame``."""
    src_ar = source_aspect if (math.isfinite(source_aspect) and source_aspect > 0) else target_aspect
    dst_ar = target_aspect if (math.isfinite(target_aspect) and target_aspect > 0) else (9.0 / 16.0)
    p = clamp01(progress)
    amount = _clamp(_safe_float(params.get("zoom_amount"), 0.05), 0.0, 0.35)
    motion = str(params.get("motion", "none")).strip().lower()
    drift = motion in ("drift_left", "drift_right")
    if drift:
        zoom = 1.0 + max(0.05, amount)
    elif motion == "push_in":
        zoom = 1.0 + amount * p
    elif motion == "pull_out":
        zoom = 1.0 + amount * (1.0 - p)
    elif motion == "punch_in":
        zoom = 1.0 + amount
    else:
        zoom = 1.0

    dx = (0.03 * (0.5 - p) * (1.0 if motion == "drift_left" else -1.0)) if drift else 0.0
    fit_mode = str(params.get("fit_mode", "cover")).strip().lower()
    fit_width = fit_mode in ("fit_width", "contain")
    height = min(1.0, dst_ar / src_ar) if fit_width else 1.0
    top = min(1.0 - height, clamp01(_safe_float(params.get("fit_y_norm"), 0.05))) if fit_width else 0.0

    w = (1.0 if fit_width else min(1.0, dst_ar / src_ar)) / zoom
    h = (1.0 if fit_width else min(1.0, src_ar / dst_ar)) / zoom
    cx = _safe_float(params.get("crop_x", params.get("speaker_crop_x")), 0.5)
    cy = _safe_float(params.get("crop_y", params.get("speaker_crop_y")), 0.5)
    x = _clamp(cx + dx - w / 2.0, 0.0, max(0.0, 1.0 - w))
    y = _clamp(cy - h / 2.0, 0.0, max(0.0, 1.0 - h))
    return CropWindow(
        x=_round_dec(x),
        y=_round_dec(y),
        w=_round_dec(w),
        h=_round_dec(h),
        top=_round_dec(top),
        height=_round_dec(height),
        flip=bool(params.get("flip_x", False)),
    )


def _aspect_fit_box_around(
    box: NormalizedBox,
    src_aspect: float,
    dst_aspect: float,
) -> NormalizedBox:
    """Expand ``box`` minimally so its displayed aspect ratio matches ``dst_aspect``."""
    src_ar = src_aspect if (math.isfinite(src_aspect) and src_aspect > 0) else 1.0
    dst_ar = dst_aspect if (math.isfinite(dst_aspect) and dst_aspect > 0) else 1.0
    bw = box.x1 - box.x0
    bh = box.y1 - box.y0
    cx = (box.x0 + box.x1) / 2.0
    cy = (box.y0 + box.y1) / 2.0
    # Normalized aspect ratio ratio = (bw * src_ar) / bh
    disp_ar = (bw * src_ar) / max(1e-6, bh)
    if disp_ar > dst_ar:
        nw = bw
        nh = (nw * src_ar) / dst_ar
    else:
        nh = bh
        nw = (nh * dst_ar) / src_ar
    if nw > 1.0:
        scale = 1.0 / nw
        nw = 1.0
        nh = min(1.0, nh * scale)
    if nh > 1.0:
        scale = 1.0 / nh
        nh = 1.0
        nw = min(1.0, nw * scale)
    x0 = _clamp(cx - nw / 2.0, 0.0, max(0.0, 1.0 - nw))
    y0 = _clamp(cy - nh / 2.0, 0.0, max(0.0, 1.0 - nh))
    return NormalizedBox(
        x0=_round_dec(x0),
        y0=_round_dec(y0),
        x1=_round_dec(x0 + nw),
        y1=_round_dec(y0 + nh),
    )


def compute_asset_crop_window(
    source_aspect: float,
    target_aspect: float,
    *,
    focus_box: Optional[NormalizedBox] = None,
    closeup_box: Optional[NormalizedBox] = None,
    closeup_progress: float = 0.0,
    fit_mode: str = "contain",
) -> CropWindow:
    """Compute normalized source window for a visual asset or screen step payoff."""
    src_ar = source_aspect if (math.isfinite(source_aspect) and source_aspect > 0) else 1.0
    dst_ar = target_aspect if (math.isfinite(target_aspect) and target_aspect > 0) else 1.0
    mode = str(fit_mode or "contain").strip().lower()
    cp = ease_in_out_cubic(clamp01(closeup_progress))

    if mode == "cover":
        base_w = min(1.0, dst_ar / src_ar)
        base_h = min(1.0, src_ar / dst_ar)
        if focus_box is not None:
            start_cx = (focus_box.x0 + focus_box.x1) / 2.0
            start_cy = (focus_box.y0 + focus_box.y1) / 2.0
        else:
            start_cx, start_cy = 0.5, 0.5
        sx0 = _clamp(start_cx - base_w / 2.0, 0.0, max(0.0, 1.0 - base_w))
        sy0 = _clamp(start_cy - base_h / 2.0, 0.0, max(0.0, 1.0 - base_h))
        start_box = NormalizedBox(sx0, sy0, sx0 + base_w, sy0 + base_h)
        if closeup_box is not None and cp > 0.0:
            end_box = _aspect_fit_box_around(closeup_box, src_ar, dst_ar)
        else:
            end_box = start_box
    else:
        start_box = focus_box if focus_box is not None else NormalizedBox(0.0, 0.0, 1.0, 1.0)
        end_box = closeup_box if (closeup_box is not None and cp > 0.0) else start_box

    x0 = start_box.x0 + (end_box.x0 - start_box.x0) * cp
    y0 = start_box.y0 + (end_box.y0 - start_box.y0) * cp
    x1 = start_box.x1 + (end_box.x1 - start_box.x1) * cp
    y1 = start_box.y1 + (end_box.y1 - start_box.y1) * cp
    w = max(0.05, x1 - x0)
    h = max(0.05, y1 - y0)

    # Letterbox placement when using contain mode.
    if mode == "cover":
        top = 0.0
        height = 1.0
    else:
        disp_ar = (w * src_ar) / h
        height = min(1.0, dst_ar / max(1e-6, disp_ar))
        top = (1.0 - height) / 2.0

    return CropWindow(
        x=_round_dec(x0),
        y=_round_dec(y0),
        w=_round_dec(w),
        h=_round_dec(h),
        top=_round_dec(top),
        height=_round_dec(height),
        flip=False,
    )


# ---------------------------------------------------------------------------
# Reading time & Recap math (mirrored identically in TS)
# ---------------------------------------------------------------------------


def compute_recap_reading_time(
    title: str,
    items: Sequence[str],
    *,
    cta: str = "",
    scene_duration_sec: float = 0.0,
    wpm: float = DEFAULT_WPM,
    base_sec: float = DEFAULT_RECAP_BASE_SEC,
    per_item_pause_sec: float = DEFAULT_RECAP_ITEM_PAUSE_SEC,
    min_sec: float = DEFAULT_RECAP_MIN_SEC,
    max_sec: float = DEFAULT_RECAP_MAX_SEC,
) -> Dict[str, Any]:
    """Deterministic mobile reading-time estimate for recap cards."""
    safe_wpm = _clamp(_safe_float(wpm, DEFAULT_WPM), 80.0, 320.0)
    safe_base = _clamp(_safe_float(base_sec, DEFAULT_RECAP_BASE_SEC), 0.0, 5.0)
    safe_pause = _clamp(_safe_float(per_item_pause_sec, DEFAULT_RECAP_ITEM_PAUSE_SEC), 0.0, 2.0)
    safe_min = _clamp(_safe_float(min_sec, DEFAULT_RECAP_MIN_SEC), 1.0, 30.0)
    safe_max = max(safe_min, _clamp(_safe_float(max_sec, DEFAULT_RECAP_MAX_SEC), safe_min, 60.0))
    dur = max(0.0, _safe_float(scene_duration_sec, 0.0))

    word_count = (
        count_unicode_words(title)
        + sum(count_unicode_words(item) for item in items)
        + count_unicode_words(cta)
    )
    raw = safe_base + (word_count / safe_wpm) * 60.0 + max(0, len(items) - 1) * safe_pause
    raw_rounded = round_half_up(raw * 100.0) / 100.0
    recommended = _clamp(raw_rounded, safe_min, safe_max)
    sufficient = (dur + 0.05) >= recommended
    deficit = 0.0 if sufficient else round_half_up((recommended - dur) * 100.0) / 100.0
    label_secs = max(1, int(math.ceil(recommended - 1e-9)))
    return {
        "word_count": word_count,
        "wpm": safe_wpm,
        "raw_reading_sec": raw_rounded,
        "recommended_duration_sec": recommended,
        "scene_duration_sec": _round_dec(dur, 3),
        "sufficient_reading_time": sufficient,
        "deficit_sec": deficit,
        "reading_time_label": f"{label_secs}s read",
    }


# ---------------------------------------------------------------------------
# Strict supplied-mask validation (NO segmentation, NO auto cutout)
# ---------------------------------------------------------------------------


def validate_supplied_mask(image: Optional[Image.Image]) -> MaskValidationResult:
    """Validate that a user/pipeline-supplied mask image is a usable matte.

    Strictly rejects:
      - missing/unreadable images
      - tiny degenerate images (< 16px on either axis)
      - opaque RGBA images (all-255 alpha) or fully empty alpha (all-0)
      - saturated RGB color photos (max |R-G|, |G-B| > 4) masquerading as masks
      - near-empty (< 1% foreground) or near-solid (> 99% foreground) mattes
    """
    if image is None:
        return MaskValidationResult(False, "missing_mask_asset", 0.0, 0, 0, "none", None)
    w, h = image.size
    if w < MIN_MASK_DIM or h < MIN_MASK_DIM:
        return MaskValidationResult(False, "degenerate_mask_size", 0.0, w, h, image.mode, None)

    bands = image.getbands()
    if "A" in bands:
        mask_l = image.getchannel("A")
    elif image.mode in ("L", "1"):
        mask_l = image.convert("L")
    elif image.mode == "P" and "transparency" in image.info:
        mask_l = image.convert("RGBA").getchannel("A")
    elif image.mode in ("RGB", "RGBX"):
        arr_rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
        rg_diff = int(np.max(np.abs(arr_rgb[:, :, 0] - arr_rgb[:, :, 1])))
        gb_diff = int(np.max(np.abs(arr_rgb[:, :, 1] - arr_rgb[:, :, 2])))
        if max(rg_diff, gb_diff) > MAX_RGB_MATTE_CHANNEL_DIFF:
            return MaskValidationResult(False, "non_matte_rgb_mask", 0.0, w, h, image.mode, None)
        mask_l = image.convert("L")
    else:
        return MaskValidationResult(False, "unsupported_mask_mode", 0.0, w, h, image.mode, None)

    arr = np.asarray(mask_l, dtype=np.uint8)
    min_val = int(arr.min())
    max_val = int(arr.max())
    if max_val == 0:
        return MaskValidationResult(False, "empty_mask", 0.0, w, h, image.mode, None)
    if min_val == 255:
        return MaskValidationResult(False, "solid_mask", 1.0, w, h, image.mode, None)
    if min_val == max_val:
        return MaskValidationResult(False, "uniform_mask", float(min_val) / 255.0, w, h, image.mode, None)

    fg_fraction = float(np.mean(arr >= 128))
    if fg_fraction < MIN_MASK_FG_FRACTION:
        return MaskValidationResult(False, "mask_too_small", _round_dec(fg_fraction, 4), w, h, image.mode, None)
    if fg_fraction > MAX_MASK_FG_FRACTION:
        return MaskValidationResult(False, "mask_covers_frame", _round_dec(fg_fraction, 4), w, h, image.mode, None)

    return MaskValidationResult(True, None, _round_dec(fg_fraction, 4), w, h, image.mode, mask_l)


def _resolve_asset_file(
    tl: UnifiedTimeline,
    asset_id: str,
    *,
    assets: Optional[AssetCache] = None,
    base_dir: Optional[Path] = None,
) -> Optional[Path]:
    ref = tl.assets.get(asset_id)
    if ref is None or not str(ref.path or "").strip():
        return None
    raw = Path(ref.path)
    if raw.is_file() and raw.stat().st_size > 0:
        return raw
    root = base_dir if base_dir is not None else getattr(assets, "_base_dir", Path.cwd())
    candidate = (Path(root) / ref.path).resolve()
    if candidate.is_file() and candidate.stat().st_size > 0:
        return candidate
    return None


def _try_load_photo(
    tl: UnifiedTimeline,
    asset_id: str,
    *,
    assets: Optional[AssetCache] = None,
    base_dir: Optional[Path] = None,
    grade: str = "clean",
) -> Optional[Image.Image]:
    if not asset_id or asset_id not in tl.assets:
        return None
    path = _resolve_asset_file(tl, asset_id, assets=assets, base_dir=base_dir)
    if path is None:
        return None
    if assets is not None:
        try:
            return assets.get_photo(asset_id, grade=grade)
        except Exception:
            return None
    try:
        with Image.open(path) as im:
            rgb = im.convert("RGB")
            ref = tl.assets[asset_id]
            if ref.crop_box is not None:
                w, h = rgb.size
                x0, y0, x1, y1 = ref.crop_box
                rgb = rgb.crop((int(w * x0), int(h * y0), int(w * x1), int(h * y1)))
            return rgb.copy()
    except Exception:
        return None


def _try_load_mask(
    tl: UnifiedTimeline,
    mask_asset_id: Optional[str],
    *,
    assets: Optional[AssetCache] = None,
    base_dir: Optional[Path] = None,
) -> MaskValidationResult:
    if not mask_asset_id:
        return MaskValidationResult(False, "missing_mask_asset", 0.0, 0, 0, "none", None)
    if mask_asset_id not in tl.assets:
        return MaskValidationResult(False, "missing_mask_asset", 0.0, 0, 0, "none", None)
    path = _resolve_asset_file(tl, mask_asset_id, assets=assets, base_dir=base_dir)
    if path is None:
        return MaskValidationResult(False, "missing_mask_file", 0.0, 0, 0, "none", None)
    try:
        with Image.open(path) as raw:
            copy_im = raw.copy()
    except Exception:
        return MaskValidationResult(False, "unreadable_mask_asset", 0.0, 0, 0, "none", None)
    return validate_supplied_mask(copy_im)


# ---------------------------------------------------------------------------
# Color resolution
# ---------------------------------------------------------------------------


def _resolve_colors(params: Mapping[str, Any], art: ArtDirectionLock) -> ResolvedColors:
    pal = art.palette
    surface_key = str(params.get("surface", "primary")).strip().lower()
    if surface_key not in ("primary", "paper", "dark"):
        surface_key = "primary"
    bg_hex, text_hex, accent_hex = surface_colors(surface_key, pal)
    accent_override = pal.resolve(str(params.get("accent_color", ""))) if params.get("accent_color") else accent_hex
    border_hex = pal.resolve(str(params.get("border_color", ""))) if params.get("border_color") else accent_override
    divider_hex = pal.resolve(str(params.get("divider_color", ""))) if params.get("divider_color") else accent_override
    panel_bg = pal.paper if surface_key != "paper" else pal.dark
    panel_text = pick_readable_text(panel_bg, dark_hex=pal.ink, light_hex=pal.light_text)
    readable_text = pick_readable_text(bg_hex, dark_hex=pal.ink, light_hex=pal.light_text)
    # Keep palette text color when it already hits >= 4.5:1 contrast.
    if contrast_ratio(bg_hex, text_hex) >= 4.5:
        readable_text = text_hex
    return ResolvedColors(
        bg=bg_hex,
        text=readable_text,
        accent=accent_override,
        muted=pal.muted_text,
        border=border_hex,
        divider=divider_hex,
        panel_bg=panel_bg,
        panel_text=panel_text,
    )


# ---------------------------------------------------------------------------
# Chapter tabs resolver (composable on any layout)
# ---------------------------------------------------------------------------


def resolve_chapter_tabs(
    raw_tabs: Any,
    t: float,
    total_duration: float,
    frame_w: int,
    frame_h: int,
    art: ArtDirectionLock,
    *,
    y_norm: float = 0.052,
    max_tabs: int = DEFAULT_MAX_CHAPTER_TABS,
    active_index_override: Optional[int] = None,
) -> Optional[ChapterTabsState]:
    """Resolve deterministic top-safe chapter tab pills with active progress fill."""
    if not isinstance(raw_tabs, (list, tuple)) or not raw_tabs:
        return None
    cleaned: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_tabs):
        if isinstance(item, str) and item.strip():
            cleaned.append({"id": f"ch_{idx + 1}", "label": item.strip(), "start": None, "end": None})
        elif isinstance(item, Mapping):
            label = str(item.get("label") or item.get("title") or "").strip()
            if not label:
                continue
            start_v = _safe_float(item.get("start"), -1.0) if item.get("start") is not None else None
            end_v = _safe_float(item.get("end"), -1.0) if item.get("end") is not None else None
            cleaned.append({
                "id": str(item.get("id") or f"ch_{idx + 1}"),
                "label": label,
                "start": start_v if (start_v is not None and start_v >= 0.0) else None,
                "end": end_v if (end_v is not None and end_v >= 0.0) else None,
            })
    if not cleaned:
        return None

    dur = max(0.001, _safe_float(total_duration, float(len(cleaned))))
    step_span = dur / float(len(cleaned))
    entries: List[Tuple[str, str, float, float]] = []
    for idx, c in enumerate(cleaned):
        s = c["start"] if c["start"] is not None else idx * step_span
        e = c["end"] if (c["end"] is not None and c["end"] > s) else (
            cleaned[idx + 1]["start"]
            if (idx + 1 < len(cleaned) and cleaned[idx + 1]["start"] is not None and cleaned[idx + 1]["start"] > s)
            else min(dur, s + step_span)
        )
        if e <= s:
            e = s + max(0.2, step_span)
        entries.append((c["id"], c["label"], _round_dec(s, 3), _round_dec(e, 3)))

    # Determine active index across ALL chapters
    if active_index_override is not None:
        active_idx = max(0, min(len(entries) - 1, int(active_index_override)))
    else:
        active_idx = 0
        for idx, (_, _, s, e) in enumerate(entries):
            if t >= s:
                active_idx = idx
            if s <= t < e:
                active_idx = idx
                break

    # Deterministic sliding window when more chapters than max_tabs
    cap = max(1, min(6, int(max_tabs)))
    if len(entries) <= cap:
        win_start = 0
    else:
        half = cap // 2
        win_start = max(0, min(len(entries) - cap, active_idx - half))
    window = entries[win_start : win_start + cap]

    scale_x = frame_w / float(BASE_WIDTH)
    scale_y = frame_h / float(BASE_HEIGHT)
    pad_x = 40.0 * scale_x
    gap = 10.0 * scale_x
    bar_h = max(36.0, 56.0 * scale_y)
    safe_y = _clamp(_safe_float(y_norm, 0.052), 0.035, 0.14)
    bar_y = safe_y * frame_h
    bar_w = max(100.0, frame_w - pad_x * 2.0)
    bar_rect = make_rect(pad_x, bar_y, bar_w, bar_h, frame_w, frame_h, radius=round_half_up(bar_h / 2.0))

    n_vis = len(window)
    tab_w = (bar_w - gap * (n_vis - 1)) / float(n_vis)
    max_chars = max(5, min(18, int(round_half_up(tab_w / max(10.0, 15.0 * scale_x)))))

    pal = art.palette
    active_bg = pal.paper
    active_text = pick_readable_text(active_bg, dark_hex=pal.ink, light_hex=DARK_FALLBACK_HEX)
    inactive_bg = _mix_hex(pal.dark, "#000000", 0.25)
    inactive_text = pick_readable_text(inactive_bg, dark_hex=pal.ink, light_hex=pal.light_text)
    progress_fill = pal.accent if contrast_ratio(pal.accent, active_text) >= 3.0 else pal.primary

    tabs: List[ChapterTabItem] = []
    for offset, (tab_id, label, s, e) in enumerate(window):
        real_idx = win_start + offset
        tx = pad_x + offset * (tab_w + gap)
        rect = make_rect(tx, bar_y, tab_w, bar_h, frame_w, frame_h, radius=round_half_up(bar_h / 2.0))
        is_active = real_idx == active_idx
        is_completed = real_idx < active_idx
        prog = 1.0 if is_completed else (clamp01((t - s) / max(0.001, e - s)) if is_active else 0.0)
        tabs.append(
            ChapterTabItem(
                index=real_idx,
                tab_id=tab_id,
                label=label,
                display_label=shorten_label_to_fit(label, max_chars),
                start=s,
                end=e,
                active=is_active,
                completed=is_completed,
                progress=_round_dec(prog, 4),
                rect=rect,
            )
        )

    return ChapterTabsState(
        y_norm=_round_dec(safe_y),
        bar_rect=bar_rect,
        active_index=active_idx,
        total_chapters=len(entries),
        tabs=tuple(tabs),
        active_bg=active_bg,
        active_text=active_text,
        inactive_bg=inactive_bg,
        inactive_text=inactive_text,
        progress_fill=progress_fill,
    )


# ---------------------------------------------------------------------------
# Pure deterministic layout resolver (preview/export single source of truth)
# ---------------------------------------------------------------------------


def _active_camera(tracks: Sequence[CameraSegment], t: float) -> Optional[CameraSegment]:
    for seg in tracks:
        if seg.start <= t < seg.end:
            return seg
    return None


def _active_caption(captions: Sequence[CaptionBeat], t: float) -> Optional[CaptionBeat]:
    for cap in reversed(captions):
        if cap.start <= t < cap.end:
            return cap
    return None


def _speaker_params_with_camera(
    params: Mapping[str, Any],
    cam: Optional[CameraSegment],
) -> Dict[str, Any]:
    merged: Dict[str, Any] = {}
    if cam is not None:
        merged.update({
            "crop_x": cam.crop_x,
            "crop_y": cam.crop_y,
            "flip_x": cam.flip_x,
            "motion": cam.motion,
            "zoom_amount": cam.zoom_amount,
            "fit_mode": cam.fit_mode,
            "fit_y_norm": cam.fit_y_norm,
            "caption_y": cam.caption_y,
        })
    merged.update(params)
    if "speaker_crop_x" in params and "crop_x" not in params:
        merged["crop_x"] = params["speaker_crop_x"]
    if "speaker_crop_y" in params and "crop_y" not in params:
        merged["crop_y"] = params["speaker_crop_y"]
    return merged


def _build_speaker_fallback(
    *,
    preset: str,
    requested_preset: str,
    reason: str,
    frame_w: int,
    frame_h: int,
    source_aspect: float,
    spk_params: Mapping[str, Any],
    prog: float,
    colors: ResolvedColors,
    chapter_bar: Optional[ChapterTabsState],
    assets_missing: Sequence[str],
    hide_captions: bool,
    caption_y_norm: float,
    keyword_state: Optional[MaskedKeywordState] = None,
    mask_reason: Optional[str] = None,
) -> ResolvedSpeakerLayout:
    spk_rect = make_rect(0, 0, frame_w, frame_h, frame_w, frame_h)
    spk_crop = compute_speaker_crop_window(
        source_aspect,
        frame_w / float(max(1, frame_h)),
        spk_params,
        prog,
    )
    return ResolvedSpeakerLayout(
        preset=preset,
        requested_preset=requested_preset,
        render_mode="speaker_camera",
        frame_width=frame_w,
        frame_height=frame_h,
        fallback_applied=True,
        fallback_reason=reason,
        assets_used=(),
        assets_missing=tuple(assets_missing),
        mask_applied=False,
        mask_space=None,
        mask_reason=mask_reason,
        layer_order=("speaker_bg", "chapter_tabs") if chapter_bar else ("speaker_bg",),
        speaker_rect=spk_rect,
        speaker_crop=spk_crop,
        visual_rect=None,
        visual_crop=None,
        divider_rect=None,
        inset_shape=None,
        inset_border_px=0,
        entry_slide_px=0,
        entry_opacity=1.0,
        pip_label="",
        visual_kicker="",
        visual_hero="",
        speaker_label="",
        visual_label="",
        step_state=None,
        keyword_state=keyword_state,
        chapter_bar=chapter_bar,
        recap_state=None,
        caption_y_norm=_round_dec(caption_y_norm, 4),
        hide_captions=hide_captions,
        colors=colors,
    )


def resolve_speaker_layout_state(
    tl: UnifiedTimeline,
    scene: Scene,
    t: float,
    *,
    source_aspect: Optional[float] = None,
    asset_aspects: Optional[Mapping[str, float]] = None,
    asset_availability: Optional[Mapping[str, bool]] = None,
    mask_validation: Optional[MaskValidationResult] = None,
) -> ResolvedSpeakerLayout:
    """Resolve exact, deterministic geometry and fallback state for preview & export.

    When ``asset_availability`` is omitted, availability checks whether the
    referenced ``asset_id`` is declared in ``tl.assets``. When rendering to
    pixels, ``render_speaker_layout`` passes real disk/decode availability so
    unreadable or deleted files trigger the exact same fallback path.
    """
    p = dict(scene.params or {})
    fw = max(1, int(tl.width))
    fh = max(1, int(tl.height))
    scale_x = fw / float(BASE_WIDTH)
    scale_y = fh / float(BASE_HEIGHT)
    art = tl.art_direction
    colors = _resolve_colors(p, art)

    requested_preset = str(p.get("speaker_layout") or p.get("layout") or "divider")
    preset = normalize_speaker_layout_preset(requested_preset)
    rel = max(0.0, _safe_float(t, scene.start) - scene.start)
    dur = max(0.001, scene.end - scene.start)
    prog = clamp01(rel / dur)
    entry = ease_out_cubic(rel * 5.0)
    entry_slide = round_half_up(22.0 * scale_y * (1.0 - entry))

    cam = _active_camera(tl.camera_tracks, t)
    spk_params = _speaker_params_with_camera(p, cam)
    src_ar = source_aspect if (source_aspect and math.isfinite(source_aspect) and source_aspect > 0) else (fw / float(fh))
    hide_captions = bool(p.get("hide_captions", False))
    default_cap_y = _safe_float(p.get("caption_y", cam.caption_y if cam else 0.695), 0.695)

    def has_asset(aid: str) -> bool:
        if not aid or aid not in tl.assets:
            return False
        if asset_availability is not None:
            return bool(asset_availability.get(aid, False))
        return True

    def get_asset_ar(aid: str, fallback: float = 16.0 / 9.0) -> float:
        if asset_aspects and aid in asset_aspects:
            v = _safe_float(asset_aspects[aid], fallback)
            if v > 0:
                return v
        return fallback

    # Composable chapter tabs (scene params override timeline metadata).
    raw_chapters = p.get("chapter_tabs")
    if raw_chapters is None:
        raw_chapters = (tl.metadata or {}).get("chapter_tabs")
    chapter_bar = resolve_chapter_tabs(
        raw_chapters,
        t,
        tl.duration,
        fw,
        fh,
        art,
        y_norm=_safe_float(p.get("chapter_tabs_y_norm"), 0.052),
        max_tabs=_safe_int(p.get("chapter_max_tabs"), DEFAULT_MAX_CHAPTER_TABS),
        active_index_override=(
            _safe_int(p["chapter_active_index"], 0) if p.get("chapter_active_index") is not None else None
        ),
    )
    top_safe_norm = 0.105 if chapter_bar is not None else 0.050

    visual_kicker = str(p.get("kicker", "")).strip()
    visual_hero = str(p.get("hero", "")).strip()
    speaker_label = str(p.get("speaker_label", "")).strip()
    visual_label = str(p.get("visual_label", "")).strip()
    pip_label = str(p.get("pip_label", "")).strip()

    # ------------------------------------------------------------------
    # Preset 1: anchored_screen_steps (with eased close-up payoff)
    # ------------------------------------------------------------------
    if preset == "anchored_screen_steps":
        raw_steps = p.get("screen_steps") if isinstance(p.get("screen_steps"), (list, tuple)) else []
        valid_raw: List[Dict[str, Any]] = []
        skipped: List[str] = []
        for idx, item in enumerate(raw_steps):
            if isinstance(item, str):
                aid = item.strip()
                item_dict: Dict[str, Any] = {"asset_id": aid, "label": f"Step {idx + 1}"}
            elif isinstance(item, Mapping):
                item_dict = dict(item)
                aid = str(item_dict.get("asset_id") or "").strip()
            else:
                continue
            if has_asset(aid):
                valid_raw.append({**item_dict, "asset_id": aid})
            elif aid:
                skipped.append(aid)

        if not valid_raw:
            return _build_speaker_fallback(
                preset=preset,
                requested_preset=requested_preset,
                reason="missing_screen_steps",
                frame_w=fw,
                frame_h=fh,
                source_aspect=src_ar,
                spk_params=spk_params,
                prog=prog,
                colors=colors,
                chapter_bar=chapter_bar,
                assets_missing=skipped,
                hide_captions=hide_captions,
                caption_y_norm=default_cap_y,
            )

        speaker_pos = str(p.get("speaker_position", "bottom")).strip().lower()
        speaker_on_top = speaker_pos == "top"
        split_ratio = _clamp(_safe_float(p.get("split_ratio"), 0.56), 0.38, 0.68)
        div_thick = round_half_up(_clamp(_safe_float(p.get("divider_thickness"), 6.0), 2.0, 20.0) * scale_y)

        if speaker_on_top:
            spk_h = round_half_up(fh * (1.0 - split_ratio))
            scr_y = spk_h
            scr_h = fh - spk_h
            spk_rect = make_rect(0, 0, fw, spk_h, fw, fh)
            div_rect = make_rect(0, spk_h - div_thick / 2.0, fw, div_thick, fw, fh)
            pad_x = 38.0 * scale_x
            pad_top = 24.0 * scale_y
            pad_bot = 68.0 * scale_y
            vis_rect = make_rect(
                pad_x,
                scr_y + pad_top,
                fw - pad_x * 2.0,
                max(120.0, scr_h - pad_top - pad_bot),
                fw,
                fh,
                radius=round_half_up(22.0 * scale_x),
            )
            prog_bar_rect = make_rect(
                pad_x,
                fh - 48.0 * scale_y,
                fw - pad_x * 2.0,
                max(14.0, 14.0 * scale_y),
                fw,
                fh,
                radius=round_half_up(7.0 * scale_y),
            )
            cap_y = _safe_float(p.get("caption_y"), 0.33)
        else:
            scr_h = round_half_up(fh * split_ratio)
            spk_rect = make_rect(0, scr_h, fw, fh - scr_h, fw, fh)
            div_rect = make_rect(0, scr_h - div_thick / 2.0, fw, div_thick, fw, fh)
            pad_x = 38.0 * scale_x
            pad_top = fh * top_safe_norm
            pad_bot = 54.0 * scale_y
            vis_rect = make_rect(
                pad_x,
                pad_top,
                fw - pad_x * 2.0,
                max(120.0, scr_h - pad_top - pad_bot),
                fw,
                fh,
                radius=round_half_up(22.0 * scale_x),
            )
            prog_bar_rect = make_rect(
                pad_x,
                scr_h - 36.0 * scale_y,
                fw - pad_x * 2.0,
                max(12.0, 12.0 * scale_y),
                fw,
                fh,
                radius=round_half_up(6.0 * scale_y),
            )
            cap_y = _safe_float(p.get("caption_y"), 0.855)

        # Assign deterministic step timings.
        n_steps = len(valid_raw)
        explicit_starts = [
            _safe_float(st["at_rel"], -1.0) if st.get("at_rel") is not None else None
            for st in valid_raw
        ]
        if all(s is not None and s >= 0.0 for s in explicit_starts):
            starts = [min(dur - 0.05, max(0.0, float(s))) for s in explicit_starts]  # type: ignore[arg-type]
        else:
            step_span = dur / float(n_steps)
            starts = [idx * step_span for idx in range(n_steps)]

        payoff_enabled = bool(p.get("payoff_closeup", True))
        explicit_payoff_idx = next(
            (idx for idx, st in enumerate(valid_raw) if bool(st.get("is_payoff", False))),
            None,
        )
        payoff_idx = explicit_payoff_idx if explicit_payoff_idx is not None else (n_steps - 1 if payoff_enabled else None)

        steps: List[ScreenStepItemState] = []
        for idx, st in enumerate(valid_raw):
            s_rel = starts[idx]
            e_rel = starts[idx + 1] if (idx + 1 < n_steps and starts[idx + 1] > s_rel) else dur
            if e_rel <= s_rel:
                e_rel = min(dur, s_rel + max(0.1, dur / float(n_steps)))
            is_payoff = payoff_enabled and (idx == payoff_idx)
            f_box = parse_normalized_box(st.get("focus_box"))
            c_box = parse_normalized_box(st.get("closeup_box"))
            if is_payoff and c_box is None:
                c_box = NormalizedBox(*DEFAULT_CLOSEUP_BOX)
            steps.append(
                ScreenStepItemState(
                    index=idx,
                    asset_id=st["asset_id"],
                    label=str(st.get("label") or f"Step {idx + 1}").strip(),
                    caption=str(st.get("caption") or "").strip(),
                    start_rel=_round_dec(s_rel, 3),
                    end_rel=_round_dec(e_rel, 3),
                    is_payoff=is_payoff,
                    fit_mode=str(st.get("fit_mode") or p.get("screen_fit_mode") or "contain").strip().lower(),
                    focus_box=f_box,
                    closeup_box=c_box,
                )
            )

        active_step = steps[0]
        for st in steps:
            if rel >= st.start_rel:
                active_step = st
        step_dur = max(0.05, active_step.end_rel - active_step.start_rel)
        step_prog = clamp01((rel - active_step.start_rel) / step_dur)

        in_payoff = active_step.is_payoff and active_step.closeup_box is not None
        if in_payoff:
            payoff_delay = _safe_float(p.get("payoff_delay_rel"), min(0.35, step_dur * 0.22))
            payoff_ramp = _safe_float(p.get("payoff_ramp_sec"), min(0.65, max(0.25, step_dur * 0.45)))
            payoff_prog = clamp01((rel - active_step.start_rel - payoff_delay) / max(0.1, payoff_ramp))
        else:
            payoff_prog = 0.0

        step_crop = compute_asset_crop_window(
            get_asset_ar(active_step.asset_id, 16.0 / 9.0),
            vis_rect.w / float(max(1, vis_rect.h)),
            focus_box=active_step.focus_box,
            closeup_box=active_step.closeup_box if in_payoff else None,
            closeup_progress=payoff_prog,
            fit_mode=active_step.fit_mode,
        )
        spk_crop = compute_speaker_crop_window(
            src_ar,
            spk_rect.w / float(max(1, spk_rect.h)),
            spk_params,
            prog,
        )

        # Target callout highlight box projected into vis_rect before full zoom locks.
        active_focus_rect: Optional[LayoutRect] = None
        if in_payoff and active_step.closeup_box is not None:
            cb = active_step.closeup_box
            fx = vis_rect.x + ((cb.x0 - step_crop.x) / max(1e-4, step_crop.w)) * vis_rect.w
            fy = vis_rect.y + step_crop.top * vis_rect.h + ((cb.y0 - step_crop.y) / max(1e-4, step_crop.h)) * (step_crop.height * vis_rect.h)
            fw_box = ((cb.x1 - cb.x0) / max(1e-4, step_crop.w)) * vis_rect.w
            fh_box = ((cb.y1 - cb.y0) / max(1e-4, step_crop.h)) * (step_crop.height * vis_rect.h)
            cx0 = _clamp(fx, vis_rect.x, vis_rect.x + vis_rect.w - 4)
            cy0 = _clamp(fy, vis_rect.y, vis_rect.y + vis_rect.h - 4)
            cx1 = _clamp(fx + fw_box, cx0 + 4, vis_rect.x + vis_rect.w)
            cy1 = _clamp(fy + fh_box, cy0 + 4, vis_rect.y + vis_rect.h)
            active_focus_rect = make_rect(cx0, cy0, cx1 - cx0, cy1 - cy0, fw, fh, radius=round_half_up(14.0 * scale_x))

        step_state = ScreenStepState(
            total_steps=n_steps,
            active_index=active_step.index,
            active_step=active_step,
            step_progress=_round_dec(step_prog, 4),
            in_payoff=in_payoff,
            payoff_progress=_round_dec(payoff_prog, 4),
            payoff_label=str(p.get("payoff_label", "PAYOFF")).strip(),
            payoff_box=active_step.closeup_box if in_payoff else None,
            skipped_asset_ids=tuple(skipped),
            steps=tuple(steps),
            progress_bar_rect=prog_bar_rect,
            step_crop=step_crop,
            active_focus_rect=active_focus_rect,
        )

        layers = ["screen_step", "speaker_anchored", "divider"]
        if chapter_bar is not None:
            layers.append("chapter_tabs")

        return ResolvedSpeakerLayout(
            preset=preset,
            requested_preset=requested_preset,
            render_mode="anchored_screen_steps",
            frame_width=fw,
            frame_height=fh,
            fallback_applied=bool(skipped),
            fallback_reason="partial_missing_screen_steps" if skipped else None,
            assets_used=tuple(st.asset_id for st in steps),
            assets_missing=tuple(skipped),
            mask_applied=False,
            mask_space=None,
            mask_reason=None,
            layer_order=tuple(layers),
            speaker_rect=spk_rect,
            speaker_crop=spk_crop,
            visual_rect=vis_rect,
            visual_crop=step_crop,
            divider_rect=div_rect,
            inset_shape=None,
            inset_border_px=round_half_up(4.0 * scale_x),
            entry_slide_px=0,
            entry_opacity=1.0,
            pip_label="",
            visual_kicker=visual_kicker,
            visual_hero=visual_hero,
            speaker_label=speaker_label,
            visual_label=visual_label or active_step.label,
            step_state=step_state,
            keyword_state=None,
            chapter_bar=chapter_bar,
            recap_state=None,
            caption_y_norm=_round_dec(cap_y, 4),
            hide_captions=hide_captions,
            colors=colors,
        )

    # ------------------------------------------------------------------
    # Preset 2: presenter_inset (full visual + framed corner speaker)
    # ------------------------------------------------------------------
    if preset == "presenter_inset":
        aid = str(p.get("asset_id") or p.get("visual_asset_id") or "").strip()
        if not has_asset(aid):
            return _build_speaker_fallback(
                preset=preset,
                requested_preset=requested_preset,
                reason="missing_visual_asset",
                frame_w=fw,
                frame_h=fh,
                source_aspect=src_ar,
                spk_params=spk_params,
                prog=prog,
                colors=colors,
                chapter_bar=chapter_bar,
                assets_missing=[aid] if aid else [],
                hide_captions=hide_captions,
                caption_y_norm=default_cap_y,
            )

        corner = str(p.get("inset_corner", "bottom_right")).strip().lower()
        if corner not in VALID_CORNERS:
            corner = "bottom_right"
        shape = str(p.get("inset_shape", "rounded")).strip().lower()
        if shape not in VALID_INSET_SHAPES:
            shape = "rounded"

        margin_x = 48.0 * scale_x
        margin_top = fh * (0.115 if chapter_bar is not None else 0.065)
        margin_bot = fh * 0.115

        if shape == "circle":
            size = fw * _clamp(_safe_float(p.get("inset_size_norm"), 0.27), 0.18, 0.40)
            iw, ih = size, size
            radius = round_half_up(size / 2.0)
        elif shape == "portrait":
            iw = fw * _clamp(_safe_float(p.get("inset_w_norm"), 0.31), 0.20, 0.44)
            ih = fh * _clamp(_safe_float(p.get("inset_h_norm"), 0.27), 0.16, 0.38)
            radius = round_half_up(20.0 * scale_x)
        else:
            iw = fw * _clamp(_safe_float(p.get("inset_w_norm"), 0.285), 0.20, 0.44)
            ih = fh * _clamp(_safe_float(p.get("inset_h_norm"), 0.215), 0.15, 0.34)
            radius = round_half_up(28.0 * scale_x)

        ix = margin_x if "left" in corner else (fw - margin_x - iw)
        iy = margin_top if "top" in corner else (fh - margin_bot - ih)
        spk_rect = make_rect(ix, iy, iw, ih, fw, fh, radius=radius)
        vis_rect = make_rect(0, 0, fw, fh, fw, fh)

        vis_fit = str(p.get("visual_fit_mode", "contain")).strip().lower()
        vis_crop = compute_asset_crop_window(
            get_asset_ar(aid, 16.0 / 9.0),
            fw / float(fh),
            focus_box=parse_normalized_box(p.get("focus_box")),
            closeup_box=parse_normalized_box(p.get("closeup_box")),
            closeup_progress=prog if p.get("closeup_box") else 0.0,
            fit_mode=vis_fit,
        )
        spk_crop = compute_speaker_crop_window(
            src_ar,
            spk_rect.w / float(max(1, spk_rect.h)),
            spk_params,
            prog,
        )
        cap_y = _safe_float(p.get("caption_y"), 0.72 if "top" in corner else 0.62)
        layers = ["visual_bg", "speaker_inset"]
        if chapter_bar is not None:
            layers.append("chapter_tabs")

        return ResolvedSpeakerLayout(
            preset=preset,
            requested_preset=requested_preset,
            render_mode="presenter_inset",
            frame_width=fw,
            frame_height=fh,
            fallback_applied=False,
            fallback_reason=None,
            assets_used=(aid,),
            assets_missing=(),
            mask_applied=False,
            mask_space=None,
            mask_reason=None,
            layer_order=tuple(layers),
            speaker_rect=spk_rect,
            speaker_crop=spk_crop,
            visual_rect=vis_rect,
            visual_crop=vis_crop,
            divider_rect=None,
            inset_shape=shape,
            inset_border_px=max(2, round_half_up(6.0 * scale_x)),
            entry_slide_px=entry_slide,
            entry_opacity=_round_dec(entry, 4),
            pip_label="",
            visual_kicker=visual_kicker,
            visual_hero=visual_hero,
            speaker_label=speaker_label,
            visual_label=visual_label,
            step_state=None,
            keyword_state=None,
            chapter_bar=chapter_bar,
            recap_state=None,
            caption_y_norm=_round_dec(cap_y, 4),
            hide_captions=hide_captions,
            colors=colors,
        )

    # ------------------------------------------------------------------
    # Preset 3: divider (vertical or horizontal split with rule)
    # ------------------------------------------------------------------
    if preset == "divider":
        aid = str(p.get("asset_id") or p.get("visual_asset_id") or "").strip()
        asset_ok = has_asset(aid)
        allow_text_surface = bool(p.get("allow_text_surface_fallback", True))
        has_panel_text = bool(visual_kicker or visual_hero)

        if not asset_ok and not (allow_text_surface and has_panel_text):
            return _build_speaker_fallback(
                preset=preset,
                requested_preset=requested_preset,
                reason="missing_visual_asset",
                frame_w=fw,
                frame_h=fh,
                source_aspect=src_ar,
                spk_params=spk_params,
                prog=prog,
                colors=colors,
                chapter_bar=chapter_bar,
                assets_missing=[aid] if aid else [],
                hide_captions=hide_captions,
                caption_y_norm=default_cap_y,
            )

        orientation = str(p.get("orientation", "vertical")).strip().lower()
        if orientation not in VALID_DIVIDER_ORIENTATIONS:
            orientation = "vertical"

        req_lower = requested_preset.strip().lower()
        default_order = "speaker_first" if req_lower == "top_speaker_bottom_visual" else "visual_first"
        order = str(p.get("order", default_order)).strip().lower()
        if order not in VALID_DIVIDER_ORDERS:
            order = "visual_first"
        visual_first = order == "visual_first"

        split_ratio = _clamp(_safe_float(p.get("split_ratio"), 0.50), 0.30, 0.70)
        div_thick = round_half_up(
            _clamp(_safe_float(p.get("divider_thickness"), 6.0), 2.0, 20.0)
            * (scale_y if orientation == "vertical" else scale_x)
        )

        if orientation == "horizontal":
            first_w = round_half_up(fw * split_ratio)
            second_w = fw - first_w
            if visual_first:
                vis_rect = make_rect(0, 0, first_w, fh, fw, fh)
                spk_rect = make_rect(first_w, 0, second_w, fh, fw, fh)
            else:
                spk_rect = make_rect(0, 0, first_w, fh, fw, fh)
                vis_rect = make_rect(first_w, 0, second_w, fh, fw, fh)
            div_rect = make_rect(first_w - div_thick / 2.0, 0, div_thick, fh, fw, fh)
            cap_y = _safe_float(p.get("caption_y"), 0.72)
        else:
            top_h = round_half_up(fh * split_ratio)
            bot_h = fh - top_h
            if visual_first:
                vis_rect = make_rect(0, 0, fw, top_h, fw, fh)
                spk_rect = make_rect(0, top_h, fw, bot_h, fw, fh)
                cap_y = _safe_float(p.get("caption_y"), 0.84)
            else:
                spk_rect = make_rect(0, 0, fw, top_h, fw, fh)
                vis_rect = make_rect(0, top_h, fw, bot_h, fw, fh)
                cap_y = _safe_float(p.get("caption_y"), 0.41)
            div_rect = make_rect(0, top_h - div_thick / 2.0, fw, div_thick, fw, fh)

        vis_crop = (
            compute_asset_crop_window(
                get_asset_ar(aid, 16.0 / 9.0),
                vis_rect.w / float(max(1, vis_rect.h)),
                fit_mode=str(p.get("visual_fit_mode", "cover")).strip().lower(),
            )
            if asset_ok
            else None
        )
        spk_crop = compute_speaker_crop_window(
            src_ar,
            spk_rect.w / float(max(1, spk_rect.h)),
            spk_params,
            prog,
        )
        layers = ["visual_panel", "speaker_panel", "divider"] if visual_first else ["speaker_panel", "visual_panel", "divider"]
        if chapter_bar is not None:
            layers.append("chapter_tabs")

        return ResolvedSpeakerLayout(
            preset=preset,
            requested_preset=requested_preset,
            render_mode="divider",
            frame_width=fw,
            frame_height=fh,
            fallback_applied=not asset_ok,
            fallback_reason=None if asset_ok else "missing_visual_asset_text_surface",
            assets_used=(aid,) if asset_ok else (),
            assets_missing=() if asset_ok else ((aid,) if aid else ()),
            mask_applied=False,
            mask_space=None,
            mask_reason=None,
            layer_order=tuple(layers),
            speaker_rect=spk_rect,
            speaker_crop=spk_crop,
            visual_rect=vis_rect,
            visual_crop=vis_crop,
            divider_rect=div_rect,
            inset_shape=None,
            inset_border_px=div_thick,
            entry_slide_px=0,
            entry_opacity=1.0,
            pip_label="",
            visual_kicker=visual_kicker,
            visual_hero=visual_hero,
            speaker_label=speaker_label,
            visual_label=visual_label,
            step_state=None,
            keyword_state=None,
            chapter_bar=chapter_bar,
            recap_state=None,
            caption_y_norm=_round_dec(cap_y, 4),
            hide_captions=hide_captions,
            colors=colors,
        )

    # ------------------------------------------------------------------
    # Preset 4: pip (full-bleed speaker + floating secondary window)
    # ------------------------------------------------------------------
    if preset == "pip":
        aid = str(p.get("pip_asset_id") or p.get("asset_id") or "").strip()
        if not has_asset(aid):
            return _build_speaker_fallback(
                preset=preset,
                requested_preset=requested_preset,
                reason="missing_pip_asset",
                frame_w=fw,
                frame_h=fh,
                source_aspect=src_ar,
                spk_params=spk_params,
                prog=prog,
                colors=colors,
                chapter_bar=chapter_bar,
                assets_missing=[aid] if aid else [],
                hide_captions=hide_captions,
                caption_y_norm=default_cap_y,
            )

        corner = str(p.get("pip_corner", "top_right")).strip().lower()
        if corner not in VALID_CORNERS:
            corner = "top_right"
        pw = fw * _clamp(_safe_float(p.get("pip_w_norm"), 0.36), 0.24, 0.46)
        pip_ar = _clamp(_safe_float(p.get("pip_aspect"), get_asset_ar(aid, 4.0 / 3.0)), 0.5, 2.0)
        ph = min(fh * 0.30, pw / pip_ar)

        margin_x = 48.0 * scale_x
        margin_top = fh * (0.115 if chapter_bar is not None else 0.065)
        margin_bot = fh * (0.18 if hide_captions else 0.28)
        px = margin_x if "left" in corner else (fw - margin_x - pw)
        py = margin_top if "top" in corner else (fh - margin_bot - ph)

        spk_rect = make_rect(0, 0, fw, fh, fw, fh)
        vis_rect = make_rect(px, py, pw, ph, fw, fh, radius=round_half_up(22.0 * scale_x))
        spk_crop = compute_speaker_crop_window(src_ar, fw / float(fh), spk_params, prog)
        vis_crop = compute_asset_crop_window(
            get_asset_ar(aid, pip_ar),
            vis_rect.w / float(max(1, vis_rect.h)),
            fit_mode=str(p.get("pip_fit_mode", "cover")).strip().lower(),
        )
        layers = ["speaker_bg", "pip_window"]
        if chapter_bar is not None:
            layers.append("chapter_tabs")

        return ResolvedSpeakerLayout(
            preset=preset,
            requested_preset=requested_preset,
            render_mode="pip",
            frame_width=fw,
            frame_height=fh,
            fallback_applied=False,
            fallback_reason=None,
            assets_used=(aid,),
            assets_missing=(),
            mask_applied=False,
            mask_space=None,
            mask_reason=None,
            layer_order=tuple(layers),
            speaker_rect=spk_rect,
            speaker_crop=spk_crop,
            visual_rect=vis_rect,
            visual_crop=vis_crop,
            divider_rect=None,
            inset_shape="rounded",
            inset_border_px=max(2, round_half_up(5.0 * scale_x)),
            entry_slide_px=entry_slide,
            entry_opacity=_round_dec(entry, 4),
            pip_label=pip_label,
            visual_kicker=visual_kicker,
            visual_hero=visual_hero,
            speaker_label=speaker_label,
            visual_label=visual_label,
            step_state=None,
            keyword_state=None,
            chapter_bar=chapter_bar,
            recap_state=None,
            caption_y_norm=_round_dec(default_cap_y, 4),
            hide_captions=hide_captions,
            colors=colors,
        )

    # ------------------------------------------------------------------
    # Preset 5: masked_keyword (STRICTLY requires supplied valid mask)
    # ------------------------------------------------------------------
    if preset == "masked_keyword":
        keyword = str(p.get("keyword") or p.get("hero") or "").strip()
        mask_asset_id = str(p.get("mask_asset_id") or "").strip() or None
        mask_space = str(p.get("mask_space", "source")).strip().lower()
        if mask_space not in VALID_MASK_SPACES:
            mask_space = "source"
        fallback_policy = str(p.get("mask_fallback", "foreground_overlay")).strip().lower()
        if fallback_policy not in ("foreground_overlay", "speaker_only"):
            fallback_policy = "foreground_overlay"

        spk_rect = make_rect(0, 0, fw, fh, fw, fh)
        spk_crop = compute_speaker_crop_window(src_ar, fw / float(fh), spk_params, prog)

        if not keyword:
            return _build_speaker_fallback(
                preset=preset,
                requested_preset=requested_preset,
                reason="empty_keyword",
                frame_w=fw,
                frame_h=fh,
                source_aspect=src_ar,
                spk_params=spk_params,
                prog=prog,
                colors=colors,
                chapter_bar=chapter_bar,
                assets_missing=[mask_asset_id] if mask_asset_id and not has_asset(mask_asset_id) else [],
                hide_captions=hide_captions,
                caption_y_norm=default_cap_y,
                mask_reason="empty_keyword",
            )

        # Fail-closed mask determination: never assume a mask is valid!
        if mask_validation is not None:
            mask_ok = mask_validation.valid
            mask_reason = mask_validation.reason
        elif not mask_asset_id:
            mask_ok = False
            mask_reason = "missing_mask_asset"
        elif not has_asset(mask_asset_id):
            mask_ok = False
            mask_reason = "missing_mask_asset"
        else:
            # Without pixel inspection (pure metadata call), require explicit flag.
            ref = tl.assets[mask_asset_id]
            mask_declared_valid = p.get("mask_valid")
            if mask_declared_valid is True and str(ref.kind).lower() in ("mask", "matte", "photo", "cutout"):
                mask_ok = True
                mask_reason = None
            else:
                mask_ok = False
                mask_reason = "mask_unverified"

        kw_color = art.palette.resolve(str(p.get("keyword_color") or art.palette.accent))
        if mask_ok and mask_asset_id:
            kw_y = _clamp(_safe_float(p.get("keyword_y_norm"), 0.25), 0.14, 0.55)
            kw_sz = round_half_up(_clamp(_safe_float(p.get("keyword_size"), 210.0), 72.0, 290.0) * art.typography.hero_scale * scale_x)
            kw_state = MaskedKeywordState(
                keyword=keyword,
                mask_asset_id=mask_asset_id,
                mask_applied=True,
                mask_space=mask_space,
                mask_reason=None,
                keyword_y_norm=_round_dec(kw_y, 4),
                keyword_size_px=kw_sz,
                keyword_color=kw_color,
                scrim_alpha=0.22,
                fallback_policy=fallback_policy,
            )
            layers = ["speaker_bg", "keyword", "speaker_fg_masked"]
            if chapter_bar is not None:
                layers.append("chapter_tabs")
            return ResolvedSpeakerLayout(
                preset=preset,
                requested_preset=requested_preset,
                render_mode="masked_keyword",
                frame_width=fw,
                frame_height=fh,
                fallback_applied=False,
                fallback_reason=None,
                assets_used=(mask_asset_id,),
                assets_missing=(),
                mask_applied=True,
                mask_space=mask_space,
                mask_reason=None,
                layer_order=tuple(layers),
                speaker_rect=spk_rect,
                speaker_crop=spk_crop,
                visual_rect=None,
                visual_crop=None,
                divider_rect=None,
                inset_shape=None,
                inset_border_px=0,
                entry_slide_px=entry_slide,
                entry_opacity=_round_dec(entry, 4),
                pip_label="",
                visual_kicker=visual_kicker,
                visual_hero=keyword,
                speaker_label=speaker_label,
                visual_label="",
                step_state=None,
                keyword_state=kw_state,
                chapter_bar=chapter_bar,
                recap_state=None,
                caption_y_norm=_round_dec(default_cap_y, 4),
                hide_captions=hide_captions,
                colors=colors,
            )

        # Fallback: NO mask applied! Never composite speaker over keyword.
        missing_list = [mask_asset_id] if (mask_asset_id and not has_asset(mask_asset_id)) else []
        reason = mask_reason or "missing_mask_asset"
        if fallback_policy == "speaker_only":
            kw_state = MaskedKeywordState(
                keyword=keyword,
                mask_asset_id=mask_asset_id,
                mask_applied=False,
                mask_space=mask_space,
                mask_reason=reason,
                keyword_y_norm=_round_dec(0.20 if chapter_bar else 0.16, 4),
                keyword_size_px=0,
                keyword_color=kw_color,
                scrim_alpha=0.0,
                fallback_policy=fallback_policy,
            )
            return _build_speaker_fallback(
                preset=preset,
                requested_preset=requested_preset,
                reason=reason,
                frame_w=fw,
                frame_h=fh,
                source_aspect=src_ar,
                spk_params=spk_params,
                prog=prog,
                colors=colors,
                chapter_bar=chapter_bar,
                assets_missing=missing_list,
                hide_captions=hide_captions,
                caption_y_norm=default_cap_y,
                keyword_state=kw_state,
                mask_reason=reason,
            )

        fb_y = 0.20 if chapter_bar is not None else 0.165
        fb_sz = round_half_up(_clamp(min(_safe_float(p.get("keyword_size"), 118.0), 118.0), 56.0, 128.0) * art.typography.hero_scale * scale_x)
        kw_state = MaskedKeywordState(
            keyword=keyword,
            mask_asset_id=mask_asset_id,
            mask_applied=False,
            mask_space=mask_space,
            mask_reason=reason,
            keyword_y_norm=_round_dec(fb_y, 4),
            keyword_size_px=fb_sz,
            keyword_color=kw_color,
            scrim_alpha=0.58,
            fallback_policy=fallback_policy,
        )
        layers = ["speaker_bg", "scrim", "keyword"]
        if chapter_bar is not None:
            layers.append("chapter_tabs")
        return ResolvedSpeakerLayout(
            preset=preset,
            requested_preset=requested_preset,
            render_mode="speaker_overlay_fallback",
            frame_width=fw,
            frame_height=fh,
            fallback_applied=True,
            fallback_reason=reason,
            assets_used=(),
            assets_missing=tuple(missing_list),
            mask_applied=False,
            mask_space=None,
            mask_reason=reason,
            layer_order=tuple(layers),
            speaker_rect=spk_rect,
            speaker_crop=spk_crop,
            visual_rect=None,
            visual_crop=None,
            divider_rect=None,
            inset_shape=None,
            inset_border_px=0,
            entry_slide_px=entry_slide,
            entry_opacity=_round_dec(entry, 4),
            pip_label="",
            visual_kicker=visual_kicker,
            visual_hero=keyword,
            speaker_label=speaker_label,
            visual_label="",
            step_state=None,
            keyword_state=kw_state,
            chapter_bar=chapter_bar,
            recap_state=None,
            caption_y_norm=_round_dec(default_cap_y, 4),
            hide_captions=hide_captions,
            colors=colors,
        )

    # ------------------------------------------------------------------
    # Preset 6: recap (takeaway card + deterministic reading time)
    # ------------------------------------------------------------------
    if preset == "recap":
        raw_items = p.get("items") or p.get("bullets") or p.get("points") or []
        all_items: List[str] = []
        if isinstance(raw_items, (list, tuple)):
            for item in raw_items:
                if isinstance(item, Mapping):
                    txt = str(item.get("text") or item.get("label") or "").strip()
                else:
                    txt = str(item or "").strip()
                if txt:
                    all_items.append(txt)
        max_items = max(1, min(8, _safe_int(p.get("max_items"), DEFAULT_MAX_RECAP_ITEMS)))
        items = all_items[:max_items]
        truncated = max(0, len(all_items) - len(items))

        title = str(p.get("title") or p.get("hero") or "Recap").strip()
        kicker = str(p.get("kicker") or "KEY TAKEAWAYS").strip()
        cta = str(p.get("cta") or "").strip()
        show_speaker = bool(p.get("show_speaker", False))

        rt = compute_recap_reading_time(
            title,
            items,
            cta=cta,
            scene_duration_sec=dur,
            wpm=_safe_float(p.get("wpm"), DEFAULT_WPM),
            base_sec=_safe_float(p.get("base_sec"), DEFAULT_RECAP_BASE_SEC),
            per_item_pause_sec=_safe_float(p.get("per_item_pause_sec"), DEFAULT_RECAP_ITEM_PAUSE_SEC),
            min_sec=_safe_float(p.get("min_reading_sec"), DEFAULT_RECAP_MIN_SEC),
            max_sec=_safe_float(p.get("max_reading_sec"), DEFAULT_RECAP_MAX_SEC),
        )
        recommended = float(rt["recommended_duration_sec"])
        reading_progress = clamp01(rel / max(0.001, recommended))

        # Reveal all bullets within first 55% of scene so viewers get a full static read window.
        reveal_window = min(dur * 0.55, max(0.35, recommended * 0.35))
        step_dt = reveal_window / float(max(1, len(items)))
        bullets: List[RecapBulletState] = []
        for idx, text in enumerate(items):
            appear_at = round_half_up(idx * step_dt * 1000.0) / 1000.0
            visible = rel >= appear_at
            b_prog = ease_out_cubic((rel - appear_at) * 5.0) if visible else 0.0
            bullets.append(
                RecapBulletState(
                    index=idx,
                    text=text,
                    appear_at_rel=appear_at,
                    visible=visible,
                    slide_px=round_half_up(20.0 * scale_y * (1.0 - b_prog)),
                    opacity=_round_dec(b_prog, 4),
                )
            )

        card_x = 68.0 * scale_x
        card_y = fh * (0.145 if chapter_bar is not None else 0.115)
        card_w = fw - card_x * 2.0
        card_h = fh * (0.71 if chapter_bar is not None else 0.74)
        card_rect = make_rect(card_x, card_y, card_w, card_h, fw, fh, radius=round_half_up(32.0 * scale_x))

        recap_state = RecapState(
            title=title,
            kicker=kicker,
            cta=cta,
            word_count=int(rt["word_count"]),
            wpm=float(rt["wpm"]),
            raw_reading_sec=float(rt["raw_reading_sec"]),
            recommended_duration_sec=recommended,
            scene_duration_sec=float(rt["scene_duration_sec"]),
            sufficient_reading_time=bool(rt["sufficient_reading_time"]),
            deficit_sec=float(rt["deficit_sec"]),
            reading_time_label=str(rt["reading_time_label"]),
            reading_progress=_round_dec(reading_progress, 4),
            truncated_items=truncated,
            show_speaker=show_speaker,
            card_rect=card_rect,
            bullets=tuple(bullets),
        )

        spk_rect = make_rect(0, 0, fw, fh, fw, fh) if show_speaker else None
        spk_crop = compute_speaker_crop_window(src_ar, fw / float(fh), spk_params, prog) if show_speaker else None
        layers = ["speaker_bg", "recap_card"] if show_speaker else ["surface_bg", "recap_card"]
        if chapter_bar is not None:
            layers.append("chapter_tabs")

        return ResolvedSpeakerLayout(
            preset=preset,
            requested_preset=requested_preset,
            render_mode="recap",
            frame_width=fw,
            frame_height=fh,
            fallback_applied=False,
            fallback_reason=None,
            assets_used=(),
            assets_missing=(),
            mask_applied=False,
            mask_space=None,
            mask_reason=None,
            layer_order=tuple(layers),
            speaker_rect=spk_rect,
            speaker_crop=spk_crop,
            visual_rect=card_rect,
            visual_crop=None,
            divider_rect=None,
            inset_shape="rounded",
            inset_border_px=max(2, round_half_up(4.0 * scale_x)),
            entry_slide_px=0,
            entry_opacity=1.0,
            pip_label="",
            visual_kicker=kicker,
            visual_hero=title,
            speaker_label="",
            visual_label="",
            step_state=None,
            keyword_state=None,
            chapter_bar=chapter_bar,
            recap_state=recap_state,
            caption_y_norm=_round_dec(default_cap_y, 4),
            hide_captions=True,
            colors=colors,
        )

    # Unknown preset -> graceful speaker_camera fallback
    return _build_speaker_fallback(
        preset="speaker_camera",
        requested_preset=requested_preset,
        reason="unknown_layout_preset",
        frame_w=fw,
        frame_h=fh,
        source_aspect=src_ar,
        spk_params=spk_params,
        prog=prog,
        colors=colors,
        chapter_bar=chapter_bar,
        assets_missing=(),
        hide_captions=hide_captions,
        caption_y_norm=default_cap_y,
    )


# ---------------------------------------------------------------------------
# Pillow Rendering Helpers (pixel-faithful execution of ResolvedSpeakerLayout)
# ---------------------------------------------------------------------------


def _crop_image_by_window(
    im: Image.Image,
    rect: LayoutRect,
    crop: CropWindow,
    *,
    bg_hex: str = "#0C101C",
    blur_backdrop: bool = False,
) -> Image.Image:
    src = ImageOps.mirror(im) if crop.flip else im
    src_w, src_h = src.size
    sx0 = _clamp(crop.x * src_w, 0.0, max(0.0, src_w - 1.0))
    sy0 = _clamp(crop.y * src_h, 0.0, max(0.0, src_h - 1.0))
    sx1 = _clamp((crop.x + crop.w) * src_w, sx0 + 1.0, float(src_w))
    sy1 = _clamp((crop.y + crop.h) * src_h, sy0 + 1.0, float(src_h))
    cropped = src.crop((int(sx0), int(sy0), int(math.ceil(sx1)), int(math.ceil(sy1))))

    if crop.height >= 0.999 and crop.top <= 0.001:
        return cropped.resize((rect.w, rect.h), Image.Resampling.BICUBIC)

    if blur_backdrop:
        canvas = ImageOps.fit(src, (rect.w, rect.h), Image.Resampling.BILINEAR)
        canvas = canvas.filter(ImageFilter.GaussianBlur(radius=24))
        arr = np.asarray(canvas, dtype=np.float32) * 0.34
        canvas = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    else:
        canvas = Image.new("RGB", (rect.w, rect.h), hex_to_rgb(bg_hex))

    fg_h = max(1, min(rect.h, round_half_up(crop.height * rect.h)))
    fg_y = max(0, min(rect.h - fg_h, round_half_up(crop.top * rect.h)))
    fg = cropped.resize((rect.w, fg_h), Image.Resampling.BICUBIC)
    canvas.paste(fg, (0, fg_y))
    return canvas


def _crop_mask_by_window(
    mask_l: Image.Image,
    frame_w: int,
    frame_h: int,
    crop: CropWindow,
    mask_space: str,
) -> Image.Image:
    if mask_space == "canvas":
        return mask_l.resize((frame_w, frame_h), Image.Resampling.BILINEAR)
    src = ImageOps.mirror(mask_l) if crop.flip else mask_l
    src_w, src_h = src.size
    sx0 = _clamp(crop.x * src_w, 0.0, max(0.0, src_w - 1.0))
    sy0 = _clamp(crop.y * src_h, 0.0, max(0.0, src_h - 1.0))
    sx1 = _clamp((crop.x + crop.w) * src_w, sx0 + 1.0, float(src_w))
    sy1 = _clamp((crop.y + crop.h) * src_h, sy0 + 1.0, float(src_h))
    cropped = src.crop((int(sx0), int(sy0), int(math.ceil(sx1)), int(math.ceil(sy1))))
    if crop.height >= 0.999 and crop.top <= 0.001:
        return cropped.resize((frame_w, frame_h), Image.Resampling.BILINEAR)
    canvas = Image.new("L", (frame_w, frame_h), 0)
    fg_h = max(1, min(frame_h, round_half_up(crop.height * frame_h)))
    fg_y = max(0, min(frame_h - fg_h, round_half_up(crop.top * frame_h)))
    fg = cropped.resize((frame_w, fg_h), Image.Resampling.BILINEAR)
    canvas.paste(fg, (0, fg_y))
    return canvas


def _paste_rounded_card(
    canvas: Image.Image,
    panel: Image.Image,
    rect: LayoutRect,
    *,
    border_hex: str,
    border_px: int = 4,
    shadow_alpha: int = 120,
    y_offset: int = 0,
    opacity: float = 1.0,
) -> None:
    op = clamp01(opacity)
    if op <= 0.01:
        return
    px, py = rect.x, rect.y + y_offset
    r = min(rect.radius, rect.w // 2, rect.h // 2)

    if shadow_alpha > 0:
        pad = 24
        sh = Image.new("RGBA", (rect.w + pad * 2, rect.h + pad * 2), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        sa = int(round(shadow_alpha * op))
        if rect.w == rect.h and r >= rect.w // 2 - 1:
            sd.ellipse((pad, pad + 8, pad + rect.w, pad + rect.h + 8), fill=(4, 6, 12, sa))
        else:
            sd.rounded_rectangle((pad, pad + 8, pad + rect.w, pad + rect.h + 8), radius=r, fill=(4, 6, 12, sa))
        sh = sh.filter(ImageFilter.GaussianBlur(radius=10))
        canvas.paste(sh, (px - pad, py - pad), sh)

    mask = Image.new("L", (rect.w, rect.h), 0)
    md = ImageDraw.Draw(mask)
    fill_val = int(round(255 * op))
    if rect.w == rect.h and r >= rect.w // 2 - 1:
        md.ellipse((0, 0, rect.w - 1, rect.h - 1), fill=fill_val)
    else:
        md.rounded_rectangle((0, 0, rect.w - 1, rect.h - 1), radius=r, fill=fill_val)

    canvas.paste(panel, (px, py), mask)

    if border_px > 0:
        overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        bc = (*hex_to_rgb(border_hex), int(round(255 * op)))
        if rect.w == rect.h and r >= rect.w // 2 - 1:
            od.ellipse((px, py, px + rect.w - 1, py + rect.h - 1), outline=bc, width=border_px)
        else:
            od.rounded_rectangle((px, py, px + rect.w - 1, py + rect.h - 1), radius=r, outline=bc, width=border_px)
        canvas.paste(overlay, (0, 0), overlay)


def _draw_pill(
    canvas: Image.Image,
    fonts: FontBank,
    text: str,
    x: int,
    y: int,
    h: int,
    *,
    bg_hex: str,
    fg_hex: str,
    font_name: str,
    font_size: int,
    pad_x: int = 20,
    max_w: int = 520,
    border_hex: Optional[str] = None,
    border_px: int = 0,
) -> LayoutRect:
    clean = str(text or "").strip()
    if not clean:
        return make_rect(x, y, 1, h, canvas.width, canvas.height)
    plan = fit_text_block(fonts, clean, font_size, font_name, max(40, max_w - pad_x * 2), max_lines=1, wrap=False)
    tw = int(round(plan.line_widths[0])) if plan.line_widths else 40
    pw = max(h, min(max_w, tw + pad_x * 2))
    r = h // 2
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        (x, y, x + pw, y + h),
        radius=r,
        fill=hex_to_rgb(bg_hex),
        outline=hex_to_rgb(border_hex) if (border_hex and border_px > 0) else None,
        width=border_px if (border_hex and border_px > 0) else 0,
    )
    draw_centered_text(
        canvas,
        fonts,
        clean,
        y=y + h / 2.0,
        size=plan.font_size,
        font_name=font_name,
        color=fg_hex,
        x=x + pw / 2.0,
        max_width=pw - pad_x,
        max_lines=1,
        wrap=False,
    )
    return make_rect(x, y, pw, h, canvas.width, canvas.height, radius=r)


def draw_chapter_tabs(
    canvas: Image.Image,
    chapter_bar: Optional[ChapterTabsState],
    art: ArtDirectionLock,
    fonts: FontBank,
) -> None:
    """Render deterministic chapter tabs pill bar onto ``canvas``."""
    if chapter_bar is None or not chapter_bar.tabs:
        return
    scale_x = canvas.width / float(BASE_WIDTH)
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for tab in chapter_bar.tabs:
        r = tab.rect
        bg_rgb = hex_to_rgb(chapter_bar.active_bg if tab.active else chapter_bar.inactive_bg)
        bg_alpha = 248 if tab.active else 206
        od.rounded_rectangle(
            (r.x, r.y, r.x + r.w, r.y + r.h),
            radius=r.radius,
            fill=(*bg_rgb, bg_alpha),
        )
        if tab.active and tab.progress > 0.01:
            fill_w = max(r.radius, round_half_up(r.w * tab.progress))
            bar_h = max(4, round_half_up(6.0 * (canvas.height / float(BASE_HEIGHT))))
            od.rounded_rectangle(
                (r.x + 4, r.y + r.h - bar_h - 2, min(r.x + r.w - 4, r.x + fill_w), r.y + r.h - 2),
                radius=bar_h // 2,
                fill=(*hex_to_rgb(chapter_bar.progress_fill), 255),
            )
    canvas.paste(overlay, (0, 0), overlay)

    font_size = max(18, round_half_up(25.0 * scale_x * art.typography.caption_scale))
    for tab in chapter_bar.tabs:
        r = tab.rect
        fg = chapter_bar.active_text if tab.active else chapter_bar.inactive_text
        draw_centered_text(
            canvas,
            fonts,
            tab.display_label,
            y=r.y + r.h / 2.0 - (2 if tab.active else 0),
            size=font_size,
            font_name=art.typography.sans_font,
            color=fg,
            x=r.x + r.w / 2.0,
            max_width=max(24, r.w - 16),
            max_lines=1,
            wrap=False,
        )


def _draw_caption_overlay(
    im: Image.Image,
    tl: UnifiedTimeline,
    t: float,
    fonts: FontBank,
    y_norm: float,
) -> None:
    cap = _active_caption(tl.captions, t)
    if cap is None:
        return
    art = tl.art_direction
    pal = art.palette
    typ = art.typography
    entry = ease_out_cubic((t - cap.start) * 6.5)
    dy = round_half_up(20.0 * (1.0 - entry))
    anchor_y = im.height * y_norm
    max_w = im.width * 0.78
    if cap.lead:
        draw_centered_text(
            im,
            fonts,
            cap.lead,
            y=anchor_y - (86 * typ.caption_scale if cap.hero else 0) + dy,
            size=round_half_up(46 * typ.caption_scale * (im.width / float(BASE_WIDTH))),
            font_name=typ.sans_font,
            color=pal.light_text,
            x=im.width * 0.5,
            max_width=max_w,
            shadow_alpha=185,
            max_lines=2,
        )
    if cap.hero:
        draw_centered_text(
            im,
            fonts,
            cap.hero,
            y=anchor_y + dy,
            size=round_half_up((cap.hero_size or 88) * typ.hero_scale * (im.width / float(BASE_WIDTH))),
            font_name=typ.serif_italic_font,
            color=pal.light_text,
            x=im.width * 0.5,
            max_width=max_w,
            shadow_alpha=195,
            max_lines=2,
        )


def render_speaker_layout(
    raw_frame: Image.Image,
    tl: UnifiedTimeline,
    t: float,
    scene: Scene,
    fonts: FontBank,
    assets: Optional[AssetCache] = None,
    *,
    base_dir: Optional[Path] = None,
) -> Tuple[Image.Image, ResolvedSpeakerLayout]:
    """Render any speaker layout preset deterministically and return ``(frame, state)``.

    Never raises on missing/corrupt assets or masks; falls back deterministically
    and reports the exact fallback reason in the returned ``ResolvedSpeakerLayout``.
    """
    p = dict(scene.params or {})
    preset = normalize_speaker_layout_preset(p.get("speaker_layout") or p.get("layout") or "divider")
    fw, fh = max(1, int(tl.width)), max(1, int(tl.height))
    scale_x = fw / float(BASE_WIDTH)
    scale_y = fh / float(BASE_HEIGHT)
    art = tl.art_direction
    typ = art.typography

    # Probe real asset availability & aspects offline.
    probe_ids: List[str] = []
    for key in ("asset_id", "visual_asset_id", "pip_asset_id"):
        if p.get(key):
            probe_ids.append(str(p[key]).strip())
    if isinstance(p.get("screen_steps"), (list, tuple)):
        for item in p["screen_steps"]:
            aid = item.strip() if isinstance(item, str) else (str(item.get("asset_id") or "").strip() if isinstance(item, Mapping) else "")
            if aid:
                probe_ids.append(aid)

    loaded_photos: Dict[str, Image.Image] = {}
    availability: Dict[str, bool] = {}
    aspects: Dict[str, float] = {}
    grade = str(p.get("grade", "clean")).strip().lower()
    for aid in dict.fromkeys(probe_ids):
        img = _try_load_photo(tl, aid, assets=assets, base_dir=base_dir, grade=grade)
        if img is not None:
            loaded_photos[aid] = img
            availability[aid] = True
            aspects[aid] = img.width / float(max(1, img.height))
        else:
            availability[aid] = False

    mask_result: Optional[MaskValidationResult] = None
    if preset == "masked_keyword":
        mask_aid = str(p.get("mask_asset_id") or "").strip() or None
        mask_result = _try_load_mask(tl, mask_aid, assets=assets, base_dir=base_dir)
        if mask_aid:
            availability[mask_aid] = mask_result.valid

    src_ar = raw_frame.width / float(max(1, raw_frame.height))
    state = resolve_speaker_layout_state(
        tl,
        scene,
        t,
        source_aspect=src_ar,
        asset_aspects=aspects,
        asset_availability=availability,
        mask_validation=mask_result,
    )

    colors = state.colors
    mode = state.render_mode

    # 1. Pure speaker_camera fallback
    if mode == "speaker_camera":
        assert state.speaker_rect is not None and state.speaker_crop is not None
        canvas = _crop_image_by_window(
            raw_frame,
            state.speaker_rect,
            state.speaker_crop,
            bg_hex=art.palette.dark,
            blur_backdrop=True,
        )
        apply_shade(canvas, str(p.get("shade", "bottom")), min(0.92, art.texture.shade_strength * 1.1), dark_hex=art.palette.dark)
        if not state.hide_captions:
            _draw_caption_overlay(canvas, tl, t, fonts, state.caption_y_norm)
        draw_chapter_tabs(canvas, state.chapter_bar, art, fonts)
        return canvas, state

    # 2. anchored_screen_steps
    if mode == "anchored_screen_steps":
        assert state.step_state is not None and state.visual_rect is not None and state.speaker_rect is not None and state.speaker_crop is not None
        canvas = make_textured_surface(fw, fh, colors.bg, art.texture.grain_strength * 0.5, art.texture.vignette_strength * 0.4).copy()
        st = state.step_state
        step_img = loaded_photos[st.active_step.asset_id]
        screen_panel = _crop_image_by_window(step_img, state.visual_rect, st.step_crop, bg_hex=art.palette.dark)
        _paste_rounded_card(
            canvas,
            screen_panel,
            state.visual_rect,
            border_hex=colors.accent if st.in_payoff else colors.border,
            border_px=state.inset_border_px,
            shadow_alpha=110,
        )

        # Draw highlight ring around payoff focal box while zooming into close-up.
        if st.in_payoff and st.active_focus_rect is not None and st.payoff_progress < 0.96:
            ring_alpha = int(round(235 * (1.0 - st.payoff_progress * 0.65)))
            ov = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            fr = st.active_focus_rect
            ImageDraw.Draw(ov).rounded_rectangle(
                (fr.x, fr.y, fr.x + fr.w, fr.y + fr.h),
                radius=fr.radius,
                outline=(*hex_to_rgb(colors.accent), ring_alpha),
                width=max(3, round_half_up(5.0 * scale_x)),
            )
            canvas.paste(ov, (0, 0), ov)

        # Step badge & payoff chip inside screen card top corners.
        badge_h = max(32, round_half_up(44.0 * scale_y))
        badge_text = f"{st.active_index + 1}/{st.total_steps} · {st.active_step.label}"
        _draw_pill(
            canvas,
            fonts,
            badge_text,
            state.visual_rect.x + round_half_up(18.0 * scale_x),
            state.visual_rect.y + round_half_up(18.0 * scale_y),
            badge_h,
            bg_hex=art.palette.dark,
            fg_hex=pick_readable_text(art.palette.dark, dark_hex=art.palette.ink, light_hex=art.palette.light_text),
            font_name=typ.sans_font,
            font_size=max(16, round_half_up(24.0 * scale_x)),
            max_w=round_half_up(state.visual_rect.w * 0.64),
        )
        if st.in_payoff and st.payoff_label:
            payoff_w_est = round_half_up(180.0 * scale_x)
            _draw_pill(
                canvas,
                fonts,
                st.payoff_label,
                max(state.visual_rect.x, state.visual_rect.x + state.visual_rect.w - payoff_w_est - round_half_up(18.0 * scale_x)),
                state.visual_rect.y + round_half_up(18.0 * scale_y),
                badge_h,
                bg_hex=colors.accent,
                fg_hex=pick_readable_text(colors.accent, dark_hex=art.palette.ink, light_hex=LIGHT_FALLBACK_HEX),
                font_name=typ.sans_font,
                font_size=max(16, round_half_up(23.0 * scale_x)),
                max_w=payoff_w_est,
            )

        # Step progress segmented bar.
        pb = st.progress_bar_rect
        gap = max(6, round_half_up(8.0 * scale_x))
        seg_w = (pb.w - gap * (st.total_steps - 1)) / float(max(1, st.total_steps))
        d = ImageDraw.Draw(canvas)
        for idx in range(st.total_steps):
            sx0 = round_half_up(pb.x + idx * (seg_w + gap))
            sx1 = round_half_up(sx0 + seg_w)
            track_rgb = hex_to_rgb(_mix_hex(colors.bg, art.palette.dark, 0.35))
            d.rounded_rectangle((sx0, pb.y, sx1, pb.y + pb.h), radius=pb.radius, fill=track_rgb)
            if idx < st.active_index:
                d.rounded_rectangle((sx0, pb.y, sx1, pb.y + pb.h), radius=pb.radius, fill=hex_to_rgb(colors.accent))
            elif idx == st.active_index:
                fw_fill = max(pb.h, round_half_up((sx1 - sx0) * st.step_progress))
                d.rounded_rectangle((sx0, pb.y, min(sx1, sx0 + fw_fill), pb.y + pb.h), radius=pb.radius, fill=hex_to_rgb(colors.accent))

        # Anchored speaker panel.
        spk_panel = _crop_image_by_window(raw_frame, state.speaker_rect, state.speaker_crop, bg_hex=art.palette.dark, blur_backdrop=True)
        apply_shade(spk_panel, "bottom", art.texture.shade_strength * 0.72, dark_hex=art.palette.dark)
        canvas.paste(spk_panel, (state.speaker_rect.x, state.speaker_rect.y))

        if state.divider_rect is not None:
            dr = state.divider_rect
            ImageDraw.Draw(canvas).rectangle((dr.x, dr.y, dr.x + dr.w, dr.y + dr.h), fill=hex_to_rgb(colors.divider))

        if not state.hide_captions:
            _draw_caption_overlay(canvas, tl, t, fonts, state.caption_y_norm)
        draw_chapter_tabs(canvas, state.chapter_bar, art, fonts)
        return canvas, state

    # 3. presenter_inset
    if mode == "presenter_inset":
        assert state.visual_rect is not None and state.visual_crop is not None and state.speaker_rect is not None and state.speaker_crop is not None
        aid = state.assets_used[0]
        canvas = _crop_image_by_window(loaded_photos[aid], state.visual_rect, state.visual_crop, bg_hex=colors.bg)
        spk_panel = _crop_image_by_window(raw_frame, state.speaker_rect, state.speaker_crop, bg_hex=art.palette.dark, blur_backdrop=True)
        _paste_rounded_card(
            canvas,
            spk_panel,
            state.speaker_rect,
            border_hex=colors.border,
            border_px=state.inset_border_px,
            shadow_alpha=150,
            y_offset=state.entry_slide_px,
            opacity=state.entry_opacity,
        )
        if state.speaker_label:
            lh = max(28, round_half_up(36.0 * scale_y))
            _draw_pill(
                canvas,
                fonts,
                state.speaker_label,
                state.speaker_rect.x + round_half_up(12.0 * scale_x),
                max(0, state.speaker_rect.y + state.entry_slide_px - lh - round_half_up(8.0 * scale_y)),
                lh,
                bg_hex=art.palette.dark,
                fg_hex=pick_readable_text(art.palette.dark, dark_hex=art.palette.ink, light_hex=art.palette.light_text),
                font_name=typ.sans_font,
                font_size=max(15, round_half_up(22.0 * scale_x)),
                max_w=state.speaker_rect.w,
            )
        if not state.hide_captions:
            _draw_caption_overlay(canvas, tl, t, fonts, state.caption_y_norm)
        draw_chapter_tabs(canvas, state.chapter_bar, art, fonts)
        return canvas, state

    # 4. divider
    if mode == "divider":
        assert state.visual_rect is not None and state.speaker_rect is not None and state.speaker_crop is not None
        canvas = Image.new("RGB", (fw, fh), hex_to_rgb(art.palette.dark))
        if state.assets_used and state.visual_crop is not None:
            vis_panel = _crop_image_by_window(loaded_photos[state.assets_used[0]], state.visual_rect, state.visual_crop, bg_hex=colors.bg)
            apply_shade(vis_panel, "top", 0.45, dark_hex=art.palette.dark)
        else:
            vis_panel = make_textured_surface(
                state.visual_rect.w,
                state.visual_rect.h,
                colors.bg,
                art.texture.grain_strength * 0.7,
                art.texture.vignette_strength * 0.5,
            ).copy()

        if state.visual_kicker:
            draw_centered_text(
                vis_panel,
                fonts,
                state.visual_kicker,
                y=vis_panel.height * 0.34,
                size=max(20, round_half_up(40.0 * typ.caption_scale * scale_x)),
                font_name=typ.sans_font,
                color=colors.accent if state.assets_used else colors.text,
                x=vis_panel.width / 2.0,
                max_width=vis_panel.width * 0.84,
                max_lines=2,
                shadow_alpha=120 if state.assets_used else 0,
            )
        if state.visual_hero:
            draw_centered_text(
                vis_panel,
                fonts,
                state.visual_hero,
                y=vis_panel.height * 0.56,
                size=max(28, round_half_up(84.0 * typ.hero_scale * scale_x)),
                font_name=typ.serif_italic_font,
                color=art.palette.light_text if state.assets_used else colors.text,
                x=vis_panel.width / 2.0,
                max_width=vis_panel.width * 0.86,
                max_lines=2,
                max_height=vis_panel.height * 0.42,
                shadow_alpha=140 if state.assets_used else 0,
            )

        spk_panel = _crop_image_by_window(raw_frame, state.speaker_rect, state.speaker_crop, bg_hex=art.palette.dark, blur_backdrop=True)
        apply_shade(spk_panel, "bottom", art.texture.shade_strength * 0.75, dark_hex=art.palette.dark)

        canvas.paste(vis_panel, (state.visual_rect.x, state.visual_rect.y))
        canvas.paste(spk_panel, (state.speaker_rect.x, state.speaker_rect.y))
        if state.divider_rect is not None:
            dr = state.divider_rect
            ImageDraw.Draw(canvas).rectangle((dr.x, dr.y, dr.x + dr.w, dr.y + dr.h), fill=hex_to_rgb(colors.divider))
        if not state.hide_captions:
            _draw_caption_overlay(canvas, tl, t, fonts, state.caption_y_norm)
        draw_chapter_tabs(canvas, state.chapter_bar, art, fonts)
        return canvas, state

    # 5. pip
    if mode == "pip":
        assert state.speaker_rect is not None and state.speaker_crop is not None and state.visual_rect is not None and state.visual_crop is not None
        canvas = _crop_image_by_window(raw_frame, state.speaker_rect, state.speaker_crop, bg_hex=art.palette.dark, blur_backdrop=True)
        apply_shade(canvas, "bottom", min(0.92, art.texture.shade_strength * 1.05), dark_hex=art.palette.dark)
        pip_img = loaded_photos[state.assets_used[0]]
        pip_panel = _crop_image_by_window(pip_img, state.visual_rect, state.visual_crop, bg_hex=art.palette.dark)
        _paste_rounded_card(
            canvas,
            pip_panel,
            state.visual_rect,
            border_hex=colors.border,
            border_px=state.inset_border_px,
            shadow_alpha=145,
            y_offset=state.entry_slide_px,
            opacity=state.entry_opacity,
        )
        if state.pip_label:
            lh = max(28, round_half_up(36.0 * scale_y))
            _draw_pill(
                canvas,
                fonts,
                state.pip_label,
                state.visual_rect.x + round_half_up(12.0 * scale_x),
                state.visual_rect.y + state.entry_slide_px + round_half_up(12.0 * scale_y),
                lh,
                bg_hex=art.palette.dark,
                fg_hex=pick_readable_text(art.palette.dark, dark_hex=art.palette.ink, light_hex=art.palette.light_text),
                font_name=typ.sans_font,
                font_size=max(14, round_half_up(21.0 * scale_x)),
                max_w=max(60, state.visual_rect.w - round_half_up(24.0 * scale_x)),
            )
        if not state.hide_captions:
            _draw_caption_overlay(canvas, tl, t, fonts, state.caption_y_norm)
        draw_chapter_tabs(canvas, state.chapter_bar, art, fonts)
        return canvas, state

    # 6. masked_keyword (STRICTLY composited using supplied valid mask)
    if mode in ("masked_keyword", "speaker_overlay_fallback"):
        assert state.speaker_rect is not None and state.speaker_crop is not None and state.keyword_state is not None
        kw = state.keyword_state
        spk_full = _crop_image_by_window(raw_frame, state.speaker_rect, state.speaker_crop, bg_hex=art.palette.dark, blur_backdrop=True)

        if mode == "masked_keyword" and kw.mask_applied and mask_result is not None and mask_result.alpha_mask is not None:
            canvas_bg = spk_full.copy()
            # Subtle top scrim behind keyword BEFORE compositing speaker foreground.
            apply_shade(canvas_bg, "top", kw.scrim_alpha, dark_hex=art.palette.dark)
            draw_centered_text(
                canvas_bg,
                fonts,
                kw.keyword,
                y=fh * kw.keyword_y_norm + state.entry_slide_px,
                size=kw.keyword_size_px,
                font_name=typ.display_font,
                color=kw.keyword_color,
                x=fw * 0.5,
                max_width=fw * 0.90,
                max_lines=2,
                shadow_alpha=110,
            )
            aligned_mask = _crop_mask_by_window(mask_result.alpha_mask, fw, fh, state.speaker_crop, kw.mask_space)
            canvas = Image.composite(spk_full, canvas_bg, aligned_mask)
            apply_shade(canvas, "bottom", min(0.88, art.texture.shade_strength), dark_hex=art.palette.dark)
        else:
            # Honest foreground fallback — speaker stays behind text with readability scrim.
            canvas = spk_full.copy()
            apply_shade(canvas, "both", min(0.88, max(kw.scrim_alpha, art.texture.shade_strength * 0.9)), dark_hex=art.palette.dark)
            draw_centered_text(
                canvas,
                fonts,
                kw.keyword,
                y=fh * kw.keyword_y_norm + state.entry_slide_px,
                size=kw.keyword_size_px,
                font_name=typ.display_font,
                color=kw.keyword_color,
                x=fw * 0.5,
                max_width=fw * 0.84,
                max_lines=2,
                shadow_alpha=185,
            )

        if not state.hide_captions:
            _draw_caption_overlay(canvas, tl, t, fonts, state.caption_y_norm)
        draw_chapter_tabs(canvas, state.chapter_bar, art, fonts)
        return canvas, state

    # 7. recap (with deterministic reading time & progressive bullet reveal)
    assert state.recap_state is not None
    rs = state.recap_state
    if rs.show_speaker and state.speaker_rect is not None and state.speaker_crop is not None:
        canvas = _crop_image_by_window(raw_frame, state.speaker_rect, state.speaker_crop, bg_hex=art.palette.dark, blur_backdrop=True)
        overlay = Image.new("RGBA", (fw, fh), (*hex_to_rgb(art.palette.dark), 192))
        canvas.paste(overlay, (0, 0), overlay)
    else:
        canvas = make_textured_surface(fw, fh, colors.bg, art.texture.grain_strength * 0.55, art.texture.vignette_strength * 0.45).copy()

    cr = rs.card_rect
    card_bg = colors.panel_bg
    card_fg = colors.panel_text
    card_accent = colors.accent if contrast_ratio(card_bg, colors.accent) >= 3.0 else art.palette.primary
    card_muted = _mix_hex(card_bg, card_fg, 0.62)

    card = Image.new("RGB", (cr.w, cr.h), hex_to_rgb(card_bg))
    cd = ImageDraw.Draw(card)

    pad_x = round_half_up(58.0 * scale_x)
    top_y = round_half_up(58.0 * scale_y)

    # Reading time badge at top-right of card.
    pill_h = max(34, round_half_up(46.0 * scale_y))
    pill_bg = card_accent
    pill_fg = pick_readable_text(pill_bg, dark_hex=art.palette.ink, light_hex=LIGHT_FALLBACK_HEX)
    est_pill_w = max(140, round_half_up(176.0 * scale_x))
    _draw_pill(
        card,
        fonts,
        rs.reading_time_label,
        cr.w - pad_x - est_pill_w,
        top_y,
        pill_h,
        bg_hex=pill_bg,
        fg_hex=pill_fg,
        font_name=typ.sans_font,
        font_size=max(16, round_half_up(24.0 * scale_x)),
        max_w=est_pill_w,
    )

    if rs.kicker:
        draw_centered_text(
            card,
            fonts,
            rs.kicker,
            y=top_y + pill_h / 2.0,
            size=max(18, round_half_up(28.0 * scale_x * typ.caption_scale)),
            font_name=typ.sans_font,
            color=card_muted,
            x=pad_x + (cr.w - pad_x * 2 - est_pill_w) * 0.42,
            max_width=max(120, cr.w - pad_x * 2 - est_pill_w - 20),
            max_lines=1,
            wrap=False,
        )

    title_y = top_y + round_half_up(146.0 * scale_y)
    draw_centered_text(
        card,
        fonts,
        rs.title,
        y=title_y,
        size=max(32, round_half_up(84.0 * scale_x * typ.hero_scale)),
        font_name=typ.serif_italic_font,
        color=card_fg,
        x=cr.w / 2.0,
        max_width=cr.w - pad_x * 2,
        max_lines=2,
        max_height=round_half_up(180.0 * scale_y),
    )

    # Reading progress rule directly under title.
    rule_y = title_y + round_half_up(102.0 * scale_y)
    rule_h = max(6, round_half_up(8.0 * scale_y))
    cd.rounded_rectangle(
        (pad_x, rule_y, cr.w - pad_x, rule_y + rule_h),
        radius=rule_h // 2,
        fill=hex_to_rgb(_mix_hex(card_bg, card_fg, 0.16)),
    )
    if rs.reading_progress > 0.01:
        fill_w = max(rule_h, round_half_up((cr.w - pad_x * 2) * rs.reading_progress))
        cd.rounded_rectangle(
            (pad_x, rule_y, min(cr.w - pad_x, pad_x + fill_w), rule_y + rule_h),
            radius=rule_h // 2,
            fill=hex_to_rgb(card_accent),
        )

    # Progressive bullets
    list_top = rule_y + round_half_up(68.0 * scale_y)
    list_bottom = cr.h - (round_half_up(130.0 * scale_y) if rs.cta else round_half_up(60.0 * scale_y))
    n_bullets = max(1, len(rs.bullets))
    row_h = max(68.0 * scale_y, (list_bottom - list_top) / float(n_bullets))
    badge_d = max(40, round_half_up(54.0 * scale_x))
    badge_fg = pick_readable_text(card_accent, dark_hex=art.palette.ink, light_hex=LIGHT_FALLBACK_HEX)

    for b in rs.bullets:
        if not b.visible:
            continue
        by = list_top + b.index * row_h + row_h * 0.42 + b.slide_px
        bx = pad_x + badge_d / 2.0
        cd.ellipse(
            (bx - badge_d / 2.0, by - badge_d / 2.0, bx + badge_d / 2.0, by + badge_d / 2.0),
            fill=hex_to_rgb(card_accent),
        )
        draw_centered_text(
            card,
            fonts,
            f"0{b.index + 1}",
            y=by,
            size=max(16, round_half_up(24.0 * scale_x)),
            font_name=typ.sans_font,
            color=badge_fg,
            x=bx,
            max_width=badge_d - 6,
            max_lines=1,
            wrap=False,
        )
        text_x_left = pad_x + badge_d + round_half_up(24.0 * scale_x)
        text_w = cr.w - text_x_left - pad_x
        draw_centered_text(
            card,
            fonts,
            b.text,
            y=by,
            size=max(20, round_half_up(40.0 * scale_x * typ.caption_scale)),
            font_name=typ.sans_font,
            color=card_fg,
            x=text_x_left + text_w / 2.0,
            max_width=text_w,
            max_lines=2,
            max_height=row_h * 0.88,
        )

    if rs.cta:
        draw_centered_text(
            card,
            fonts,
            rs.cta,
            y=cr.h - round_half_up(68.0 * scale_y),
            size=max(18, round_half_up(32.0 * scale_x * typ.caption_scale)),
            font_name=typ.sans_font,
            color=card_accent,
            x=cr.w / 2.0,
            max_width=cr.w - pad_x * 2,
            max_lines=1,
            wrap=False,
        )

    _paste_rounded_card(
        canvas,
        card,
        cr,
        border_hex=card_accent,
        border_px=state.inset_border_px,
        shadow_alpha=115,
    )
    draw_chapter_tabs(canvas, state.chapter_bar, art, fonts)
    return canvas, state


__all__ = [
    "BASE_HEIGHT",
    "BASE_WIDTH",
    "DEFAULT_CLOSEUP_BOX",
    "LEGACY_SPLIT_ALIASES",
    "SPEAKER_LAYOUT_PRESETS",
    "ChapterTabItem",
    "ChapterTabsState",
    "CropWindow",
    "LayoutRect",
    "MaskValidationResult",
    "MaskedKeywordState",
    "NormalizedBox",
    "RecapBulletState",
    "RecapState",
    "ResolvedColors",
    "ResolvedSpeakerLayout",
    "ScreenStepItemState",
    "ScreenStepState",
    "contrast_ratio",
    "count_unicode_words",
    "compute_asset_crop_window",
    "compute_recap_reading_time",
    "compute_speaker_crop_window",
    "draw_chapter_tabs",
    "is_speaker_layout_preset",
    "make_rect",
    "normalize_speaker_layout_preset",
    "parse_normalized_box",
    "pick_readable_text",
    "relative_luminance",
    "render_speaker_layout",
    "resolve_chapter_tabs",
    "resolve_speaker_layout_state",
    "round_half_up",
    "shorten_label_to_fit",
    "validate_supplied_mask",
]
