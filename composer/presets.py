"""Shared motion-preset registry for the edit engine.

This is the Python half of one contract shared with the browser preview and the
Hyperframes renderer: the text/FX preset names, their timings and their SFX
cues live here, and ``blocks/animation/presets.js`` mirrors them for GSAP. Any
name the editor or ``edit.json`` may use must exist in both halves.

Design rules (docs/AGENTIC_EDIT.md sections 3 and 9):

* text entrances animate only ``transform``, ``opacity`` and ``filter``;
* entrance / hold / exit are explicit, entrances are 0.18-0.35 s;
* randomness is seeded, never ``Math.random`` or wall-clock;
* captions stay inside the platform-UI safe zone (bottom 22%, side margins).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

#: 9:16 canvas for this product.
CANVAS_W, CANVAS_H = 1080, 1920

#: Bottom ~22% of a 9:16 frame is covered by TikTok/Reels/Shorts UI.
SAFE_BOTTOM_PCT = 22.0
SAFE_SIDE_PCT = 6.0
SAFE_TOP_PCT = 6.0

TEXT_PRESET_NAMES: tuple[str, ...] = (
    "swipe_up",
    "swipe_down",
    "swipe_left",
    "swipe_right",
    "bounce_scale",
    "blur_scale",
    "pop",
)

#: Legacy EDL ``caption_style.params.motion`` values map onto the new presets.
LEGACY_MOTION_ALIASES: dict[str, str] = {
    "slide_up": "swipe_up",
    "slide_down": "swipe_down",
    "slide_left": "swipe_left",
    "slide_right": "swipe_right",
    "scale": "bounce_scale",
    "blur": "blur_scale",
}


@dataclass(frozen=True)
class TextPreset:
    name: str
    in_dur: float
    out_dur: float
    ease: str
    enter: Mapping[str, float | str]
    exit: Mapping[str, float | str]
    emphasis_scale: float = 1.0
    sfx: str = "whoosh"

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "in_dur": self.in_dur,
            "out_dur": self.out_dur,
            "ease": self.ease,
            "enter": dict(self.enter),
            "exit": dict(self.exit),
            "emphasis_scale": self.emphasis_scale,
            "sfx": self.sfx,
        }


def _preset(
    name: str,
    *,
    enter: Mapping[str, float | str],
    ease: str,
    in_dur: float,
    exit: Mapping[str, float | str] | None = None,
    out_dur: float = 0.16,
    emphasis_scale: float = 1.0,
    sfx: str = "whoosh",
) -> TextPreset:
    return TextPreset(
        name=name,
        in_dur=in_dur,
        out_dur=out_dur,
        ease=ease,
        enter=enter,
        exit=exit or {"opacity": 0, "y": -22},
        emphasis_scale=emphasis_scale,
        sfx=sfx,
    )


#: The seven entrances from section 0.1, each with its own exit.
TEXT_PRESETS: dict[str, TextPreset] = {
    p.name: p
    for p in (
        _preset(
            "swipe_up",
            enter={"opacity": 0, "x": 0, "y": 64, "scale": 1.0, "filter": "blur(0px)"},
            ease="power3.out",
            in_dur=0.24,
            exit={"opacity": 0, "y": -28},
            sfx="whoosh",
        ),
        _preset(
            "swipe_down",
            enter={"opacity": 0, "x": 0, "y": -64, "scale": 1.0, "filter": "blur(0px)"},
            ease="power3.out",
            in_dur=0.24,
            exit={"opacity": 0, "y": 28},
            sfx="whoosh",
        ),
        _preset(
            "swipe_left",
            enter={"opacity": 0, "x": 72, "y": 0, "scale": 1.0, "filter": "blur(0px)"},
            ease="power3.out",
            in_dur=0.24,
            exit={"opacity": 0, "x": -30},
            sfx="whoosh",
        ),
        _preset(
            "swipe_right",
            enter={"opacity": 0, "x": -72, "y": 0, "scale": 1.0, "filter": "blur(0px)"},
            ease="power3.out",
            in_dur=0.24,
            exit={"opacity": 0, "x": 30},
            sfx="whoosh",
        ),
        _preset(
            "bounce_scale",
            enter={"opacity": 0, "x": 0, "y": 0, "scale": 0.7, "filter": "blur(0px)"},
            ease="back.out(2.2)",
            in_dur=0.30,
            exit={"opacity": 0, "scale": 0.9},
            emphasis_scale=1.08,
            sfx="pop",
        ),
        _preset(
            "blur_scale",
            enter={"opacity": 0, "x": 0, "y": 0, "scale": 0.9, "filter": "blur(10px)"},
            ease="expo.out",
            in_dur=0.28,
            exit={"opacity": 0, "scale": 0.96, "filter": "blur(4px)"},
            emphasis_scale=1.06,
            sfx="pop",
        ),
        _preset(
            "pop",
            enter={"opacity": 0, "x": 0, "y": 0, "scale": 0.82, "filter": "blur(0px)"},
            ease="back.out(1.7)",
            in_dur=0.18,
            exit={"opacity": 0, "scale": 0.92},
            emphasis_scale=1.08,
            sfx="pop",
        ),
    )
}


def resolve_text_preset(name: str | None) -> TextPreset:
    """Return a preset, tolerating legacy names; unknown names fall back to pop."""
    key = (name or "").strip().lower()
    key = LEGACY_MOTION_ALIASES.get(key, key)
    return TEXT_PRESETS.get(key, TEXT_PRESETS["pop"])


HERO_PRESET_NAMES: tuple[str, ...] = (
    "slam_scale",
    "swipe_up",
    "swipe_down",
    "swipe_left",
    "swipe_right",
    "bounce_scale",
    "blur_scale",
)

#: Hero text presets for text-behind-head: reuses shared text presets plus slam_scale.
HERO_PRESETS: dict[str, TextPreset] = {
    "slam_scale": _preset(
        "slam_scale",
        enter={"opacity": 0, "x": 0, "y": 0, "scale": 1.4, "filter": "blur(14px)"},
        ease="expo.out",
        in_dur=0.32,
        exit={"opacity": 0, "filter": "blur(8px)"},
        out_dur=0.16,
        sfx="hit",
    ),
    **{k: TEXT_PRESETS[k] for k in ("swipe_up", "swipe_down", "swipe_left", "swipe_right", "bounce_scale", "blur_scale")},
}


def resolve_hero_preset(name: str | None) -> TextPreset:
    """Return a hero-text entrance preset from the shared registry."""
    key = (name or "").strip().lower()
    key = LEGACY_MOTION_ALIASES.get(key, key)
    return HERO_PRESETS.get(key, HERO_PRESETS["slam_scale"])


#: Named camera effects and the block that renders each one.
FX_PRESETS: dict[str, dict[str, Any]] = {
    "punch_zoom": {
        "block": "zoom",
        "mode": "punch_zoom",
        "scale": 1.08,
        "dur": 0.2,
        "ease": "power3.out",
        "hold": 0.35,
        "motion_blur": 0.35,
        "sfx": "whoosh",
    },
    "slow_push": {
        "block": "zoom",
        "mode": "slow_push",
        "scale": 1.06,
        "dur": 2.4,
        "ease": "none",
        "hold": 0.0,
        "motion_blur": 0.0,
        "sfx": "",
    },
    "shake": {
        "block": "shake",
        "intensity": 0.5,
        "frequency": 7.0,
        "decay": 0.7,
        "rotation": 0.6,
        "motion_blur": 0.3,
        "seed": 1,
        "sfx": "hit",
    },
    "motion_blur": {
        "block": "zoom",
        "mode": "motion_blur",
        "scale": 1.02,
        "dur": 0.18,
        "ease": "power2.out",
        "hold": 0.0,
        "motion_blur": 0.8,
        "sfx": "",
    },
}


def resolve_fx_preset(name: str | None) -> dict[str, Any]:
    key = (name or "").strip().lower()
    return dict(FX_PRESETS.get(key, FX_PRESETS["punch_zoom"]))


#: SFX cue map: logical cue -> manifest asset id.
SFX_CUES: dict[str, str] = {
    "whoosh": "whoosh_soft",
    "hit": "impact_boom",
    "pop": "pop_tick",
}

#: Text presets that make a sound when they land (generated cue, not a whisper).
PRESET_SFX: dict[str, str] = {p.name: p.sfx for p in TEXT_PRESETS.values()}


@dataclass(frozen=True)
class SafeZone:
    left: int
    right: int
    top: int
    bottom: int

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)

    def as_dict(self) -> dict[str, int]:
        return {
            "left": self.left,
            "right": self.right,
            "top": self.top,
            "bottom": self.bottom,
            "width": self.width,
            "height": self.height,
        }


def caption_safe_zone(style: Mapping[str, Any] | None = None) -> SafeZone:
    """Pixel safe box for captions on the 1080x1920 canvas.

    The bottom 22% is reserved for platform UI; side margins keep the outline
    clear of the rounded corners/edge gestures.
    """
    position = (style or {}).get("position") or {}
    bottom_pct = float(position.get("safe_bottom_pct", SAFE_BOTTOM_PCT))
    side_pct = float(position.get("safe_side_pct", SAFE_SIDE_PCT))
    top_pct = float(position.get("safe_top_pct", SAFE_TOP_PCT))
    return SafeZone(
        left=int(round(CANVAS_W * side_pct / 100.0)),
        right=int(round(CANVAS_W * (1.0 - side_pct / 100.0))),
        top=int(round(CANVAS_H * top_pct / 100.0)),
        bottom=int(round(CANVAS_H * (1.0 - bottom_pct / 100.0))),
    )


def caption_center_y(style: Mapping[str, Any] | None = None) -> int:
    """Vertical centre of the caption block, clamped into the safe zone."""
    zone = caption_safe_zone(style)
    pct = float(((style or {}).get("position") or {}).get("y_center_pct", 62.0))
    y = int(round(CANVAS_H * pct / 100.0))
    return max(zone.top, min(zone.bottom, y))


def preset_catalog() -> list[dict[str, Any]]:
    """The registry as plain JSON (used by tests, docs and the preview)."""
    return [p.as_dict() for p in TEXT_PRESETS.values()]


def sfx_for_text_preset(name: str | None) -> str | None:
    preset = resolve_text_preset(name)
    return SFX_CUES.get(preset.sfx)


def sfx_for_fx(name: str | None) -> str | None:
    cue = str(resolve_fx_preset(name).get("sfx") or "")
    return SFX_CUES.get(cue) if cue else None


def punch_times(duration: float, style: Mapping[str, Any], seed: str = "") -> list[float]:
    """Seeded cadence shared by analysis and render-time Format Copy overrides."""
    import hashlib
    zoom = style.get("zoom") or {}
    if zoom.get("enabled", True) is False:
        return []
    raw = zoom.get("every_sec") or [2.5, 4.0]
    if isinstance(raw, (int, float)):
        raw = [raw, raw]
    try:
        low, high = sorted(float(v) for v in raw)
        if not all(__import__("math").isfinite(v) for v in (low, high)):
            return []
    except (TypeError, ValueError):
        return []
    low, high = max(.5, low), max(.5, high)
    times, cursor = [], 0.0
    while len(times) < 2000:
        fraction = int(hashlib.sha256(f"{seed}:{len(times)}".encode()).hexdigest()[:8], 16) / 0xffffffff
        cursor += low + (high - low) * fraction
        if cursor + .3 > duration:
            break
        times.append(round(cursor, 3))
    return times
