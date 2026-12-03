"""CreativeContextPacket schema for the Phase 4 media understanding layer.

This module defines the deterministic, JSON-serializable contract between the
media-understanding builders (:mod:`backend.pipeline.media_understanding`) and
downstream creative direction / edit planning stages.

Every field is derived deterministically from transcript word timings, framing /
subject detection data, and audio / FFmpeg metadata.
"""

from __future__ import annotations

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

MEDIA_CONTEXT_SCHEMA_VERSION = "1.0.0"

BeatRole = Literal[
    "hook",
    "setup",
    "escalation",
    "reveal",
    "payoff",
    "rehook",
    "cta",
    "transition",
    "info",
]
EnergyLevel = Literal["low", "medium", "high"]
AudioCueKind = Literal[
    "peak",
    "steep_peak",
    "valley",
    "steep_valley",
    "beat",
    "onset",
]
SilenceKind = Literal["silence", "dramatic_pause", "valley"]
SafeTextZone = Literal["top", "bottom", "center", "left", "right"]


class _ContextModel(BaseModel):
    """Strict base model: unknown keys are rejected."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class MediaMetadata(_ContextModel):
    """Normalized video/audio container metadata (from FFmpeg / ffprobe or clip info)."""

    source_path: Optional[str] = None
    duration_s: float = Field(ge=0.0)
    fps: float = Field(default=30.0, gt=0.0)
    width: int = Field(default=1920, ge=0)
    height: int = Field(default=1080, ge=0)
    has_audio: bool = True
    sample_rate: Optional[int] = Field(default=None, ge=0)
    codec: Optional[str] = None


class SemanticBeat(_ContextModel):
    """One narrative / rhythmic beat grouped from transcript words."""

    beat_id: str = Field(min_length=1)
    t0: float = Field(ge=0.0)
    t1: float = Field(gt=0.0)
    role: BeatRole = "info"
    text: str = ""
    word_count: int = Field(default=0, ge=0)
    keywords: List[str] = Field(default_factory=list)
    energy_level: EnergyLevel = "medium"
    score: float = Field(default=0.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_time_order(self) -> "SemanticBeat":
        if self.t1 <= self.t0:
            raise ValueError(f"SemanticBeat {self.beat_id}: t1 ({self.t1}) must be > t0 ({self.t0})")
        return self


class HookPayoffSpan(_ContextModel):
    """Anchor span for either the opening hook or the closing/climax payoff."""

    t0: float = Field(ge=0.0)
    t1: float = Field(ge=0.0)
    text: str = ""
    strength: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str = ""

    @model_validator(mode="after")
    def _check_time_order(self) -> "HookPayoffSpan":
        if self.t1 < self.t0:
            raise ValueError(f"HookPayoffSpan: t1 ({self.t1}) must be >= t0 ({self.t0})")
        return self


class HookPayoffSummary(_ContextModel):
    """Hook-to-payoff narrative arc summary for the clip."""

    hook: Optional[HookPayoffSpan] = None
    payoff: Optional[HookPayoffSpan] = None
    has_valley_to_peak: bool = False
    arc_score: float = Field(default=0.0, ge=0.0, le=1.0)


class VisualSceneDescriptor(_ContextModel):
    """Visual scene / shot descriptor covering ``[t0, t1)``."""

    scene_id: str = Field(min_length=1)
    t0: float = Field(ge=0.0)
    t1: float = Field(gt=0.0)
    layout_type: str = "blur_fit"
    shot_index: int = Field(default=0, ge=0)
    subject_count: int = Field(default=0, ge=0)
    motion_intensity: float = Field(default=0.0, ge=0.0, le=1.0)
    brightness: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    contrast: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    dominant_colors: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_time_order(self) -> "VisualSceneDescriptor":
        if self.t1 <= self.t0:
            raise ValueError(
                f"VisualSceneDescriptor {self.scene_id}: t1 ({self.t1}) must be > t0 ({self.t0})"
            )
        return self


class AudioCuePoint(_ContextModel):
    """Point-in-time audio energy, onset, or beat cue."""

    t: float = Field(ge=0.0)
    kind: AudioCueKind
    energy: float = Field(default=0.0, ge=0.0)
    relative_to_mean: float = Field(default=1.0, ge=0.0)
    score: float = Field(default=0.0, ge=0.0)


class SilenceRegion(_ContextModel):
    """Low-energy or silent pause interval ``[t0, t1)``."""

    t0: float = Field(ge=0.0)
    t1: float = Field(gt=0.0)
    duration_s: float = Field(gt=0.0)
    depth: float = Field(default=0.0, ge=0.0, le=1.0)
    kind: SilenceKind = "silence"

    @model_validator(mode="after")
    def _check_time_order(self) -> "SilenceRegion":
        if self.t1 <= self.t0:
            raise ValueError(f"SilenceRegion: t1 ({self.t1}) must be > t0 ({self.t0})")
        return self


class AudioContext(_ContextModel):
    """Aggregated audio energy, silence, and rhythmic beat cues."""

    mean_energy: float = Field(default=0.0, ge=0.0)
    peak_energy: float = Field(default=0.0, ge=0.0)
    bpm: Optional[float] = Field(default=None, gt=0.0)
    cues: List[AudioCuePoint] = Field(default_factory=list)
    silences: List[SilenceRegion] = Field(default_factory=list)
    speech_ratio: float = Field(default=0.0, ge=0.0, le=1.0)


class FramingBox(_ContextModel):
    """Normalized ``[0..1]`` subject bounding / crop box at timestamp ``t``."""

    t: float = Field(ge=0.0)
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    w: float = Field(gt=0.0, le=1.0)
    h: float = Field(gt=0.0, le=1.0)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    label: str = "face"


class SubjectTrack(_ContextModel):
    """Tracked subject across time with framing boxes and safe caption placement."""

    track_id: int = Field(ge=0)
    label: str = "speaker"
    is_primary: bool = False
    t0: float = Field(ge=0.0)
    t1: float = Field(ge=0.0)
    boxes: List[FramingBox] = Field(default_factory=list)
    mean_box: Optional[FramingBox] = None
    safe_text_zone: SafeTextZone = "bottom"

    @model_validator(mode="after")
    def _check_time_order(self) -> "SubjectTrack":
        if self.t1 < self.t0:
            raise ValueError(
                f"SubjectTrack {self.track_id}: t1 ({self.t1}) must be >= t0 ({self.t0})"
            )
        return self


class CreativeContextPacket(_ContextModel):
    """Unified deterministic media-understanding packet for a clip."""

    schema_version: Literal["1.0.0"] = MEDIA_CONTEXT_SCHEMA_VERSION
    clip_id: str = Field(min_length=1)
    media: MediaMetadata
    semantic_beats: List[SemanticBeat] = Field(default_factory=list)
    hook_payoff: HookPayoffSummary = Field(default_factory=HookPayoffSummary)
    visual_scenes: List[VisualSceneDescriptor] = Field(default_factory=list)
    audio: AudioContext = Field(default_factory=AudioContext)
    subjects: List[SubjectTrack] = Field(default_factory=list)
    primary_subject_id: Optional[int] = Field(default=None, ge=0)
    transcript_text: str = ""
    word_count: int = Field(default=0, ge=0)
    summary_tags: List[str] = Field(default_factory=list)
    provenance: Dict[str, str] = Field(default_factory=dict)


__all__ = [
    "AudioContext",
    "AudioCueKind",
    "AudioCuePoint",
    "BeatRole",
    "CreativeContextPacket",
    "EnergyLevel",
    "FramingBox",
    "HookPayoffSpan",
    "HookPayoffSummary",
    "MEDIA_CONTEXT_SCHEMA_VERSION",
    "MediaMetadata",
    "SafeTextZone",
    "SemanticBeat",
    "SilenceKind",
    "SilenceRegion",
    "SubjectTrack",
    "VisualSceneDescriptor",
]
