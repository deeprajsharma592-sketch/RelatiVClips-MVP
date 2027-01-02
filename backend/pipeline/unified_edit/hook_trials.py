"""Step 13 — Multi-take alternative opening hook trial exporter for Unified Edit.

Exports 2–3 distinct alternative opening hook MP4s using actual preserved alternate
takes for ONE explicitly approved multi-take talking-head session while preserving:
  - exact body timing (frame-quantized body start, scenes, captions, underlines, words,
    camera tracks, and protected moments shifted uniformly by exact delta),
  - locked scenes (locked body scenes remain untouched; locked opening/straddling scenes
    fail closed with SceneLockedError),
  - audio locks (frame-locked container-PTS assembly, matching stream presence, locked
    body SFX cues shifted by exact delta including whoosh lead times, A/V sync <= 50ms,
    and decoded body PCM correlation verification),
  - owner/source trust invariants (strictly validated local files inside allowed roots),
  - explicit session approval without mutating the approved EditSessionState or baseline
    export artifact.

Pure Python stdlib + Pillow + existing unified_edit & narrative_cut modules.
Zero external network, LLM, or paid API calls.
"""
from __future__ import annotations

import array
from copy import deepcopy
from dataclasses import asdict, dataclass, field
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

try:
    import numpy as _np
except ImportError:  # pragma: no cover - stdlib fallback handles audio checks
    _np = None  # type: ignore[assignment]

from ..narrative_cut import CutSpan, SourceCutMap, assemble_narrative_cut, probe_media_geometry
from .audio_polish import (
    AudioMixPlan,
    DEFAULT_BED_GAIN_DB,
    MIN_CUE_SPACING_SEC,
    SIGNOFF_TAIL_SEC,
    SfxCue,
    _candidate_cue_for_scene,
    _is_blocked_signoff_or_tail,
    _signoff_caption_windows,
    apply_audio_polish,
    derive_audio_plan,
    probe_media,
)
from .compositor import probe_video, render_unified_timeline, verify_render
from .qa_gate import MAX_AV_SYNC_DELTA_MS, QAReport, run_deterministic_qa
from .revisions import (
    ApprovalRequiredError,
    EditSessionState,
    SceneLockedError,
    _captions_from_words,
    _remap_time,
)
from .schema import Scene, UnifiedTimeline, timeline_from_dict, timeline_to_dict

MIN_HOOK_TRIALS = 2
MAX_HOOK_TRIALS = 3
MIN_HOOK_DURATION_SEC = 0.25
MAX_HOOK_DURATION_SEC = 30.0
MAX_BODY_TIMING_DRIFT_SEC = 0.002
MAX_BODY_AUDIO_LAG_MS = 30.0
MIN_BODY_AUDIO_CORR_UNPOLISHED = 0.95
MIN_BODY_AUDIO_CORR_POLISHED = 0.90
_DEFAULT_SAMPLE_RATE = 8000
_SAFE_TOKEN_RE = re.compile(r"[^A-Za-z0-9_-]+")


class HookTrialError(ValueError):
    """Base error for opening hook trial validation and export failures."""


class HookTrialValidationError(HookTrialError):
    """Raised when session state, hook selection, timing, or media fails validation."""


class InsufficientAlternateTakesError(HookTrialValidationError):
    """Raised when fewer than 2 distinct real alternate opening takes exist."""


class UntrustedHookSourceError(PermissionError):
    """Raised when an alternate take or raw source path fails trust/root checks."""


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HookTakeSpec:
    """Explicit creator selection of one alternate opening hook take."""

    alternate_source_id: str
    label: Optional[str] = None
    source_start: Optional[float] = None
    source_end: Optional[float] = None


@dataclass(frozen=True)
class HookCandidate:
    """Sanitized alternate opening take candidate derived from session.alternate_takes."""

    take_id: str
    source_id: str
    span_id: Optional[str]
    source_start: float
    source_end: float
    duration: float
    text: str
    reason: str
    word_count: int
    eligible: bool
    ineligible_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BodyTimingLockReport:
    """Deterministic verification that body timing & locked body scenes stayed intact."""

    passed: bool
    baseline_body_start_sec: float
    trial_body_start_sec: float
    baseline_body_duration_sec: float
    trial_body_duration_sec: float
    delta_from_baseline_sec: float
    body_scene_count: int
    body_scene_offsets_preserved: bool
    body_caption_count: int
    body_caption_offsets_preserved: bool
    body_word_count: int
    body_word_offsets_preserved: bool
    body_camera_offsets_preserved: bool
    locked_body_scene_ids: tuple[str, ...]
    locked_body_scenes_untouched: bool
    straddling_scene_ids: tuple[str, ...]
    issues: tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["locked_body_scene_ids"] = list(self.locked_body_scene_ids)
        d["straddling_scene_ids"] = list(self.straddling_scene_ids)
        d["issues"] = list(self.issues)
        return d


@dataclass(frozen=True)
class AudioLockReport:
    """Audio stream continuity, SFX offset lock, A/V sync, and body PCM lock report."""

    passed: bool
    expected_has_audio: bool
    actual_has_audio: bool
    av_sync_delta_ms: float
    body_sfx_expected_count: int
    body_sfx_preserved: bool
    body_audio_corr: Optional[float]
    body_audio_lag_ms: Optional[float]
    body_audio_checked: bool
    body_audio_reference: Optional[str]
    polish_audio: bool
    issues: tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["issues"] = list(self.issues)
        return d


@dataclass(frozen=True)
class HookTrialPlan:
    """In-memory execution plan for one alternative opening hook trial."""

    trial_id: str
    slot_index: int
    label: str
    alternate_source_id: str
    source_path: str
    source_start: float
    source_end: float
    base_hook_frames: int
    hook_frames: int
    body_frames: int
    base_hook_duration_sec: float
    hook_duration_sec: float
    body_duration_sec: float
    delta_sec: float
    timeline: UnifiedTimeline
    source_map: Dict[str, Any]
    source_map_hash: str
    audio_plan: AudioMixPlan
    baseline_body_cues: tuple[SfxCue, ...]
    boundary_transition_style: str
    straddling_scene_ids: tuple[str, ...]
    locked_body_scene_ids: tuple[str, ...]
    body_timing_lock: BodyTimingLockReport
    expect_audio: bool
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class HookTrialExportItem:
    """Rendered output and full verification evidence for one hook trial variant."""

    trial_id: str
    slot_index: int
    label: str
    alternate_source_id: str
    output_path: Path
    contact_sheet_path: Optional[Path]
    source_map_hash: str
    hook_frames: int
    body_frames: int
    total_frames: int
    hook_duration_sec: float
    body_duration_sec: float
    total_duration_sec: float
    delta_from_baseline_sec: float
    width: int
    height: int
    boundary_transition_style: str
    body_timing_lock: BodyTimingLockReport
    audio_lock: AudioLockReport
    qa_report: QAReport
    font_manifest: Dict[str, Dict[str, str]] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    elapsed_sec: float = 0.0
    ok: bool = False
    issues: tuple[str, ...] = ()


@dataclass(frozen=True)
class HookTrialPackResult:
    """Aggregated outcome for one pack of 2–3 alternative opening hook exports."""

    ok: bool
    pack_id: str
    session_id: str
    approved_version_id: str
    approved_timeline_hash: str
    baseline_source_map_hash: str
    opening_span_id: str
    baseline_opening_source_id: str
    baseline_opening_duration_sec: float
    body_span_count: int
    body_duration_sec: float
    polish_audio: bool
    enable_bed: bool
    trials: tuple[HookTrialExportItem, ...]
    omitted_alternate_source_ids: tuple[str, ...]
    baseline_audio_checked: bool
    elapsed_sec: float
    issues: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _resolve_binary(name: str, env_var: str) -> str:
    override = os.getenv(env_var, "").strip()
    if override:
        return override
    return shutil.which(name) or name


def _source_map_hash(source_map: Mapping[str, Any]) -> str:
    payload = [
        {
            "span_id": sp.get("span_id"),
            "source_id": sp.get("source_id"),
            "source_start": round(float(sp.get("source_start", 0.0)), 4),
            "source_end": round(float(sp.get("source_end", 0.0)), 4),
        }
        for sp in (source_map.get("spans") or [])
    ]
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:12]


def _safe_token(raw: str, max_len: int = 24) -> str:
    cleaned = _SAFE_TOKEN_RE.sub("_", str(raw or "").strip()).strip("_-")
    if not cleaned:
        cleaned = "alt"
    return cleaned[:max_len]


def _validate_local_file(
    raw_path: str,
    *,
    allowed_roots: Optional[Sequence[str | Path]] = None,
    label: str = "media",
) -> Path:
    text = str(raw_path or "").strip()
    if not text or "://" in text:
        raise UntrustedHookSourceError(f"Only local validated files are allowed for {label}.")
    p = Path(text)
    if not p.exists():
        raise UntrustedHookSourceError(f"Missing {label} file.")
    resolved = p.resolve(strict=True)
    if not resolved.is_file() or resolved.stat().st_size <= 0:
        raise UntrustedHookSourceError(f"Invalid or empty {label} file.")
    if allowed_roots is not None:
        roots = [Path(r).resolve() for r in allowed_roots if str(r).strip()]
        if not roots or not any(resolved.is_relative_to(r) for r in roots):
            raise UntrustedHookSourceError(f"{label} resides outside trusted owner roots.")
    return resolved


def make_hook_trial_pack_id(
    *,
    approved_version_id: str,
    approved_timeline_hash: str,
    specs: Sequence[HookTakeSpec],
    polish_audio: bool,
    enable_bed: bool,
) -> str:
    """Deterministic safe ID binding pack to exact approval hash, variants, and audio mode."""
    payload = {
        "approved_version_id": approved_version_id,
        "approved_timeline_hash": approved_timeline_hash,
        "variants": [
            {
                "alternate_source_id": s.alternate_source_id,
                "source_start": None if s.source_start is None else round(float(s.source_start), 4),
                "source_end": None if s.source_end is None else round(float(s.source_end), 4),
                "label": (s.label or "").strip(),
            }
            for s in specs
        ],
        "polish_audio": bool(polish_audio),
        "enable_bed": bool(enable_bed),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:12]
    return f"htp_{digest}"


def _window_key(source_id: str, start: float, end: float) -> Tuple[str, int, int]:
    return (str(source_id), int(round(start * 1000)), int(round(end * 1000)))


def _same_opening_window(
    opening_span: Mapping[str, Any],
    alt_source_id: str,
    alt_start: float,
    alt_end: float,
) -> bool:
    if str(opening_span.get("source_id") or "") != str(alt_source_id):
        return False
    b0 = float(opening_span.get("source_start", 0.0))
    b1 = float(opening_span.get("source_end", 0.0))
    return abs(alt_start - b0) <= 0.05 and abs(alt_end - b1) <= 0.05


def _quantize_frames(duration_sec: float, fps: int) -> int:
    return max(1, int(round(float(duration_sec) * int(fps))))


def _effective_take_bounds(
    alt_rec: Mapping[str, Any],
    spec: Optional[HookTakeSpec] = None,
) -> Tuple[float, float]:
    s_raw = (
        spec.source_start
        if (spec is not None and spec.source_start is not None)
        else alt_rec.get("source_start", 0.0)
    )
    e_raw = (
        spec.source_end
        if (spec is not None and spec.source_end is not None)
        else alt_rec.get("source_end")
    )
    try:
        s0 = float(s_raw)
    except (TypeError, ValueError) as exc:
        raise HookTrialValidationError(f"Invalid source_start for alternate take {alt_rec.get('source_id')!r}") from exc
    if e_raw is None:
        wlist = alt_rec.get("words") or []
        if wlist:
            e_raw = float(wlist[-1].get("end", wlist[-1].get("source_end", s0 + 1.0))) + 0.12
        elif alt_rec.get("duration") is not None:
            e_raw = s0 + float(alt_rec["duration"])
        else:
            raise HookTrialValidationError(
                f"Alternate take {alt_rec.get('source_id')!r} is missing source_end/duration."
            )
    try:
        s1 = float(e_raw)
    except (TypeError, ValueError) as exc:
        raise HookTrialValidationError(f"Invalid source_end for alternate take {alt_rec.get('source_id')!r}") from exc
    if not (math.isfinite(s0) and math.isfinite(s1)) or s0 < 0.0 or s1 <= s0:
        raise HookTrialValidationError(
            f"Invalid take bounds [{s0}, {s1}] for alternate take {alt_rec.get('source_id')!r}."
        )
    return s0, s1


# ---------------------------------------------------------------------------
# Approval, Eligibility & Candidate Discovery
# ---------------------------------------------------------------------------


def validate_approved_multitake_session(
    session: EditSessionState,
    *,
    approved_version_id: Optional[str] = None,
    approved_timeline_hash: Optional[str] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], float, float]:
    """Enforce explicit current-version approval + valid multi-span (hook + body) topology."""
    cur = session.current_version
    if session.approved_version_id is None or session.approved_version_id != cur.version_id:
        raise ApprovalRequiredError(
            f"Session version {cur.version_id!r} must be explicitly approved before exporting hook trials "
            f"(approved={session.approved_version_id!r})."
        )
    if approved_version_id is not None and approved_version_id != cur.version_id:
        raise ApprovalRequiredError(
            f"Requested approved_version_id {approved_version_id!r} does not match current approved "
            f"version {cur.version_id!r}."
        )
    if approved_timeline_hash is not None and approved_timeline_hash != cur.timeline_hash:
        raise HookTrialValidationError(
            f"Timeline/source_map hash mismatch: expected {cur.timeline_hash!r}, got {approved_timeline_hash!r}."
        )

    spans = list((cur.source_map or {}).get("spans") or [])
    if len(spans) < 2:
        raise HookTrialValidationError(
            "Hook trials require a multi-take session with a distinct opening hook span and at least one body span."
        )

    opening = deepcopy(dict(spans[0]))
    body = [deepcopy(dict(sp)) for sp in spans[1:]]
    open_start = float(opening.get("cut_start", 0.0))
    open_end = float(
        opening.get(
            "cut_end",
            open_start + max(0.0, float(opening["source_end"]) - float(opening["source_start"])),
        )
    )
    if abs(open_start) > 0.05 or open_end <= open_start:
        raise HookTrialValidationError(
            f"Opening span must start at 0.0s with positive duration (got {open_start}..{open_end})."
        )

    prev_end = open_end
    for idx, sp in enumerate(body, start=1):
        cs = float(sp.get("cut_start", prev_end))
        ce = float(sp.get("cut_end", cs + max(0.0, float(sp["source_end"]) - float(sp["source_start"]))))
        if abs(cs - prev_end) > 0.08 or ce <= cs:
            raise HookTrialValidationError(
                f"Body span[{idx}] ({sp.get('span_id')}) is not contiguous with prior span ({cs} vs {prev_end})."
            )
        prev_end = ce

    body_dur = max(0.0, prev_end - open_end)
    if body_dur <= 0.05:
        raise HookTrialValidationError("Locked body duration must be positive.")

    return opening, body, open_end, body_dur


def list_hook_candidates(
    session: EditSessionState,
    *,
    validated_raw_sources: Mapping[str, str],
    allowed_roots: Optional[Sequence[str | Path]] = None,
    probe_audio: bool = False,
) -> Tuple[List[HookCandidate], List[HookCandidate]]:
    """List preserved alternate takes and determine which are eligible opening hook variants."""
    cur = session.current_version
    spans = list((cur.source_map or {}).get("spans") or [])
    opening = spans[0] if spans else None
    opening_span_id = str((opening or {}).get("span_id") or "")

    expect_audio: Optional[bool] = None
    if probe_audio and opening is not None:
        open_sid = str(opening.get("source_id") or "")
        open_path = validated_raw_sources.get(open_sid) or ""
        if open_path:
            try:
                resolved_open = _validate_local_file(open_path, allowed_roots=allowed_roots, label="opening_source")
                expect_audio = probe_media(resolved_open).has_audio
            except (UntrustedHookSourceError, RuntimeError, subprocess.SubprocessError, OSError):
                expect_audio = None

    eligible: List[HookCandidate] = []
    all_cands: List[HookCandidate] = []
    seen_windows: Set[Tuple[str, int, int]] = set()
    seen_sources: Set[str] = set()

    for idx, alt in enumerate(session.alternate_takes or []):
        sid = str(alt.get("source_id") or "").strip()
        take_id = str(alt.get("take_id") or f"alt_{_safe_token(sid)}_{idx + 1}")
        alt_span_id = alt.get("span_id")
        alt_span_str = str(alt_span_id) if alt_span_id else None
        text = str(alt.get("text") or "").strip()
        reason = str(alt.get("reason") or "alternate_take")
        word_count = len(alt.get("words") or [])
        ineligible_reason: Optional[str] = None

        try:
            s0, s1 = _effective_take_bounds(alt)
        except HookTrialValidationError:
            s0, s1 = 0.0, 0.0
            ineligible_reason = "invalid_bounds"
        dur = max(0.0, s1 - s0)

        if not sid:
            ineligible_reason = ineligible_reason or "missing_source_id"
        elif opening is None or len(spans) < 2:
            ineligible_reason = ineligible_reason or "not_multi_span_session"
        elif alt_span_str and opening_span_id and alt_span_str != opening_span_id:
            ineligible_reason = ineligible_reason or "bound_to_body_span"
        elif opening is not None and _same_opening_window(opening, sid, s0, s1):
            ineligible_reason = ineligible_reason or "matches_approved_opening"
        elif dur < MIN_HOOK_DURATION_SEC:
            ineligible_reason = ineligible_reason or "hook_too_short"
        elif dur > MAX_HOOK_DURATION_SEC:
            ineligible_reason = ineligible_reason or "hook_too_long"
        elif _window_key(sid, s0, s1) in seen_windows or sid in seen_sources:
            ineligible_reason = ineligible_reason or "duplicate_alternate_take"
        else:
            raw_path = validated_raw_sources.get(sid) or ""
            if not raw_path:
                ineligible_reason = "source_not_validated_for_owner"
            else:
                try:
                    resolved = _validate_local_file(
                        raw_path, allowed_roots=allowed_roots, label=f"alternate_take:{sid}"
                    )
                    if probe_audio:
                        mp = probe_media(resolved)
                        if mp.video_duration > 0.0 and s1 > mp.video_duration + 0.08:
                            ineligible_reason = "bounds_exceed_source_duration"
                        elif expect_audio is True and not mp.has_audio:
                            ineligible_reason = "missing_audio_stream"
                        elif expect_audio is False and mp.has_audio:
                            ineligible_reason = "unexpected_audio_stream"
                except (UntrustedHookSourceError, RuntimeError, subprocess.SubprocessError, OSError):
                    ineligible_reason = "source_file_unavailable"

        is_ok = ineligible_reason is None
        if is_ok:
            seen_windows.add(_window_key(sid, s0, s1))
            seen_sources.add(sid)

        cand = HookCandidate(
            take_id=take_id,
            source_id=sid,
            span_id=alt_span_str,
            source_start=round(s0, 4),
            source_end=round(s1, 4),
            duration=round(dur, 4),
            text=text,
            reason=reason,
            word_count=word_count,
            eligible=is_ok,
            ineligible_reason=ineligible_reason,
        )
        all_cands.append(cand)
        if is_ok:
            eligible.append(cand)

    return eligible, all_cands


# ---------------------------------------------------------------------------
# Audio Plan Locking (Body SFX Cues Preserved Verbatim at Shifted Offsets)
# ---------------------------------------------------------------------------


def derive_hook_trial_audio_plan(
    baseline_tl: UnifiedTimeline,
    trial_tl: UnifiedTimeline,
    *,
    body_scene_ids: Set[str],
    delta_sec: float,
    enable_bed: bool = False,
    max_cues: int = 12,
) -> Tuple[AudioMixPlan, tuple[SfxCue, ...]]:
    """Lock all baseline body SFX cues (shifted by exact delta_sec) and add non-colliding hook cues."""
    base_plan = derive_audio_plan(baseline_tl, enable_bed=enable_bed, max_cues=max_cues)
    locked_body_cues: List[SfxCue] = []
    for cue in base_plan.cues:
        cue_scene_id = cue.reason.split(":", 1)[0]
        if cue_scene_id in body_scene_ids:
            shifted_at = max(0.0, round(cue.at_sec + delta_sec, 4))
            if shifted_at < max(0.0, float(trial_tl.duration) - SIGNOFF_TAIL_SEC):
                locked_body_cues.append(
                    SfxCue(
                        at_sec=shifted_at,
                        kind=cue.kind,
                        gain_db=cue.gain_db,
                        reason=cue.reason,
                    )
                )

    first_body_cue_at = locked_body_cues[0].at_sec if locked_body_cues else None
    signoff_windows = _signoff_caption_windows(trial_tl.captions)
    hook_cues: List[SfxCue] = []
    for sc in sorted(trial_tl.scenes, key=lambda s: (s.start, s.end)):
        if sc.id in body_scene_ids:
            continue
        cand = _candidate_cue_for_scene(sc)
        if cand is None:
            continue
        if _is_blocked_signoff_or_tail(cand.at_sec, sc, float(trial_tl.duration), signoff_windows):
            continue
        # Never allow a hook cue to suppress or collide with the first locked body cue.
        if first_body_cue_at is not None and (first_body_cue_at - cand.at_sec) < (MIN_CUE_SPACING_SEC - 1e-6):
            continue
        if hook_cues and (cand.at_sec - hook_cues[-1].at_sec) < (MIN_CUE_SPACING_SEC - 1e-6):
            continue
        hook_cues.append(cand)

    # Cap only excess hook cues so locked body cues are never dropped.
    remaining_hook_budget = max(0, max_cues - len(locked_body_cues))
    if len(hook_cues) > remaining_hook_budget:
        hook_cues = hook_cues[:remaining_hook_budget]

    combined = tuple(sorted(hook_cues + locked_body_cues, key=lambda c: (c.at_sec, c.reason)))
    plan = AudioMixPlan(
        dialogue_cleanup=base_plan.dialogue_cleanup,
        highpass_hz=base_plan.highpass_hz,
        normalize_dialogue=base_plan.normalize_dialogue,
        cues=combined,
        enable_bed=enable_bed,
        bed_gain_db=DEFAULT_BED_GAIN_DB,
    )
    return plan, tuple(locked_body_cues)


# ---------------------------------------------------------------------------
# Body Timing Verification
# ---------------------------------------------------------------------------


def _shift_optional_time(val: Any, delta: float) -> Optional[float]:
    if val is None:
        return None
    return round(max(0.0, float(val) + delta), 3)


def verify_body_timing_lock(
    *,
    baseline_tl_dict: Mapping[str, Any],
    trial_tl_dict: Mapping[str, Any],
    baseline_source_map: Mapping[str, Any],
    trial_source_map: Mapping[str, Any],
    opening_span_id: str,
    old_body_start: float,
    new_body_start: float,
    locked_body_scene_ids: Sequence[str],
    straddling_scene_ids: Sequence[str],
) -> BodyTimingLockReport:
    """Strictly verify that every body scene, caption, underline, word, and camera track shifted uniformly."""
    issues: List[str] = []
    delta = new_body_start - old_body_start
    base_body_dur = float(baseline_tl_dict["duration"]) - old_body_start
    trial_body_dur = float(trial_tl_dict["duration"]) - new_body_start

    # Check body scene preservation
    base_body_scenes = [
        sc for sc in (baseline_tl_dict.get("scenes") or []) if float(sc["start"]) >= old_body_start - 0.02
    ]
    trial_scenes_by_id = {sc["id"]: sc for sc in (trial_tl_dict.get("scenes") or [])}
    scenes_ok = True
    locked_ok = True
    locked_set = set(locked_body_scene_ids)

    for bsc in base_body_scenes:
        sid = bsc["id"]
        tsc = trial_scenes_by_id.get(sid)
        if tsc is None:
            scenes_ok = False
            if sid in locked_set:
                locked_ok = False
            issues.append(f"Body scene {sid!r} missing from trial timeline")
            continue
        if tsc["primitive"] != bsc["primitive"] or tsc.get("params") != bsc.get("params"):
            scenes_ok = False
            if sid in locked_set:
                locked_ok = False
            issues.append(f"Body scene {sid!r} primitive/params mutated")
        expected_s0 = float(bsc["start"]) + delta
        expected_s1 = float(bsc["end"]) + delta
        if (
            abs(float(tsc["start"]) - expected_s0) > MAX_BODY_TIMING_DRIFT_SEC
            or abs(float(tsc["end"]) - expected_s1) > MAX_BODY_TIMING_DRIFT_SEC
        ):
            scenes_ok = False
            if sid in locked_set:
                locked_ok = False
            issues.append(
                f"Body scene {sid!r} timing drifted: got {tsc['start']}..{tsc['end']}, "
                f"expected {expected_s0:.4f}..{expected_s1:.4f}"
            )

    # Check body captions (text + timing + underline offsets)
    base_body_caps = [
        c for c in (baseline_tl_dict.get("captions") or []) if float(c["start"]) >= old_body_start - 0.02
    ]
    trial_body_caps = [
        c for c in (trial_tl_dict.get("captions") or []) if float(c["start"]) >= new_body_start - 0.02
    ]
    caps_ok = len(base_body_caps) == len(trial_body_caps)
    if not caps_ok:
        issues.append(
            f"Body caption count mismatch: baseline={len(base_body_caps)}, trial={len(trial_body_caps)}"
        )
    else:
        for idx, (bc, tc) in enumerate(zip(base_body_caps, trial_body_caps)):
            if (
                bc.get("lead") != tc.get("lead")
                or bc.get("hero") != tc.get("hero")
                or bc.get("hero_size") != tc.get("hero_size")
                or bc.get("underline_color") != tc.get("underline_color")
            ):
                caps_ok = False
                issues.append(f"Body caption[{idx}] content mutated")
            if (
                abs(float(tc["start"]) - (float(bc["start"]) + delta)) > MAX_BODY_TIMING_DRIFT_SEC
                or abs(float(tc["end"]) - (float(bc["end"]) + delta)) > MAX_BODY_TIMING_DRIFT_SEC
            ):
                caps_ok = False
                issues.append(f"Body caption[{idx}] timing drifted")
            for ufield in ("underline_start", "underline_end"):
                bv = bc.get(ufield)
                tv = tc.get(ufield)
                if (bv is None) != (tv is None):
                    caps_ok = False
                    issues.append(f"Body caption[{idx}] {ufield} presence changed")
                elif bv is not None and abs(float(tv) - (float(bv) + delta)) > MAX_BODY_TIMING_DRIFT_SEC:
                    caps_ok = False
                    issues.append(f"Body caption[{idx}] {ufield} drifted")

    # Check body words (source provenance + shifted cut timestamps)
    base_body_words = [
        w
        for w in (baseline_source_map.get("words") or [])
        if w.get("span_id") != opening_span_id
        and (w.get("span_id") is not None or float(w.get("start", 0.0)) >= old_body_start - 0.02)
    ]
    trial_body_words = [
        w
        for w in (trial_source_map.get("words") or [])
        if w.get("span_id") != opening_span_id
        and (w.get("span_id") is not None or float(w.get("start", 0.0)) >= new_body_start - 0.02)
    ]
    words_ok = len(base_body_words) == len(trial_body_words)
    if not words_ok:
        issues.append(
            f"Body word count mismatch: baseline={len(base_body_words)}, trial={len(trial_body_words)}"
        )
    else:
        for idx, (bw, tw) in enumerate(zip(base_body_words, trial_body_words)):
            if (
                bw.get("word") != tw.get("word")
                or bw.get("source_id") != tw.get("source_id")
                or bw.get("span_id") != tw.get("span_id")
            ):
                words_ok = False
                issues.append(f"Body word[{idx}] provenance mutated")
                break
            if (
                abs(float(tw["start"]) - (float(bw["start"]) + delta)) > MAX_BODY_TIMING_DRIFT_SEC
                or abs(float(tw["end"]) - (float(bw["end"]) + delta)) > MAX_BODY_TIMING_DRIFT_SEC
            ):
                words_ok = False
                issues.append(f"Body word[{idx}] cut timing drifted")
                break

    # Check body camera tracks
    base_body_cams = [
        cm for cm in (baseline_tl_dict.get("camera_tracks") or []) if float(cm["start"]) >= old_body_start - 0.02
    ]
    trial_body_cams = [
        cm for cm in (trial_tl_dict.get("camera_tracks") or []) if float(cm["start"]) >= new_body_start - 0.02
    ]
    cams_ok = len(base_body_cams) == len(trial_body_cams)
    if not cams_ok:
        issues.append(
            f"Body camera segment count mismatch: baseline={len(base_body_cams)}, trial={len(trial_body_cams)}"
        )
    else:
        for idx, (bcm, tcm) in enumerate(zip(base_body_cams, trial_body_cams)):
            for key in ("crop_x", "crop_y", "flip_x", "motion", "zoom_amount", "fit_mode", "fit_y_norm", "caption_y"):
                if bcm.get(key) != tcm.get(key):
                    cams_ok = False
                    issues.append(f"Body camera[{idx}] {key} mutated")
            if (
                abs(float(tcm["start"]) - (float(bcm["start"]) + delta)) > MAX_BODY_TIMING_DRIFT_SEC
                or abs(float(tcm["end"]) - (float(bcm["end"]) + delta)) > MAX_BODY_TIMING_DRIFT_SEC
            ):
                cams_ok = False
                issues.append(f"Body camera[{idx}] timing drifted")

    if abs(trial_body_dur - base_body_dur) > 0.05:
        issues.append(
            f"Body duration drift: trial={trial_body_dur:.4f}s vs baseline={base_body_dur:.4f}s"
        )

    passed = scenes_ok and locked_ok and caps_ok and words_ok and cams_ok and len(issues) == 0
    return BodyTimingLockReport(
        passed=passed,
        baseline_body_start_sec=round(old_body_start, 4),
        trial_body_start_sec=round(new_body_start, 4),
        baseline_body_duration_sec=round(base_body_dur, 4),
        trial_body_duration_sec=round(trial_body_dur, 4),
        delta_from_baseline_sec=round(delta, 4),
        body_scene_count=len(base_body_scenes),
        body_scene_offsets_preserved=scenes_ok,
        body_caption_count=len(base_body_caps),
        body_caption_offsets_preserved=caps_ok,
        body_word_count=len(base_body_words),
        body_word_offsets_preserved=words_ok,
        body_camera_offsets_preserved=cams_ok,
        locked_body_scene_ids=tuple(locked_body_scene_ids),
        locked_body_scenes_untouched=locked_ok,
        straddling_scene_ids=tuple(straddling_scene_ids),
        issues=tuple(issues),
    )


# ---------------------------------------------------------------------------
# Plan Construction (Non-Mutating, Frame-Quantized, Lock-Safe)
# ---------------------------------------------------------------------------


def _scale_concept_diagram_reveal(params: Dict[str, Any], old_dur: float, new_dur: float) -> Dict[str, Any]:
    if "reveal_sec" not in params or not isinstance(params["reveal_sec"], list) or old_dur <= 0:
        return params
    out = deepcopy(params)
    ratio = new_dur / old_dur
    scaled: List[float] = []
    prev = 0.0
    max_t = max(0.0, new_dur - 0.01)
    for raw_t in out["reveal_sec"]:
        t = min(max_t, max(prev, round(float(raw_t) * ratio, 4)))
        scaled.append(t)
        prev = t
    out["reveal_sec"] = scaled
    return out


def _resolve_requested_specs(
    session: EditSessionState,
    *,
    validated_raw_sources: Mapping[str, str],
    allowed_roots: Optional[Sequence[str | Path]],
    specs: Optional[Sequence[HookTakeSpec]],
    alternate_source_ids: Optional[Sequence[str]],
) -> Tuple[List[Tuple[HookTakeSpec, Dict[str, Any], float, float, Path]], Tuple[str, ...]]:
    if specs is not None and alternate_source_ids is not None:
        raise HookTrialValidationError("Provide either specs or alternate_source_ids, not both.")

    opening, _body, _open_end, _body_dur = validate_approved_multitake_session(session)
    opening_span_id = str(opening.get("span_id") or "")
    alt_by_source: Dict[str, Dict[str, Any]] = {}
    for raw_alt in session.alternate_takes or []:
        sid = str(raw_alt.get("source_id") or "").strip()
        if sid and sid not in alt_by_source:
            alt_by_source[sid] = deepcopy(dict(raw_alt))

    omitted: List[str] = []
    if specs is not None:
        chosen_specs = list(specs)
    elif alternate_source_ids is not None:
        chosen_specs = [HookTakeSpec(alternate_source_id=str(sid).strip()) for sid in alternate_source_ids]
    else:
        eligible, _all = list_hook_candidates(
            session,
            validated_raw_sources=validated_raw_sources,
            allowed_roots=allowed_roots,
            probe_audio=False,
        )
        if len(eligible) < MIN_HOOK_TRIALS:
            raise InsufficientAlternateTakesError(
                f"Need {MIN_HOOK_TRIALS}–{MAX_HOOK_TRIALS} distinct eligible alternate opening takes; "
                f"found {len(eligible)}."
            )
        top = eligible[:MAX_HOOK_TRIALS]
        omitted = [c.source_id for c in eligible[MAX_HOOK_TRIALS:]]
        chosen_specs = [
            HookTakeSpec(
                alternate_source_id=c.source_id,
                source_start=c.source_start,
                source_end=c.source_end,
            )
            for c in top
        ]

    if len(chosen_specs) < MIN_HOOK_TRIALS:
        raise InsufficientAlternateTakesError(
            f"Select {MIN_HOOK_TRIALS}–{MAX_HOOK_TRIALS} distinct alternate opening takes (got {len(chosen_specs)})."
        )
    if len(chosen_specs) > MAX_HOOK_TRIALS:
        raise HookTrialValidationError(
            f"At most {MAX_HOOK_TRIALS} alternative opening hooks may be exported per pack (got {len(chosen_specs)})."
        )

    resolved: List[Tuple[HookTakeSpec, Dict[str, Any], float, float, Path]] = []
    seen_windows: Set[Tuple[str, int, int]] = set()
    seen_sources: Set[str] = set()
    for spec in chosen_specs:
        sid = str(spec.alternate_source_id or "").strip()
        if not sid:
            raise HookTrialValidationError("alternate_source_id cannot be empty.")
        alt_rec = alt_by_source.get(sid)
        if alt_rec is None:
            raise HookTrialValidationError(
                f"Alternate take {sid!r} is not a preserved alternate take in this session."
            )
        alt_span = str(alt_rec.get("span_id") or "")
        if alt_span and opening_span_id and alt_span != opening_span_id:
            raise HookTrialValidationError(
                f"Alternate take {sid!r} belongs to body span {alt_span!r}, not opening hook span {opening_span_id!r}."
            )
        s0, s1 = _effective_take_bounds(alt_rec, spec)
        dur = s1 - s0
        if dur < MIN_HOOK_DURATION_SEC:
            raise HookTrialValidationError(
                f"Alternate take {sid!r} duration {dur:.3f}s is shorter than minimum {MIN_HOOK_DURATION_SEC:.2f}s."
            )
        if dur > MAX_HOOK_DURATION_SEC:
            raise HookTrialValidationError(
                f"Alternate take {sid!r} duration {dur:.3f}s exceeds maximum {MAX_HOOK_DURATION_SEC:.2f}s."
            )
        if _same_opening_window(opening, sid, s0, s1):
            raise HookTrialValidationError(
                f"Alternate take {sid!r} matches the approved baseline opening hook; select actual alternate takes."
            )
        wkey = _window_key(sid, s0, s1)
        if wkey in seen_windows or sid in seen_sources:
            raise HookTrialValidationError(
                f"Duplicate alternate opening take {sid!r} in hook trial request."
            )
        seen_windows.add(wkey)
        seen_sources.add(sid)

        raw_path = validated_raw_sources.get(sid) or ""
        if not raw_path:
            raise UntrustedHookSourceError(
                f"Alternate take {sid!r} is not backed by an owner-validated recording."
            )
        resolved_path = _validate_local_file(
            raw_path, allowed_roots=allowed_roots, label=f"alternate_take:{sid}"
        )
        resolved.append((spec, alt_rec, s0, s1, resolved_path))

    return resolved, tuple(omitted)


def build_hook_trial_plans(
    session: EditSessionState,
    *,
    validated_raw_sources: Mapping[str, str],
    allowed_roots: Optional[Sequence[str | Path]] = None,
    approved_version_id: Optional[str] = None,
    approved_timeline_hash: Optional[str] = None,
    specs: Optional[Sequence[HookTakeSpec]] = None,
    alternate_source_ids: Optional[Sequence[str]] = None,
    polish_audio: bool = True,
    enable_bed: bool = False,
) -> Tuple[List[HookTrialPlan], Dict[str, Any]]:
    """Build verified, non-mutating execution plans for 2–3 alternative opening hook exports."""
    opening, body_spans, old_body_cut_end, _body_dur = validate_approved_multitake_session(
        session,
        approved_version_id=approved_version_id,
        approved_timeline_hash=approved_timeline_hash,
    )
    resolved_specs, omitted_ids = _resolve_requested_specs(
        session,
        validated_raw_sources=validated_raw_sources,
        allowed_roots=allowed_roots,
        specs=specs,
        alternate_source_ids=alternate_source_ids,
    )

    cur = session.current_version
    base_tl = session.current_timeline
    base_tl_dict = timeline_to_dict(base_tl)
    base_sm = deepcopy(cur.source_map)
    fps = int(base_tl.fps or 30)
    opening_span_id = str(opening.get("span_id") or "span_1")
    opening_source_id = str(opening.get("source_id") or "")

    # Check scene locks BEFORE planning any hook mutation:
    # - locked opening or straddling scenes MUST refuse with SceneLockedError
    # - locked body scenes are ALLOWED and verified untouched verbatim!
    locked_opening_ids: List[str] = []
    locked_body_ids: List[str] = []
    straddling_ids: List[str] = []
    body_scene_ids: Set[str] = set()
    for sc in base_tl_dict.get("scenes") or []:
        s0 = float(sc["start"])
        s1 = float(sc["end"])
        sid = str(sc["id"])
        is_body = s0 >= old_body_cut_end - 0.02
        is_straddle = s0 < old_body_cut_end - 0.02 and s1 > old_body_cut_end + 0.02
        if is_body:
            body_scene_ids.add(sid)
            if sid in session.locked_scene_ids:
                locked_body_ids.append(sid)
        else:
            if is_straddle:
                straddling_ids.append(sid)
            if sid in session.locked_scene_ids:
                locked_opening_ids.append(sid)

    if locked_opening_ids:
        raise SceneLockedError(
            "Cannot generate opening hook trials over locked opening/straddling scene(s): "
            f"{', '.join(locked_opening_ids)}. Unlock them or keep only body scenes locked."
        )

    # Probe baseline opening & body media streams to enforce strict audio lock consistency.
    open_raw = validated_raw_sources.get(opening_source_id) or ""
    if not open_raw:
        raise UntrustedHookSourceError(
            f"Approved opening source {opening_source_id!r} is missing from validated owner sources."
        )
    open_path = _validate_local_file(open_raw, allowed_roots=allowed_roots, label="baseline_opening")
    open_probe = probe_media(open_path)
    expect_audio = bool(open_probe.has_audio)

    validated_body_paths: Dict[str, Path] = {}
    for sp in body_spans:
        bsid = str(sp.get("source_id") or "")
        braw = validated_raw_sources.get(bsid) or ""
        if not braw:
            raise UntrustedHookSourceError(
                f"Approved body source {bsid!r} is missing from validated owner sources."
            )
        bpath = _validate_local_file(braw, allowed_roots=allowed_roots, label=f"body_source:{bsid}")
        bprobe = probe_media(bpath)
        if bool(bprobe.has_audio) != expect_audio:
            raise HookTrialValidationError(
                f"Body span source {bsid!r} audio presence ({bprobe.has_audio}) disagrees with opening ({expect_audio})."
            )
        validated_body_paths[bsid] = bpath

    # Compute exact frame-quantized body durations matching narrative_cut.assemble_narrative_cut
    base_hook_frames = _quantize_frames(
        float(opening["source_end"]) - float(opening["source_start"]), fps
    )
    body_span_frames: List[int] = [
        _quantize_frames(float(sp["source_end"]) - float(sp["source_start"]), fps)
        for sp in body_spans
    ]
    total_body_frames = sum(body_span_frames)
    body_dur_quantized = total_body_frames / float(fps)

    first_body_scene = next(
        (sc for sc in sorted(base_tl_dict.get("scenes") or [], key=lambda x: float(x["start"])) if sc["id"] in body_scene_ids),
        None,
    )
    boundary_transition_style = str(
        ((first_body_scene or {}).get("params") or {}).get("transition_in", "crossfade")
    ).strip().lower()

    # Exact baseline cut end relative to frame-quantized timeline duration
    base_hook_dur_q = base_hook_frames / float(fps)
    old_total_dur = float(base_tl_dict["duration"])
    old_body_end_delta = (old_body_cut_end + body_dur_quantized) - old_total_dur

    plans: List[HookTrialPlan] = []
    for slot_idx, (spec, alt_rec, s0, s1, alt_path) in enumerate(resolved_specs, start=1):
        alt_probe = probe_media(alt_path)
        if bool(alt_probe.has_audio) != expect_audio:
            if expect_audio:
                raise HookTrialValidationError(
                    f"Alternate hook source {spec.alternate_source_id!r} lacks an audio stream required "
                    "to satisfy the approved session audio lock."
                )
            raise HookTrialValidationError(
                f"Alternate hook source {spec.alternate_source_id!r} has unexpected audio stream while "
                "the approved session is video-only."
            )
        if alt_probe.video_duration > 0.0 and s1 > alt_probe.video_duration + 0.08:
            raise HookTrialValidationError(
                f"Alternate hook {spec.alternate_source_id!r} end ({s1:.3f}s) exceeds media duration "
                f"({alt_probe.video_duration:.3f}s)."
            )

        alt_frames = _quantize_frames(s1 - s0, fps)
        # Never trim past actual EOF by rounding up by half a frame.
        if alt_probe.video_duration > 0.0 and (s0 + alt_frames / float(fps)) > alt_probe.video_duration + 1e-4:
            alt_frames = max(1, int(math.floor((alt_probe.video_duration - s0) * fps)))
        new_hook_dur = alt_frames / float(fps)
        effective_s1 = round(s0 + new_hook_dur, 6)
        new_total_dur = round((alt_frames + total_body_frames) / float(fps), 6)

        # Delta mapping baseline body coordinates (>= old_body_cut_end) directly to exact new_hook_dur.
        remap_delta = new_hook_dur - old_body_cut_end
        warnings: List[str] = []
        if abs(old_body_end_delta) > 0.05:
            warnings.append("baseline_duration_quantized_to_frame_grid")

        # 1. Build trial source_map with exact quantized opening + untouched body spans.
        trial_sm = deepcopy(base_sm)
        new_opening_span = {
            **deepcopy(opening),
            "source_id": spec.alternate_source_id,
            "source_path": str(alt_path),
            "source_start": round(s0, 6),
            "source_end": effective_s1,
            "cut_start": 0.0,
            "cut_end": round(new_hook_dur, 6),
            "reason": f"Hook trial #{slot_idx} using alternate take {spec.alternate_source_id}",
        }
        rebuilt_spans: List[Dict[str, Any]] = [new_opening_span]
        cursor = new_hook_dur
        for sp, sp_frames in zip(body_spans, body_span_frames):
            sp_dur = sp_frames / float(fps)
            bsid = str(sp["source_id"])
            rebuilt_spans.append({
                **deepcopy(sp),
                "source_path": str(validated_body_paths[bsid]),
                "cut_start": round(cursor, 6),
                "cut_end": round(cursor + sp_dur, 6),
            })
            cursor += sp_dur
        trial_sm["spans"] = rebuilt_spans
        trial_sm["cut_duration"] = round(cursor, 6)

        # Realign alternate opening words strictly within [0.0, new_hook_dur] & shift body words verbatim.
        raw_alt_words = list(alt_rec.get("words") or [])
        realigned_alt_words: List[Dict[str, Any]] = []
        for w in raw_alt_words:
            ws = float(w.get("source_start", w.get("start", 0.0)))
            we = float(w.get("source_end", w.get("end", ws + 0.1)))
            if we <= s0 - 0.05 or ws >= effective_s1 + 0.05:
                continue
            cs = round(max(0.0, min(new_hook_dur - 0.04, ws - s0)), 4)
            ce = round(min(new_hook_dur, max(cs + 0.04, we - s0)), 4)
            realigned_alt_words.append({
                "word": str(w.get("word") or ""),
                "start": cs,
                "end": ce,
                "source_id": spec.alternate_source_id,
                "source_start": round(ws, 4),
                "source_end": round(we, 4),
                "span_id": opening_span_id,
            })

        rebuilt_words: List[Dict[str, Any]] = list(realigned_alt_words)
        for w in base_sm.get("words") or []:
            wsp = w.get("span_id")
            if wsp == opening_span_id or (wsp is None and float(w.get("start", 0.0)) < old_body_cut_end - 0.02):
                continue
            nw = dict(w)
            nw["start"] = round(max(0.0, float(nw.get("start", 0.0)) + remap_delta), 4)
            nw["end"] = round(max(nw["start"] + 0.04, float(nw.get("end", 0.0)) + remap_delta), 4)
            rebuilt_words.append(nw)
        trial_sm["words"] = rebuilt_words

        # 2. Build trial timeline with preserved body timing, underlines, scenes, camera, protected moments.
        trial_tl_dict = deepcopy(base_tl_dict)
        trial_tl_dict["duration"] = new_total_dur

        # Camera tracks: opening remapped; straddling stretched on opening side only; body shifted verbatim.
        remapped_cams: List[Dict[str, Any]] = []
        for seg in base_tl_dict.get("camera_tracks") or []:
            orig_s0, orig_s1 = float(seg["start"]), float(seg["end"])
            if orig_s0 >= old_body_cut_end - 0.02:
                ns0 = round(max(0.0, orig_s0 + remap_delta), 4)
                ns1 = round(max(ns0 + 0.04, orig_s1 + remap_delta), 4)
            else:
                ns0 = _remap_time(orig_s0, 0.0, old_body_cut_end, remap_delta)
                ns1 = _remap_time(orig_s1, 0.0, old_body_cut_end, remap_delta)
            if ns1 > ns0 + 0.02:
                remapped_cams.append({**deepcopy(seg), "start": ns0, "end": ns1})
        if remapped_cams:
            remapped_cams[0]["start"] = 0.0
            remapped_cams[-1]["end"] = new_total_dur
        trial_tl_dict["camera_tracks"] = remapped_cams

        # Scenes: body scenes copied verbatim shifted by remap_delta; opening scenes remapped inside [0, new_hook_dur].
        remapped_scenes: List[Dict[str, Any]] = []
        for sc in sorted(base_tl_dict.get("scenes") or [], key=lambda x: (float(x["start"]), float(x["end"]))):
            orig_s0, orig_s1 = float(sc["start"]), float(sc["end"])
            sid = str(sc["id"])
            if sid in body_scene_ids:
                ns0 = round(max(0.0, orig_s0 + remap_delta), 4)
                ns1 = round(max(ns0 + 0.02, orig_s1 + remap_delta), 4)
                remapped_scenes.append({
                    **deepcopy(sc),
                    "start": ns0,
                    "end": ns1,
                })
            else:
                ns0 = _remap_time(orig_s0, 0.0, old_body_cut_end, remap_delta)
                ns1 = _remap_time(orig_s1, 0.0, old_body_cut_end, remap_delta)
                if ns1 <= ns0 + 0.02:
                    continue
                params = deepcopy(sc.get("params") or {})
                if sc["primitive"] == "concept_diagram":
                    params = _scale_concept_diagram_reveal(params, orig_s1 - orig_s0, ns1 - ns0)
                remapped_scenes.append({
                    **deepcopy(sc),
                    "start": ns0,
                    "end": ns1,
                    "params": params,
                })
        if remapped_scenes:
            remapped_scenes[0]["start"] = 0.0
            for i in range(1, len(remapped_scenes)):
                # Snap only opening-side boundaries; keep body scene starts exact!
                if str(remapped_scenes[i]["id"]) in body_scene_ids:
                    remapped_scenes[i - 1]["end"] = remapped_scenes[i]["start"]
                else:
                    remapped_scenes[i]["start"] = remapped_scenes[i - 1]["end"]
            # Snap final scene end only if within half a frame quantization tolerance
            if abs(remapped_scenes[-1]["end"] - new_total_dur) <= 0.06:
                remapped_scenes[-1]["end"] = new_total_dur
            else:
                # Re-verify end clamps strictly inside timeline duration
                if remapped_scenes[-1]["end"] > new_total_dur:
                    remapped_scenes[-1]["end"] = new_total_dur
        trial_tl_dict["scenes"] = remapped_scenes

        # Captions: alternate real word captions for opening + verbatim shifted body captions (incl. underlines!).
        body_caps: List[Dict[str, Any]] = []
        opening_caps_base: List[Dict[str, Any]] = []
        for c in base_tl_dict.get("captions") or []:
            cs, ce = float(c["start"]), float(c["end"])
            if cs >= old_body_cut_end - 0.02:
                nc = deepcopy(dict(c))
                nc["start"] = round(max(0.0, cs + remap_delta), 3)
                nc["end"] = round(max(nc["start"] + 0.08, ce + remap_delta), 3)
                nc["underline_start"] = _shift_optional_time(nc.get("underline_start"), remap_delta)
                nc["underline_end"] = _shift_optional_time(nc.get("underline_end"), remap_delta)
                body_caps.append(nc)
            else:
                opening_caps_base.append(deepcopy(dict(c)))

        if realigned_alt_words:
            mid_caps = _captions_from_words(realigned_alt_words)
            for c in mid_caps:
                c["start"] = round(max(0.0, min(new_hook_dur - 0.05, float(c["start"]))), 3)
                c["end"] = round(min(new_hook_dur, max(c["start"] + 0.05, float(c["end"]))), 3)
        else:
            warnings.append("alternate_words_missing_proportional_captions")
            mid_caps = []
            for c in opening_caps_base:
                ns0 = _remap_time(float(c["start"]), 0.0, old_body_cut_end, remap_delta)
                ns1 = min(new_hook_dur, _remap_time(float(c["end"]), 0.0, old_body_cut_end, remap_delta))
                if ns1 > ns0 + 0.05:
                    nc = {**c, "start": round(ns0, 3), "end": round(ns1, 3)}
                    if nc.get("underline_start") is not None:
                        nc["underline_start"] = _remap_time(float(nc["underline_start"]), 0.0, old_body_cut_end, remap_delta)
                    if nc.get("underline_end") is not None:
                        nc["underline_end"] = min(new_hook_dur, _remap_time(float(nc["underline_end"]), 0.0, old_body_cut_end, remap_delta))
                    mid_caps.append(nc)

        trial_tl_dict["captions"] = sorted(
            mid_caps + body_caps,
            key=lambda c: (float(c["start"]), float(c["end"])),
        )

        # Shift body protected moments inside story_plan metadata (non-mutating copy).
        meta = trial_tl_dict.setdefault("metadata", {})
        story_plan = meta.get("story_plan")
        if isinstance(story_plan, dict) and isinstance(story_plan.get("protected_moments"), list):
            shifted_pms = []
            for pm in story_plan["protected_moments"]:
                if not isinstance(pm, Mapping):
                    continue
                pm_copy = deepcopy(dict(pm))
                p0, p1 = float(pm_copy.get("start", 0.0)), float(pm_copy.get("end", 0.0))
                if p0 >= old_body_cut_end - 0.02:
                    pm_copy["start"] = round(max(0.0, p0 + remap_delta), 4)
                    pm_copy["end"] = round(max(pm_copy["start"] + 0.05, p1 + remap_delta), 4)
                else:
                    pm_copy["start"] = _remap_time(p0, 0.0, old_body_cut_end, remap_delta)
                    pm_copy["end"] = _remap_time(p1, 0.0, old_body_cut_end, remap_delta)
                shifted_pms.append(pm_copy)
            story_plan["protected_moments"] = shifted_pms

        label = (spec.label or "").strip() or f"Hook {chr(64 + slot_idx)} ({spec.alternate_source_id})"
        sm_hash = _source_map_hash(trial_sm)
        trial_id = f"ht_{slot_idx}_{_safe_token(spec.alternate_source_id, 20)}_{sm_hash[:8]}"
        meta["hook_trial"] = {
            "trial_id": trial_id,
            "slot_index": slot_idx,
            "label": label,
            "approved_version_id": cur.version_id,
            "approved_timeline_hash": cur.timeline_hash,
            "opening_span_id": opening_span_id,
            "baseline_opening_source_id": opening_source_id,
            "alternate_source_id": spec.alternate_source_id,
            "delta_from_baseline_sec": round(new_hook_dur - base_hook_dur_q, 4),
            "body_locked": True,
        }

        # Validate strictly via schema validator before accepting plan!
        trial_tl = timeline_from_dict(trial_tl_dict)
        clean_trial_tl_dict = timeline_to_dict(trial_tl)

        body_lock = verify_body_timing_lock(
            baseline_tl_dict=base_tl_dict,
            trial_tl_dict=clean_trial_tl_dict,
            baseline_source_map=base_sm,
            trial_source_map=trial_sm,
            opening_span_id=opening_span_id,
            old_body_start=old_body_cut_end,
            new_body_start=new_hook_dur,
            locked_body_scene_ids=locked_body_ids,
            straddling_scene_ids=straddling_ids,
        )

        audio_plan, locked_body_cues = derive_hook_trial_audio_plan(
            base_tl,
            trial_tl,
            body_scene_ids=body_scene_ids,
            delta_sec=remap_delta,
            enable_bed=enable_bed,
        )

        plans.append(
            HookTrialPlan(
                trial_id=trial_id,
                slot_index=slot_idx,
                label=label,
                alternate_source_id=spec.alternate_source_id,
                source_path=str(alt_path),
                source_start=round(s0, 6),
                source_end=effective_s1,
                base_hook_frames=base_hook_frames,
                hook_frames=alt_frames,
                body_frames=total_body_frames,
                base_hook_duration_sec=round(base_hook_dur_q, 4),
                hook_duration_sec=round(new_hook_dur, 4),
                body_duration_sec=round(body_dur_quantized, 4),
                delta_sec=round(new_hook_dur - base_hook_dur_q, 4),
                timeline=trial_tl,
                source_map=trial_sm,
                source_map_hash=sm_hash,
                audio_plan=audio_plan,
                baseline_body_cues=locked_body_cues,
                boundary_transition_style=boundary_transition_style,
                straddling_scene_ids=tuple(straddling_ids),
                locked_body_scene_ids=tuple(locked_body_ids),
                body_timing_lock=body_lock,
                expect_audio=expect_audio,
                warnings=tuple(warnings),
            )
        )

    pack_meta = {
        "approved_version_id": cur.version_id,
        "approved_timeline_hash": cur.timeline_hash,
        "baseline_source_map_hash": _source_map_hash(base_sm),
        "opening_span_id": opening_span_id,
        "baseline_opening_source_id": opening_source_id,
        "baseline_opening_duration_sec": round(base_hook_dur_q, 4),
        "body_span_count": len(body_spans),
        "body_duration_sec": round(body_dur_quantized, 4),
        "omitted_alternate_source_ids": omitted_ids,
        "selected_specs": [s for s, _a, _s0, _s1, _p in resolved_specs],
    }
    return plans, pack_meta


# ---------------------------------------------------------------------------
# Body PCM Audio Lock Verification
# ---------------------------------------------------------------------------


def _extract_mono_pcm(
    video_path: Path,
    start_sec: float,
    dur_sec: float,
    *,
    sample_rate: int = _DEFAULT_SAMPLE_RATE,
) -> List[float]:
    ffmpeg = _resolve_binary("ffmpeg", "FFMPEG_PATH")
    cmd = [
        ffmpeg, "-nostdin", "-v", "error",
        "-ss", f"{max(0.0, start_sec):.4f}",
        "-t", f"{max(0.05, dur_sec):.4f}",
        "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", str(sample_rate),
        "-f", "s16le", "pipe:1",
    ]
    raw = subprocess.check_output(cmd, timeout=30)
    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
    return [float(s) / 32768.0 for s in samples]


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    n = min(len(xs), len(ys))
    if n < 32:
        return None
    if _np is not None:
        a = _np.asarray(xs[:n], dtype=_np.float64)
        b = _np.asarray(ys[:n], dtype=_np.float64)
        a = a - a.mean()
        b = b - b.mean()
        da = float(_np.linalg.norm(a))
        db = float(_np.linalg.norm(b))
        if da < 1e-6 or db < 1e-6:
            return None
        return float(_np.dot(a, b) / (da * db))
    mean_x = sum(xs[:n]) / n
    mean_y = sum(ys[:n]) / n
    num = 0.0
    dx2 = 0.0
    dy2 = 0.0
    for i in range(n):
        vx = xs[i] - mean_x
        vy = ys[i] - mean_y
        num += vx * vy
        dx2 += vx * vx
        dy2 += vy * vy
    denom = math.sqrt(dx2 * dy2)
    if denom < 1e-9:
        return None
    return num / denom


def measure_body_audio_correlation(
    ref_video: str | Path,
    ref_body_start_sec: float,
    trial_video: str | Path,
    trial_body_start_sec: float,
    body_duration_sec: float,
    *,
    sample_rate: int = _DEFAULT_SAMPLE_RATE,
    max_lag_ms: float = MAX_BODY_AUDIO_LAG_MS,
) -> Tuple[Optional[float], Optional[float]]:
    """Measure best bounded-lag Pearson correlation between two MP4 body audio slices."""
    # Trim 80ms inward from splice edges so 12ms fade + AAC priming never create false failure.
    guard = min(0.08, body_duration_sec * 0.15)
    check_dur = max(0.15, body_duration_sec - 2.0 * guard)
    if body_duration_sec < 0.25:
        return None, None
    ref_pcm = _extract_mono_pcm(Path(ref_video), ref_body_start_sec + guard, check_dur, sample_rate=sample_rate)
    tri_pcm = _extract_mono_pcm(Path(trial_video), trial_body_start_sec + guard, check_dur, sample_rate=sample_rate)
    if len(ref_pcm) < 64 or len(tri_pcm) < 64:
        return None, None

    lag0 = _pearson(ref_pcm, tri_pcm)
    if lag0 is None:
        return None, None
    if lag0 >= 0.99:
        return round(lag0, 4), 0.0

    max_lag = int(round(max_lag_ms * sample_rate / 1000.0))
    best_corr = lag0
    best_lag = 0
    step = 1 if _np is not None else max(1, sample_rate // 1000)
    if _np is not None:
        ra = _np.asarray(ref_pcm, dtype=_np.float64)
        ta = _np.asarray(tri_pcm, dtype=_np.float64)
        for lag in range(-max_lag, max_lag + 1, step):
            if lag == 0:
                continue
            if lag > 0:
                a, b = ra[lag:], ta[: len(ra) - lag]
            else:
                a, b = ra[: len(ta) + lag], ta[-lag:]
            n = min(len(a), len(b))
            if n < 64:
                continue
            a = a[:n] - a[:n].mean()
            b = b[:n] - b[:n].mean()
            denom = float(_np.linalg.norm(a) * _np.linalg.norm(b))
            if denom < 1e-6:
                continue
            c = float(_np.dot(a, b) / denom)
            if c > best_corr:
                best_corr = c
                best_lag = lag
    else:
        for lag in range(-max_lag, max_lag + 1, step):
            if lag == 0:
                continue
            c = _pearson(ref_pcm[lag:], tri_pcm) if lag > 0 else _pearson(ref_pcm, tri_pcm[-lag:])
            if c is not None and c > best_corr:
                best_corr = c
                best_lag = lag
    lag_ms = round(best_lag * 1000.0 / sample_rate, 2)
    return round(best_corr, 4), lag_ms


# ---------------------------------------------------------------------------
# Materialization & Full Export Pipeline
# ---------------------------------------------------------------------------


def _build_cut_map(source_map: Mapping[str, Any]) -> SourceCutMap:
    spans = tuple(
        CutSpan(
            span_id=str(sp.get("span_id") or f"span_{idx + 1}"),
            source_id=str(sp["source_id"]),
            source_path=str(Path(str(sp["source_path"])).resolve()),
            source_start=float(sp["source_start"]),
            source_end=float(sp["source_end"]),
            cut_start=float(sp.get("cut_start", 0.0)),
            cut_end=float(sp.get("cut_end", float(sp["source_end"]) - float(sp["source_start"]))),
            kept_pauses=tuple(sp.get("kept_pauses") or ()),
            reason=str(sp.get("reason") or ""),
        )
        for idx, sp in enumerate(source_map.get("spans") or [])
    )
    return SourceCutMap(
        spans=spans,
        words=(),
        total_raw_duration=float(source_map.get("total_raw_duration") or sum(s.duration for s in spans)),
        cut_duration=float(source_map.get("cut_duration") or sum(s.duration for s in spans)),
    )


def _assemble_video_only_cut(cut_map: SourceCutMap, output_path: Path, *, fps: int = 30) -> None:
    """Assemble frame-quantized video-only CutSpans (assemble_narrative_cut requires ':a' streams)."""
    if not cut_map.spans:
        raise ValueError("Cannot assemble an empty SourceCutMap")
    ffmpeg = _resolve_binary("ffmpeg", "FFMPEG_PATH")
    out = Path(output_path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    target_w, target_h, _, _ = probe_media_geometry(cut_map.spans[0].source_path)
    target_w = max(2, (target_w // 2) * 2)
    target_h = max(2, (target_h // 2) * 2)

    cmd: List[str] = [ffmpeg, "-nostdin", "-v", "error", "-y"]
    v_chains: List[str] = []
    for idx, sp in enumerate(cut_map.spans):
        cmd.extend(["-i", sp.source_path])
        exact_frames = max(1, int(round(sp.duration * fps)))
        exact_dur = exact_frames / float(fps)
        s0 = sp.source_start
        s1 = sp.source_start + exact_dur
        v_chains.append(
            f"[{idx}:v]fps={fps},trim=start={s0:.6f}:end={s1:.6f},setpts=PTS-STARTPTS,"
            f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,"
            f"tpad=stop_mode=clone:stop_duration=0.10,trim=duration={exact_dur:.6f},setpts=PTS-STARTPTS[v{idx}]"
        )
    n = len(cut_map.spans)
    if n == 1:
        filter_graph = ";".join(v_chains)
        v_map = "[v0]"
    else:
        v_inputs = "".join(f"[v{i}]" for i in range(n))
        filter_graph = ";".join(v_chains + [f"{v_inputs}concat=n={n}:v=1:a=0[vout]"])
        v_map = "[vout]"
    cmd.extend([
        "-filter_complex", filter_graph,
        "-map", v_map,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(out),
    ])
    subprocess.run(cmd, check=True, timeout=max(180, int(cut_map.cut_duration * 6)))


def _count_frames(video_path: Path) -> int:
    ffprobe = _resolve_binary("ffprobe", "FFPROBE_PATH")
    cmd = [
        ffprobe, "-v", "error", "-select_streams", "v:0",
        "-count_packets", "-show_entries", "stream=nb_read_packets",
        "-of", "csv=p=0", str(video_path),
    ]
    raw = subprocess.check_output(cmd, text=True, timeout=20).strip()
    return int(raw.splitlines()[0]) if raw else 0


def export_hook_trials(
    session: EditSessionState,
    *,
    output_dir: str | Path,
    validated_raw_sources: Mapping[str, str],
    cut_cache_dir: Optional[str | Path] = None,
    baseline_media_path: Optional[str | Path] = None,
    baseline_body_start_sec: Optional[float] = None,
    allowed_roots: Optional[Sequence[str | Path]] = None,
    approved_version_id: Optional[str] = None,
    approved_timeline_hash: Optional[str] = None,
    specs: Optional[Sequence[HookTakeSpec]] = None,
    alternate_source_ids: Optional[Sequence[str]] = None,
    explicit_export: bool = False,
    polish_audio: bool = True,
    enable_bed: bool = False,
    sfx_dir: Optional[str | Path] = None,
    crf: int = 17,
    preset: str = "veryfast",
    threads: int = 4,
) -> HookTrialPackResult:
    """Export 2–3 alternative opening hook MP4s for an approved multi-take session."""
    t_pack = time.monotonic()
    if not explicit_export:
        raise ApprovalRequiredError("Hook trial export requires explicit_export=True.")

    # Snapshot baseline approval invariants to prove we never mutate the session.
    orig_approved_id = session.approved_version_id
    orig_version_id = session.current_version.version_id
    orig_timeline_hash = session.current_version.timeline_hash
    orig_version_count = len(session.versions)

    plans, pack_meta = build_hook_trial_plans(
        session,
        validated_raw_sources=validated_raw_sources,
        allowed_roots=allowed_roots,
        approved_version_id=approved_version_id,
        approved_timeline_hash=approved_timeline_hash,
        specs=specs,
        alternate_source_ids=alternate_source_ids,
        polish_audio=polish_audio,
        enable_bed=enable_bed,
    )

    pack_id = make_hook_trial_pack_id(
        approved_version_id=pack_meta["approved_version_id"],
        approved_timeline_hash=pack_meta["approved_timeline_hash"],
        specs=pack_meta["selected_specs"],
        polish_audio=polish_audio,
        enable_bed=enable_bed,
    )
    pack_dir = (Path(output_dir).resolve() / pack_id)
    pack_dir.mkdir(parents=True, exist_ok=True)
    cache_root = Path(cut_cache_dir).resolve() if cut_cache_dir else None
    if cache_root is not None:
        cache_root.mkdir(parents=True, exist_ok=True)

    baseline_audio_ref: Optional[Path] = None
    if baseline_media_path:
        cand = Path(baseline_media_path).resolve()
        if cand.is_file() and cand.stat().st_size > 0:
            baseline_audio_ref = cand

    ref_body_start = (
        float(baseline_body_start_sec)
        if baseline_body_start_sec is not None
        else float(pack_meta["baseline_opening_duration_sec"])
    )
    corr_floor = MIN_BODY_AUDIO_CORR_POLISHED if polish_audio else MIN_BODY_AUDIO_CORR_UNPOLISHED

    items: List[HookTrialExportItem] = []
    pack_issues: List[str] = []
    first_trial_audio_ref: Optional[Tuple[Path, float]] = None

    for plan in plans:
        t0 = time.monotonic()
        out_mp4 = (pack_dir / f"{plan.trial_id}.mp4").resolve()
        sheet_jpg = (pack_dir / f"{plan.trial_id}.sheet.jpg").resolve()
        if not out_mp4.is_relative_to(pack_dir) or not sheet_jpg.is_relative_to(pack_dir):
            raise HookTrialValidationError("Invalid hook trial output path.")

        temp_cut_dir: Optional[tempfile.TemporaryDirectory[str]] = None
        tmp_pre_fd, tmp_pre_name = tempfile.mkstemp(dir=pack_dir, prefix=f".{plan.trial_id}.pre.", suffix=".mp4")
        os.close(tmp_pre_fd)
        tmp_pre = Path(tmp_pre_name)
        tmp_final_fd, tmp_final_name = tempfile.mkstemp(dir=pack_dir, prefix=f".{plan.trial_id}.fin.", suffix=".mp4")
        os.close(tmp_final_fd)
        tmp_final = Path(tmp_final_name)
        tmp_sheet_fd, tmp_sheet_name = tempfile.mkstemp(dir=pack_dir, prefix=f".{plan.trial_id}.sht.", suffix=".jpg")
        os.close(tmp_sheet_fd)
        tmp_sheet = Path(tmp_sheet_name)

        trial_issues: List[str] = list(plan.body_timing_lock.issues)
        trial_warnings: List[str] = list(plan.warnings)
        try:
            if cache_root is not None:
                cut_master = cache_root / f"cut_v2_{plan.source_map_hash}.mp4"
            else:
                temp_cut_dir = tempfile.TemporaryDirectory(prefix="relativ_ht_cut_")
                cut_master = Path(temp_cut_dir.name) / f"cut_v2_{plan.source_map_hash}.mp4"

            if not cut_master.is_file():
                cut_map = _build_cut_map(plan.source_map)
                if plan.expect_audio:
                    assemble_narrative_cut(
                        cut_map,
                        cut_master,
                        fps=int(plan.timeline.fps),
                        normalize_audio=True,
                    )
                else:
                    _assemble_video_only_cut(
                        cut_map,
                        cut_master,
                        fps=int(plan.timeline.fps),
                    )

            # Render exact frames via unified compositor with polish_audio=False so we can
            # apply the body-locked AudioMixPlan verbatim below.
            render_res = render_unified_timeline(
                plan.timeline,
                cut_master,
                tmp_pre,
                contact_sheet_path=tmp_sheet,
                crf=crf,
                preset=preset,
                threads=threads,
                polish_audio=False,
            )
            if not render_res.ok:
                trial_issues.extend(render_res.issues)

            audio_issues: List[str] = []
            body_sfx_preserved = True
            if polish_audio:
                audio_res = apply_audio_polish(
                    tmp_pre,
                    tmp_final,
                    plan.timeline,
                    plan=plan.audio_plan,
                    sfx_dir=sfx_dir,
                    enable_bed=enable_bed,
                )
                if not audio_res.ok:
                    audio_issues.extend(audio_res.issues)
                # Confirm every locked body cue stayed in the plan at its exact shifted offset.
                plan_cue_keys = {(round(c.at_sec, 3), c.kind, c.reason) for c in plan.audio_plan.cues}
                for bcue in plan.baseline_body_cues:
                    if (round(bcue.at_sec, 3), bcue.kind, bcue.reason) not in plan_cue_keys:
                        body_sfx_preserved = False
                        audio_issues.append(f"Locked body SFX cue missing: {bcue.reason}@{bcue.at_sec:.3f}s")
                if audio_res.skipped_cues:
                    trial_warnings.append(f"sfx_assets_missing:{len(audio_res.skipped_cues)}")
                os.replace(tmp_final, out_mp4)
            else:
                os.replace(tmp_pre, out_mp4)

            if tmp_sheet.is_file() and tmp_sheet.stat().st_size > 0:
                os.replace(tmp_sheet, sheet_jpg)
            sheet_out: Optional[Path] = sheet_jpg if sheet_jpg.is_file() else None

            out_probe, av_delta_ms, verify_issues = verify_render(
                out_mp4,
                expected_width=plan.timeline.width,
                expected_height=plan.timeline.height,
                expected_duration=plan.timeline.duration,
                expect_audio=plan.expect_audio,
            )
            trial_issues.extend(verify_issues)
            if av_delta_ms > MAX_AV_SYNC_DELTA_MS:
                audio_issues.append(
                    f"A/V sync delta {av_delta_ms:.1f}ms exceeds {MAX_AV_SYNC_DELTA_MS:.1f}ms"
                )
            if bool(out_probe.has_audio) != plan.expect_audio:
                audio_issues.append(
                    f"Audio stream mismatch: expected {plan.expect_audio}, got {out_probe.has_audio}"
                )

            actual_frames = _count_frames(out_mp4)
            expected_frames = plan.hook_frames + plan.body_frames
            if abs(actual_frames - expected_frames) > 1:
                trial_issues.append(
                    f"Frame count mismatch: got {actual_frames}, expected {expected_frames}"
                )

            # Body PCM audio lock check against approved baseline media (preferred) or sibling trial 0.
            body_audio_corr: Optional[float] = None
            body_audio_lag_ms: Optional[float] = None
            body_audio_checked = False
            body_audio_ref_label: Optional[str] = None
            if plan.expect_audio and out_probe.has_audio:
                ref_pair: Optional[Tuple[Path, float, str]] = None
                if baseline_audio_ref is not None:
                    ref_pair = (baseline_audio_ref, ref_body_start, "baseline")
                elif first_trial_audio_ref is not None:
                    ref_pair = (first_trial_audio_ref[0], first_trial_audio_ref[1], "trial_1")

                if ref_pair is not None:
                    try:
                        body_audio_corr, body_audio_lag_ms = measure_body_audio_correlation(
                            ref_pair[0],
                            ref_pair[1],
                            out_mp4,
                            plan.hook_duration_sec,
                            plan.body_duration_sec,
                        )
                        if body_audio_corr is not None:
                            body_audio_checked = True
                            body_audio_ref_label = ref_pair[2]
                            if body_audio_corr < corr_floor:
                                audio_issues.append(
                                    f"Body audio correlation {body_audio_corr:.3f} below floor {corr_floor:.2f} "
                                    f"vs {ref_pair[2]}"
                                )
                            if body_audio_lag_ms is not None and abs(body_audio_lag_ms) > MAX_BODY_AUDIO_LAG_MS:
                                audio_issues.append(
                                    f"Body audio lag {body_audio_lag_ms:.1f}ms exceeds {MAX_BODY_AUDIO_LAG_MS:.1f}ms"
                                )
                    except (subprocess.SubprocessError, OSError, ValueError) as exc:
                        trial_warnings.append(f"body_audio_check_skipped:{type(exc).__name__}")

                if first_trial_audio_ref is None:
                    first_trial_audio_ref = (out_mp4, plan.hook_duration_sec)

            audio_lock = AudioLockReport(
                passed=len(audio_issues) == 0,
                expected_has_audio=plan.expect_audio,
                actual_has_audio=bool(out_probe.has_audio),
                av_sync_delta_ms=round(av_delta_ms, 2),
                body_sfx_expected_count=len(plan.baseline_body_cues),
                body_sfx_preserved=body_sfx_preserved,
                body_audio_corr=body_audio_corr,
                body_audio_lag_ms=body_audio_lag_ms,
                body_audio_checked=body_audio_checked,
                body_audio_reference=body_audio_ref_label,
                polish_audio=polish_audio,
                issues=tuple(audio_issues),
            )

            qa = run_deterministic_qa(
                plan.timeline,
                source_map=plan.source_map,
                render_report={
                    "ok": len(verify_issues) == 0 and render_res.ok,
                    "issues": list(render_res.issues) + list(verify_issues),
                    "av_sync_delta_ms": av_delta_ms,
                    "probe": {
                        "width": out_probe.width,
                        "height": out_probe.height,
                        "duration": out_probe.duration,
                    },
                    "font_manifest": render_res.font_manifest,
                },
                check_asset_files_exist=True,
            )

            trial_issues.extend(audio_issues)
            ok = qa.passed and plan.body_timing_lock.passed and audio_lock.passed and len(trial_issues) == 0
            if not ok:
                pack_issues.extend(f"{plan.trial_id}:{msg}" for msg in trial_issues)

            items.append(
                HookTrialExportItem(
                    trial_id=plan.trial_id,
                    slot_index=plan.slot_index,
                    label=plan.label,
                    alternate_source_id=plan.alternate_source_id,
                    output_path=out_mp4,
                    contact_sheet_path=sheet_out,
                    source_map_hash=plan.source_map_hash,
                    hook_frames=plan.hook_frames,
                    body_frames=plan.body_frames,
                    total_frames=actual_frames,
                    hook_duration_sec=plan.hook_duration_sec,
                    body_duration_sec=plan.body_duration_sec,
                    total_duration_sec=round(out_probe.duration, 4),
                    delta_from_baseline_sec=plan.delta_sec,
                    width=out_probe.width,
                    height=out_probe.height,
                    boundary_transition_style=plan.boundary_transition_style,
                    body_timing_lock=plan.body_timing_lock,
                    audio_lock=audio_lock,
                    qa_report=qa,
                    font_manifest=render_res.font_manifest,
                    warnings=tuple(trial_warnings),
                    elapsed_sec=round(time.monotonic() - t0, 3),
                    ok=ok,
                    issues=tuple(trial_issues),
                )
            )
        finally:
            for tmp_p in (tmp_pre, tmp_final, tmp_sheet):
                if tmp_p.exists():
                    tmp_p.unlink(missing_ok=True)
            if temp_cut_dir is not None:
                temp_cut_dir.cleanup()

    # Assert session itself was never mutated during hook trial generation.
    assert session.approved_version_id == orig_approved_id
    assert session.current_version.version_id == orig_version_id
    assert session.current_version.timeline_hash == orig_timeline_hash
    assert len(session.versions) == orig_version_count

    return HookTrialPackResult(
        ok=len(items) >= MIN_HOOK_TRIALS and all(it.ok for it in items) and len(pack_issues) == 0,
        pack_id=pack_id,
        session_id=session.session_id,
        approved_version_id=pack_meta["approved_version_id"],
        approved_timeline_hash=pack_meta["approved_timeline_hash"],
        baseline_source_map_hash=pack_meta["baseline_source_map_hash"],
        opening_span_id=pack_meta["opening_span_id"],
        baseline_opening_source_id=pack_meta["baseline_opening_source_id"],
        baseline_opening_duration_sec=pack_meta["baseline_opening_duration_sec"],
        body_span_count=pack_meta["body_span_count"],
        body_duration_sec=pack_meta["body_duration_sec"],
        polish_audio=polish_audio,
        enable_bed=enable_bed,
        trials=tuple(items),
        omitted_alternate_source_ids=pack_meta["omitted_alternate_source_ids"],
        baseline_audio_checked=any(
            it.audio_lock.body_audio_reference == "baseline" and it.audio_lock.body_audio_checked
            for it in items
        ),
        elapsed_sec=round(time.monotonic() - t_pack, 3),
        issues=tuple(pack_issues),
    )


__all__ = [
    "AudioLockReport",
    "BodyTimingLockReport",
    "HookCandidate",
    "HookTakeSpec",
    "HookTrialError",
    "HookTrialExportItem",
    "HookTrialPackResult",
    "HookTrialPlan",
    "HookTrialValidationError",
    "InsufficientAlternateTakesError",
    "MAX_HOOK_TRIALS",
    "MIN_HOOK_TRIALS",
    "UntrustedHookSourceError",
    "build_hook_trial_plans",
    "derive_hook_trial_audio_plan",
    "export_hook_trials",
    "list_hook_candidates",
    "make_hook_trial_pack_id",
    "measure_body_audio_correlation",
    "validate_approved_multitake_session",
    "verify_body_timing_lock",
]
