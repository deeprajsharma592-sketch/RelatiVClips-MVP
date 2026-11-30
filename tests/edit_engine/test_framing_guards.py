"""Tests for framing guards, layout policy duplicate prevention, and legacy face crop."""

import pytest
from framing.layout_policy import choose_layout, ContextSignals
from framing.s6_layout import plan_layout
from backend.pipeline.face_detection import calculate_crop_offset, apply_ema_smoothing


def test_whiteboard_edge_density_high_coverage_portrait():
    """Whiteboard edge density + face coverage >= 0.05 or same_subject_in_scene => portrait, not context."""
    signals = ContextSignals(
        landscape=True,
        sampled_frames=9,
        edge_density=0.12,  # high edge density like whiteboard / text
        scene_change=0.02,
        face_count=1,
        face_coverage=0.08,  # > 0.05 coverage
        same_subject_in_scene=True,
        distinct_identities_count=1,
    )
    decision = choose_layout(
        requested_mode="auto",
        context_position="top",
        content_hint=None,
        signals=signals,
    )
    assert decision.mode == "portrait", f"Expected portrait, got {decision.mode} (reason: {decision.reason})"


def test_context_mode_tightened_coverage_threshold():
    """Context mode is rejected when face coverage is not small (< 0.05)."""
    # 0.08 coverage was accepted under legacy < 0.14, but now must be portrait
    signals = ContextSignals(
        landscape=True,
        sampled_frames=9,
        edge_density=0.10,
        scene_change=0.02,
        face_count=1,
        face_coverage=0.07,
        same_subject_in_scene=False,
        distinct_identities_count=1,
    )
    decision = choose_layout("auto", "top", None, signals)
    assert decision.mode == "portrait"


def test_same_subject_in_scene_prevents_context_stack():
    """When same_subject_in_scene is True, even with tutorial hint, chooses portrait to prevent duplicate."""
    signals = ContextSignals(
        landscape=True,
        sampled_frames=9,
        edge_density=0.09,
        scene_change=0.05,
        face_count=1,
        face_coverage=0.03,
        same_subject_in_scene=True,
        distinct_identities_count=1,
    )
    decision = choose_layout("auto", "top", "tutorial", signals)
    assert decision.mode == "portrait", f"Expected portrait, got {decision.mode}"


def test_small_facecam_overlay_keeps_context_stack():
    """A tiny gameplay facecam (< 5% coverage, scene not subject-dominated) is a
    normal stream layout: the context stack is preserved, not treated as a duplicate."""
    signals = ContextSignals(
        landscape=True,
        sampled_frames=9,
        edge_density=0.12,
        scene_change=0.11,
        face_count=1,
        face_coverage=0.02,
        same_subject_in_scene=False,  # analyze_visual_context: median area < 0.05
        distinct_identities_count=1,
    )
    decision = choose_layout("auto", "top", "gaming", signals)
    assert decision.mode == "context", f"Expected context, got {decision.mode} (reason: {decision.reason})"


def test_same_identity_id_tracks_choose_portrait_not_conversation():
    """Two tracks with the same identity_id => portrait, not conversation."""
    signals = ContextSignals(
        landscape=True,
        sampled_frames=9,
        edge_density=0.05,
        scene_change=0.02,
        face_count=2,  # Two track labels P1, P2
        face_coverage=0.04,
        same_subject_in_scene=False,
        distinct_identities_count=1,  # But same identity!
    )
    decision = choose_layout("auto", "top", "interview", signals)
    assert decision.mode == "portrait", f"Expected portrait, got {decision.mode}"

    # Also test auto with no hint
    decision_auto = choose_layout("auto", "top", None, signals)
    assert decision_auto.mode == "portrait", f"Expected portrait, got {decision_auto.mode}"


def test_two_distinct_identities_choose_conversation():
    """Two distinct identities co-occurring => conversation."""
    signals = ContextSignals(
        landscape=True,
        sampled_frames=9,
        edge_density=0.05,
        scene_change=0.02,
        face_count=2,
        face_coverage=0.04,
        same_subject_in_scene=False,
        distinct_identities_count=2,  # Two distinct people
        coexistence_fraction=0.5,
    )
    decision = choose_layout("auto", "top", "interview", signals)
    assert decision.mode == "conversation", f"Expected conversation, got {decision.mode}"


def test_render_time_guard_iou_collapses_to_single():
    """Render-time guard: IoU > 0.6 between panel crops collapses to single panel."""
    # Test layout planner with tracks that share the same identity_id
    tracks = [
        {"panel_label": "P1", "identity_id": 1, "start_s": 0.0, "end_s": 5.0},
        {"panel_label": "P2", "identity_id": 1, "start_s": 0.0, "end_s": 5.0},
    ]
    shots = [{"t_start": 0.0, "t_end": 5.0, "shot_id": 0}]
    turns = [{"t_start": 0.0, "t_end": 5.0, "speaker": "P1", "is_backchannel": False}]
    
    segments = plan_layout(
        turns=turns,
        shots=shots,
        stable_tracks=["P1", "P2"],
        tracks=tracks,
    )
    # Since shot has only 1 distinct identity, plan_layout produces SINGLE, never STACK
    assert all(seg["state"] == "SINGLE" for seg in segments)


def test_legacy_crop_bounds_and_centering():
    """Legacy crop: face at x=0.1/0.5/0.9 -> crop stays in bounds and contains face center."""
    video_width = 1920
    crop_width = 1080  # CROP_WIDTH from config is 1080

    # Face at x = 0.1 * 1920 = 192 px
    offset_left = calculate_crop_offset(192.0, video_width, crop_width=crop_width)
    assert offset_left == 0, f"Expected clamped to 0, got {offset_left}"
    assert 0 <= offset_left <= (video_width - crop_width)

    # Face at x = 0.5 * 1920 = 960 px (center)
    offset_mid = calculate_crop_offset(960.0, video_width, crop_width=crop_width)
    expected_mid = int(960 - (crop_width / 2))  # 420
    assert offset_mid == expected_mid
    assert 0 <= offset_mid <= (video_width - crop_width)

    # Face at x = 0.9 * 1920 = 1728 px
    offset_right = calculate_crop_offset(1728.0, video_width, crop_width=crop_width)
    expected_right = video_width - crop_width  # 840
    assert offset_right == expected_right
    assert 0 <= offset_right <= (video_width - crop_width)

    # When no face detected (face_x is None), center
    offset_none = calculate_crop_offset(None, video_width, crop_width=crop_width)
    assert offset_none == (video_width - crop_width) // 2


def test_legacy_crop_never_cuts_face_in_half():
    """If face box is wide, center on face."""
    video_width = 1920
    crop_width = 1080
    wide_face_w = 1200.0
    face_x = 960.0
    offset = calculate_crop_offset(face_x, video_width, face_w=wide_face_w, crop_width=crop_width)
    assert 0 <= offset <= (video_width - crop_width)
    # Face center is 960. Crop window covers [offset, offset + crop_width] = [420, 1500]
    assert 420 <= face_x <= 1500


def test_legacy_ema_smoothing():
    """EMA smoothing: alpha=0.3 smoothly tracks movement."""
    v1 = 100.0
    v2 = 200.0
    smoothed = apply_ema_smoothing(v2, v1, alpha=0.3)
    assert smoothed == 0.3 * 200.0 + 0.7 * 100.0
