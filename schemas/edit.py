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
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Literal, Mapping, Optional, Sequence

from pydantic import BaseModel, ConfigDict, Field, ValidationError

EDIT_SCHEMA_VERSION = "1.0.0"
PRODUCT_SIZE: tuple[int, int] = (1080, 1920)
DEFAULT_FPS = 30

LayoutType = Literal["single_face", "blur_fit", "stack_2", "facecam_stack"]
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

    panel: Literal["fit"] = Field(default="fit")
    position: Literal["top", "bottom"] = Field(default="top")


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
    fps: int = Field(default=DEFAULT_FPS, ge=1, le=240)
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


def _root_errors(doc: Mapping[str, Any], errors: list[str]) -> None:
    size = doc.get("size")
    if isinstance(size, list) and len(size) == 2:
        if list(size) != list(PRODUCT_SIZE):
            errors.append(
                f"$.size: must be [{PRODUCT_SIZE[0]}, {PRODUCT_SIZE[1]}] "
                f"(got {_show(size)}); this product only renders 9:16 1080x1920"
            )
    meta = doc.get("meta")
    if isinstance(meta, Mapping):
        version = meta.get("schema_version")
        if version is not None and version != EDIT_SCHEMA_VERSION:
            errors.append(
                f"$.meta.schema_version: must be '{EDIT_SCHEMA_VERSION}' "
                f"(got {_show(version)})"
            )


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


def validate_edit_document(data: Any) -> list[str]:
    """Structural (pydantic/JSON Schema) + semantic validation errors."""
    try:
        model = EditDocument.model_validate(data)
    except ValidationError as error:
        return format_validation_error(error)
    return edit_semantic_errors(model.model_dump(mode="python"))


def parse_edit_document(data: Any, *, source: str = "edit.json") -> EditDocument:
    """Validate and return ``EditDocument``; raises :class:`EditValidationError`."""
    try:
        model = EditDocument.model_validate(data)
    except ValidationError as error:
        raise EditValidationError(format_validation_error(error), source=source) from None
    semantic = edit_semantic_errors(model.model_dump(mode="python"))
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
        if isinstance(document, EditDocument)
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


__all__ = [
    "CAPTION_ANIMS",
    "Caption",
    "CaptionAnim",
    "CaptionWord",
    "Crop",
    "DEFAULT_FPS",
    "EDIT_CONTRACTS",
    "EDIT_SCHEMA_VERSION",
    "EditDocument",
    "EditModel",
    "HERO_ANIMS",
    "HeroAnim",
    "HeroText",
    "EditValidationError",
    "Fx",
    "FxType",
    "LAYOUT_TYPES",
    "LayoutSegment",
    "LayoutType",
    "MatteQC",
    "MatteRange",
    "Keyframe",
    "Meta",
    "MetaHashes",
    "PRODUCT_SIZE",
    "Sfx",
    "Source",
    "dump_edit_document",
    "edit_document_json_schema",
    "edit_semantic_errors",
    "format_validation_error",
    "load_edit_document",
    "parse_edit_document",
    "parse_edit_json",
    "validate_edit_document",
]
