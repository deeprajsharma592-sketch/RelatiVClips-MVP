"""Phase 11: Style reference learning.

A :class:`StyleProfile` is a deterministic, renderer-consumable description of
one look: typography, palette, pacing, motion presets and safe zones. Profiles
are learned from either a ``templates/<name>/style.json`` preset or a concrete
:class:`~schemas.edit.EditDocumentV2` (the cuts, captions and overrides that
actually shipped), then applied to another edit so the visual language stays
consistent.

The profile is intentionally additive: applying it writes the same nested
``meta.style_overrides`` shape ``composer.style.load_style`` already consumes,
plus palette keys read by :mod:`backend.pipeline.visual_feedback`. No renderer
change is required, and no document is mutated in place.

Everything here is deterministic: no model call, no clock, no randomness. A
profile extracted from the same input always compares equal, and applying a
profile twice produces the same document.
"""

from __future__ import annotations

import copy
import json
import statistics
from pathlib import Path
from typing import Annotated, Any, Iterable, Literal, Mapping, Optional, Sequence

import engine_config
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from composer.style import DEFAULT_STYLE
from schemas.edit import (
    CAPTION_ANIMS,
    HERO_ANIMS,
    CaptionAnim,
    HeroAnim,
    validate_edit_document,
)

Color = Annotated[
    str,
    StringConstraints(pattern=r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$"),
]

HEX_RE = r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$"
DOC_STYLES = ("p1", "p2", "p3", "hormozi", "clean", "karaoke", "text-behind")
TEMPLATES_DIR = engine_config.REPO_ROOT / "templates"

#: The style vocabulary above uses "crossfade"; the V2 contract names its
#: equivalent transition "cross_dissolve". Applying a profile maps between them.
TRANSITION_TO_V2: dict[str, str] = {
    "crossfade": "cross_dissolve",
    "cross_dissolve": "cross_dissolve",
    "dissolve": "cross_dissolve",
    "fade": "fade_to_black",
    "fade_to_black": "fade_to_black",
    "slide": "slide_up",
    "slide_up": "slide_up",
    "slide_down": "slide_down",
    "wipe_left": "wipe_left",
    "wipe_right": "wipe_right",
    "blur": "blur_dissolve",
    "blur_dissolve": "blur_dissolve",
}
V2_TRANSITIONS = tuple(TRANSITION_TO_V2.values()) + ("cut",)

DEFAULT_ACCENTS: tuple[str, ...] = ("#FFE600", "#00E676")


class StyleReferenceError(ValueError):
    """Raised when a style source cannot be read or the result is invalid."""

    def __init__(self, errors: Sequence[str], *, source: str = "style reference"):
        self.errors = list(errors)
        self.source = source
        joined = "\n".join(f"- {error}" for error in self.errors)
        super().__init__(f"{source} failed:\n{joined}")


class _StyleModel(BaseModel):
    """Strict base: unknown keys are rejected so a typo cannot reach a render."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Typography(_StyleModel):
    """Font and caption fill/stroke decisions of one look."""

    family: str = Field(default="Montserrat", min_length=1, max_length=120)
    font_file: Optional[str] = Field(default=None, max_length=200)
    weight: int = Field(default=800, ge=100, le=1000)
    size: float = Field(default=104.0, gt=0, le=2000)
    line_height: float = Field(default=1.05, gt=0, le=5)
    letter_spacing: str = Field(default="-0.01em", max_length=40)
    uppercase: bool = True
    fill: Color = "#FFFFFF"
    stroke: Color = "#000000"
    stroke_width: float = Field(default=10.0, ge=0, le=80)
    shadow: str = Field(default="0 6px 0 rgba(0,0,0,.35)", max_length=300)
    emphasis_colors: list[Color] = Field(
        default_factory=lambda: list(DEFAULT_ACCENTS), min_length=1
    )
    emphasis_scale: float = Field(default=1.08, gt=0, le=3)


class Palette(_StyleModel):
    """Frame and ink colours shared by captions, hero text and contrast QA."""

    background: Color = "#0D1018"
    surface: Color = "#10131C"
    text: Color = "#FFFFFF"
    stroke: Color = "#000000"
    muted: Color = "#9AA3B2"
    accent: list[Color] = Field(default_factory=lambda: list(DEFAULT_ACCENTS), min_length=1)

    @property
    def secondary(self) -> str:
        return self.accent[1] if len(self.accent) > 1 else self.accent[0]


class Grade(_StyleModel):
    """Deterministic CSS grade knobs (1.0 = unchanged)."""

    brightness: float = Field(default=1.0, ge=0.1, le=3.0)
    contrast: float = Field(default=1.0, ge=0.1, le=3.0)
    saturate: float = Field(default=1.0, ge=0.1, le=3.0)


class Pacing(_StyleModel):
    """Caption cadence, zoom cadence and measured cut rhythm."""

    words_per_group_min: int = Field(default=1, ge=1, le=12)
    words_per_group_max: int = Field(default=3, ge=1, le=12)
    max_chars: int = Field(default=18, ge=1, le=200)
    zoom_enabled: bool = True
    zoom_every_sec: list[float] = Field(
        default_factory=lambda: [2.5, 4.5], min_length=2, max_length=2
    )
    punch_scale: float = Field(default=1.08, gt=0, le=3)
    zoom_dur: float = Field(default=0.2, gt=0, le=10)
    caption_in_dur: float = Field(default=0.18, gt=0, le=10)
    caption_out_dur: float = Field(default=0.16, gt=0, le=10)
    shake_enabled: bool = True
    shake_intensity: float = Field(default=0.5, ge=0, le=1)
    shake_dur: float = Field(default=0.25, gt=0, le=10)
    cut_interval_s: Optional[float] = Field(default=None, gt=0)
    cuts_per_min: Optional[float] = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> "Pacing":
        if self.words_per_group_max < self.words_per_group_min:
            raise ValueError("words_per_group_max must be >= words_per_group_min")
        low, high = self.zoom_every_sec
        if low <= 0 or high <= 0:
            raise ValueError("zoom_every_sec values must be > 0")
        if high < low:
            self.zoom_every_sec = [high, low]
        return self


class MotionPresets(_StyleModel):
    """Named entrances/transitions that make motion feel like the reference."""

    caption_in: CaptionAnim = "pop"
    caption_out: str = Field(default="cut", min_length=1, max_length=40)
    caption_ease: str = Field(default="back.out(1.7)", min_length=1, max_length=80)
    hero_in: HeroAnim = "slam_scale"
    hero_in_dur: float = Field(default=0.32, gt=0, le=10)
    transition: str = Field(default="crossfade", min_length=1, max_length=40)
    fade_dur: float = Field(default=0.28, ge=0, le=10)
    punch_ease: str = Field(default="power3.out", min_length=1, max_length=80)
    sfx_auto: bool = True


class SafeZones(_StyleModel):
    """Percent safe-area insets for a vertical 9:16 canvas."""

    top_pct: float = Field(default=6.0, ge=0, le=45)
    bottom_pct: float = Field(default=22.0, ge=0, le=45)
    left_pct: float = Field(default=6.0, ge=0, le=45)
    right_pct: float = Field(default=6.0, ge=0, le=45)
    y_center_pct: float = Field(default=62.0, ge=0, le=100)
    max_width_pct: float = Field(default=88.0, ge=20, le=100)

    @model_validator(mode="after")
    def _inside_canvas(self) -> "SafeZones":
        if self.top_pct + self.bottom_pct >= 100:
            raise ValueError("top_pct + bottom_pct must be < 100")
        if self.left_pct + self.right_pct >= 100:
            raise ValueError("left_pct + right_pct must be < 100")
        return self


class StyleProfile(_StyleModel):
    """One reference look, ready to apply to an edit document."""

    version: Literal["1.0.0"] = "1.0.0"
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    source: Literal["template", "edit_document", "profile"] = "template"
    canvas: list[int] = Field(default_factory=lambda: [1080, 1920], min_length=2, max_length=2)
    typography: Typography
    palette: Palette
    pacing: Pacing
    motion_presets: MotionPresets
    safe_zones: SafeZones
    grade: Grade = Field(default_factory=Grade)

    def to_style_overrides(self) -> dict[str, Any]:
        """Nested overrides shape consumed by ``composer.style.load_style``."""
        typo, pal, pace = self.typography, self.palette, self.pacing
        motion = self.motion_presets
        zones = self.safe_zones
        font: dict[str, Any] = {
            "family": typo.family,
            "weight": typo.weight,
            "size": typo.size,
            "line_height": typo.line_height,
            "letter_spacing": typo.letter_spacing,
            "uppercase": typo.uppercase,
        }
        if typo.font_file:
            font["file"] = typo.font_file
        overrides: dict[str, Any] = {
            "font": font,
            "text": {
                "fill": typo.fill,
                "stroke": typo.stroke,
                "stroke_width": typo.stroke_width,
                "shadow": typo.shadow,
            },
            "emphasis": {
                "colors": list(typo.emphasis_colors),
                "scale": typo.emphasis_scale,
            },
            "words_per_group": {
                "min": pace.words_per_group_min,
                "max": pace.words_per_group_max,
                "max_chars": pace.max_chars,
            },
            "position": {
                "y_center_pct": zones.y_center_pct,
                "max_width_pct": zones.max_width_pct,
                "safe_top_pct": zones.top_pct,
                "safe_bottom_pct": zones.bottom_pct,
                "safe_side_pct": max(zones.left_pct, zones.right_pct),
                "safe_left_pct": zones.left_pct,
                "safe_right_pct": zones.right_pct,
            },
            "anim": {
                "in": motion.caption_in,
                "out": motion.caption_out,
                "in_dur": pace.caption_in_dur,
                "out_dur": pace.caption_out_dur,
                "ease": motion.caption_ease,
            },
            "zoom": {
                "enabled": pace.zoom_enabled,
                "every_sec": list(pace.zoom_every_sec),
                "punch_scale": pace.punch_scale,
                "dur": pace.zoom_dur,
                "ease": motion.punch_ease,
            },
            "shake": {
                "enabled": pace.shake_enabled,
                "intensity": pace.shake_intensity,
                "dur": pace.shake_dur,
            },
            "layout": {
                "transition": motion.transition,
                "fade_dur": motion.fade_dur,
            },
            "sfx": {"auto_cues": motion.sfx_auto},
            "grade": {
                "brightness": self.grade.brightness,
                "contrast": self.grade.contrast,
                "saturate": self.grade.saturate,
            },
            "text_behind": {
                "fill": list(pal.accent),
                "entrance": motion.hero_in,
                "in_dur": motion.hero_in_dur,
                "font": {"family": typo.family, "size": typo.size},
            },
            # Flat palette keys are the shared vocabulary read by
            # ``backend.pipeline.visual_feedback`` (contrast checks).
            "text_color": pal.text,
            "caption_color": pal.text,
            "bg_color": pal.background,
            "surface_color": pal.surface,
            "accent_color": pal.accent[0],
        }
        return overrides


# --------------------------------------------------------------------------- #
# Coercion helpers (templates and documents are user-editable JSON)
# --------------------------------------------------------------------------- #


def _as_float(value: Any, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number in (float("inf"), float("-inf")):
        return default
    return number


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def _as_color(value: Any, default: str) -> str:
    import re

    text = str(value or "").strip()
    return text if re.match(HEX_RE, text) else default


def _as_colors(value: Any, default: Sequence[str]) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return list(default)
    colors = [_as_color(item, "") for item in value]
    colors = [color for color in colors if color]
    return colors or list(default)


def _as_range(value: Any, default: Sequence[float]) -> list[float]:
    if isinstance(value, (list, tuple)) and value:
        numbers = [
            _as_float(item, 0.0)
            for item in value
            if _as_float(item, 0.0) > 0
        ]
        if len(numbers) == 1:
            return [numbers[0], numbers[0]]
        if len(numbers) >= 2:
            low, high = sorted(numbers[:2])
            return [round(low, 3), round(high, 3)]
    return list(default)


def _as_pct(value: Any, default: float, lo: float = 0.0, hi: float = 45.0) -> float:
    return min(max(_as_float(value, default), lo), hi)


def _deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        key: copy.deepcopy(value) for key, value in base.items()
    }
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(out.get(key), Mapping):
            out[key] = _deep_merge(out[key], value)  # type: ignore[arg-type]
        else:
            out[key] = copy.deepcopy(value)
    return out


def _dominant(values: Iterable[Any]) -> Any:
    """First value with the highest count (ties keep document order)."""
    counts: dict[Any, int] = {}
    best: Any = None
    for value in values:
        counts[value] = counts.get(value, 0) + 1
        if best is None or counts[value] > counts[best]:
            best = value
    return best


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


# --------------------------------------------------------------------------- #
# Extraction from a style.json / style dict
# --------------------------------------------------------------------------- #


def _profile_from_style(
    raw: Mapping[str, Any],
    *,
    name: str,
    source: Literal["template", "edit_document", "profile"] = "template",
) -> StyleProfile:
    style = _deep_merge(DEFAULT_STYLE, raw)
    font = _mapping(style.get("font"))
    text = _mapping(style.get("text"))
    emphasis = _mapping(style.get("emphasis"))
    words = _mapping(style.get("words_per_group"))
    position = _mapping(style.get("position"))
    anim = _mapping(style.get("anim"))
    zoom = _mapping(style.get("zoom"))
    shake = _mapping(style.get("shake"))
    layout = _mapping(style.get("layout"))
    sfx = _mapping(style.get("sfx"))
    text_behind = _mapping(style.get("text_behind"))
    grade = _mapping(style.get("grade"))
    palette_raw = _mapping(style.get("palette"))

    caption_in = str(anim.get("in") or "pop").strip().lower()
    if caption_in not in CAPTION_ANIMS:
        caption_in = "pop"
    hero_in = str(text_behind.get("entrance") or "slam_scale").strip().lower()
    if hero_in not in HERO_ANIMS:
        hero_in = "slam_scale"

    top = _as_pct(position.get("safe_top_pct"), 6.0)
    bottom = _as_pct(position.get("safe_bottom_pct"), 22.0)
    side = _as_pct(position.get("safe_side_pct"), 6.0)
    left = _as_pct(position.get("safe_left_pct"), side) if "safe_left_pct" in position else side
    right = (
        _as_pct(position.get("safe_right_pct"), side)
        if "safe_right_pct" in position
        else side
    )
    if top + bottom >= 100 or left + right >= 100:
        top, bottom, left, right = 6.0, 22.0, 6.0, 6.0

    accents = _as_colors(emphasis.get("colors"), DEFAULT_ACCENTS)
    flat_accent = _as_color(style.get("accent_color"), "")
    if flat_accent:
        accents = [flat_accent] + [color for color in accents if color != flat_accent]
    text_fill = _as_color(
        style.get("text_color") or style.get("caption_color") or text.get("fill"),
        "#FFFFFF",
    )
    text_stroke = _as_color(text.get("stroke"), "#000000")
    background = _as_color(
        palette_raw.get("background")
        or style.get("bg_color")
        or style.get("background_color"),
        "#0D1018",
    )
    surface = _as_color(
        palette_raw.get("surface") or style.get("surface_color"), "#10131C"
    )
    muted = _as_color(
        palette_raw.get("muted") or style.get("muted_color"), "#9AA3B2"
    )

    size = _as_float(font.get("size"), 104.0)
    if size <= 0:
        size = 104.0
    weight = _as_int(font.get("weight"), 800)
    if not 100 <= weight <= 1000:
        weight = 800

    canvas_raw = style.get("canvas")
    canvas: list[int] = []
    if isinstance(canvas_raw, (list, tuple)):
        for value in list(canvas_raw)[:2]:
            try:
                canvas.append(int(value))
            except (TypeError, ValueError):
                canvas.append(0)
    if len(canvas) != 2 or any(value <= 0 for value in canvas):
        canvas = [1080, 1920]

    profile = StyleProfile(
        name=name or str(style.get("name") or "reference"),
        description=str(style.get("description") or ""),
        source=source,
        canvas=canvas,
        typography=Typography(
            family=str(font.get("family") or "Montserrat"),
            font_file=str(font["file"]) if font.get("file") else None,
            weight=weight,
            size=size,
            line_height=max(_as_float(font.get("line_height"), 1.05), 0.1),
            letter_spacing=str(font.get("letter_spacing") or "-0.01em"),
            uppercase=_as_bool(font.get("uppercase"), True),
            fill=text_fill,
            stroke=text_stroke,
            stroke_width=max(_as_float(text.get("stroke_width"), 10.0), 0.0),
            shadow=str(text.get("shadow") or ""),
            emphasis_colors=accents,
            emphasis_scale=max(_as_float(emphasis.get("scale"), 1.08), 0.01),
        ),
        palette=Palette(
            background=background,
            surface=surface,
            text=text_fill,
            stroke=text_stroke,
            muted=muted,
            accent=accents,
        ),
        pacing=Pacing(
            words_per_group_min=max(_as_int(words.get("min"), 1), 1),
            words_per_group_max=max(_as_int(words.get("max"), 3), 1),
            max_chars=max(_as_int(words.get("max_chars"), 18), 1),
            zoom_enabled=_as_bool(zoom.get("enabled"), True),
            zoom_every_sec=_as_range(zoom.get("every_sec"), [2.5, 4.5]),
            punch_scale=max(_as_float(zoom.get("punch_scale"), 1.08), 0.01),
            zoom_dur=max(_as_float(zoom.get("dur"), 0.2), 0.01),
            caption_in_dur=max(_as_float(anim.get("in_dur"), 0.18), 0.01),
            caption_out_dur=max(_as_float(anim.get("out_dur"), 0.16), 0.01),
            shake_enabled=_as_bool(shake.get("enabled"), True),
            shake_intensity=min(max(_as_float(shake.get("intensity"), 0.5), 0.0), 1.0),
            shake_dur=max(_as_float(shake.get("dur"), 0.25), 0.01),
        ),
        motion_presets=MotionPresets(
            caption_in=caption_in,
            caption_out=str(anim.get("out") or "cut"),
            caption_ease=str(anim.get("ease") or "back.out(1.7)"),
            hero_in=hero_in,
            hero_in_dur=max(_as_float(text_behind.get("in_dur"), 0.32), 0.01),
            transition=str(layout.get("transition") or "crossfade").lower(),
            fade_dur=max(_as_float(layout.get("fade_dur"), 0.28), 0.0),
            punch_ease=str(zoom.get("ease") or "power3.out"),
            sfx_auto=_as_bool(sfx.get("auto_cues"), True),
        ),
        safe_zones=SafeZones(
            top_pct=top,
            bottom_pct=bottom,
            left_pct=left,
            right_pct=right,
            y_center_pct=min(max(_as_float(position.get("y_center_pct"), 62.0), 0.0), 100.0),
            max_width_pct=min(max(_as_float(position.get("max_width_pct"), 88.0), 20.0), 100.0),
        ),
        grade=Grade(
            brightness=min(max(_as_float(grade.get("brightness"), 1.0), 0.1), 3.0),
            contrast=min(max(_as_float(grade.get("contrast"), 1.0), 0.1), 3.0),
            saturate=min(max(_as_float(grade.get("saturate"), 1.0), 0.1), 3.0),
        ),
    )
    return profile


def _style_path(source: str | Path, templates_dir: Path = TEMPLATES_DIR) -> Optional[Path]:
    candidate = Path(str(source)).expanduser()
    if candidate.is_file():
        return candidate
    if candidate.is_dir() and (candidate / "style.json").is_file():
        return candidate / "style.json"
    name = candidate.stem if candidate.suffix == ".json" else candidate.name
    resolved = templates_dir / name / "style.json"
    return resolved if resolved.is_file() else None


def _looks_like_document(data: Mapping[str, Any]) -> bool:
    if not isinstance(data, Mapping):
        return False
    if "clip_id" in data and ("source" in data or "layout_segments" in data):
        return True
    meta = data.get("meta")
    return isinstance(meta, Mapping) and meta.get("schema_version") == "2.0.0"


_PROFILE_KEYS = frozenset(
    {"typography", "palette", "pacing", "motion_presets", "safe_zones"}
)


def _looks_like_profile(data: Mapping[str, Any]) -> bool:
    return _PROFILE_KEYS <= set(data.keys())


# --------------------------------------------------------------------------- #
# Extraction from an EditDocument / EditDocumentV2
# --------------------------------------------------------------------------- #


def _doc_cut_times(doc: Mapping[str, Any]) -> list[float]:
    duration = _as_float(doc.get("duration"), 0.0)
    times: set[float] = {0.0}
    if duration > 0:
        times.add(round(duration, 6))
    for transition in doc.get("transitions") or []:
        if isinstance(transition, Mapping):
            value = _as_float(transition.get("t"), -1.0)
            if value >= 0:
                times.add(round(value, 6))
    for track in doc.get("tracks") or []:
        if not isinstance(track, Mapping):
            continue
        for clip in track.get("clips") or []:
            if isinstance(clip, Mapping):
                value = _as_float(clip.get("t0"), -1.0)
                if value > 0:
                    times.add(round(value, 6))
    for segment in doc.get("layout_segments") or []:
        if isinstance(segment, Mapping):
            value = _as_float(segment.get("t0"), -1.0)
            if value > 0:
                times.add(round(value, 6))
    return sorted(times)


def _profile_from_document(doc: Mapping[str, Any]) -> StyleProfile:
    style_name = doc.get("style")
    name = str(style_name) if isinstance(style_name, str) and style_name else "edit_document"
    path = _style_path(name) if style_name else None
    raw: Mapping[str, Any] = {}
    if path is not None:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}
    meta = _mapping(doc.get("meta"))
    overrides = _mapping(meta.get("style_overrides"))
    # Fold the document's own overrides into the template before reading.
    merged = _deep_merge(raw, overrides)
    profile = _profile_from_style(merged, name=name, source="edit_document")

    # Canvas comes from the document when present.
    size = doc.get("size")
    if isinstance(size, (list, tuple)) and len(size) == 2:
        profile.canvas = [int(size[0]), int(size[1])]

    captions = [item for item in doc.get("captions") or [] if isinstance(item, Mapping)]
    caption_anims = [
        str(item.get("anim")).strip().lower()
        for item in captions
        if str(item.get("anim") or "").strip().lower() in CAPTION_ANIMS
    ]
    if caption_anims:
        profile.motion_presets.caption_in = _dominant(caption_anims)

    heroes = [item for item in doc.get("hero_text") or [] if isinstance(item, Mapping)]
    hero_anims = [
        str(item.get("anim")).strip().lower()
        for item in heroes
        if str(item.get("anim") or "").strip().lower() in HERO_ANIMS
    ]
    if hero_anims:
        profile.motion_presets.hero_in = _dominant(hero_anims)

    transitions = [
        item for item in doc.get("transitions") or [] if isinstance(item, Mapping)
    ]
    transition_types = [
        str(item.get("type")).strip().lower()
        for item in transitions
        if str(item.get("type") or "").strip().lower() in V2_TRANSITIONS
        and str(item.get("type")).strip().lower() != "cut"
    ]
    if transition_types:
        profile.motion_presets.transition = _dominant(transition_types)
    elif transitions:
        profile.motion_presets.transition = "cut"

    cuts = _doc_cut_times(doc)
    gaps = [
        round(second - first, 6)
        for first, second in zip(cuts, cuts[1:])
        if second - first > 0.05
    ]
    if gaps:
        interval = statistics.median(gaps)
        profile.pacing.cut_interval_s = round(interval, 6)
        profile.pacing.cuts_per_min = round(60.0 / interval, 3)
        # The reference's own cut rhythm is the zoom cadence to follow.
        low = max(0.5, interval)
        profile.pacing.zoom_every_sec = [round(low, 3), round(low * 1.4, 3)]

    effects = [item for item in doc.get("fx") or [] if isinstance(item, Mapping)]
    effect_types = {str(item.get("type") or "").strip().lower() for item in effects}
    if effects:
        profile.pacing.zoom_enabled = "punch_zoom" in effect_types
        profile.pacing.shake_enabled = "shake" in effect_types
    return profile


# --------------------------------------------------------------------------- #
# Public extraction entry point
# --------------------------------------------------------------------------- #


def extract_style_profile(
    source: StyleProfile | BaseModel | Mapping[str, Any] | str | Path,
    *,
    templates_dir: str | Path | None = None,
) -> StyleProfile:
    """Learn a :class:`StyleProfile` from a preset or an edit document.

    Accepted sources:

    * a ``templates/<name>/style.json`` path, a templates directory, or a bare
      style name (``"hormozi"``);
    * the parsed JSON contents of either of those;
    * an ``EditDocumentV2`` / ``EditDocument`` model or its dict form, in which
      case cuts, captions, transitions and ``meta.style_overrides`` are learned;
    * an existing :class:`StyleProfile` (returned as a deep copy).
    """
    if isinstance(source, StyleProfile):
        return source.model_copy(deep=True)
    if isinstance(source, BaseModel):
        source = source.model_dump(mode="python")

    if isinstance(source, Mapping):
        data = dict(source)
        if _looks_like_profile(data):
            return StyleProfile.model_validate(data)
        if _looks_like_document(data):
            return _profile_from_document(data)
        name = str(data.get("name") or "reference")
        return _profile_from_style(data, name=name, source="template")

    if isinstance(source, (str, Path)):
        text = str(source).strip()
        if text.startswith("{"):
            try:
                data = json.loads(text)
            except json.JSONDecodeError as error:
                raise StyleReferenceError(
                    [f"$: invalid JSON at {error.msg} (line {error.lineno})"],
                    source="style reference",
                ) from None
            if not isinstance(data, Mapping):
                raise StyleReferenceError(
                    ["$: style reference JSON must be an object"]
                )
            if _looks_like_profile(data):
                return StyleProfile.model_validate(dict(data))
            if _looks_like_document(data):
                return _profile_from_document(data)
            return _profile_from_style(
                data, name=str(data.get("name") or "reference")
            )
        directory = Path(templates_dir) if templates_dir is not None else TEMPLATES_DIR
        path = _style_path(source, directory)
        if path is None:
            raise StyleReferenceError(
                [f"$: style reference not found: {source!r}"],
                source=str(source),
            )
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise StyleReferenceError(
                [f"$: could not read {path}: {error}"], source=str(path)
            ) from None
        if not isinstance(data, Mapping):
            raise StyleReferenceError([f"$: {path} must contain a JSON object"])
        if _looks_like_profile(data):
            return StyleProfile.model_validate(dict(data))
        if _looks_like_document(data):
            return _profile_from_document(data)
        return _profile_from_style(
            data,
            name=path.parent.name,
        )

    raise TypeError(
        "style reference source must be a style name/path, JSON mapping, "
        "StyleProfile or edit document"
    )


# --------------------------------------------------------------------------- #
# Apply a profile to a document
# --------------------------------------------------------------------------- #


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _stable_seed(clip_id: str, t: float) -> int:
    """Deterministic non-zero shake seed (FNV-1a over clip id + time)."""
    digest = 2166136261
    for char in f"{clip_id}:{t:.6f}":
        digest ^= ord(char)
        digest = (digest * 16777619) & 0xFFFFFFFF
    return digest or 1


def _apply_scene_safe_zones(nodes: Sequence[Any], zones: SafeZones) -> None:
    left = zones.left_pct / 100.0
    right = 1.0 - zones.right_pct / 100.0
    top = zones.top_pct / 100.0
    bottom = 1.0 - zones.bottom_pct / 100.0
    max_w, max_h = right - left, bottom - top
    for node in nodes:
        if not isinstance(node, dict):
            continue
        if node.get("kind") == "text":
            transform = node.get("transform")
            if isinstance(transform, dict):
                width = _clamp(_as_float(transform.get("w"), 1.0), 0.01, max_w)
                height = _clamp(_as_float(transform.get("h"), 1.0), 0.01, max_h)
                transform["w"] = round(width, 6)
                transform["h"] = round(height, 6)
                transform["x"] = round(
                    _clamp(_as_float(transform.get("x"), 0.0), left, right - width), 6
                )
                transform["y"] = round(
                    _clamp(_as_float(transform.get("y"), 0.0), top, bottom - height), 6
                )
        children = node.get("children")
        if isinstance(children, list) and children:
            _apply_scene_safe_zones(children, zones)


def _apply_hero_safe_zones(payload: dict[str, Any], zones: SafeZones) -> None:
    x_min = max(5.0, zones.left_pct)
    x_max = min(95.0, 100.0 - zones.right_pct)
    y_min = max(10.0, zones.top_pct)
    y_max = min(62.0, 100.0 - zones.bottom_pct)
    width_max = max(40.0, min(95.0, zones.max_width_pct))
    for hero in payload.get("hero_text") or []:
        if not isinstance(hero, dict):
            continue
        hero["x_pct"] = round(_clamp(_as_float(hero.get("x_pct"), 50.0), x_min, x_max), 6)
        hero["y_pct"] = round(_clamp(_as_float(hero.get("y_pct"), 35.0), y_min, y_max), 6)
        hero["width_pct"] = round(
            min(max(_as_float(hero.get("width_pct"), 90.0), 40.0), width_max), 6
        )


def _apply_fx(payload: dict[str, Any], profile: StyleProfile) -> None:
    duration = _as_float(payload.get("duration"), 0.0)
    clip_id = str(payload.get("clip_id") or "clip")
    retuned: list[dict[str, Any]] = []
    for effect in payload.get("fx") or []:
        if not isinstance(effect, dict):
            continue
        kind = str(effect.get("type") or "").strip().lower()
        if kind == "shake":
            if not profile.pacing.shake_enabled:
                continue
            start = _as_float(effect.get("t"), 0.0)
            if start > 2.0:
                # The contract only allows the hook shake in the first 2s.
                continue
            available = duration - start if duration > 0 else profile.pacing.shake_dur
            effect["dur"] = round(
                _clamp(profile.pacing.shake_dur, 0.08, max(0.08, available)), 6
            )
            effect["intensity"] = profile.pacing.shake_intensity
            if not _as_int(effect.get("seed"), 0):
                effect["seed"] = _stable_seed(clip_id, start)
        elif kind == "punch_zoom":
            if not profile.pacing.zoom_enabled:
                continue
            start = _as_float(effect.get("t"), 0.0)
            available = duration - start if duration > 0 else profile.pacing.zoom_dur
            effect["dur"] = round(
                _clamp(profile.pacing.zoom_dur, 0.08, max(0.08, available)), 6
            )
        retuned.append(effect)
    payload["fx"] = retuned


def _apply_transitions(payload: dict[str, Any], profile: StyleProfile) -> None:
    target = profile.motion_presets.transition.strip().lower()
    transitions = payload.get("transitions")
    if not isinstance(transitions, list):
        return
    for transition in transitions:
        if not isinstance(transition, dict):
            continue
        if target == "cut":
            transition["type"] = "cut"
            transition["dur"] = 0
            continue
        # A cut has dur 0; turning it into a fade would violate the contract.
        if str(transition.get("type") or "").strip().lower() == "cut":
            continue
        mapped = TRANSITION_TO_V2.get(target)
        if mapped is not None:
            transition["type"] = mapped


def apply_style_profile(
    doc: BaseModel | Mapping[str, Any],
    profile: StyleProfile | Mapping[str, Any],
) -> BaseModel | dict[str, Any]:
    """Apply ``profile`` to ``doc`` and return a validated copy.

    The input is never mutated. A mapping returns a mapping; a pydantic edit
    document returns a new instance of the same model. Caption/hero entrances,
    camera effects, transition types and text safe zones are normalised to the
    profile, and the full visual language is written to
    ``meta.style_overrides`` for the composer and contrast checker.
    """
    if isinstance(profile, Mapping):
        profile = extract_style_profile(profile)
    if not isinstance(profile, StyleProfile):
        raise TypeError("profile must be a StyleProfile or a style mapping")
    if isinstance(doc, BaseModel):
        model_cls = type(doc)
        payload = doc.model_dump(mode="python")
    elif isinstance(doc, Mapping):
        model_cls = None
        payload = copy.deepcopy(dict(doc))
    else:
        raise TypeError("doc must be an EditDocument(V2) or a JSON mapping")

    meta = payload.get("meta")
    if not isinstance(meta, dict):
        meta = {}
        payload["meta"] = meta
    existing_overrides = meta.get("style_overrides")
    overrides = (
        dict(existing_overrides) if isinstance(existing_overrides, Mapping) else {}
    )
    meta["style_overrides"] = _deep_merge(overrides, profile.to_style_overrides())
    if not meta.get("style_reason"):
        meta["style_reason"] = f"style_reference:{profile.name}"

    if profile.name in DOC_STYLES:
        payload["style"] = profile.name

    for caption in payload.get("captions") or []:
        if isinstance(caption, dict):
            caption["anim"] = profile.motion_presets.caption_in

    for hero in payload.get("hero_text") or []:
        if isinstance(hero, dict):
            hero["anim"] = profile.motion_presets.hero_in

    _apply_fx(payload, profile)
    _apply_transitions(payload, profile)
    _apply_hero_safe_zones(payload, profile.safe_zones)
    if isinstance(payload.get("scene"), list):
        _apply_scene_safe_zones(payload["scene"], profile.safe_zones)

    errors = validate_edit_document(payload)
    if errors:
        raise StyleReferenceError(errors, source=f"apply_style_profile({profile.name})")

    if model_cls is not None:
        return model_cls.model_validate(payload)
    return payload


__all__ = [
    "Color",
    "DOC_STYLES",
    "DEFAULT_ACCENTS",
    "Grade",
    "MotionPresets",
    "Pacing",
    "Palette",
    "SafeZones",
    "StyleProfile",
    "StyleReferenceError",
    "Typography",
    "apply_style_profile",
    "extract_style_profile",
]
