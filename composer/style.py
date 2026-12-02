"""Style presets: every tunable of a look lives in ``templates/<id>/style.json``.

The renderer reads a style by name (or by path) and the builder never hard-codes
a font size, colour or zoom cadence. Adding a new look (Theo Von, a user preset)
is therefore a JSON file plus a name, not a Python change.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

import engine_config

REPO_ROOT = engine_config.REPO_ROOT
TEMPLATES_DIR = REPO_ROOT / "templates"
FONT_DIR = REPO_ROOT / "backend" / "assets" / "fonts"

DEFAULT_STYLE: dict[str, Any] = {
    "name": "default",
    "canvas": [1080, 1920],
    "font": {
        "family": "Montserrat",
        "file": "Montserrat-ExtraBold.ttf",
        "weight": 800,
        "uppercase": True,
        "size": 104,
        "line_height": 1.05,
        "letter_spacing": "-0.01em",
    },
    "text": {
        "fill": "#FFFFFF",
        "stroke": "#000000",
        "stroke_width": 10,
        "shadow": "0 6px 0 rgba(0,0,0,.35)",
    },
    "emphasis": {"colors": ["#FFE600", "#00E676"], "scale": 1.08},
    "words_per_group": {"min": 1, "max": 3, "max_chars": 18},
    "position": {
        "y_center_pct": 62,
        "max_width_pct": 88,
        "safe_bottom_pct": 22,
        "safe_side_pct": 6,
        "safe_top_pct": 6,
    },
    "anim": {"in": "pop", "in_dur": 0.18, "ease": "back.out(1.7)", "out": "cut", "stagger": 0.0},
    "zoom": {"punch_scale": 1.08, "dur": 0.2, "ease": "power3.out", "every_sec": [2.5, 4.5]},
    "shake": {"hook_only": True, "intensity": 0.5, "dur": 0.25, "decay": "expo.out"},
    "layout": {"transition": "crossfade", "fade_dur": 0.28, "blur_sigma": 28, "blur_dim": 0.55},
    "sfx": {
        "auto_cues": True,
        "pop_gain_db": -22,
        "whoosh_on_layout_change": True,
        "max_per_sec": 0.7,
        "hook_lufs": -16,
    },
    "text_behind": {
        "font": {"family": "Montserrat", "weight": 800, "uppercase": True, "size": 360},
        "fill": ["#FFE600", "#FFFFFF", "#00E676", "#FF4D6D"],
        "outline": "#000000",
        "outline_width": 0,
        "glow": "0 10px 36px rgba(0,0,0,.42)",
        "entrance": "slam_scale",
        "in_dur": 0.32,
        "hold": 0.8,
        "exit_dur": 0.16,
        "parallax_px": 8,
        "subject_shadow": "0 18px 36px rgba(0,0,0,.30)",
        "max_occlusion": 0.4,
    },
}


def _deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {k: (dict(v) if isinstance(v, Mapping) else v) for k, v in base.items()}
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(out.get(key), Mapping):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def style_path(name_or_path: str | Path) -> Path:
    candidate = Path(str(name_or_path)).expanduser()
    if candidate.is_file():
        return candidate
    name = str(name_or_path).strip()
    if name.endswith(".json"):
        name = Path(name).stem
    return TEMPLATES_DIR / name / "style.json"


def load_style(
    name_or_path: str | Path | Mapping[str, Any] = "hormozi",
    style_overrides: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge additive Format Copy overrides without mutating preset defaults.

    Canonical overrides use grade.{brightness,contrast,saturate} and
    zoom.every_sec. cadence.punch_every_sec is accepted as a convenience alias.
    """
    if isinstance(name_or_path, Mapping):
        raw = dict(name_or_path)
    else:
        path = style_path(name_or_path or "hormozi")
        raw = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"name": path.parent.name}
    merged = _deep_merge(json.loads(json.dumps(DEFAULT_STYLE)), raw)
    overrides = dict(style_overrides or {})
    cadence = overrides.get("cadence") or {}
    if isinstance(cadence, Mapping) and "punch_every_sec" in cadence:
        overrides["zoom"] = {**dict(overrides.get("zoom") or {}), "every_sec": cadence["punch_every_sec"]}
    if isinstance(overrides.get("zoom"), Mapping) and "every_sec" in overrides["zoom"]:
        overrides["zoom"] = {"enabled": True, **overrides["zoom"]}
    return _deep_merge(merged, overrides)


def available_styles() -> list[str]:
    if not TEMPLATES_DIR.is_dir():
        return []
    return sorted(p.parent.name for p in TEMPLATES_DIR.glob("*/style.json"))


def font_file(style: Mapping[str, Any]) -> Path | None:
    """Resolve the style's font file inside backend/assets/fonts, if present."""
    name = str((style.get("font") or {}).get("file") or "").strip()
    if not name:
        return None
    candidate = FONT_DIR / name
    return candidate if candidate.is_file() else None
