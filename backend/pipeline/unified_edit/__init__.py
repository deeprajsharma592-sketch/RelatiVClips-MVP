"""RelatiV Unified Creative Director engine (Phases 1–4).

Provides:
  - Renderer-agnostic UnifiedTimeline schema, 4 ArtDirectionLock presets, 6 composable primitives
  - Streaming Python/FFmpeg compositor + bundled static OFL fonts + SSIM parity lock + audio polish
  - Phase 3 Unified Creative Director (DeepSeek v4.1 Flash 1214 default)
  - 3-scope editable/resettable CreatorMemory
  - Reversible EditSessionState (scene locks, visual swap, alternate-take restore, undo/redo, explicit export)
  - Full unit-economics ExportCostLedger & Deterministic Technical QA Gate
"""
from .cost_ledger import ExportCostLedger
from .director import (
    DEFAULT_PLANNER_MODEL,
    DirectorAuthRequiredError,
    DirectorBrief,
    DirectorPlanResult,
    SampledFramesSummary,
    UnifiedDirectorConfig,
    extract_sampled_frame_summary,
    plan_scene_revision,
    plan_unified_edit,
)
from .editorial_principles import (
    EDITORIAL_PRINCIPLES,
    EditorialPrinciple,
    select_relevant_principles,
)
from .memory import (
    CreatorMemory,
    record_correction,
    reset_memory,
    resolve_effective_preferences,
    set_preference,
    set_private_signal_consent,
)
from .qa_gate import QAReport, run_deterministic_qa
from .revisions import ApprovalRequiredError, EditSessionState, SceneLockedError, TimelineVersion
from .semantic_vision import (
    SemanticFrameObservation,
    SemanticVisionSummary,
    extract_semantic_frame_observations,
)
from .story_plan import (
    StoryPlan,
    build_offline_story_plan,
    build_story_transcript_context,
    compute_adaptive_speaker_target,
)
from .schema import (
    ART_DIRECTION_PRESETS,
    SCHEMA_VERSION,
    ArtDirectionLock,
    AssetRef,
    CameraSegment,
    CaptionBeat,
    PacingSettings,
    Palette,
    Scene,
    TextureSettings,
    Typography,
    UnifiedTimeline,
    load_timeline_file,
    timeline_from_dict,
    timeline_to_dict,
    validate_timeline,
)

__all__ = [
    "ART_DIRECTION_PRESETS",
    "ApprovalRequiredError",
    "ArtDirectionLock",
    "AssetRef",
    "CameraSegment",
    "CaptionBeat",
    "CreatorMemory",
    "DEFAULT_PLANNER_MODEL",
    "DirectorAuthRequiredError",
    "DirectorBrief",
    "DirectorPlanResult",
    "EditSessionState",
    "ExportCostLedger",
    "PacingSettings",
    "Palette",
    "QAReport",
    "SCHEMA_VERSION",
    "SampledFramesSummary",
    "Scene",
    "SceneLockedError",
    "TextureSettings",
    "TimelineVersion",
    "Typography",
    "UnifiedDirectorConfig",
    "UnifiedTimeline",
    "extract_sampled_frame_summary",
    "load_timeline_file",
    "plan_scene_revision",
    "plan_unified_edit",
    "record_correction",
    "reset_memory",
    "resolve_effective_preferences",
    "run_deterministic_qa",
    "set_preference",
    "set_private_signal_consent",
    "timeline_from_dict",
    "timeline_to_dict",
    "validate_timeline",
]
