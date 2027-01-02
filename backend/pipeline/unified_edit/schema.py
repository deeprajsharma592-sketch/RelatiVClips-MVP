"""Renderer-agnostic JSON schema and validator for the Unified Creative Director.

Pure Python standard library (dataclasses + typing) so the schema runs identically
in minimal render workers, LOQ Python environments, and the full backend without
extra runtime dependencies.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple

SCHEMA_VERSION = "1.0"

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

VALID_PRIMITIVES = frozenset({
    "speaker_camera",
    "editorial_cutout",
    "kinetic_typo",
    "concept_diagram",
    "full_bleed_broll",
    "split_overlay",
})

VALID_SURFACES = frozenset({"primary", "paper", "dark"})
VALID_MOTIONS = frozenset({
    "none",
    "push_in",
    "pull_out",
    "punch_in",
    "drift_left",
    "drift_right",
})
VALID_BROLL_MOTIONS = frozenset({
    "static",
    "ken_burns_in",
    "ken_burns_out",
    "pan_left",
    "pan_right",
})
VALID_GRADES = frozenset({"clean", "moody", "bw", "warm", "cool"})
VALID_CUTOUT_MODES = frozenset({"none", "edge_flood_etching", "white_to_alpha", "rgba"})
VALID_DIAGRAM_KINDS = frozenset({"arc_flow", "step_cards", "comparison", "counter", "state_rollback", "setting_dialog", "scoped_comparison", "live_meter", "stacked_ab_payoff"})
VALID_SPLIT_LAYOUTS = frozenset({
    "top_visual_bottom_speaker",
    "top_speaker_bottom_visual",
    "card_over_speaker",
})


@dataclass(frozen=True)
class Palette:
    primary: str = "#113ABD"
    paper: str = "#F4EFDF"
    ink: str = "#161721"
    accent: str = "#FFDA68"
    dark: str = "#0C101C"
    light_text: str = "#F4EFDF"
    muted_text: str = "#B7C0D6"

    def resolve(self, color_or_key: str) -> str:
        """Resolve either a palette token name or an explicit #RRGGBB hex."""
        if not color_or_key:
            return self.light_text
        if HEX_COLOR_RE.match(color_or_key):
            return color_or_key
        mapping = {
            "primary": self.primary,
            "paper": self.paper,
            "ink": self.ink,
            "accent": self.accent,
            "dark": self.dark,
            "light_text": self.light_text,
            "muted_text": self.muted_text,
        }
        return mapping.get(color_or_key, self.light_text)


@dataclass(frozen=True)
class Typography:
    sans_font: str = "Inter-Bold"
    serif_italic_font: str = "Serif-Italic"
    display_font: str = "Inter-ExtraBold"
    caption_scale: float = 1.0
    hero_scale: float = 1.0


@dataclass(frozen=True)
class TextureSettings:
    grain_strength: float = 0.25
    vignette_strength: float = 0.35
    shade_strength: float = 0.70


@dataclass(frozen=True)
class PacingSettings:
    max_visual_inserts_per_minute: int = 12
    min_speaker_hold_sec: float = 1.0
    cut_pad_ms: int = 30
    transition_sec: float = 0.12


@dataclass(frozen=True)
class ArtDirectionLock:
    """One cohesive visual identity governing every primitive in a reel."""

    preset: str = "minimal_editorial"
    palette: Palette = field(default_factory=Palette)
    typography: Typography = field(default_factory=Typography)
    texture: TextureSettings = field(default_factory=TextureSettings)
    pacing: PacingSettings = field(default_factory=PacingSettings)


ART_DIRECTION_PRESETS: Dict[str, ArtDirectionLock] = {
    "minimal_editorial": ArtDirectionLock(
        preset="minimal_editorial",
        palette=Palette(
            primary="#113ABD",
            paper="#F4EFDF",
            ink="#161721",
            accent="#FFDA68",
            dark="#0C101C",
            light_text="#F4EFDF",
            muted_text="#C4CEE8",
        ),
        typography=Typography(
            sans_font="Inter-Bold",
            serif_italic_font="Serif-Italic",
            display_font="Inter-ExtraBold",
            caption_scale=1.0,
            hero_scale=1.0,
        ),
        texture=TextureSettings(grain_strength=0.25, vignette_strength=0.35, shade_strength=0.70),
        pacing=PacingSettings(transition_sec=0.10),
    ),
    "high_energy_premium": ArtDirectionLock(
        preset="high_energy_premium",
        palette=Palette(
            primary="#151926",
            paper="#F3EFE6",
            ink="#12141C",
            accent="#F59E0B",
            dark="#0B0D14",
            light_text="#F8F7F4",
            muted_text="#9CA8C2",
        ),
        typography=Typography(
            sans_font="Inter-ExtraBold",
            serif_italic_font="Serif-Italic",
            display_font="Anton-Regular",
            caption_scale=1.04,
            hero_scale=1.05,
        ),
        texture=TextureSettings(grain_strength=0.20, vignette_strength=0.45, shade_strength=0.78),
        pacing=PacingSettings(transition_sec=0.08),
    ),
    "educational_explainer": ArtDirectionLock(
        preset="educational_explainer",
        palette=Palette(
            primary="#193366",
            paper="#F7F4EC",
            ink="#141824",
            accent="#2563EB",
            dark="#111827",
            light_text="#F9FAFB",
            muted_text="#CBD5E1",
        ),
        typography=Typography(
            sans_font="Inter-Bold",
            serif_italic_font="Serif-Italic",
            display_font="Inter-ExtraBold",
            caption_scale=0.98,
            hero_scale=0.98,
        ),
        texture=TextureSettings(grain_strength=0.16, vignette_strength=0.24, shade_strength=0.68),
        pacing=PacingSettings(transition_sec=0.12),
    ),
    "warm_documentary": ArtDirectionLock(
        preset="warm_documentary",
        palette=Palette(
            primary="#241B17",
            paper="#F2EADF",
            ink="#1C1613",
            accent="#D97742",
            dark="#14100E",
            light_text="#F5EFE6",
            muted_text="#C7B9AC",
        ),
        typography=Typography(
            sans_font="Inter-Bold",
            serif_italic_font="Serif-Italic",
            display_font="Inter-ExtraBold",
            caption_scale=0.96,
            hero_scale=1.02,
        ),
        texture=TextureSettings(grain_strength=0.32, vignette_strength=0.48, shade_strength=0.75),
        pacing=PacingSettings(transition_sec=0.16),
    ),
}


@dataclass(frozen=True)
class AssetRef:
    """Reference to a visual asset plus provenance/license metadata."""

    asset_id: str
    path: str
    kind: str = "photo"
    cutout_mode: str = "none"
    crop_box: Optional[Tuple[float, float, float, float]] = None
    provider: str = "local"
    source_url: str = ""
    license: str = "unknown"
    attribution: str = ""


@dataclass(frozen=True)
class CaptionBeat:
    """Speaker-overlay caption line with optional emphasized hero word & stroke."""

    start: float
    end: float
    lead: str = ""
    hero: str = ""
    hero_size: Optional[int] = None
    underline_start: Optional[float] = None
    underline_end: Optional[float] = None
    underline_color: str = "accent"


@dataclass(frozen=True)
class CameraSegment:
    """Default speaker framing & motion track for speaker_camera intervals."""

    start: float
    end: float
    crop_x: float = 0.5
    crop_y: float = 0.5
    flip_x: bool = False
    motion: str = "none"
    zoom_amount: float = 0.05
    fit_mode: str = "cover"
    fit_y_norm: float = 0.05
    caption_y: float = 0.695


@dataclass(frozen=True)
class Scene:
    """One beat in the unified timeline rendered by one of the 6 primitives."""

    id: str
    primitive: str
    start: float
    end: float
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class UnifiedTimeline:
    """Top-level renderer-agnostic edit document."""

    version: str = SCHEMA_VERSION
    title: str = "Untitled Edit"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    duration: float = 0.0
    art_direction: ArtDirectionLock = field(default_factory=ArtDirectionLock)
    assets: Dict[str, AssetRef] = field(default_factory=dict)
    captions: List[CaptionBeat] = field(default_factory=list)
    camera_tracks: List[CameraSegment] = field(default_factory=list)
    scenes: List[Scene] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


def _merge_art_direction(raw: Optional[Mapping[str, Any]]) -> ArtDirectionLock:
    if not raw:
        return ART_DIRECTION_PRESETS["minimal_editorial"]
    preset_name = str(raw.get("preset") or "minimal_editorial")
    base = ART_DIRECTION_PRESETS.get(preset_name, ART_DIRECTION_PRESETS["minimal_editorial"])

    pal_raw = raw.get("palette") if isinstance(raw.get("palette"), Mapping) else {}
    palette = Palette(
        primary=str(pal_raw.get("primary", base.palette.primary)),
        paper=str(pal_raw.get("paper", base.palette.paper)),
        ink=str(pal_raw.get("ink", base.palette.ink)),
        accent=str(pal_raw.get("accent", base.palette.accent)),
        dark=str(pal_raw.get("dark", base.palette.dark)),
        light_text=str(pal_raw.get("light_text", base.palette.light_text)),
        muted_text=str(pal_raw.get("muted_text", base.palette.muted_text)),
    )

    typ_raw = raw.get("typography") if isinstance(raw.get("typography"), Mapping) else {}
    typography = Typography(
        sans_font=str(typ_raw.get("sans_font", base.typography.sans_font)),
        serif_italic_font=str(typ_raw.get("serif_italic_font", base.typography.serif_italic_font)),
        display_font=str(typ_raw.get("display_font", base.typography.display_font)),
        caption_scale=float(typ_raw.get("caption_scale", base.typography.caption_scale)),
        hero_scale=float(typ_raw.get("hero_scale", base.typography.hero_scale)),
    )

    tex_raw = raw.get("texture") if isinstance(raw.get("texture"), Mapping) else {}
    texture = TextureSettings(
        grain_strength=float(tex_raw.get("grain_strength", base.texture.grain_strength)),
        vignette_strength=float(tex_raw.get("vignette_strength", base.texture.vignette_strength)),
        shade_strength=float(tex_raw.get("shade_strength", base.texture.shade_strength)),
    )

    pac_raw = raw.get("pacing") if isinstance(raw.get("pacing"), Mapping) else {}
    pacing = PacingSettings(
        max_visual_inserts_per_minute=int(
            pac_raw.get("max_visual_inserts_per_minute", base.pacing.max_visual_inserts_per_minute)
        ),
        min_speaker_hold_sec=float(
            pac_raw.get("min_speaker_hold_sec", base.pacing.min_speaker_hold_sec)
        ),
        cut_pad_ms=int(pac_raw.get("cut_pad_ms", base.pacing.cut_pad_ms)),
        transition_sec=float(pac_raw.get("transition_sec", base.pacing.transition_sec)),
    )

    return ArtDirectionLock(
        preset=preset_name,
        palette=palette,
        typography=typography,
        texture=texture,
        pacing=pacing,
    )


def timeline_from_dict(data: Mapping[str, Any]) -> UnifiedTimeline:
    """Parse a JSON mapping into a validated UnifiedTimeline."""
    assets: Dict[str, AssetRef] = {}
    raw_assets = data.get("assets") or {}
    if isinstance(raw_assets, list):
        items = [(str(a["asset_id"]), a) for a in raw_assets]
    else:
        items = [(str(k), v) for k, v in raw_assets.items()]

    for aid, item in items:
        crop = item.get("crop_box")
        crop_tuple = tuple(float(v) for v in crop) if crop is not None else None
        assets[aid] = AssetRef(
            asset_id=aid,
            path=str(item["path"]),
            kind=str(item.get("kind", "photo")),
            cutout_mode=str(item.get("cutout_mode", "none")),
            crop_box=crop_tuple,  # type: ignore[arg-type]
            provider=str(item.get("provider", "local")),
            source_url=str(item.get("source_url", "")),
            license=str(item.get("license", "unknown")),
            attribution=str(item.get("attribution", "")),
        )

    captions = [
        CaptionBeat(
            start=float(c["start"]),
            end=float(c["end"]),
            lead=str(c.get("lead", "")),
            hero=str(c.get("hero", "")),
            hero_size=int(c["hero_size"]) if c.get("hero_size") is not None else None,
            underline_start=(
                float(c["underline_start"]) if c.get("underline_start") is not None else None
            ),
            underline_end=(
                float(c["underline_end"]) if c.get("underline_end") is not None else None
            ),
            underline_color=str(c.get("underline_color", "accent")),
        )
        for c in (data.get("captions") or [])
    ]

    camera_tracks = [
        CameraSegment(
            start=float(seg["start"]),
            end=float(seg["end"]),
            crop_x=float(seg.get("crop_x", 0.5)),
            crop_y=float(seg.get("crop_y", 0.5)),
            flip_x=bool(seg.get("flip_x", False)),
            motion=str(seg.get("motion", "none")),
            zoom_amount=float(seg.get("zoom_amount", 0.05)),
            fit_mode=str(seg.get("fit_mode", "cover")),
            fit_y_norm=float(seg.get("fit_y_norm", 0.05)),
            caption_y=float(seg.get("caption_y", 0.695)),
        )
        for seg in (data.get("camera_tracks") or [])
    ]

    scenes = [
        Scene(
            id=str(s.get("id") or f"scene_{idx + 1}"),
            primitive=str(s["primitive"]),
            start=float(s["start"]),
            end=float(s["end"]),
            params=dict(s.get("params") or {}),
        )
        for idx, s in enumerate(data.get("scenes") or [])
    ]

    tl = UnifiedTimeline(
        version=str(data.get("version", SCHEMA_VERSION)),
        title=str(data.get("title", "Untitled Edit")),
        width=int(data.get("width", 1080)),
        height=int(data.get("height", 1920)),
        fps=int(data.get("fps", 30)),
        duration=float(data.get("duration", 0.0)),
        art_direction=_merge_art_direction(data.get("art_direction")),
        assets=assets,
        captions=captions,
        camera_tracks=camera_tracks,
        scenes=scenes,
        metadata=dict(data.get("metadata") or {}),
    )
    errors = validate_timeline(tl)
    if errors:
        raise ValueError("Invalid UnifiedTimeline:\n- " + "\n- ".join(errors))
    return tl


def timeline_to_dict(timeline: UnifiedTimeline) -> Dict[str, Any]:
    return asdict(timeline)


def load_timeline_file(path: str | Path) -> UnifiedTimeline:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return timeline_from_dict(raw)


def validate_timeline(tl: UnifiedTimeline) -> List[str]:
    """Return a list of schema/consistency errors (empty list = valid)."""
    errors: List[str] = []
    if tl.width <= 0 or tl.height <= 0:
        errors.append(f"Invalid frame dimensions: {tl.width}x{tl.height}")
    if tl.fps <= 0 or tl.fps > 120:
        errors.append(f"Invalid fps: {tl.fps}")
    if tl.duration <= 0:
        errors.append(f"Timeline duration must be > 0, got {tl.duration}")

    # Palette validation
    pal = tl.art_direction.palette
    for field_name in ("primary", "paper", "ink", "accent", "dark", "light_text", "muted_text"):
        val = getattr(pal, field_name)
        if not HEX_COLOR_RE.match(val):
            errors.append(f"Invalid palette hex color for {field_name}: {val!r}")

    if not (0.0 <= tl.art_direction.pacing.transition_sec <= 0.6):
        errors.append(
            f"transition_sec out of range [0.0, 0.6]: {tl.art_direction.pacing.transition_sec}"
        )

    # Asset validation
    for aid, asset in tl.assets.items():
        if asset.cutout_mode not in VALID_CUTOUT_MODES:
            errors.append(f"Asset {aid!r} has invalid cutout_mode: {asset.cutout_mode!r}")
        if asset.crop_box is not None:
            if len(asset.crop_box) != 4:
                errors.append(f"Asset {aid!r} crop_box must have 4 floats")
            else:
                x0, y0, x1, y1 = asset.crop_box
                if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
                    errors.append(f"Asset {aid!r} crop_box out of [0,1] bounds: {asset.crop_box}")

    # Caption validation
    for i, cap in enumerate(tl.captions):
        if cap.start < 0 or cap.end <= cap.start:
            errors.append(f"Caption[{i}] invalid timing: {cap.start}..{cap.end}")

    # Camera tracks validation
    for i, cam in enumerate(tl.camera_tracks):
        if cam.start < 0 or cam.end <= cam.start:
            errors.append(f"CameraSegment[{i}] invalid timing: {cam.start}..{cam.end}")
        if cam.motion not in VALID_MOTIONS:
            errors.append(f"CameraSegment[{i}] invalid motion: {cam.motion!r}")
        if not (0.0 <= cam.crop_x <= 1.0 and 0.0 <= cam.crop_y <= 1.0):
            errors.append(f"CameraSegment[{i}] crop_x/crop_y out of [0,1]")

    # Scene validation
    seen_ids: set[str] = set()
    sorted_scenes = sorted(tl.scenes, key=lambda s: (s.start, s.end))
    prev_end = -1.0
    for sc in sorted_scenes:
        if sc.id in seen_ids:
            errors.append(f"Duplicate scene id: {sc.id!r}")
        seen_ids.add(sc.id)
        if sc.primitive not in VALID_PRIMITIVES:
            errors.append(f"Scene {sc.id!r} unknown primitive: {sc.primitive!r}")
        if sc.start < 0 or sc.end <= sc.start:
            errors.append(f"Scene {sc.id!r} invalid timing: {sc.start}..{sc.end}")
        if sc.end > tl.duration + 0.05:
            errors.append(f"Scene {sc.id!r} ends ({sc.end}) past duration ({tl.duration})")
        if sc.start < prev_end - 1e-3:
            errors.append(f"Scene {sc.id!r} overlaps previous scene at {sc.start} < {prev_end}")
        prev_end = sc.end

        p = sc.params
        if sc.primitive == "speaker_camera":
            motion = str(p.get("motion", "none"))
            if motion not in VALID_MOTIONS:
                errors.append(f"Scene {sc.id!r} invalid speaker motion: {motion!r}")
        elif sc.primitive == "editorial_cutout":
            surface = str(p.get("surface", "primary"))
            if surface not in VALID_SURFACES:
                errors.append(f"Scene {sc.id!r} invalid surface: {surface!r}")
            aid = p.get("asset_id")
            if aid and aid not in tl.assets:
                errors.append(f"Scene {sc.id!r} references missing asset_id: {aid!r}")
        elif sc.primitive == "kinetic_typo":
            surface = str(p.get("surface", "paper"))
            if surface not in VALID_SURFACES:
                errors.append(f"Scene {sc.id!r} invalid surface: {surface!r}")
            if not p.get("lines") and not p.get("hero"):
                errors.append(f"Scene {sc.id!r} kinetic_typo needs 'lines' or 'hero'")
        elif sc.primitive == "concept_diagram":
            surface = str(p.get("surface", "primary"))
            if surface not in VALID_SURFACES:
                errors.append(f"Scene {sc.id!r} invalid surface: {surface!r}")
            dkind = str(p.get("diagram_kind", "arc_flow"))
            if "reveal_sec" in p:
                times = p["reveal_sec"]
                count = 2 if dkind == "comparison" else len(p.get("nodes") or [])
                if (not isinstance(times, list) or not times or len(times) != count
                        or not all(type(t) in (int, float) and 0 <= t < sc.end - sc.start for t in times)
                        or sorted(times) != times):
                    errors.append(f"Scene {sc.id!r} invalid reveal timings")
            if dkind not in VALID_DIAGRAM_KINDS:
                errors.append(f"Scene {sc.id!r} invalid diagram_kind: {dkind!r}")
            elif dkind in ("scoped_comparison", "live_meter", "stacked_ab_payoff"):
                from .metric_cards import validate_metric_card_params
                errors.extend(f"Scene {sc.id!r} {err}" for err in validate_metric_card_params(dkind, p, sc.end - sc.start))
            elif dkind in ("state_rollback", "setting_dialog"):
                from .mock_ui import validate_mock_ui_params
                errors.extend(f"Scene {sc.id!r} {err}" for err in validate_mock_ui_params(dkind, p, sc.end - sc.start))
            aid = p.get("cutout_asset_id")
            if aid and aid not in tl.assets:
                errors.append(f"Scene {sc.id!r} references missing cutout_asset_id: {aid!r}")
        elif sc.primitive == "full_bleed_broll":
            aid = p.get("asset_id")
            if not aid or aid not in tl.assets:
                errors.append(f"Scene {sc.id!r} full_bleed_broll requires valid asset_id")
            motion = str(p.get("motion", "ken_burns_in"))
            if motion not in VALID_BROLL_MOTIONS:
                errors.append(f"Scene {sc.id!r} invalid broll motion: {motion!r}")
            grade = str(p.get("grade", "moody"))
            if grade not in VALID_GRADES:
                errors.append(f"Scene {sc.id!r} invalid grade: {grade!r}")
        elif sc.primitive == "split_overlay":
            layout = str(p.get("layout", "top_visual_bottom_speaker"))
            if layout not in VALID_SPLIT_LAYOUTS:
                errors.append(f"Scene {sc.id!r} invalid split layout: {layout!r}")
            aid = p.get("asset_id")
            if aid and aid not in tl.assets:
                errors.append(f"Scene {sc.id!r} references missing asset_id: {aid!r}")

    return errors
