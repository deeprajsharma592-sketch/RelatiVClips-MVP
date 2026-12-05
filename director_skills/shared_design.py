"""Shared design system constants and deterministic helpers for editing skills.

Covers five core visual & audio craft domains for short-form vertical video
(1080x1920) and landscape formats:

1. Safe zones (platform UI margins, pixel bounds, subject-aware anchors).
2. Typography hierarchy (hero, headline, caption, label scales + 3:1 ratio).
3. Pacing rules (entrance/exit timings, beat durations, visual change cadence).
4. Color contrast (WCAG 2.1 relative luminance, AA/AAA checks, auto-contrast).
5. Audio mixing (LUFS targets, true peak ceiling, music ducking, linear gain).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Iterable, Mapping

CANVAS_WIDTH = 1080
CANVAS_HEIGHT = 1920

# Matches composer/presets.py platform UI safe-zone percentages.
SAFE_TOP_PCT = 6.0
SAFE_BOTTOM_PCT = 22.0
SAFE_SIDE_PCT = 6.0

MIN_HERO_TO_CAPTION_RATIO = 3.0

WCAG_AA_NORMAL = 4.5
WCAG_AA_LARGE = 3.0
WCAG_AAA_NORMAL = 7.0
WCAG_AAA_LARGE = 4.5

_HEX_COLOR_RE = re.compile(r"^#?(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


@dataclass(frozen=True)
class SafeZoneSpec:
    """Pixel and percentage safe-zone bounds for a target canvas."""

    platform: str
    canvas_width: int
    canvas_height: int
    top_pct: float
    bottom_pct: float
    left_pct: float
    right_pct: float

    @property
    def left(self) -> int:
        return int(round(self.canvas_width * self.left_pct / 100.0))

    @property
    def right(self) -> int:
        return int(round(self.canvas_width * (1.0 - self.right_pct / 100.0)))

    @property
    def top(self) -> int:
        return int(round(self.canvas_height * self.top_pct / 100.0))

    @property
    def bottom(self) -> int:
        return int(round(self.canvas_height * (1.0 - self.bottom_pct / 100.0)))

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)

    def as_dict(self) -> dict[str, int | float | str]:
        return {
            "platform": self.platform,
            "canvas_width": self.canvas_width,
            "canvas_height": self.canvas_height,
            "left": self.left,
            "right": self.right,
            "top": self.top,
            "bottom": self.bottom,
            "width": self.width,
            "height": self.height,
        }


PLATFORM_SAFE_ZONES: dict[str, SafeZoneSpec] = {
    "vertical_9_16": SafeZoneSpec(
        platform="vertical_9_16",
        canvas_width=CANVAS_WIDTH,
        canvas_height=CANVAS_HEIGHT,
        top_pct=SAFE_TOP_PCT,
        bottom_pct=SAFE_BOTTOM_PCT,
        left_pct=SAFE_SIDE_PCT,
        right_pct=SAFE_SIDE_PCT,
    ),
    "shorts": SafeZoneSpec(
        platform="shorts",
        canvas_width=CANVAS_WIDTH,
        canvas_height=CANVAS_HEIGHT,
        top_pct=8.0,
        bottom_pct=24.0,
        left_pct=6.0,
        right_pct=12.0,
    ),
    "reels": SafeZoneSpec(
        platform="reels",
        canvas_width=CANVAS_WIDTH,
        canvas_height=CANVAS_HEIGHT,
        top_pct=8.0,
        bottom_pct=23.0,
        left_pct=6.0,
        right_pct=10.0,
    ),
    "tiktok": SafeZoneSpec(
        platform="tiktok",
        canvas_width=CANVAS_WIDTH,
        canvas_height=CANVAS_HEIGHT,
        top_pct=8.0,
        bottom_pct=24.0,
        left_pct=6.0,
        right_pct=12.0,
    ),
    "landscape_16_9": SafeZoneSpec(
        platform="landscape_16_9",
        canvas_width=1920,
        canvas_height=1080,
        top_pct=5.0,
        bottom_pct=8.0,
        left_pct=5.0,
        right_pct=5.0,
    ),
}


def get_safe_zone(platform: str = "vertical_9_16") -> SafeZoneSpec:
    """Return the :class:`SafeZoneSpec` for ``platform``."""
    key = (platform or "vertical_9_16").strip().lower()
    if key not in PLATFORM_SAFE_ZONES:
        raise KeyError(
            f"Unknown safe-zone platform {platform!r}; expected one of {sorted(PLATFORM_SAFE_ZONES)}"
        )
    return PLATFORM_SAFE_ZONES[key]


def is_within_safe_zone(
    x: float,
    y: float,
    width: float = 0.0,
    height: float = 0.0,
    *,
    platform: str = "vertical_9_16",
) -> bool:
    """Return True if a box ``[x, y, x+width, y+height]`` sits inside the safe zone."""
    if width < 0 or height < 0:
        raise ValueError("width and height must be non-negative")
    zone = get_safe_zone(platform)
    return (
        x >= zone.left
        and y >= zone.top
        and (x + width) <= zone.right
        and (y + height) <= zone.bottom
    )


def clamp_to_safe_zone(
    x: float,
    y: float,
    width: float = 0.0,
    height: float = 0.0,
    *,
    platform: str = "vertical_9_16",
) -> tuple[float, float]:
    """Clamp top-left ``(x, y)`` so a box fits inside the platform safe zone."""
    if width < 0 or height < 0:
        raise ValueError("width and height must be non-negative")
    zone = get_safe_zone(platform)
    max_x = max(float(zone.left), float(zone.right) - width)
    max_y = max(float(zone.top), float(zone.bottom) - height)
    clamped_x = min(max(float(x), float(zone.left)), max_x)
    clamped_y = min(max(float(y), float(zone.top)), max_y)
    return clamped_x, clamped_y


def safe_anchor_for_zone(
    zone_name: str,
    *,
    platform: str = "vertical_9_16",
) -> tuple[float, float]:
    """Return normalized ``(x_pct, y_pct)`` anchor inside the safe zone for a text region."""
    zone = get_safe_zone(platform)
    left_pct = zone.left_pct
    right_pct = 100.0 - zone.right_pct
    top_pct = zone.top_pct
    bottom_pct = 100.0 - zone.bottom_pct
    center_x = (left_pct + right_pct) / 2.0
    center_y = (top_pct + bottom_pct) / 2.0

    mapping: dict[str, tuple[float, float]] = {
        "top": (center_x, round(top_pct + 10.0, 2)),
        "bottom": (center_x, round(min(bottom_pct - 6.0, 62.0), 2)),
        "center": (center_x, round(center_y, 2)),
        "left": (round(left_pct + 14.0, 2), round(center_y, 2)),
        "right": (round(right_pct - 14.0, 2), round(center_y, 2)),
    }
    key = (zone_name or "bottom").strip().lower()
    if key not in mapping:
        raise KeyError(f"Unknown text zone {zone_name!r}; expected one of {sorted(mapping)}")
    return mapping[key]


@dataclass(frozen=True)
class TypographyTier:
    """Typographic scale, weight, and density constraints for a role."""

    role: str
    min_size_px: int
    default_size_px: int
    max_size_px: int
    font_weight: int
    line_height: float
    letter_spacing_em: float
    max_words_per_cue: int
    max_lines: int
    uppercase: bool = False


TYPOGRAPHY_HIERARCHY: dict[str, TypographyTier] = {
    "hero": TypographyTier(
        role="hero",
        min_size_px=180,
        default_size_px=204,
        max_size_px=260,
        font_weight=900,
        line_height=0.92,
        letter_spacing_em=-0.03,
        max_words_per_cue=2,
        max_lines=1,
        uppercase=True,
    ),
    "headline": TypographyTier(
        role="headline",
        min_size_px=80,
        default_size_px=96,
        max_size_px=128,
        font_weight=800,
        line_height=1.05,
        letter_spacing_em=-0.02,
        max_words_per_cue=5,
        max_lines=2,
        uppercase=False,
    ),
    "caption": TypographyTier(
        role="caption",
        min_size_px=48,
        default_size_px=60,
        max_size_px=72,
        font_weight=700,
        line_height=1.12,
        letter_spacing_em=-0.01,
        max_words_per_cue=3,
        max_lines=2,
        uppercase=False,
    ),
    "label": TypographyTier(
        role="label",
        min_size_px=26,
        default_size_px=32,
        max_size_px=40,
        font_weight=600,
        line_height=1.2,
        letter_spacing_em=0.08,
        max_words_per_cue=4,
        max_lines=1,
        uppercase=True,
    ),
}


def get_typography_tier(role: str) -> TypographyTier:
    """Return the :class:`TypographyTier` for ``role``."""
    key = (role or "").strip().lower()
    if key not in TYPOGRAPHY_HIERARCHY:
        raise KeyError(
            f"Unknown typography tier {role!r}; expected one of {sorted(TYPOGRAPHY_HIERARCHY)}"
        )
    return TYPOGRAPHY_HIERARCHY[key]


def validate_typography_hierarchy(
    hero_size_px: float,
    caption_size_px: float,
    headline_size_px: float | None = None,
) -> list[str]:
    """Validate relative typography scale rules and return human-readable issues."""
    issues: list[str] = []
    if caption_size_px <= 0 or hero_size_px <= 0:
        return ["Font sizes must be positive."]
    ratio = hero_size_px / caption_size_px
    if ratio < MIN_HERO_TO_CAPTION_RATIO:
        issues.append(
            f"Hero-to-caption size ratio {ratio:.2f}x is below minimum "
            f"{MIN_HERO_TO_CAPTION_RATIO:.1f}x ({hero_size_px}px vs {caption_size_px}px)."
        )
    caption_tier = TYPOGRAPHY_HIERARCHY["caption"]
    if not (caption_tier.min_size_px <= caption_size_px <= caption_tier.max_size_px):
        issues.append(
            f"Caption size {caption_size_px}px outside recommended "
            f"[{caption_tier.min_size_px}, {caption_tier.max_size_px}]px range."
        )
    if headline_size_px is not None:
        if headline_size_px <= caption_size_px:
            issues.append(
                f"Headline size ({headline_size_px}px) must exceed caption size ({caption_size_px}px)."
            )
        if hero_size_px <= headline_size_px:
            issues.append(
                f"Hero size ({hero_size_px}px) must exceed headline size ({headline_size_px}px)."
            )
    return issues


@dataclass(frozen=True)
class PacingSpec:
    """Rhythm, entrance/exit, and visual-change cadence rules by energy level."""

    energy: str
    min_beat_s: float
    max_beat_s: float
    visual_change_interval_s: float
    entrance_min_s: float
    entrance_max_s: float
    exit_min_s: float
    exit_max_s: float
    hook_window_s: float
    cut_alignment_tolerance_s: float


PACING_PROFILES: dict[str, PacingSpec] = {
    "low": PacingSpec(
        energy="low",
        min_beat_s=2.0,
        max_beat_s=6.5,
        visual_change_interval_s=4.2,
        entrance_min_s=0.22,
        entrance_max_s=0.35,
        exit_min_s=0.18,
        exit_max_s=0.28,
        hook_window_s=3.0,
        cut_alignment_tolerance_s=0.15,
    ),
    "medium": PacingSpec(
        energy="medium",
        min_beat_s=1.4,
        max_beat_s=4.5,
        visual_change_interval_s=2.8,
        entrance_min_s=0.18,
        entrance_max_s=0.32,
        exit_min_s=0.15,
        exit_max_s=0.25,
        hook_window_s=2.5,
        cut_alignment_tolerance_s=0.12,
    ),
    "high": PacingSpec(
        energy="high",
        min_beat_s=0.8,
        max_beat_s=3.0,
        visual_change_interval_s=1.8,
        entrance_min_s=0.18,
        entrance_max_s=0.26,
        exit_min_s=0.12,
        exit_max_s=0.20,
        hook_window_s=2.0,
        cut_alignment_tolerance_s=0.08,
    ),
}


def get_pacing_profile(energy: str = "medium") -> PacingSpec:
    """Return the :class:`PacingSpec` for ``energy`` (``low``, ``medium``, ``high``)."""
    key = (energy or "medium").strip().lower()
    if key not in PACING_PROFILES:
        raise KeyError(
            f"Unknown pacing energy {energy!r}; expected one of {sorted(PACING_PROFILES)}"
        )
    return PACING_PROFILES[key]


def validate_beat_duration(duration_s: float, *, energy: str = "medium") -> bool:
    """Return True if ``duration_s`` falls within the pacing profile's beat bounds."""
    spec = get_pacing_profile(energy)
    return spec.min_beat_s <= duration_s <= spec.max_beat_s


def _parse_hex_rgb(hex_color: str) -> tuple[int, int, int]:
    raw = (hex_color or "").strip()
    if not _HEX_COLOR_RE.match(raw):
        raise ValueError(f"Invalid hex color: {hex_color!r}")
    digits = raw.lstrip("#")
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)


def relative_luminance(hex_color: str) -> float:
    """Compute WCAG 2.1 relative luminance in ``[0.0, 1.0]`` for a hex color."""
    r, g, b = _parse_hex_rgb(hex_color)

    def _linearize(channel: int) -> float:
        srgb = channel / 255.0
        if srgb <= 0.03928:
            return srgb / 12.92
        return ((srgb + 0.055) / 1.055) ** 2.4

    return 0.2126 * _linearize(r) + 0.7152 * _linearize(g) + 0.0722 * _linearize(b)


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Compute WCAG 2.1 contrast ratio in ``[1.0, 21.0]``."""
    lum1 = relative_luminance(fg_hex)
    lum2 = relative_luminance(bg_hex)
    lighter = max(lum1, lum2)
    darker = min(lum1, lum2)
    return (lighter + 0.05) / (darker + 0.05)


def meets_wcag_aa(fg_hex: str, bg_hex: str, *, large_text: bool = False) -> bool:
    """Return True if ``fg_hex`` over ``bg_hex`` meets WCAG 2.1 AA."""
    threshold = WCAG_AA_LARGE if large_text else WCAG_AA_NORMAL
    return contrast_ratio(fg_hex, bg_hex) >= threshold


def meets_wcag_aaa(fg_hex: str, bg_hex: str, *, large_text: bool = False) -> bool:
    """Return True if ``fg_hex`` over ``bg_hex`` meets WCAG 2.1 AAA."""
    threshold = WCAG_AAA_LARGE if large_text else WCAG_AAA_NORMAL
    return contrast_ratio(fg_hex, bg_hex) >= threshold


def pick_accessible_text_color(
    bg_hex: str,
    candidates: Iterable[str] = ("#FFFFFF", "#0B0D12"),
) -> str:
    """Pick the candidate foreground color with the highest contrast against ``bg_hex``."""
    candidate_list = list(candidates)
    if not candidate_list:
        raise ValueError("candidates must not be empty")
    return max(candidate_list, key=lambda fg: contrast_ratio(fg, bg_hex))


@dataclass(frozen=True)
class AudioMixSpec:
    """Broadcast-safe short-form audio loudness and ducking targets."""

    speech_target_lufs: float = -16.0
    true_peak_ceiling_dbtp: float = -1.5
    lra_target_lu: float = 7.0
    sfx_hook_lufs: float = -16.0
    sfx_subtle_lufs: float = -20.0
    music_bed_lufs: float = -28.0
    music_ducked_lufs: float = -34.0
    ducking_depth_db: float = -8.0
    duck_attack_s: float = 0.08
    duck_release_s: float = 0.35


AUDIO_MIX_DEFAULTS = AudioMixSpec()


def compute_ducked_gain_db(
    speech_active: bool,
    *,
    spec: AudioMixSpec = AUDIO_MIX_DEFAULTS,
) -> float:
    """Return target music bed level in LUFS depending on whether speech is active."""
    return spec.music_ducked_lufs if speech_active else spec.music_bed_lufs


def lufs_to_linear_gain(lufs: float, *, reference_lufs: float = -16.0) -> float:
    """Convert a target LUFS level into a clamped linear gain factor in ``[0.05, 1.5]``."""
    if not math.isfinite(lufs) or not math.isfinite(reference_lufs):
        raise ValueError("lufs and reference_lufs must be finite numbers")
    delta_db = float(lufs) - float(reference_lufs)
    linear = 10.0 ** (delta_db / 20.0)
    return max(0.05, min(1.5, linear))


def validate_audio_mix(
    speech_lufs: float,
    music_lufs: float,
    sfx_lufs: float | None = None,
    *,
    spec: AudioMixSpec = AUDIO_MIX_DEFAULTS,
) -> list[str]:
    """Validate relative audio mix levels and return any craft violations."""
    issues: list[str] = []
    if speech_lufs > -10.0 or speech_lufs < -24.0:
        issues.append(f"Speech level {speech_lufs} LUFS is outside safe [-24, -10] LUFS window.")
    if music_lufs >= speech_lufs - 6.0:
        issues.append(
            f"Music bed ({music_lufs} LUFS) must stay at least 6 dB below speech ({speech_lufs} LUFS)."
        )
    if sfx_lufs is not None and sfx_lufs > speech_lufs + 2.0:
        issues.append(
            f"SFX ({sfx_lufs} LUFS) must not exceed speech ({speech_lufs} LUFS) by more than 2 dB."
        )
    if spec.true_peak_ceiling_dbtp > -1.0:
        issues.append("True peak ceiling must be <= -1.0 dBTP.")
    return issues


def shared_design_prompt_block(platform: str = "vertical_9_16") -> str:
    """Render a concise prompt summary of the shared design rules."""
    zone = get_safe_zone(platform)
    hero = TYPOGRAPHY_HIERARCHY["hero"]
    cap = TYPOGRAPHY_HIERARCHY["caption"]
    med = PACING_PROFILES["medium"]
    mix = AUDIO_MIX_DEFAULTS
    return "\n".join(
        [
            "### Shared Design Rules",
            (
                f"- **Safe Zone ({zone.platform})**: Keep all text/UI inside "
                f"x=[{zone.left}, {zone.right}]px, y=[{zone.top}, {zone.bottom}]px "
                f"(bottom {zone.bottom_pct:.0f}% reserved for platform UI)."
            ),
            (
                f"- **Typography Hierarchy**: Hero {hero.default_size_px}px (>= {MIN_HERO_TO_CAPTION_RATIO:.0f}:1 "
                f"vs caption {cap.default_size_px}px); captions <= {cap.max_words_per_cue} words, "
                f"<= {cap.max_lines} lines."
            ),
            (
                f"- **Pacing**: Entrances {med.entrance_min_s:.2f}-{med.entrance_max_s:.2f}s, "
                f"visual change every ~{med.visual_change_interval_s:.1f}s, hook within {med.hook_window_s:.1f}s."
            ),
            (
                f"- **Color Contrast**: WCAG AA >= {WCAG_AA_NORMAL:.1f}:1 normal text, "
                f">= {WCAG_AA_LARGE:.1f}:1 large display text."
            ),
            (
                f"- **Audio Mixing**: Speech {mix.speech_target_lufs:.0f} LUFS, "
                f"music bed {mix.music_bed_lufs:.0f} LUFS (ducked to {mix.music_ducked_lufs:.0f} LUFS under speech), "
                f"SFX hook {mix.sfx_hook_lufs:.0f} LUFS, ceiling {mix.true_peak_ceiling_dbtp:.1f} dBTP."
            ),
        ]
    )


__all__ = [
    "AUDIO_MIX_DEFAULTS",
    "AudioMixSpec",
    "CANVAS_HEIGHT",
    "CANVAS_WIDTH",
    "MIN_HERO_TO_CAPTION_RATIO",
    "PACING_PROFILES",
    "PLATFORM_SAFE_ZONES",
    "PacingSpec",
    "SAFE_BOTTOM_PCT",
    "SAFE_SIDE_PCT",
    "SAFE_TOP_PCT",
    "SafeZoneSpec",
    "TYPOGRAPHY_HIERARCHY",
    "TypographyTier",
    "WCAG_AA_LARGE",
    "WCAG_AA_NORMAL",
    "WCAG_AAA_LARGE",
    "WCAG_AAA_NORMAL",
    "clamp_to_safe_zone",
    "compute_ducked_gain_db",
    "contrast_ratio",
    "get_pacing_profile",
    "get_safe_zone",
    "get_typography_tier",
    "is_within_safe_zone",
    "lufs_to_linear_gain",
    "meets_wcag_aa",
    "meets_wcag_aaa",
    "pick_accessible_text_color",
    "relative_luminance",
    "safe_anchor_for_zone",
    "shared_design_prompt_block",
    "validate_audio_mix",
    "validate_beat_duration",
    "validate_typography_hierarchy",
]
