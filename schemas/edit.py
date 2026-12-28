"""The frozen ``edit.json`` contract (docs/AGENTIC_EDIT.md section 0.1).

This module is additive: :mod:`schemas.models` still owns ``StoryPlan``, ``EDL``
and ``JudgeReport``. ``EditDocument`` is the single source of truth the preview
and the final render both read; LLMs only ever emit this JSON, never HTML.

Everything in section 0.1 is encoded here, including the invariants that JSON
Schema can express. The invariants that need arithmetic (coverage, overlap,
normalised crop bounds, emphasis indexes, shake seeds) live in
:func:`edit_semantic_errors`, which is also wired into
:func:`schemas.validate.validate` so every entry point gets the same messages.

Messages are path-precise on purpose, because they are pasted straight into an
LLM repair turn::

    $.layout_segments[0].crops[0].keyframes[1].w: must be > 0 (got 0)

EditDocument V2 (RelatiV_Piv phase 3) extends this module additively:
``EditDocumentV2`` adds a scene graph, timeline tracks, transitions and audio
cues with frame-aligned deterministic timing. :func:`parse_edit_document` and
:func:`validate_edit_document` route to V2 when a document is stamped
``meta.schema_version == "2.0.0"`` *and* uses a V2 capability field; every
other document stays on the frozen V1 contract above, unchanged.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional, Sequence

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

EDIT_SCHEMA_VERSION = "1.0.0"
PRODUCT_SIZE: tuple[int, int] = (1080, 1920)
DEFAULT_FPS = 30

LayoutType = Literal["single_face", "blur_fit", "stack_2", "stack_n", "facecam_stack"]
CaptionAnim = Literal[
    "swipe_up",
    "swipe_down",
    "swipe_left",
    "swipe_right",
    "bounce_scale",
    "blur_scale",
    "pop",
]
HeroAnim = Literal[
    "slam_scale",
    "swipe_up",
    "swipe_down",
    "swipe_left",
    "swipe_right",
    "bounce_scale",
    "blur_scale",
]
FxType = Literal["shake", "punch_zoom"]

LAYOUT_TYPES: tuple[str, ...] = (
    "single_face",
    "blur_fit",
    "stack_2",
    "stack_n",
    "facecam_stack",
)
CAPTION_ANIMS: tuple[str, ...] = (
    "swipe_up",
    "swipe_down",
    "swipe_left",
    "swipe_right",
    "bounce_scale",
    "blur_scale",
    "pop",
)
HERO_ANIMS: tuple[str, ...] = (
    "slam_scale",
    "swipe_up",
    "swipe_down",
    "swipe_left",
    "swipe_right",
    "bounce_scale",
    "blur_scale",
)
FX_TYPES: tuple[str, ...] = ("shake", "punch_zoom")

EPS = 1e-6
# Word timings and caption bounds are allowed to disagree by one frame-ish.
TIMING_EPS = 0.05
HEX64 = r"^[0-9a-fA-F]{64}$"
# Content-cache keys may be md5 (32) or sha256 (64); both are opaque hashes.
CONTENT_HASH = r"^[0-9a-fA-F]{16,128}$"


class EditModel(BaseModel):
    """Strict base: unknown fields are rejected so typos never reach a render."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Source(EditModel):
    """Local source file for the clip."""

    path: str = Field(min_length=1, description="Local path to the source file.")
    sha256: str = Field(pattern=HEX64, description="sha256 of the source bytes.")
    proxy_path: Optional[str] = Field(
        default=None, description="Optional low-resolution preview proxy."
    )


class Keyframe(EditModel):
    """One normalised crop window, in source-frame coordinates."""

    t: float = Field(ge=0, description="Seconds, clip-relative.")
    x: float = Field(ge=0, le=1, description="Crop top-left x, normalised 0..1.")
    y: float = Field(ge=0, le=1, description="Crop top-left y, normalised 0..1.")
    w: float = Field(gt=0, le=1, description="Crop width, normalised 0..1.")
    h: float = Field(gt=0, le=1, description="Crop height, normalised 0..1.")


class Crop(EditModel):
    """Crop window over time for one panel."""

    track_id: int = Field(ge=0, description="Tracker id from the face tracker.")
    keyframes: List[Keyframe] = Field(min_length=1)


class ScenePanel(EditModel):
    """Optional scene placement for ``facecam_stack`` (additive, §0.1).

    Agent 1's layout engine emits one tracked facecrop plus this scene panel.
    Absent means the scene sits on top; the tracked facecam sits below.
    """

    height_frac: Optional[float] = Field(default=None, gt=0, lt=1)
    panel: Literal["fit"] = Field(default="fit")
    position: Literal["top", "bottom"] = Field(default="top")
    crop: Optional[Keyframe] = Field(
        default=None, description="Optional tighter normalised crop around scene content."
    )


class LayoutSegment(EditModel):
    """One layout decision covering ``[t0, t1)``."""

    t0: float = Field(ge=0)
    t1: float = Field(gt=0)
    type: LayoutType
    crops: List[Crop] = Field(default_factory=list)
    scene: Optional[ScenePanel] = Field(
        default=None, description="Additive facecam_stack scene placement."
    )


class CaptionWord(EditModel):
    w: str = Field(min_length=1)
    t0: float = Field(ge=0)
    t1: float = Field(gt=0)


class Caption(EditModel):
    t0: float = Field(ge=0)
    t1: float = Field(gt=0)
    words: List[CaptionWord] = Field(min_length=1)
    emphasis: List[int] = Field(default_factory=list, description="0-based word indexes.")
    anim: CaptionAnim
    style: Optional[str] = None
    y_pct: Optional[float] = Field(
        default=None,
        ge=5,
        le=95,
        description="Optional vertical centre override (% of canvas height) to clear baked-in subtitles.",
    )
    pill_bg: Optional[bool] = Field(
        default=None,
        description="Optional high-contrast dark pill background override when relocated over complex video.",
    )


class MatteQC(EditModel):
    """Measured gate for one selectively-matted range."""

    accepted: bool = False
    reason: str = "not_processed"
    mean_iou: Optional[float] = Field(default=None, ge=0, le=1)
    min_iou: Optional[float] = Field(default=None, ge=0, le=1)
    mean_area_ratio: Optional[float] = Field(default=None, ge=0, le=1)
    edge_touch_ratio: Optional[float] = Field(default=None, ge=0, le=1)
    side_top_edge_ratio: Optional[float] = Field(default=None, ge=0, le=1)
    face_coverage: Optional[float] = Field(default=None, ge=0, le=1)
    mask_to_face_ratio: Optional[float] = Field(default=None, ge=0)
    model: Optional[str] = None
    sampled_frames: int = Field(default=0, ge=0)
    processing_seconds: float = Field(default=0.0, ge=0)


class MatteRange(EditModel):
    """Cached alpha artefacts for a hero-word interval.

    Failed ranges remain in the document with ``enabled=false`` and a QC
    reason, allowing the UI to explain the quiet caption fallback without
    inventing an asset path.
    """

    t0: float = Field(ge=0)
    t1: float = Field(gt=0)
    enabled: bool = True
    matte_path: Optional[str] = None
    cutout_path: Optional[str] = None
    proxy_path: Optional[str] = None
    content_hash: Optional[str] = Field(default=None, pattern=CONTENT_HASH)
    qc: MatteQC = Field(default_factory=MatteQC)


class HeroText(EditModel):
    """One transcript-aligned hero word placed behind the subject."""

    t0: float = Field(ge=0)
    t1: float = Field(gt=0)
    word: str = Field(min_length=1, max_length=32)
    anim: HeroAnim
    color_idx: int = Field(default=0, ge=0)
    enabled: bool = True
    # Placement is computed after selection. Defaults keep the LLM response
    # exactly the five requested fields while giving both renderers one plan.
    x_pct: float = Field(default=50.0, ge=5, le=95)
    y_pct: float = Field(default=35.0, ge=10, le=62)
    width_pct: float = Field(default=90.0, ge=40, le=95)
    occlusion: Optional[float] = Field(default=None, ge=0, le=1)


class Fx(EditModel):
    t: float = Field(ge=0)
    type: FxType
    intensity: float = Field(ge=0, le=1)
    dur: float = Field(ge=0.08)
    seed: int = Field(default=0, description="Required and non-zero for shake.")


class Sfx(EditModel):
    t: float = Field(ge=0)
    id: str = Field(min_length=1)
    lufs: float = Field(default=-16.0, ge=-60.0, le=0.0)


class MetaHashes(EditModel):
    """Content hashes of the heavy artefacts this document was built from."""

    transcript: Optional[str] = Field(default=None, pattern=CONTENT_HASH)
    detections: Optional[str] = Field(default=None, pattern=CONTENT_HASH)
    layout: Optional[str] = Field(default=None, pattern=CONTENT_HASH)
    render: Optional[str] = Field(default=None, pattern=CONTENT_HASH)


class Meta(EditModel):
    schema_version: Literal["1.0.0"] = EDIT_SCHEMA_VERSION
    hashes: MetaHashes = Field(default_factory=MetaHashes)
    # Additive provenance fields announced by the layout agent; optional so a
    # minimal document from any producer still validates.
    niche: Optional[str] = None
    style_reason: Optional[str] = None
    style_overrides: Optional[Dict[str, Any]] = None
    producer: Optional[str] = None
    source_size: Optional[List[int]] = Field(default=None, min_length=2, max_length=2)


class EditDocument(EditModel):
    """The frozen edit contract read by preview and final render."""

    style: Optional[Literal["p1", "p2", "p3", "hormozi", "clean", "karaoke", "text-behind"]] = None
    clip_id: str = Field(min_length=1)
    fps: int = Field(default=DEFAULT_FPS, ge=1, le=120)
    size: List[int] = Field(default_factory=lambda: list(PRODUCT_SIZE), min_length=2, max_length=2)
    duration: float = Field(gt=0)
    source: Source
    layout_segments: List[LayoutSegment] = Field(min_length=1)
    captions: List[Caption] = Field(default_factory=list)
    matte_ranges: List[MatteRange] = Field(default_factory=list)
    hero_text: List[HeroText] = Field(default_factory=list)
    fx: List[Fx] = Field(default_factory=list)
    sfx: List[Sfx] = Field(default_factory=list)
    # Additive, announced by Agent 1: dwell/drop reasons from the layout engine.
    # Consumers may ignore it; it is diagnostics, not render input.
    layout_diagnostics: Optional[Dict[str, Any]] = None
    meta: Meta = Field(default_factory=Meta)

    def segment_at(self, t: float) -> LayoutSegment | None:
        for segment in self.layout_segments:
            if segment.t0 <= t < segment.t1:
                return segment
        return None

    def hash(self) -> str:
        """Stable content hash of the normalised document (for render reuse)."""
        from .edit_hash import sha256_json

        return sha256_json(self.model_dump(mode="json"))

    def model_dump(self, *args, **kwargs):  # type: ignore[override]
        """Serialise without optional-null noise.

        Additive fields (``scene``, ``style``, ``layout_diagnostics``) must not
        appear as ``None`` in the canonical document: the preview and renderer
        compare/produce byte-identical JSON, and the LLM repair loop treats an
        absent optional field differently from an explicit null.
        """
        kwargs.setdefault("exclude_none", True)
        return super().model_dump(*args, **kwargs)


EDIT_CONTRACTS: dict[str, type[EditModel]] = {"EditDocument": EditDocument}


# --------------------------------------------------------------------------- #
# EditDocument V2 (RelatiV_Piv phase 3)
# --------------------------------------------------------------------------- #

EDIT_SCHEMA_VERSION_V2 = "2.0.0"
# V2 determinism rule: every V2-owned timestamp is an exact multiple of the
# frame duration (1/fps), so the same document always renders the same frames.
ID_PATTERN = r"^[A-Za-z0-9_.-]+$"
EASINGS: tuple[str, ...] = ("linear", "ease_in", "ease_out", "ease_in_out", "hold")
SCENE_NODE_KINDS: tuple[str, ...] = ("video", "image", "text", "shape", "group")
TRACK_KINDS: tuple[str, ...] = ("video", "overlay", "text", "audio")
TRACK_BANDS: tuple[str, ...] = (
    "background",
    "graphics",
    "person",
    "text",
    "overlay",
    "captions",
)
# Legacy V2 tracks predate the explicit band. Default by track kind alone;
# never inspect the node kind (an overlay track may legitimately hold a video
# or image node). Explicit `band` always wins.
_LEGACY_TRACK_BAND: dict[str, str] = {
    "video": "background",
    "overlay": "graphics",
    "text": "captions",
    "audio": "graphics",
}
TRANSITION_TYPES: tuple[str, ...] = (
    "cut",
    "cross_dissolve",
    "fade_to_black",
    "wipe_left",
    "wipe_right",
    "slide_up",
    "slide_down",
    "blur_dissolve",
)
AUDIO_CUE_KINDS: tuple[str, ...] = ("sfx", "music", "voiceover")

EasingName = Literal["linear", "ease_in", "ease_out", "ease_in_out", "hold"]
SceneNodeKind = Literal["video", "image", "text", "shape", "group"]
TrackKind = Literal["video", "overlay", "text", "audio"]
TrackBand = Literal["background", "graphics", "person", "text", "overlay", "captions"]
TransitionType = Literal[
    "cut",
    "cross_dissolve",
    "fade_to_black",
    "wipe_left",
    "wipe_right",
    "slide_up",
    "slide_down",
    "blur_dissolve",
]
AudioCueKind = Literal["sfx", "music", "voiceover"]


class Transform2D(EditModel):
    """Normalised placement of a node on the product canvas (origin top-left)."""

    x: float = Field(default=0.0, ge=0, le=1, description="Left edge, normalised 0..1.")
    y: float = Field(default=0.0, ge=0, le=1, description="Top edge, normalised 0..1.")
    w: float = Field(default=1.0, gt=0, le=1, description="Width, normalised 0..1.")
    h: float = Field(default=1.0, gt=0, le=1, description="Height, normalised 0..1.")
    rotation: float = Field(
        default=0.0, ge=-360.0, le=360.0, description="Degrees, clockwise."
    )
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    z: int = Field(default=0, ge=0, description="Draw order within a track; higher on top.")


class SceneNode(EditModel):
    """One node of the V2 scene graph.

    Nodes carry their own canvas placement and payload; timing and layering
    come from the track clips that reference the node by id. ``group`` nodes
    nest children, which inherit the parent's transform.
    """

    id: str = Field(min_length=1, max_length=64, pattern=ID_PATTERN)
    kind: SceneNodeKind
    t0: float = Field(ge=0, description="Seconds; must sit on the fps frame grid.")
    t1: float = Field(gt=0, description="Seconds; must sit on the fps frame grid.")
    src: Optional[str] = Field(default=None, description="Asset path for video/image nodes.")
    text: Optional[str] = Field(default=None, description="Copy for text nodes.")
    transform: Transform2D = Field(default_factory=Transform2D)
    children: List["SceneNode"] = Field(default_factory=list)


class TrackClip(EditModel):
    """One clip on a track: a time range plus the scene nodes it shows."""

    id: str = Field(min_length=1, max_length=64, pattern=ID_PATTERN)
    t0: float = Field(ge=0, description="Seconds; must sit on the fps frame grid.")
    t1: float = Field(gt=0, description="Seconds; must sit on the fps frame grid.")
    node_ids: List[str] = Field(
        default_factory=list, description="Scene node ids active during this clip."
    )


class Track(EditModel):
    """One timeline layer.

    ``band`` is the semantic draw band (§3.2): band rank wins over list order
    across bands, while array order then ``Transform2D.z`` order layers within
    one band. Legacy V2 documents that omit ``band`` default by ``kind`` alone
    (video -> background, overlay -> graphics, text -> captions, audio ->
    graphics); the node kind is never inspected. Explicit values always win.
    """

    id: str = Field(min_length=1, max_length=64, pattern=ID_PATTERN)
    kind: TrackKind
    band: TrackBand = Field(
        default="graphics",
        description=(
            "Semantic draw band. Legacy documents default by track kind: "
            "video=background, overlay=graphics, text=captions, audio=graphics."
        ),
    )
    name: Optional[str] = None
    hidden: bool = False
    muted: bool = False
    clips: List[TrackClip] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _legacy_band_default(cls, data: Any) -> Any:
        if isinstance(data, Mapping) and "band" not in data:
            kind = data.get("kind")
            if isinstance(kind, str) and kind in _LEGACY_TRACK_BAND:
                return {**data, "band": _LEGACY_TRACK_BAND[kind]}
        return data


class Transition(EditModel):
    """A transition centred on the clip boundary at time ``t``.

    ``dur`` spans ``[t - dur/2, t + dur/2]``; ``cut`` transitions must keep
    ``dur`` at 0. ``before_id``/``after_id`` name the track clips on each side.
    """

    type: TransitionType
    t: float = Field(ge=0, description="Boundary time; must sit on the fps frame grid.")
    dur: float = Field(default=0.0, ge=0, description="Transition length; 0 only for cut.")
    easing: EasingName = "ease_in_out"
    before_id: Optional[str] = None
    after_id: Optional[str] = None


class AudioCue(EditModel):
    """One ranged audio event: a one-shot sfx, a music bed or a voiceover."""

    id: str = Field(min_length=1, max_length=64, pattern=ID_PATTERN)
    kind: AudioCueKind
    t0: float = Field(ge=0, description="Start; must sit on the fps frame grid.")
    dur: float = Field(gt=0, description="Length; must sit on the fps frame grid.")
    src: Optional[str] = Field(default=None, description="Audio asset path.")
    lufs: float = Field(default=-16.0, ge=-60.0, le=0.0)
    fade_in: float = Field(default=0.0, ge=0)
    fade_out: float = Field(default=0.0, ge=0)
    loop: bool = False


class MetaV2(EditModel):
    """V2 meta: the V1 provenance block, pinned to schema version 2.0.0."""

    schema_version: Literal["2.0.0"] = EDIT_SCHEMA_VERSION_V2
    hashes: MetaHashes = Field(default_factory=MetaHashes)
    niche: Optional[str] = None
    style_reason: Optional[str] = None
    style_overrides: Optional[Dict[str, Any]] = None
    producer: Optional[str] = None
    source_size: Optional[List[int]] = Field(default=None, min_length=2, max_length=2)


class EditDocumentV2(EditModel):
    """V2 edit contract: scene graph, tracks, transitions and audio cues.

    V1 surfaces a document carries over (``layout_segments``, ``captions``,
    ``matte_ranges``, ``hero_text``, ``fx``, ``sfx``) keep the V1 rules
    verbatim; V2 is a superset of V1 (§3.2). A V2 document must place its
    visuals with ``layout_segments`` or with visible video-track clips that
    cover ``[0, duration]``. V2-owned timestamps (tracks, scene nodes,
    transitions, audio cues and ``duration`` itself) must sit on the fps frame
    grid, so identical inputs render identical frames.

    Version dispatch happens in :func:`parse_edit_document` /
    :func:`validate_edit_document`: a document stamped 2.0.0 that uses a V2
    capability field (tracks/scene/transitions/audio_cues) is validated here;
    every other document keeps the frozen V1 contract, including its version
    pin. V2 is intentionally absent from ``EDIT_CONTRACTS`` so the frozen
    section 0.1 schema manifest stays unchanged.
    """

    style: Optional[Literal["p1", "p2", "p3", "hormozi", "clean", "karaoke", "text-behind"]] = None
    clip_id: str = Field(min_length=1)
    fps: int = Field(default=DEFAULT_FPS, ge=1, le=120)
    size: List[int] = Field(default_factory=lambda: list(PRODUCT_SIZE), min_length=2, max_length=2)
    duration: float = Field(gt=0, description="Seconds; must sit on the fps frame grid.")
    source: Source
    layout_segments: List[LayoutSegment] = Field(default_factory=list)
    tracks: List[Track] = Field(default_factory=list)
    scene: List[SceneNode] = Field(default_factory=list)
    transitions: List[Transition] = Field(default_factory=list)
    audio_cues: List[AudioCue] = Field(default_factory=list)
    captions: List[Caption] = Field(default_factory=list)
    matte_ranges: List[MatteRange] = Field(default_factory=list)
    hero_text: List[HeroText] = Field(default_factory=list)
    fx: List[Fx] = Field(default_factory=list)
    sfx: List[Sfx] = Field(default_factory=list)
    meta: MetaV2 = Field(default_factory=MetaV2)

    def hash(self) -> str:
        """Stable content hash of the normalised document (for render reuse)."""
        from .edit_hash import sha256_json

        return sha256_json(self.model_dump(mode="json"))

    def model_dump(self, *args, **kwargs):  # type: ignore[override]
        """Serialise without optional-null noise (see EditDocument.model_dump)."""
        kwargs.setdefault("exclude_none", True)
        return super().model_dump(*args, **kwargs)


# --------------------------------------------------------------------------- #
# Path formatting / pydantic error rewriting
# --------------------------------------------------------------------------- #


def child_path(path: str, key: str | int) -> str:
    """Append ``key`` to a JSON path, using bracket form for indexes."""
    if isinstance(key, int):
        return f"{path}[{key}]"
    if key and key[0].isalpha() and all(ch.isalnum() or ch == "_" for ch in key):
        return f"{path}.{key}"
    return f"{path}[{json.dumps(key)}]"


def _loc_path(loc: Sequence[Any]) -> str:
    path = "$"
    for part in loc:
        path = child_path(path, part)
    return path


def _show(value: Any, limit: int = 80) -> str:
    try:
        text = json.dumps(value, default=str, ensure_ascii=False)
    except Exception:  # pragma: no cover - defensive
        text = repr(value)
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


_NUMBER_LIMITS = {
    "greater_than": (">", "gt"),
    "greater_than_equal": (">=", "ge"),
    "less_than": ("<", "lt"),
    "less_than_equal": ("<=", "le"),
}


def _format_pydantic_error(error: Mapping[str, Any]) -> str:
    path = _loc_path(error.get("loc") or ())
    kind = str(error.get("type") or "")
    value = error.get("input")
    ctx = error.get("ctx") or {}

    if kind == "missing":
        return f"{path}: required field is missing"
    if kind == "extra_forbidden":
        key = (error.get("loc") or ["?"])[-1]
        return f"{path}: unknown field '{key}'"
    if kind in _NUMBER_LIMITS:
        symbol, key = _NUMBER_LIMITS[kind]
        limit = ctx.get(key, ctx.get("limit"))
        if limit is not None:
            rendered = f"{limit:g}" if isinstance(limit, (int, float)) else str(limit)
            return f"{path}: must be {symbol} {rendered} (got {_show(value)})"
    if kind == "string_too_short":
        return f"{path}: must be at least {ctx.get('min_length')} characters (got {len(value) if isinstance(value, str) else value})"
    if kind == "string_too_long":
        return f"{path}: must be at most {ctx.get('max_length')} characters (got {len(value) if isinstance(value, str) else value})"
    if kind == "string_pattern_mismatch":
        return f"{path}: must match pattern {ctx.get('pattern')} (got {_show(value)})"
    if kind in {"literal_error", "enum"}:
        return f"{path}: must be one of {ctx.get('expected')} (got {_show(value)})"
    if kind in {"too_short", "too_long"}:
        bound = ctx.get("min_length", ctx.get("max_length"))
        word = "at least" if kind == "too_short" else "at most"
        size = len(value) if isinstance(value, (list, tuple, str)) else value
        return f"{path}: must contain {word} {bound} items (got {size})"
    if kind.endswith("_type"):
        expected = kind[: -len("_type")].replace("_", "|")
        return f"{path}: must be of type {expected} (got {_type_name(value)})"
    if kind == "value_error":
        message = str(error.get("msg") or "").replace("Value error, ", "")
        return f"{path}: {message}" if message else f"{path}: invalid value"
    message = str(error.get("msg") or kind or "invalid value")
    return f"{path}: {message}"


def format_validation_error(error: ValidationError) -> list[str]:
    """Turn a pydantic ``ValidationError`` into path-precise strings."""
    messages: list[str] = []
    for item in error.errors():
        formatted = _format_pydantic_error(item)
        if formatted not in messages:
            messages.append(formatted)
    return messages


class EditValidationError(ValueError):
    """Raised by :func:`parse_edit_document`; carries repair-ready messages."""

    def __init__(self, errors: Sequence[str], *, source: str = "edit.json"):
        self.errors = list(errors)
        self.source = source
        joined = "\n".join(f"- {error}" for error in self.errors)
        super().__init__(f"{source} failed validation:\n{joined}")

    def as_feedback(self) -> str:
        return "\n".join(f"- {error}" for error in self.errors)


# --------------------------------------------------------------------------- #
# Semantic invariants (section 0.1)
# --------------------------------------------------------------------------- #


def _num(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _coverage_errors(doc: Mapping[str, Any], errors: list[str]) -> None:
    duration = _num(doc.get("duration"))
    segments = doc.get("layout_segments")
    if duration is None or not isinstance(segments, list) or not segments:
        return

    previous_end: Optional[float] = None
    for index, segment in enumerate(segments):
        if not isinstance(segment, Mapping):
            continue
        t0 = _num(segment.get("t0"))
        t1 = _num(segment.get("t1"))
        base = f"$.layout_segments[{index}]"
        if t0 is None or t1 is None:
            continue
        if t1 <= t0:
            errors.append(f"{base}.t1: must be greater than t0 ({t0:g}) (got {t1:g})")
        if t0 < -EPS or t1 > duration + EPS:
            errors.append(
                f"{base}: must be inside [0, {duration:g}] (got [{t0:g}, {t1:g}])"
            )
        if index == 0:
            if abs(t0) > EPS:
                errors.append(
                    f"{base}.t0: layout_segments must start at 0 (got {t0:g}); "
                    "layout_segments must cover the whole clip"
                )
        elif previous_end is not None:
            if t0 > previous_end + EPS:
                errors.append(
                    f"{base}.t0: {t0:g} leaves a gap after layout_segments[{index - 1}] "
                    f"which ends at {previous_end:g}; layout_segments must be gap-free"
                )
            elif t0 + EPS < previous_end:
                errors.append(
                    f"{base}.t0: {t0:g} overlaps layout_segments[{index - 1}] "
                    f"which ends at {previous_end:g}; layout_segments must not overlap"
                )
        previous_end = t1

    last_t1 = _num(segments[-1].get("t1")) if isinstance(segments[-1], Mapping) else None
    if last_t1 is not None and abs(last_t1 - duration) > EPS:
        errors.append(
            f"$.layout_segments[{len(segments) - 1}].t1: must equal duration "
            f"({duration:g}) (got {last_t1:g}); layout_segments must cover the whole clip"
        )


def _crop_errors(segment: Mapping[str, Any], index: int, errors: list[str]) -> None:
    base = f"$.layout_segments[{index}]"
    kind = segment.get("type")
    crops = segment.get("crops")
    if not isinstance(crops, list):
        return
    expected = {"single_face": 1, "stack_2": 2}.get(str(kind))
    if kind == "stack_n":
        minimum = 2 if segment.get("scene") else 3
        if not minimum <= len(crops) <= 9:
            errors.append(f"{base}.crops: stack_n needs {minimum} to 9 panels")
    if kind == "facecam_stack":
        # Agent 1 emits one tracked facecrop plus `scene`; legacy documents
        # emitted two crops (scene + corner overlay). Both are valid.
        if len(crops) not in (1, 2):
            errors.append(
                f"{base}.crops: facecam_stack needs 1 tracked crop plus a scene panel "
                f"(or 2 explicit panels); got {len(crops)}"
            )
    elif expected is not None and len(crops) != expected:
        errors.append(
            f"{base}.crops: {kind} needs exactly {expected} crop panel(s) in panel order "
            f"(got {len(crops)})"
        )
    if kind == "blur_fit" and len(crops) > 1:
        errors.append(f"{base}.crops: blur_fit needs at most 1 crop panel (got {len(crops)})")

    t0 = _num(segment.get("t0"))
    t1 = _num(segment.get("t1"))
    for crop_index, crop in enumerate(crops):
        if not isinstance(crop, Mapping):
            continue
        keyframes = crop.get("keyframes")
        if not isinstance(keyframes, list):
            continue
        last_t: Optional[float] = None
        for frame_index, frame in enumerate(keyframes):
            if not isinstance(frame, Mapping):
                continue
            frame_base = f"{base}.crops[{crop_index}].keyframes[{frame_index}]"
            x, y = _num(frame.get("x")), _num(frame.get("y"))
            w, h = _num(frame.get("w")), _num(frame.get("h"))
            t = _num(frame.get("t"))
            if None not in (x, y, w, h):
                if w <= 0:
                    errors.append(f"{frame_base}.w: must be > 0 (got {_show(frame.get('w'))})")
                if h <= 0:
                    errors.append(f"{frame_base}.h: must be > 0 (got {_show(frame.get('h'))})")
                if x + w > 1 + EPS:
                    errors.append(
                        f"{frame_base}: x + w must be <= 1 (got {x + w:g}); "
                        "keyframes are normalised source coordinates"
                    )
                if y + h > 1 + EPS:
                    errors.append(
                        f"{frame_base}: y + h must be <= 1 (got {y + h:g}); "
                        "keyframes are normalised source coordinates"
                    )
            if t is not None:
                if t0 is not None and t + EPS < t0:
                    errors.append(
                        f"{frame_base}.t: {t:g} is before the segment start ({t0:g})"
                    )
                if t1 is not None and t > t1 + EPS:
                    errors.append(
                        f"{frame_base}.t: {t:g} is after the segment end ({t1:g})"
                    )
                if last_t is not None and t <= last_t + EPS:
                    errors.append(
                        f"{frame_base}.t: keyframes must be strictly increasing "
                        f"(previous t is {last_t:g})"
                    )
                last_t = t


def _caption_errors(doc: Mapping[str, Any], errors: list[str]) -> None:
    duration = _num(doc.get("duration"))
    captions = doc.get("captions")
    if not isinstance(captions, list):
        return
    previous_end: Optional[float] = None
    for index, caption in enumerate(captions):
        if not isinstance(caption, Mapping):
            continue
        base = f"$.captions[{index}]"
        t0 = _num(caption.get("t0"))
        t1 = _num(caption.get("t1"))
        words = caption.get("words")
        if t0 is not None and t1 is not None:
            if t1 <= t0:
                errors.append(f"{base}.t1: must be greater than t0 ({t0:g}) (got {t1:g})")
            if t1 - t0 < 0.25 - EPS:
                errors.append(
                    f"{base}: caption must stay on screen >= 0.25s (got {t1 - t0:.3f}s)"
                )
            if duration is not None and t1 > duration + EPS:
                errors.append(f"{base}.t1: {t1:g} is past duration ({duration:g})")
            if previous_end is not None and t0 + EPS < previous_end:
                errors.append(
                    f"{base}.t0: {t0:g} overlaps captions[{index - 1}] which ends at "
                    f"{previous_end:g}; captions must not overlap"
                )
            previous_end = max(previous_end or t1, t1)

        word_count = len(words) if isinstance(words, list) else 0
        if isinstance(words, list):
            last_word_end: Optional[float] = None
            for word_index, word in enumerate(words):
                if not isinstance(word, Mapping):
                    continue
                word_base = f"{base}.words[{word_index}]"
                wt0, wt1 = _num(word.get("t0")), _num(word.get("t1"))
                if wt0 is not None and wt1 is not None and wt1 <= wt0:
                    errors.append(
                        f"{word_base}.t1: must be greater than t0 ({wt0:g}) (got {wt1:g})"
                    )
                if t0 is not None and wt0 is not None and wt0 + TIMING_EPS < t0:
                    errors.append(
                        f"{word_base}.t0: {wt0:g} starts before caption t0 ({t0:g})"
                    )
                if t1 is not None and wt1 is not None and wt1 > t1 + TIMING_EPS:
                    errors.append(
                        f"{word_base}.t1: {wt1:g} ends after caption t1 ({t1:g})"
                    )
                if last_word_end is not None and wt0 is not None and wt0 + EPS < last_word_end:
                    errors.append(
                        f"{word_base}.t0: words must be ordered by time "
                        f"(previous word ends at {last_word_end:g})"
                    )
                if wt1 is not None:
                    last_word_end = wt1

        emphasis = caption.get("emphasis")
        if isinstance(emphasis, list):
            seen: set[int] = set()
            for emphasis_index, value in enumerate(emphasis):
                emphasis_base = f"{base}.emphasis[{emphasis_index}]"
                if not _is_int(value):
                    errors.append(f"{emphasis_base}: must be an integer index (got {_show(value)})")
                    continue
                if value in seen:
                    errors.append(f"{emphasis_base}: {value} is duplicated")
                seen.add(value)
                if value < 0 or value >= word_count:
                    errors.append(
                        f"{emphasis_base}: {value} is not a valid word index "
                        f"(words has {word_count} item(s))"
                    )


def _text_behind_errors(doc: Mapping[str, Any], errors: list[str]) -> None:
    duration = _num(doc.get("duration"))
    segments = doc.get("layout_segments")
    heroes = doc.get("hero_text")
    mattes = doc.get("matte_ranges")

    def single_face_covers(t0: float, t1: float) -> bool:
        if not isinstance(segments, list):
            return False
        cursor = t0
        for segment in segments:
            if not isinstance(segment, Mapping) or segment.get("type") != "single_face":
                continue
            start, end = _num(segment.get("t0")), _num(segment.get("t1"))
            if start is None or end is None:
                continue
            if start <= cursor + EPS and end > cursor:
                cursor = min(t1, end)
                if cursor >= t1 - EPS:
                    return True
        return False

    if isinstance(mattes, list):
        previous_end: Optional[float] = None
        for index, matte in enumerate(mattes):
            if not isinstance(matte, Mapping):
                continue
            base = f"$.matte_ranges[{index}]"
            t0, t1 = _num(matte.get("t0")), _num(matte.get("t1"))
            if t0 is None or t1 is None:
                continue
            if t1 <= t0:
                errors.append(f"{base}.t1: must be greater than t0 ({t0:g}) (got {t1:g})")
            if duration is not None and t1 > duration + EPS:
                errors.append(f"{base}.t1: {t1:g} is past duration ({duration:g})")
            if previous_end is not None and t0 < previous_end - EPS:
                errors.append(f"{base}.t0: matte ranges must not overlap")
            previous_end = max(previous_end or t1, t1)
            if matte.get("enabled") and not single_face_covers(t0, t1):
                errors.append(f"{base}: enabled matte ranges require single_face layout coverage")
            qc = matte.get("qc")
            if matte.get("enabled") and isinstance(qc, Mapping) and not qc.get("accepted"):
                errors.append(f"{base}.qc.accepted: enabled matte range must pass QC")
            if matte.get("enabled") and not matte.get("cutout_path"):
                errors.append(f"{base}.cutout_path: enabled matte range needs an alpha cutout")

    if isinstance(heroes, list):
        previous_start: Optional[float] = None
        for index, hero in enumerate(heroes):
            if not isinstance(hero, Mapping):
                continue
            base = f"$.hero_text[{index}]"
            t0, t1 = _num(hero.get("t0")), _num(hero.get("t1"))
            word = str(hero.get("word") or "").strip()
            if len(word.split()) > 2:
                errors.append(f"{base}.word: hero text must contain one word (two maximum)")
            if t0 is None or t1 is None:
                continue
            if t1 <= t0:
                errors.append(f"{base}.t1: must be greater than t0 ({t0:g}) (got {t1:g})")
            if duration is not None and t1 > duration + EPS:
                errors.append(f"{base}.t1: {t1:g} is past duration ({duration:g})")
            if hero.get("enabled") and not single_face_covers(t0, t1):
                errors.append(f"{base}: enabled hero text requires single_face layout coverage")
            if previous_start is not None and t0 < previous_start - EPS:
                errors.append(f"{base}.t0: hero_text must be ordered by start time")
            previous_start = t0


def _fx_errors(doc: Mapping[str, Any], errors: list[str]) -> None:
    duration = _num(doc.get("duration"))
    fx = doc.get("fx")
    if not isinstance(fx, list):
        return
    intervals: list[tuple[float, float, int]] = []
    for index, effect in enumerate(fx):
        if not isinstance(effect, Mapping):
            continue
        base = f"$.fx[{index}]"
        start = _num(effect.get("t"))
        duration_s = _num(effect.get("dur"))
        kind = effect.get("type")
        seed = effect.get("seed")
        if start is not None and duration is not None and start > duration + EPS:
            errors.append(f"{base}.t: {start:g} is past duration ({duration:g})")
        if start is not None and duration_s is not None:
            end = start + duration_s
            if duration is not None and end > duration + 0.25:
                errors.append(
                    f"{base}: effect ends at {end:g}s, past duration ({duration:g})"
                )
            if kind == "shake" and start > 2.0 + EPS:
                errors.append(
                    f"{base}.t: shake is only allowed in the first 2s of the clip "
                    f"(got {start:g})"
                )
            for other_start, other_end, other_index in intervals:
                if start < other_end - EPS and other_start < end - EPS:
                    errors.append(
                        f"{base}: overlaps fx[{other_index}] on the same source transform; "
                        "heavy camera moves must not overlap"
                    )
                    break
            intervals.append((start, end, index))
        if kind == "shake" and (not _is_int(seed) or seed == 0):
            errors.append(
                f"{base}.seed: shake needs a non-zero integer seed (got {_show(seed)})"
            )


def _sfx_errors(doc: Mapping[str, Any], errors: list[str]) -> None:
    duration = _num(doc.get("duration"))
    sfx = doc.get("sfx")
    if not isinstance(sfx, list):
        return
    for index, cue in enumerate(sfx):
        if not isinstance(cue, Mapping):
            continue
        start = _num(cue.get("t"))
        if start is not None and duration is not None and start > duration + EPS:
            errors.append(f"$.sfx[{index}].t: {start:g} is past duration ({duration:g})")


def _size_errors(doc: Mapping[str, Any], errors: list[str]) -> None:
    size = doc.get("size")
    if isinstance(size, list) and len(size) == 2:
        if list(size) != list(PRODUCT_SIZE):
            errors.append(
                f"$.size: must be [{PRODUCT_SIZE[0]}, {PRODUCT_SIZE[1]}] "
                f"(got {_show(size)}); this product only renders 9:16 1080x1920"
            )


def _root_errors(doc: Mapping[str, Any], errors: list[str]) -> None:
    _size_errors(doc, errors)
    meta = doc.get("meta")
    if isinstance(meta, Mapping):
        version = meta.get("schema_version")
        if version is not None and version != EDIT_SCHEMA_VERSION:
            errors.append(
                f"$.meta.schema_version: must be '{EDIT_SCHEMA_VERSION}' "
                f"(got {_show(version)})"
            )


# --------------------------------------------------------------------------- #
# EditDocument V2 semantic invariants
# --------------------------------------------------------------------------- #


def _document_fps(doc: Mapping[str, Any]) -> int:
    fps = doc.get("fps")
    return fps if _is_int(fps) and fps >= 1 else DEFAULT_FPS


def _frame_grid_error(path: str, value: Any, fps: int) -> Optional[str]:
    """V2 determinism rule: every time must be an exact multiple of one frame."""
    number = _num(value)
    if number is None or fps <= 0:
        return None
    frames = number * fps
    if abs(frames - round(frames)) <= EPS:
        return None
    lower = math.floor(frames) / fps
    upper = math.ceil(frames) / fps
    return (
        f"{path}: {number:g} is not on the {fps}fps frame grid "
        f"(nearest frame boundaries: {lower:g}s, {upper:g}s); "
        "V2 times must be frame-aligned for deterministic rendering"
    )


def _append_grid_error(errors: list[str], path: str, value: Any, fps: int) -> None:
    message = _frame_grid_error(path, value, fps)
    if message is not None:
        errors.append(message)


def _v2_scene_errors(doc: Mapping[str, Any], errors: list[str]) -> set[str]:
    """Validate the scene graph; returns every node id (for clip references)."""
    duration = _num(doc.get("duration"))
    fps = _document_fps(doc)
    scene = doc.get("scene")
    node_ids: set[str] = set()
    if not isinstance(scene, list):
        return node_ids

    def visit(nodes: Sequence[Any], path: str) -> None:
        for index, node in enumerate(nodes):
            if not isinstance(node, Mapping):
                continue
            base = f"{path}[{index}]"
            node_id = node.get("id")
            if isinstance(node_id, str) and node_id:
                if node_id in node_ids:
                    errors.append(
                        f"{base}.id: '{node_id}' is duplicated; scene node ids must be unique"
                    )
                node_ids.add(node_id)
            t0, t1 = _num(node.get("t0")), _num(node.get("t1"))
            if t0 is not None and t1 is not None:
                if t1 <= t0:
                    errors.append(
                        f"{base}.t1: must be greater than t0 ({t0:g}) (got {t1:g})"
                    )
                if duration is not None and (t0 < -EPS or t1 > duration + EPS):
                    errors.append(
                        f"{base}: must be inside [0, {duration:g}] (got [{t0:g}, {t1:g}])"
                    )
            _append_grid_error(errors, f"{base}.t0", node.get("t0"), fps)
            _append_grid_error(errors, f"{base}.t1", node.get("t1"), fps)
            kind = node.get("kind")
            if kind == "text" and not str(node.get("text") or "").strip():
                errors.append(f"{base}: kind 'text' requires text")
            if kind in {"video", "image"} and not node.get("src"):
                errors.append(f"{base}: kind '{kind}' requires src")
            transform = node.get("transform")
            if isinstance(transform, Mapping):
                x, y = _num(transform.get("x")), _num(transform.get("y"))
                w, h = _num(transform.get("w")), _num(transform.get("h"))
                if None not in (x, y, w, h):
                    if x + w > 1 + EPS:
                        errors.append(
                            f"{base}.transform: x + w must be <= 1 (got {x + w:g}); "
                            "node transforms are normalised canvas coordinates"
                        )
                    if y + h > 1 + EPS:
                        errors.append(
                            f"{base}.transform: y + h must be <= 1 (got {y + h:g}); "
                            "node transforms are normalised canvas coordinates"
                        )
            children = node.get("children")
            if isinstance(children, list) and children:
                visit(children, f"{base}.children")

    visit(scene, "$.scene")
    return node_ids


def _v2_track_errors(
    doc: Mapping[str, Any], errors: list[str], node_ids: set[str]
) -> tuple[dict[str, str], list[tuple[float, float]]]:
    """Validate tracks; returns clip ids and the visible (video) coverage."""
    duration = _num(doc.get("duration"))
    fps = _document_fps(doc)
    tracks = doc.get("tracks")
    clip_ids: dict[str, str] = {}
    visible: list[tuple[float, float]] = []
    if not isinstance(tracks, list):
        return clip_ids, visible

    seen_tracks: set[str] = set()
    for index, track in enumerate(tracks):
        if not isinstance(track, Mapping):
            continue
        base = f"$.tracks[{index}]"
        track_id = track.get("id")
        if isinstance(track_id, str) and track_id:
            if track_id in seen_tracks:
                errors.append(
                    f"{base}.id: '{track_id}' is duplicated; track ids must be unique"
                )
            seen_tracks.add(track_id)
        kind = track.get("kind")
        clips = track.get("clips")
        if not isinstance(clips, list):
            continue
        previous_end: Optional[float] = None
        for clip_index, clip in enumerate(clips):
            if not isinstance(clip, Mapping):
                continue
            clip_base = f"{base}.clips[{clip_index}]"
            clip_id = clip.get("id")
            if isinstance(clip_id, str) and clip_id:
                if clip_id in clip_ids:
                    errors.append(
                        f"{clip_base}.id: '{clip_id}' is duplicated; clip ids must be unique"
                    )
                else:
                    clip_ids[clip_id] = clip_base
            t0, t1 = _num(clip.get("t0")), _num(clip.get("t1"))
            if t0 is not None and t1 is not None:
                if t1 <= t0:
                    errors.append(
                        f"{clip_base}.t1: must be greater than t0 ({t0:g}) (got {t1:g})"
                    )
                if duration is not None and (t0 < -EPS or t1 > duration + EPS):
                    errors.append(
                        f"{clip_base}: must be inside [0, {duration:g}] "
                        f"(got [{t0:g}, {t1:g}])"
                    )
                if previous_end is not None and t0 + EPS < previous_end:
                    errors.append(
                        f"{clip_base}.t0: {t0:g} overlaps {base}.clips[{clip_index - 1}] "
                        f"which ends at {previous_end:g}; clips on one track must not overlap"
                    )
                previous_end = t1 if previous_end is None else max(previous_end, t1)
            _append_grid_error(errors, f"{clip_base}.t0", clip.get("t0"), fps)
            _append_grid_error(errors, f"{clip_base}.t1", clip.get("t1"), fps)
            for ref_index, ref in enumerate(clip.get("node_ids") or []):
                if isinstance(ref, str) and ref and ref not in node_ids:
                    errors.append(
                        f"{clip_base}.node_ids[{ref_index}]: "
                        f"'{ref}' does not match any scene node id"
                    )
            if kind == "video" and not track.get("hidden") and t0 is not None and t1 is not None:
                visible.append((t0, t1))
    return clip_ids, visible


def _v2_coverage_errors(
    doc: Mapping[str, Any], visible: Sequence[tuple[float, float]], errors: list[str]
) -> None:
    """The visible timeline must be covered by layout_segments or video clips."""
    segments = doc.get("layout_segments")
    tracks = doc.get("tracks")
    has_segments = isinstance(segments, list) and bool(segments)
    has_tracks = isinstance(tracks, list) and bool(tracks)
    if not has_segments and not has_tracks:
        errors.append(
            "$.tracks: a V2 document needs layout_segments or tracks to place visuals"
        )
        return
    if has_segments:
        # layout_segments coverage is already checked by _coverage_errors.
        return
    duration = _num(doc.get("duration"))
    if duration is None:
        return
    cursor = 0.0
    for t0, t1 in sorted(visible):
        if t1 <= cursor + EPS:
            continue
        if t0 > cursor + EPS:
            errors.append(
                f"$.tracks: video clips leave a gap between {cursor:g} and {t0:g}; "
                f"visible video tracks must cover [0, {duration:g}] "
                "when layout_segments is empty"
            )
            return
        cursor = max(cursor, t1)
    if cursor < duration - EPS:
        errors.append(
            f"$.tracks: video clips end at {cursor:g}, before duration ({duration:g}); "
            f"visible video tracks must cover [0, {duration:g}] "
            "when layout_segments is empty"
        )


def _v2_transition_errors(
    doc: Mapping[str, Any], clip_ids: Mapping[str, str], errors: list[str]
) -> None:
    duration = _num(doc.get("duration"))
    fps = _document_fps(doc)
    transitions = doc.get("transitions")
    if not isinstance(transitions, list):
        return
    previous_t: Optional[float] = None
    previous_end: Optional[float] = None
    for index, transition in enumerate(transitions):
        if not isinstance(transition, Mapping):
            continue
        base = f"$.transitions[{index}]"
        kind = transition.get("type")
        t = _num(transition.get("t"))
        dur = _num(transition.get("dur"))
        _append_grid_error(errors, f"{base}.t", transition.get("t"), fps)
        _append_grid_error(errors, f"{base}.dur", transition.get("dur"), fps)
        if t is not None:
            if previous_t is not None and t + EPS < previous_t:
                errors.append(
                    f"{base}.t: transitions must be ordered by time "
                    f"(previous t is {previous_t:g})"
                )
            previous_t = t
            if duration is not None and (t < -EPS or t > duration + EPS):
                errors.append(f"{base}.t: must be inside [0, {duration:g}] (got {t:g})")
        if isinstance(kind, str) and dur is not None:
            if kind == "cut" and dur > EPS:
                errors.append(f"{base}.dur: cut transitions must have dur 0 (got {dur:g})")
            if kind != "cut" and dur <= EPS:
                errors.append(f"{base}.dur: {kind} transitions need a duration > 0 (got {dur:g})")
        if t is not None and dur is not None and dur > EPS:
            span_start, span_end = t - dur / 2.0, t + dur / 2.0
            if duration is not None and (span_start < -EPS or span_end > duration + EPS):
                errors.append(
                    f"{base}: span [{span_start:g}, {span_end:g}] is outside "
                    f"[0, {duration:g}]"
                )
            if previous_end is not None and span_start < previous_end - EPS:
                errors.append(
                    f"{base}: overlaps transitions[{index - 1}]; transitions must not overlap"
                )
            previous_end = span_end
        for side in ("before_id", "after_id"):
            ref = transition.get(side)
            if isinstance(ref, str) and ref and ref not in clip_ids:
                errors.append(f"{base}.{side}: '{ref}' does not match any track clip id")


def _v2_audio_errors(doc: Mapping[str, Any], errors: list[str]) -> None:
    duration = _num(doc.get("duration"))
    fps = _document_fps(doc)
    cues = doc.get("audio_cues")
    if not isinstance(cues, list):
        return
    seen_ids: set[str] = set()
    previous_t0: Optional[float] = None
    for index, cue in enumerate(cues):
        if not isinstance(cue, Mapping):
            continue
        base = f"$.audio_cues[{index}]"
        cue_id = cue.get("id")
        if isinstance(cue_id, str) and cue_id:
            if cue_id in seen_ids:
                errors.append(
                    f"{base}.id: '{cue_id}' is duplicated; audio cue ids must be unique"
                )
            seen_ids.add(cue_id)
        t0 = _num(cue.get("t0"))
        dur = _num(cue.get("dur"))
        _append_grid_error(errors, f"{base}.t0", cue.get("t0"), fps)
        _append_grid_error(errors, f"{base}.dur", cue.get("dur"), fps)
        if t0 is not None:
            if duration is not None and (t0 < -EPS or t0 > duration + EPS):
                errors.append(f"{base}.t0: must be inside [0, {duration:g}] (got {t0:g})")
            if previous_t0 is not None and t0 + EPS < previous_t0:
                errors.append(
                    f"{base}.t0: audio_cues must be ordered by start time "
                    f"(previous t0 is {previous_t0:g})"
                )
            previous_t0 = t0
        if t0 is not None and dur is not None and duration is not None and t0 + dur > duration + EPS:
            errors.append(f"{base}: cue ends at {t0 + dur:g}, past duration ({duration:g})")
        if dur is not None:
            fades = (_num(cue.get("fade_in")) or 0.0) + (_num(cue.get("fade_out")) or 0.0)
            if fades > dur + EPS:
                errors.append(
                    f"{base}: fade_in + fade_out ({fades:g}) must be <= dur ({dur:g})"
                )


def edit_v2_semantic_errors(doc: Mapping[str, Any]) -> list[str]:
    """Return path-precise invariant violations for an EditDocumentV2 mapping.

    Mirrors :func:`edit_semantic_errors` for the V2 contract: same ``$``-paths
    and first-occurrence ordering. Carried-over V1 surfaces reuse the V1
    arithmetic checks verbatim; V2-owned structures add unique-id, overlap,
    coverage, reference and frame-grid determinism checks.
    """
    errors: list[str] = []
    if not isinstance(doc, Mapping):
        return ["$: must be a JSON object"]
    _size_errors(doc, errors)
    _append_grid_error(errors, "$.duration", doc.get("duration"), _document_fps(doc))
    # Carried-over V1 surfaces keep the V1 arithmetic checks verbatim.
    _coverage_errors(doc, errors)
    segments = doc.get("layout_segments")
    if isinstance(segments, list):
        for index, segment in enumerate(segments):
            if isinstance(segment, Mapping):
                _crop_errors(segment, index, errors)
    _caption_errors(doc, errors)
    _text_behind_errors(doc, errors)
    _fx_errors(doc, errors)
    _sfx_errors(doc, errors)
    # V2-owned structures: scene graph, tracks, transitions, audio cues.
    node_ids = _v2_scene_errors(doc, errors)
    clip_ids, visible = _v2_track_errors(doc, errors, node_ids)
    _v2_coverage_errors(doc, visible, errors)
    _v2_transition_errors(doc, clip_ids, errors)
    _v2_audio_errors(doc, errors)
    # Preserve first occurrence order, drop duplicates.
    unique: list[str] = []
    for error in errors:
        if error not in unique:
            unique.append(error)
    return unique


def edit_semantic_errors(doc: Mapping[str, Any]) -> list[str]:
    """Return path-precise invariant violations for an EditDocument mapping."""
    errors: list[str] = []
    if not isinstance(doc, Mapping):
        return ["$: must be a JSON object"]
    _root_errors(doc, errors)
    _coverage_errors(doc, errors)
    segments = doc.get("layout_segments")
    if isinstance(segments, list):
        for index, segment in enumerate(segments):
            if isinstance(segment, Mapping):
                _crop_errors(segment, index, errors)
    _caption_errors(doc, errors)
    _text_behind_errors(doc, errors)
    _fx_errors(doc, errors)
    _sfx_errors(doc, errors)
    # Preserve first occurrence order, drop duplicates.
    unique: list[str] = []
    for error in errors:
        if error not in unique:
            unique.append(error)
    return unique


# --------------------------------------------------------------------------- #
# Public entry points
# --------------------------------------------------------------------------- #


def _edit_document_version(data: Any) -> str:
    """Read ``meta.schema_version``; anything unreadable means the V1 contract."""
    if isinstance(data, Mapping):
        meta = data.get("meta")
        if isinstance(meta, Mapping):
            version = meta.get("schema_version")
            if isinstance(version, str) and version.strip():
                return version
    return EDIT_SCHEMA_VERSION


_V2_ONLY_FIELDS = ("tracks", "scene", "transitions", "audio_cues")


def _document_validators(
    data: Any,
) -> tuple[type[EditModel], Callable[[Mapping[str, Any]], list[str]]]:
    """Pick the model + semantic checks matching a document's declared version.

    A document is V2 only when it is stamped ``meta.schema_version == '2.0.0'``
    *and* uses a V2 capability field; otherwise the frozen V1 version pin still
    applies (a V1-shaped document claiming 2.0.0 is rejected, as before).
    """
    if (
        isinstance(data, Mapping)
        and _edit_document_version(data) == EDIT_SCHEMA_VERSION_V2
        and any(field in data for field in _V2_ONLY_FIELDS)
    ):
        return EditDocumentV2, edit_v2_semantic_errors
    return EditDocument, edit_semantic_errors


def validate_edit_document(data: Any) -> list[str]:
    """Structural (pydantic/JSON Schema) + semantic validation errors.

    Accepts V1 and V2 documents and dispatches on ``meta.schema_version``.
    """
    model_cls, semantic_errors = _document_validators(data)
    try:
        model = model_cls.model_validate(data)
    except ValidationError as error:
        return format_validation_error(error)
    return semantic_errors(model.model_dump(mode="python"))


def parse_edit_document(
    data: Any, *, source: str = "edit.json"
) -> EditDocument | EditDocumentV2:
    """Validate and return an ``EditDocument`` (V1) or ``EditDocumentV2``.

    Raises :class:`EditValidationError`. The contract is picked by
    ``meta.schema_version`` plus the presence of a V2 capability field;
    everything else is treated as V1.
    """
    model_cls, semantic_errors = _document_validators(data)
    try:
        model = model_cls.model_validate(data)
    except ValidationError as error:
        raise EditValidationError(format_validation_error(error), source=source) from None
    semantic = semantic_errors(model.model_dump(mode="python"))
    if semantic:
        raise EditValidationError(semantic, source=source)
    return model


def _strip_fences(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else ""
        if cleaned.rstrip().endswith("```"):
            cleaned = cleaned.rstrip()[: -3]
    return cleaned.strip()


def parse_edit_json(text: str, *, source: str = "llm") -> EditDocument:
    """Parse a JSON (or fenced JSON) string and validate it."""
    cleaned = _strip_fences(text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as error:
        raise EditValidationError(
            [f"$: invalid JSON at {error.msg} (line {error.lineno}, col {error.colno})"],
            source=source,
        ) from None
    return parse_edit_document(data, source=source)


def load_edit_document(path: str | Path) -> EditDocument:
    file_path = Path(path)
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise EditValidationError(
            [f"$: invalid JSON at {error.msg} (line {error.lineno}, col {error.colno})"],
            source=str(file_path),
        ) from None
    return parse_edit_document(data, source=str(file_path))


def dump_edit_document(document: EditDocument | Mapping[str, Any], path: str | Path) -> Path:
    """Write the document atomically (temp file + rename)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = (
        document.model_dump(mode="json")
        if isinstance(document, EditModel)
        else dict(document)
    )
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    temporary.replace(target)
    return target


def edit_document_json_schema() -> Dict[str, Any]:
    """JSON Schema for the frozen contract (also written by ``schemas.compile``)."""
    schema = EditDocument.model_json_schema(mode="validation")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "EditDocument"
    schema["description"] = (
        "Frozen edit JSON read by the browser preview and the final render "
        "(docs/AGENTIC_EDIT.md section 0.1)."
    )
    return schema


def edit_document_v2_json_schema() -> Dict[str, Any]:
    """JSON Schema for the V2 contract (scene graph, tracks, transitions, audio)."""
    schema = EditDocumentV2.model_json_schema(mode="validation")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "EditDocumentV2"
    schema["description"] = (
        "V2 edit JSON: adds a scene graph, timeline tracks, transitions and "
        "audio cues with frame-aligned deterministic timing on top of the V1 "
        "contract. Dispatched by meta.schema_version == '2.0.0'."
    )
    return schema


__all__ = [
    "AUDIO_CUE_KINDS",
    "AudioCue",
    "AudioCueKind",
    "CAPTION_ANIMS",
    "Caption",
    "CaptionAnim",
    "CaptionWord",
    "Crop",
    "DEFAULT_FPS",
    "EASINGS",
    "EDIT_CONTRACTS",
    "EDIT_SCHEMA_VERSION",
    "EDIT_SCHEMA_VERSION_V2",
    "EasingName",
    "EditDocument",
    "EditDocumentV2",
    "EditModel",
    "HERO_ANIMS",
    "HeroAnim",
    "HeroText",
    "EditValidationError",
    "Fx",
    "FxType",
    "ID_PATTERN",
    "LAYOUT_TYPES",
    "LayoutSegment",
    "LayoutType",
    "MatteQC",
    "MatteRange",
    "Keyframe",
    "Meta",
    "MetaHashes",
    "MetaV2",
    "PRODUCT_SIZE",
    "SCENE_NODE_KINDS",
    "SceneNode",
    "SceneNodeKind",
    "Sfx",
    "Source",
    "TRACK_BANDS",
    "TRACK_KINDS",
    "TRANSITION_TYPES",
    "Track",
    "TrackBand",
    "TrackClip",
    "TrackKind",
    "Transition",
    "TransitionType",
    "Transform2D",
    "dump_edit_document",
    "edit_document_json_schema",
    "edit_document_v2_json_schema",
    "edit_semantic_errors",
    "edit_v2_semantic_errors",
    "format_validation_error",
    "load_edit_document",
    "parse_edit_document",
    "parse_edit_json",
    "validate_edit_document",
]
