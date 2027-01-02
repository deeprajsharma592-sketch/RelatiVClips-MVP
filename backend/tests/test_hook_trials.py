"""Offline tests for Step 13 multi-take alternative opening hook trial exports.

Runs real tiny synthetic FFmpeg renders with distinct hook audio frequencies/colors
and a shared locked body segment. Zero network, LLM, or paid API calls.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image
import pytest

from backend.pipeline.unified_edit import (
    ApprovalRequiredError,
    EditSessionState,
    ExportCostLedger,
    SceneLockedError,
    timeline_from_dict,
)
from backend.pipeline.unified_edit.audio_polish import derive_audio_plan
from backend.pipeline.unified_edit.hook_trials import (
    HookTakeSpec,
    HookTrialValidationError,
    InsufficientAlternateTakesError,
    UntrustedHookSourceError,
    build_hook_trial_plans,
    derive_hook_trial_audio_plan,
    export_hook_trials,
    list_hook_candidates,
    measure_body_audio_correlation,
)
from backend.pipeline.unified_edit.parity import _ssim_luma
from backend.routers import auth_router, unified_edit_router, unified_hook_trials
from backend.services import unified_edit_store

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
HAS_FFMPEG = bool(FFMPEG and FFPROBE)


# ---------------------------------------------------------------------------
# Helpers (synthetic offline talking-head takes with real speech-band tones)
# ---------------------------------------------------------------------------


def _make_take_video(
    path: Path,
    *,
    color: str,
    freq_hz: int = 440,
    duration: float = 2.0,
    fps: int = 10,
    width: int = 360,
    height: int = 640,
    with_audio: bool = True,
    modulated: bool = True,
) -> Path:
    cmd = [
        FFMPEG, "-nostdin", "-v", "error", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s={width}x{height}:r={fps}:d={duration}",
    ]
    if with_audio:
        # Modulate amplitude slightly so correlation reflects real temporal alignment, not pure periodicity.
        if modulated:
            expr = f"0.45*sin(2*PI*{freq_hz}*t)*(0.55+0.45*sin(2*PI*3.1*t))"
            cmd.extend(["-f", "lavfi", "-i", f"aevalsrc={expr}:s=48000:d={duration}"])
        else:
            cmd.extend(["-f", "lavfi", "-i", f"sine=frequency={freq_hz}:sample_rate=48000:duration={duration}"])
        cmd.extend(["-c:a", "aac", "-b:a", "128k"])
    cmd.extend([
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(path),
    ])
    subprocess.run(cmd, check=True, timeout=30)
    return path


def _make_words(text: str, start: float, end: float, source_id: str, span_id: str) -> list[dict]:
    toks = text.split()
    step = (end - start) / max(1, len(toks))
    return [
        {
            "word": tok,
            "start": round(start + i * step, 4),
            "end": round(start + (i + 1) * step - 0.02, 4),
            "source_id": source_id,
            "source_start": round(i * step, 4),
            "source_end": round((i + 1) * step - 0.02, 4),
            "span_id": span_id,
        }
        for i, tok in enumerate(toks)
    ]


def _make_multitake_session(
    media_dir: Path,
    *,
    approved: bool = True,
    fps: int = 10,
    with_audio: bool = True,
    alt_with_audio: bool = True,
    include_third_alt: bool = True,
    include_fourth_alt: bool = False,
    body_dur: float = 2.4,
    include_body_diagram: bool = True,
) -> tuple[EditSessionState, dict[str, str]]:
    base_hook = _make_take_video(
        media_dir / "hook_base.mp4", color="#1E3A5F", freq_hz=260, duration=2.0, fps=fps, with_audio=with_audio
    )
    alt_a = _make_take_video(
        media_dir / "hook_alt_a.mp4", color="#DC2626", freq_hz=330, duration=1.4, fps=fps, with_audio=alt_with_audio
    )
    alt_b = _make_take_video(
        media_dir / "hook_alt_b.mp4", color="#EAB308", freq_hz=560, duration=2.6, fps=fps, with_audio=alt_with_audio
    )
    body = _make_take_video(
        media_dir / "body.mp4", color="#14532D", freq_hz=440, duration=body_dur, fps=fps, with_audio=with_audio
    )
    raw_sources = {
        "hook_base": str(base_hook),
        "hook_alt_a": str(alt_a),
        "hook_alt_b": str(alt_b),
        "body_1": str(body),
    }
    alternate_takes = [
        {
            "take_id": "alt_hook_a",
            "source_id": "hook_alt_a",
            "source_path": str(alt_a),
            "span_id": "span_1",
            "source_start": 0.0,
            "source_end": 1.4,
            "duration": 1.4,
            "text": "Stop wasting hours on slow hooks",
            "reason": "rejected_alternate_hook_a",
            "words": _make_words("Stop wasting hours on slow hooks", 0.0, 1.35, "hook_alt_a", "span_1"),
        },
        {
            "take_id": "alt_hook_b",
            "source_id": "hook_alt_b",
            "source_path": str(alt_b),
            "span_id": "span_1",
            "source_start": 0.0,
            "source_end": 2.6,
            "duration": 2.6,
            "text": "Here is the single hook mistake costing your channel views",
            "reason": "rejected_alternate_hook_b",
            "words": _make_words(
                "Here is the single hook mistake costing your channel views", 0.0, 2.52, "hook_alt_b", "span_1"
            ),
        },
    ]
    if include_third_alt:
        alt_c = _make_take_video(
            media_dir / "hook_alt_c.mp4", color="#7C3AED", freq_hz=720, duration=2.0, fps=fps, with_audio=alt_with_audio
        )
        raw_sources["hook_alt_c"] = str(alt_c)
        alternate_takes.append({
            "take_id": "alt_hook_c",
            "source_id": "hook_alt_c",
            "source_path": str(alt_c),
            "span_id": "span_1",
            "source_start": 0.0,
            "source_end": 2.0,
            "duration": 2.0,
            "text": "Three seconds decide whether viewers stay or scroll",
            "reason": "rejected_alternate_hook_c",
            "words": _make_words(
                "Three seconds decide whether viewers stay or scroll", 0.0, 1.92, "hook_alt_c", "span_1"
            ),
        })
    if include_fourth_alt:
        alt_d = _make_take_video(
            media_dir / "hook_alt_d.mp4", color="#0F766E", freq_hz=860, duration=1.8, fps=fps, with_audio=alt_with_audio
        )
        raw_sources["hook_alt_d"] = str(alt_d)
        alternate_takes.append({
            "take_id": "alt_hook_d",
            "source_id": "hook_alt_d",
            "source_path": str(alt_d),
            "span_id": "span_1",
            "source_start": 0.0,
            "source_end": 1.8,
            "duration": 1.8,
            "text": "Watch this retention fix in action",
            "reason": "rejected_alternate_hook_d",
            "words": _make_words("Watch this retention fix in action", 0.0, 1.72, "hook_alt_d", "span_1"),
        })

    total = round(2.0 + body_dur, 4)
    body_mid = round(2.0 + body_dur * 0.5, 4)
    scenes = [
        {
            "id": "scene_hook",
            "primitive": "speaker_camera",
            "start": 0.0,
            "end": 2.0,
            "params": {"motion": "push_in", "zoom_amount": 0.05},
        },
        {
            "id": "scene_body_1",
            "primitive": "kinetic_typo" if include_body_diagram else "speaker_camera",
            "start": 2.0,
            "end": body_mid,
            "params": (
                {
                    "surface": "paper",
                    "kicker": "CORE INSIGHT",
                    "hero": "Retention",
                    "hero_size": 144,
                    "transition_in": "cut",
                }
                if include_body_diagram
                else {"motion": "none", "transition_in": "cut"}
            ),
        },
        {
            "id": "scene_body_2",
            "primitive": "speaker_camera",
            "start": body_mid,
            "end": total,
            "params": {"motion": "none", "transition_in": "cut"},
        },
    ]
    tl = timeline_from_dict({
        "version": "1.0",
        "title": "Multi-Take Hook Trials",
        "width": 360,
        "height": 640,
        "fps": fps,
        "duration": total,
        "art_direction": {"preset": "minimal_editorial", "pacing": {"transition_sec": 0.1}},
        "camera_tracks": [
            {"start": 0.0, "end": 2.0, "crop_x": 0.5, "motion": "none", "caption_y": 0.70},
            {"start": 2.0, "end": total, "crop_x": 0.48, "motion": "push_in", "caption_y": 0.72},
        ],
        "captions": [
            {"start": 0.1, "end": 1.85, "lead": "Original", "hero": "hook"},
            {
                "start": 2.15,
                "end": round(body_mid - 0.1, 3),
                "lead": "The body stays",
                "hero": "locked",
                "underline_start": 2.35,
                "underline_end": 2.85,
                "underline_color": "accent",
            },
            {
                "start": round(body_mid + 0.15, 3),
                "end": round(total - 0.15, 3),
                "lead": "Final",
                "hero": "payoff",
            },
        ],
        "scenes": scenes,
        "metadata": {
            "story_plan": {
                "protected_moments": [
                    {"start": 2.2, "end": 2.9, "kind": "claim", "reason": "body claim"}
                ]
            }
        },
    })
    source_map = {
        "total_raw_duration": 2.0 + body_dur,
        "cut_duration": total,
        "spans": [
            {
                "span_id": "span_1",
                "source_id": "hook_base",
                "source_path": str(base_hook),
                "source_start": 0.0,
                "source_end": 2.0,
                "cut_start": 0.0,
                "cut_end": 2.0,
            },
            {
                "span_id": "span_2",
                "source_id": "body_1",
                "source_path": str(body),
                "source_start": 0.0,
                "source_end": body_dur,
                "cut_start": 2.0,
                "cut_end": total,
            },
        ],
        "words": (
            _make_words("Original hook line here", 0.0, 1.9, "hook_base", "span_1")
            + [
                {**w, "start": round(w["start"] + 2.0, 4), "end": round(w["end"] + 2.0, 4)}
                for w in _make_words("The body stays locked final payoff", 0.0, body_dur - 0.1, "body_1", "span_2")
            ]
        ),
        "rejected_takes": alternate_takes,
    }
    sess = EditSessionState(
        session_id="sess_hook_trials_1",
        initial_timeline=tl,
        source_map=source_map,
        raw_sources=raw_sources,
        alternate_takes=alternate_takes,
    )
    if approved:
        sess.approve_current()
    return sess, raw_sources


def _dominant_hz(video_path: Path, *, at_sec: float, dur_sec: float) -> float:
    pcm = subprocess.check_output(
        [
            FFMPEG, "-nostdin", "-v", "error",
            "-ss", f"{at_sec:.3f}", "-t", f"{dur_sec:.3f}",
            "-i", str(video_path),
            "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1",
        ],
        timeout=20,
    )
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    spec = np.abs(np.fft.rfft(samples))
    freqs = np.fft.rfftfreq(len(samples), d=1.0 / 16000.0)
    spec[0] = 0.0
    return float(freqs[int(np.argmax(spec))])


def _decode_gray(video_path: Path, *, at_sec: float, size: tuple[int, int] = (90, 160)) -> np.ndarray:
    w, h = size
    raw = subprocess.check_output(
        [
            FFMPEG, "-nostdin", "-v", "error",
            "-ss", f"{at_sec:.3f}", "-i", str(video_path),
            "-vf", f"scale={w}:{h}", "-frames:v", "1",
            "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
        ],
        timeout=20,
    )
    return np.frombuffer(raw, dtype=np.uint8).reshape((h, w)).astype(np.float64)


def _decode_rgb_mean(video_path: Path, *, at_sec: float) -> tuple[float, float, float]:
    raw = subprocess.check_output(
        [
            FFMPEG, "-nostdin", "-v", "error",
            "-ss", f"{at_sec:.3f}", "-i", str(video_path),
            "-vf", "scale=32:32", "-frames:v", "1",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
        ],
        timeout=20,
    )
    arr = np.frombuffer(raw, dtype=np.uint8).reshape((32, 32, 3)).astype(np.float64)
    return tuple(float(arr[:, :, ch].mean()) for ch in range(3))  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Unit & Validation Tests
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_validation_guards_approval_multitake_locks_and_duplicates(tmp_path: Path):
    sess_unapproved, raw = _make_multitake_session(tmp_path, approved=False)
    with pytest.raises(ApprovalRequiredError):
        build_hook_trial_plans(sess_unapproved, validated_raw_sources=raw)

    sess, raw = _make_multitake_session(tmp_path, approved=True, include_fourth_alt=True)
    # Explicit export flag required
    with pytest.raises(ApprovalRequiredError):
        export_hook_trials(
            sess,
            output_dir=tmp_path / "out",
            validated_raw_sources=raw,
            explicit_export=False,
        )

    # Stale hash rejected
    with pytest.raises(HookTrialValidationError, match="hash mismatch"):
        build_hook_trial_plans(
            sess,
            validated_raw_sources=raw,
            approved_version_id=sess.current_version.version_id,
            approved_timeline_hash="deadbeef0000",
        )

    # 1 or 4 or duplicate or baseline-matching rejected
    with pytest.raises(InsufficientAlternateTakesError):
        build_hook_trial_plans(sess, validated_raw_sources=raw, alternate_source_ids=["hook_alt_a"])
    with pytest.raises(HookTrialValidationError, match="At most 3"):
        build_hook_trial_plans(
            sess,
            validated_raw_sources=raw,
            alternate_source_ids=["hook_alt_a", "hook_alt_b", "hook_alt_c", "hook_alt_d"],
        )
    with pytest.raises(HookTrialValidationError, match="Duplicate"):
        build_hook_trial_plans(
            sess,
            validated_raw_sources=raw,
            alternate_source_ids=["hook_alt_a", "hook_alt_a"],
        )
    with pytest.raises(HookTrialValidationError, match="not a preserved alternate take"):
        build_hook_trial_plans(
            sess,
            validated_raw_sources=raw,
            alternate_source_ids=["hook_base", "hook_alt_a"],
        )

    # Auto-selection picks first 3 distinct eligible takes and records omitted 4th
    plans, meta = build_hook_trial_plans(sess, validated_raw_sources=raw, allowed_roots=[tmp_path])
    assert [p.alternate_source_id for p in plans] == ["hook_alt_a", "hook_alt_b", "hook_alt_c"]
    assert meta["omitted_alternate_source_ids"] == ("hook_alt_d",)

    # Locked BODY scene is allowed and preserved verbatim
    sess.lock_scene("scene_body_1")
    sess.lock_scene("scene_body_2")
    plans_locked_body, _ = build_hook_trial_plans(sess, validated_raw_sources=raw)
    for p in plans_locked_body:
        assert p.body_timing_lock.passed
        assert p.body_timing_lock.locked_body_scenes_untouched
        assert set(p.locked_body_scene_ids) == {"scene_body_1", "scene_body_2"}

    # Locked OPENING scene refuses fail-closed
    sess.lock_scene("scene_hook")
    with pytest.raises(SceneLockedError):
        build_hook_trial_plans(sess, validated_raw_sources=raw)


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_body_span_take_and_baseline_window_and_single_span_and_root_escape(tmp_path: Path):
    sess, raw = _make_multitake_session(tmp_path, approved=True)
    # Alternate take tied to body span must be rejected
    sess.alternate_takes.append({
        "take_id": "alt_body",
        "source_id": "body_alt",
        "span_id": "span_2",
        "source_start": 0.0,
        "source_end": 1.5,
        "text": "body alternate",
        "words": [],
    })
    raw["body_alt"] = raw["hook_alt_a"]
    with pytest.raises(HookTrialValidationError, match="body span"):
        build_hook_trial_plans(
            sess, validated_raw_sources=raw, alternate_source_ids=["hook_alt_a", "body_alt"]
        )

    # Disallowed root rejects symlink/outside path
    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(UntrustedHookSourceError):
        build_hook_trial_plans(
            sess,
            validated_raw_sources=raw,
            allowed_roots=[outside],
            alternate_source_ids=["hook_alt_a", "hook_alt_b"],
        )

    # Duplicate baseline opening window rejected even if listed in alternate_takes
    sess.alternate_takes.append({
        "take_id": "dup_open",
        "source_id": "hook_base",
        "span_id": "span_1",
        "source_start": 0.0,
        "source_end": 2.0,
        "text": "same opening",
        "words": [],
    })
    eligible, all_cands = list_hook_candidates(sess, validated_raw_sources=raw)
    assert any(c.ineligible_reason == "matches_approved_opening" for c in all_cands)
    assert any(c.ineligible_reason == "bound_to_body_span" for c in all_cands)
    assert len(eligible) == 3

    # Only 1 eligible alternate fails closed
    sess.alternate_takes = sess.alternate_takes[:1]
    with pytest.raises(InsufficientAlternateTakesError):
        build_hook_trial_plans(sess, validated_raw_sources=raw)

    # Single-span session (no locked body) rejected
    single_sm = {
        "total_raw_duration": 2.0,
        "cut_duration": 2.0,
        "spans": [sess.current_source_map["spans"][0]],
        "words": [],
    }
    single_tl = timeline_from_dict({
        "width": 360, "height": 640, "fps": 10, "duration": 2.0,
        "scenes": [{"id": "s1", "primitive": "speaker_camera", "start": 0.0, "end": 2.0, "params": {}}],
    })
    single_sess = EditSessionState(
        session_id="sess_single",
        initial_timeline=single_tl,
        source_map=single_sm,
        raw_sources=raw,
        alternate_takes=sess.alternate_takes,
    )
    single_sess.approve_current()
    with pytest.raises(HookTrialValidationError, match="multi-take session"):
        build_hook_trial_plans(single_sess, validated_raw_sources=raw)


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_locked_body_timing_underlines_protected_moments_and_sfx_lead(tmp_path: Path):
    sess, raw = _make_multitake_session(tmp_path, approved=True)
    # Remove words on alt_a to verify proportional caption fallback + explicit warning.
    sess.alternate_takes[0]["words"] = []

    # Add a body editorial_cutout scene whose whoosh lead sits at old_body_start - 0.06s.
    tl_dict = sess.current_version.timeline_dict
    tl_dict["scenes"][0] = {
        "id": "scene_hook",
        "primitive": "speaker_camera",
        "start": 0.0,
        "end": 2.0,
        "params": {"motion": "punch_in", "zoom_amount": 0.05},
    }
    tl_dict["scenes"][1] = {
        "id": "scene_body_1",
        "primitive": "kinetic_typo",
        "start": 2.0,
        "end": 3.2,
        "params": {"surface": "paper", "kicker": "BODY", "hero": "Core", "transition_in": "cut"},
    }
    # Add second opening scene with concept_diagram reveal_sec to test scaling.
    tl_dict["scenes"] = [
        {"id": "scene_hook_a", "primitive": "speaker_camera", "start": 0.0, "end": 1.0, "params": {"motion": "punch_in"}},
        {
            "id": "scene_hook_b",
            "primitive": "concept_diagram",
            "start": 1.0,
            "end": 2.0,
            "params": {
                "surface": "primary",
                "diagram_kind": "step_cards",
                "nodes": ["A", "B"],
                "reveal_sec": [0.1, 0.7],
            },
        },
        tl_dict["scenes"][1],
        tl_dict["scenes"][2],
    ]
    sess.apply_scene_revision([])  # no-op check
    # Create fresh session with modified timeline directly so we don't mutate approval
    sess2 = EditSessionState(
        session_id="sess_sfx_lock",
        initial_timeline=timeline_from_dict(tl_dict),
        source_map=sess.current_source_map,
        raw_sources=raw,
        alternate_takes=sess.alternate_takes,
    )
    sess2.lock_scene("scene_body_1")
    sess2.approve_current()

    plans, _ = build_hook_trial_plans(sess2, validated_raw_sources=raw, alternate_source_ids=["hook_alt_a", "hook_alt_b"])
    plan_a, plan_b = plans
    assert "alternate_words_missing_proportional_captions" in plan_a.warnings
    assert "alternate_words_missing_proportional_captions" not in plan_b.warnings

    # Shorter hook (-0.6s) and longer hook (+0.6s) both preserve body timing verbatim.
    assert abs(plan_a.delta_sec - (-0.6)) < 1e-3
    assert abs(plan_b.delta_sec - 0.6) < 1e-3
    for p in (plan_a, plan_b):
        assert p.body_timing_lock.passed
        # Underlines on body caption shifted by exact delta_sec
        body_caps = [c for c in p.timeline.captions if c.hero == "locked"]
        assert len(body_caps) == 1
        assert abs(body_caps[0].underline_start - (2.35 + p.delta_sec)) < 0.002
        assert abs(body_caps[0].underline_end - (2.85 + p.delta_sec)) < 0.002
        # Protected moments shifted by exact delta_sec
        pms = p.timeline.metadata["story_plan"]["protected_moments"]
        assert abs(pms[0]["start"] - (2.2 + p.delta_sec)) < 0.002
        # Opening concept_diagram reveal_sec stayed valid inside resized opening scene
        diag = next(sc for sc in p.timeline.scenes if sc.id == "scene_hook_b")
        assert all(0.0 <= t < (diag.end - diag.start) for t in diag.params["reveal_sec"])
        # Locked body SFX cue shifted by exact delta_sec AND never suppressed by hook cue!
        base_body_cues = [
            c for c in derive_audio_plan(sess2.current_timeline).cues if c.reason.startswith("scene_body_")
        ]
        assert len(base_body_cues) == len(p.baseline_body_cues) >= 1
        for bc, tc in zip(base_body_cues, p.baseline_body_cues):
            assert tc.kind == bc.kind
            assert tc.reason == bc.reason
            assert abs(tc.at_sec - (bc.at_sec + p.delta_sec)) < 0.002

    # Direct test: body editorial_cutout whoosh lead (-0.06s before body start) is locked verbatim
    # even when a hook punch_in sits inside MIN_CUE_SPACING_SEC of that body cue.
    tl_lead = sess2.current_version.timeline_dict
    tl_lead["scenes"] = [
        {"id": "scene_hook_a", "primitive": "speaker_camera", "start": 0.0, "end": 1.0, "params": {"motion": "punch_in"}},
        {"id": "scene_hook_b", "primitive": "speaker_camera", "start": 1.0, "end": 2.0, "params": {"motion": "punch_in"}},
        {"id": "scene_body_1", "primitive": "editorial_cutout", "start": 2.0, "end": 3.2, "params": {"surface": "primary", "kicker": "BODY", "hero": "Core", "transition_in": "cut"}},
        tl_lead["scenes"][3],
    ]
    tl_lead_obj = timeline_from_dict(tl_lead)
    sess3 = EditSessionState(
        session_id="sess_sfx_lead",
        initial_timeline=tl_lead_obj,
        source_map=sess.current_source_map,
        raw_sources=raw,
        alternate_takes=sess.alternate_takes,
    )
    sess3.approve_current()
    plans_lead, _ = build_hook_trial_plans(sess3, validated_raw_sources=raw, alternate_source_ids=["hook_alt_a", "hook_alt_b"])
    for pl in plans_lead:
        # Whoosh lead for scene_body_1 must sit at exactly (new_hook_dur - 0.06s).
        whooshes = [c for c in pl.baseline_body_cues if c.reason == "scene_body_1:editorial_cutout"]
        assert len(whooshes) == 1
        assert abs(whooshes[0].at_sec - (pl.hook_duration_sec - 0.06)) < 0.002
        assert whooshes[0] in pl.audio_plan.cues
        # Hook punch_in at 1.0s (for alt_b stretched to 1.3s -> <0.9s before body whoosh) must be dropped, not body cue!
        for hc in pl.audio_plan.cues:
            if hc.reason.startswith("scene_hook_"):
                assert whooshes[0].at_sec - hc.at_sec >= 0.9 - 1e-5

    # Direct test: hook cue close to body start is dropped rather than dropping locked body cue
    plan_check, locked_cues = derive_hook_trial_audio_plan(
        sess2.current_timeline,
        plan_a.timeline,
        body_scene_ids={"scene_body_1", "scene_body_2"},
        delta_sec=plan_a.delta_sec,
    )
    assert all(c in plan_check.cues for c in locked_cues)


# ---------------------------------------------------------------------------
# Real FFmpeg Render & Audio Lock Tests
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
@pytest.mark.parametrize("polish_audio", [False, True])
def test_real_ffmpeg_export_three_alternate_hooks_preserving_body_video_and_audio(tmp_path: Path, polish_audio: bool):
    sess, raw = _make_multitake_session(
        tmp_path, approved=True, include_third_alt=True, include_body_diagram=False, body_dur=2.4
    )
    orig_hash = sess.current_version.timeline_hash
    orig_approved = sess.approved_version_id
    orig_versions = len(sess.versions)

    # Create real baseline cut master for direct body audio PCM comparison.
    from backend.services.unified_transcription import materialize_source_map_video

    baseline_cut = tmp_path / "baseline_cut.mp4"
    materialize_source_map_video(sess.current_source_map, raw, baseline_cut, fps=10)

    res = export_hook_trials(
        sess,
        output_dir=tmp_path / "packs",
        validated_raw_sources=raw,
        cut_cache_dir=tmp_path / "cuts",
        baseline_media_path=baseline_cut,
        allowed_roots=[tmp_path],
        approved_version_id=sess.current_version.version_id,
        approved_timeline_hash=orig_hash,
        alternate_source_ids=["hook_alt_a", "hook_alt_b", "hook_alt_c"],
        explicit_export=True,
        polish_audio=polish_audio,
    )

    assert res.ok, f"Hook trial pack failed: {res.issues}"
    assert res.baseline_audio_checked is True
    assert len(res.trials) == 3

    # Session state remained completely immutable.
    assert sess.current_version.timeline_hash == orig_hash
    assert sess.approved_version_id == orig_approved
    assert len(sess.versions) == orig_versions

    expected_freqs = {"hook_alt_a": 330.0, "hook_alt_b": 560.0, "hook_alt_c": 720.0}
    hook_colors = []
    body_frames = []
    for tr in res.trials:
        assert tr.ok, f"{tr.trial_id} issues: {tr.issues}"
        assert tr.output_path.is_file()
        assert tr.contact_sheet_path is not None and tr.contact_sheet_path.is_file()
        assert tr.width == 360 and tr.height == 640
        assert tr.body_timing_lock.passed
        assert tr.audio_lock.passed
        assert tr.audio_lock.av_sync_delta_ms <= 50.0
        assert tr.audio_lock.body_audio_checked is True
        assert tr.audio_lock.body_audio_reference == "baseline"
        assert tr.audio_lock.body_audio_corr is not None
        assert tr.audio_lock.body_audio_corr >= (0.90 if polish_audio else 0.95)
        assert tr.qa_report.passed

        # Hook segment carries the ACTUAL alternate take's audio frequency & visual color!
        hook_hz = _dominant_hz(tr.output_path, at_sec=0.3, dur_sec=0.7)
        assert abs(hook_hz - expected_freqs[tr.alternate_source_id]) <= 25.0
        hook_colors.append(_decode_rgb_mean(tr.output_path, at_sec=0.35))

        # Body segment carries the EXACT shared body frequency (~440Hz) and visual frame!
        body_check_t = tr.hook_duration_sec + 0.5
        body_hz = _dominant_hz(tr.output_path, at_sec=body_check_t, dur_sec=1.0)
        assert abs(body_hz - 440.0) <= 25.0
        body_frames.append(_decode_gray(tr.output_path, at_sec=tr.hook_duration_sec + 0.8))

    # Every trial hook frame is visually distinct from the other two trials.
    assert max(abs(hook_colors[0][c] - hook_colors[1][c]) for c in range(3)) > 40.0
    assert max(abs(hook_colors[1][c] - hook_colors[2][c]) for c in range(3)) > 40.0

    # Every trial body frame at (hook_duration + 0.8s) is nearly pixel-identical (SSIM > 0.98).
    assert _ssim_luma(body_frames[0], body_frames[1]) > 0.98
    assert _ssim_luma(body_frames[1], body_frames[2]) > 0.98

    # Cross-trial body PCM correlation is also high.
    corr, lag_ms = measure_body_audio_correlation(
        res.trials[0].output_path,
        res.trials[0].hook_duration_sec,
        res.trials[1].output_path,
        res.trials[1].hook_duration_sec,
        res.body_duration_sec,
    )
    assert corr is not None and corr >= (0.90 if polish_audio else 0.95)
    assert lag_ms is not None and abs(lag_ms) <= 30.0


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_audio_mismatch_fails_closed_and_video_only_exports_cleanly(tmp_path: Path):
    # Audio-less alternate hook paired with audio-bearing body MUST fail closed.
    dir_bad = tmp_path / "bad_audio"
    dir_bad.mkdir()
    sess_bad, raw_bad = _make_multitake_session(dir_bad, approved=True, with_audio=True, alt_with_audio=False)
    with pytest.raises(HookTrialValidationError, match="lacks an audio stream"):
        build_hook_trial_plans(sess_bad, validated_raw_sources=raw_bad)

    # Pure video-only session (no audio anywhere) exports 2 trials cleanly.
    dir_vo = tmp_path / "video_only"
    dir_vo.mkdir()
    sess_vo, raw_vo = _make_multitake_session(
        dir_vo, approved=True, with_audio=False, alt_with_audio=False, include_third_alt=False
    )
    res_vo = export_hook_trials(
        sess_vo,
        output_dir=dir_vo / "packs",
        validated_raw_sources=raw_vo,
        allowed_roots=[dir_vo],
        explicit_export=True,
        polish_audio=False,
    )
    assert res_vo.ok
    assert len(res_vo.trials) == 2
    assert all(not t.audio_lock.actual_has_audio and t.audio_lock.passed for t in res_vo.trials)


# ---------------------------------------------------------------------------
# Router API Integration Tests (Owner Isolation, Approval, Idempotency)
# ---------------------------------------------------------------------------


def _make_api_client(user_box: dict) -> TestClient:
    app = FastAPI()
    app.include_router(unified_edit_router.router)
    app.include_router(unified_hook_trials.router)

    async def _fake_user():
        return user_box["user"]

    app.dependency_overrides[auth_router.get_current_user] = _fake_user
    return TestClient(app)


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_router_owner_isolation_approval_gate_idempotency_and_no_path_leak(tmp_path: Path, monkeypatch):
    store_root = tmp_path / "store"
    monkeypatch.setenv("UNIFIED_EDIT_STORE_DIR", str(store_root))
    monkeypatch.setattr(unified_edit_router, "TEMP_DIR", tmp_path)
    monkeypatch.setattr(unified_hook_trials, "TEMP_DIR", tmp_path)

    user_a = SimpleNamespace(id="owner_alpha_01", email="siddharthc050505@gmail.com", is_admin=True)
    user_b = SimpleNamespace(id="owner_beta_02", email="deeprajsharma592@gmail.com", is_admin=False)
    user_outsider = SimpleNamespace(id="outsider_03", email="stranger@example.com", is_admin=False)
    box = {"user": user_a}
    client = _make_api_client(box)

    # Register owned media files strictly inside User A's isolated store.
    media_src = tmp_path / "src_gen"
    media_src.mkdir()
    sess, raw = _make_multitake_session(
        media_src, approved=False, include_third_alt=True, include_body_diagram=False
    )
    owned_raw: dict[str, str] = {}
    for sid, spath in raw.items():
        m = unified_edit_store.register_user_media_file(
            str(user_a.id),
            filename=f"{sid}.mp4",
            content_bytes=Path(spath).read_bytes(),
            media_id=f"med_{sid}",
        )
        mrec = unified_edit_store.get_user_media_record(str(user_a.id), m["media_id"])
        assert mrec is not None
        owned_raw[sid] = str(mrec["_internal_path"])

    # Rebuild session pointing at User A's isolated store paths.
    sm = sess.current_source_map
    for sp in sm["spans"]:
        sp["source_path"] = owned_raw[sp["source_id"]]
    alts = []
    for alt in sess.alternate_takes:
        alts.append({**alt, "source_path": owned_raw[alt["source_id"]]})
    sess_a = EditSessionState(
        session_id="sess_api_hooks_1",
        initial_timeline=sess.current_timeline,
        source_map=sm,
        raw_sources=owned_raw,
        alternate_takes=alts,
    )
    ledger = ExportCostLedger(job_id=sess_a.session_id)
    unified_edit_store.save_session_record(
        user_id=str(user_a.id),
        session=sess_a,
        cost_ledger=ledger,
        source_video_path=owned_raw["hook_base"],
        model_mode="test",
        model_used="test",
    )

    base = f"/api/v1/edit/unified/sessions/{sess_a.session_id}/hook-trials"

    # 1. Candidates endpoint before approval -> eligible=False, blocker=approval_required, zero paths leaked.
    c_resp = client.get(f"{base}/candidates")
    assert c_resp.status_code == 200
    c_json = c_resp.json()
    assert c_json["eligible"] is False
    assert c_json["blocker_code"] == "approval_required"
    assert c_json["eligible_count"] == 3
    assert str(store_root) not in json.dumps(c_json)

    # 2. Unapproved export attempt fails 409 (never auto-approves!).
    payload = {
        "explicit_export": True,
        "approved_version_id": sess_a.current_version.version_id,
        "approved_timeline_hash": sess_a.current_version.timeline_hash,
        "alternate_source_ids": ["hook_alt_a", "hook_alt_b"],
        "polish_audio": True,
    }
    unapproved = client.post(base, json=payload)
    assert unapproved.status_code == 409
    assert unapproved.json()["detail"]["code"] == "approval_required"

    # 3. Missing explicit_export fails 400.
    assert client.post(base, json={**payload, "explicit_export": False}).status_code == 400

    # 4. Approve session explicitly and retry.
    sess_a.approve_current()
    unified_edit_store.save_session_record(
        user_id=str(user_a.id),
        session=sess_a,
        cost_ledger=ledger,
        source_video_path=owned_raw["hook_base"],
        model_mode="test",
        model_used="test",
    )
    c_ready = client.get(f"{base}/candidates").json()
    assert c_ready["eligible"] is True

    # Stale hash fails 409.
    stale = client.post(base, json={**payload, "approved_timeline_hash": "deadbeef1234"})
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "approved_timeline_mismatch"

    # Valid 2-trial export succeeds!
    exp = client.post(base, json=payload)
    assert exp.status_code == 200, exp.text
    pack = exp.json()
    assert pack["ok"] is True
    assert pack["trial_count"] == 2
    assert pack["reused_existing_pack"] is False
    assert str(store_root) not in json.dumps(pack)
    assert "source_path" not in json.dumps(pack)
    assert pack["cost_ledger"]["actual_spend_usd"] == 0.0

    # Idempotent repeat returns existing pack without re-rendering.
    exp2 = client.post(base, json=payload)
    assert exp2.status_code == 200
    assert exp2.json()["reused_existing_pack"] is True
    assert exp2.json()["pack_id"] == pack["pack_id"]

    # List, manifest, MP4 download, and contact sheet download all work for User A.
    pack_id = pack["pack_id"]
    trial_id = pack["trials"][0]["trial_id"]
    assert len(client.get(base).json()["packs"]) == 1
    assert client.get(f"{base}/{pack_id}").status_code == 200
    mp4_resp = client.get(f"{base}/{pack_id}/{trial_id}")
    assert mp4_resp.status_code == 200
    assert mp4_resp.headers["content-type"] == "video/mp4"
    assert len(mp4_resp.content) > 1000
    sheet_resp = client.get(f"{base}/{pack_id}/{trial_id}/sheet")
    assert sheet_resp.status_code == 200
    assert sheet_resp.headers["content-type"] == "image/jpeg"

    # Path traversal rejected with 404.
    assert client.get(f"{base}/..%2F..%2Fsecret").status_code == 404
    assert client.get(f"{base}/{pack_id}/..%2Fmanifest").status_code == 404

    # Session remains approved and unmodified on v1.
    reloaded = unified_edit_store.load_session_record(str(user_a.id), sess_a.session_id)
    assert reloaded is not None
    assert reloaded["session"].approved_version_id == "v1"
    assert len(reloaded["session"].versions) == 1

    # 5. Owner isolation: User B gets 404 on EVERY route.
    box["user"] = user_b
    assert client.get(f"{base}/candidates").status_code == 404
    assert client.get(base).status_code == 404
    assert client.post(base, json=payload).status_code == 404
    assert client.get(f"{base}/{pack_id}").status_code == 404
    assert client.get(f"{base}/{pack_id}/{trial_id}").status_code == 404
    assert client.get(f"{base}/{pack_id}/{trial_id}/sheet").status_code == 404

    # 6. Non-beta outsider gets 403.
    box["user"] = user_outsider
    assert client.get(f"{base}/candidates").status_code == 403
    assert client.post(base, json=payload).status_code == 403

    # 7. Editing session after approval invalidates approval -> hook trials returns 409 again!
    box["user"] = user_a
    reloaded["session"].patch_scene("scene_body_2", params_patch={"motion": "push_in"})
    unified_edit_store.save_session_record(
        user_id=str(user_a.id),
        session=reloaded["session"],
        cost_ledger=reloaded["cost_ledger"],
        source_video_path=owned_raw["hook_base"],
        model_mode="test",
        model_used="test",
    )
    after_edit = client.post(base, json={
        **payload,
        "approved_version_id": reloaded["session"].current_version.version_id,
        "approved_timeline_hash": reloaded["session"].current_version.timeline_hash,
    })
    assert after_edit.status_code == 409
    assert after_edit.json()["detail"]["code"] == "approval_required"
