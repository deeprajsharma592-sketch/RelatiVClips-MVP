"""Unit tests for Phase 10 visual feedback and bounded refinement."""

from __future__ import annotations

import copy
from typing import Any, Dict, List

import pytest
from pydantic import ValidationError

from backend.pipeline.creative_director import DirectorModelConfig, DirectorModelGateway
from backend.pipeline.visual_feedback import (
    CritiqueIssue,
    StructuredCritique,
    check_duration_fps_alignment,
    check_safe_zones,
    check_text_subject_overlap,
    check_wcag_contrast,
    make_haiku_critique_callback,
    run_bounded_refinement,
    run_deterministic_checks,
)
from schemas.edit import EDIT_SCHEMA_VERSION_V2, validate_edit_document
from schemas.media_context import (
    CreativeContextPacket,
    FramingBox,
    MediaMetadata,
    SubjectTrack,
)


def _base_v2_doc() -> Dict[str, Any]:
    """Return a valid, frame-aligned EditDocumentV2 dict."""
    return {
        "clip_id": "clip_vf_01",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 3.0,
        "source": {
            "path": "/tmp/source.mp4",
            "sha256": "a" * 64,
        },
        "scene": [
            {
                "id": "bg_video",
                "kind": "video",
                "t0": 0.0,
                "t1": 3.0,
                "src": "/tmp/source.mp4",
                "transform": {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0, "z": 0},
            },
            {
                "id": "title_text",
                "kind": "text",
                "t0": 0.0,
                "t1": 3.0,
                "text": "BIG IDEA",
                "transform": {"x": 0.1, "y": 0.65, "w": 0.7, "h": 0.1, "z": 2},
            },
        ],
        "tracks": [
            {
                "id": "main_video",
                "kind": "video",
                "clips": [{"id": "c1", "t0": 0.0, "t1": 3.0, "node_ids": ["bg_video"]}],
            },
            {
                "id": "overlay_text",
                "kind": "text",
                "clips": [{"id": "c2", "t0": 0.0, "t1": 3.0, "node_ids": ["title_text"]}],
            },
        ],
        "transitions": [],
        "audio_cues": [],
        "meta": {
            "schema_version": EDIT_SCHEMA_VERSION_V2,
            "style_overrides": {
                "text_color": "#FFFFFF",
                "bg_color": "#0B0D12",
            },
        },
    }


def _make_context_packet(
    *,
    x: float = 0.25,
    y: float = 0.2,
    w: float = 0.4,
    h: float = 0.35,
) -> CreativeContextPacket:
    return CreativeContextPacket(
        clip_id="clip_vf_01",
        media=MediaMetadata(
            source_path="/tmp/source.mp4",
            duration_s=3.0,
            fps=30.0,
            width=1080,
            height=1920,
        ),
        subjects=[
            SubjectTrack(
                track_id=1,
                is_primary=True,
                t0=0.0,
                t1=3.0,
                boxes=[
                    FramingBox(t=0.5, x=x, y=y, w=w, h=h),
                    FramingBox(t=1.5, x=x, y=y, w=w, h=h),
                ],
                mean_box=FramingBox(t=1.0, x=x, y=y, w=w, h=h),
                safe_text_zone="bottom",
            )
        ],
        primary_subject_id=1,
    )


# --------------------------------------------------------------------------- #
# Pydantic model tests
# --------------------------------------------------------------------------- #


def test_structured_critique_models_and_dedup_patches() -> None:
    issue = CritiqueIssue(
        issue_id="safe_zone:title",
        category="safe_zone",
        severity="blocker",
        path="$.scene[1].transform",
        message="Outside safe zone",
        suggested_patches=[
            {"op": "set", "path": "$.scene[1].transform.x", "value": 0.1}
        ],
    )
    critique = StructuredCritique(
        approved=False,
        score=5.5,
        summary="Needs adjustment",
        issues=[issue],
        patch_ops=[
            {"op": "set", "path": "$.scene[1].transform.x", "value": 0.1},
            {"op": "set", "path": "$.scene[1].transform.y", "value": 0.6},
        ],
    )
    assert critique.has_blockers is True
    assert critique.blocker_count == 1
    assert critique.warning_count == 0
    ops = critique.all_patch_ops()
    assert len(ops) == 2
    assert ops[0]["path"] == "$.scene[1].transform.x"
    assert ops[1]["path"] == "$.scene[1].transform.y"

    with pytest.raises(ValidationError):
        CritiqueIssue(category="safe_zone", message="bad", unknown_field=1)  # type: ignore[call-arg]


# --------------------------------------------------------------------------- #
# Deterministic visual checks
# --------------------------------------------------------------------------- #


def test_safe_zone_check_detects_and_patches_out_of_bounds_text() -> None:
    doc = _base_v2_doc()
    assert check_safe_zones(doc) == []

    # Place text in bottom-right UI chrome area (violates vertical_9_16 safe zone)
    doc["scene"][1]["transform"] = {"x": 0.4, "y": 0.85, "w": 0.55, "h": 0.1, "z": 2}
    issues = check_safe_zones(doc)
    assert len(issues) == 1
    assert issues[0].category == "safe_zone"
    assert issues[0].severity == "blocker"
    assert issues[0].suggested_patches

    res = run_bounded_refinement(doc, max_iterations=2)
    assert res.approved is True
    assert res.iterations_run == 2
    assert check_safe_zones(res.document) == []


def test_wcag_contrast_check_detects_low_contrast_and_fixes() -> None:
    doc = _base_v2_doc()
    assert check_wcag_contrast(doc) == []

    doc["meta"]["style_overrides"] = {"text_color": "#222222", "bg_color": "#111111"}
    issues = check_wcag_contrast(doc)
    assert len(issues) == 1
    assert issues[0].category == "contrast"
    assert issues[0].severity == "blocker"
    assert issues[0].suggested_patches[0]["value"] == "#FFFFFF"

    res = run_bounded_refinement(doc, max_iterations=2)
    assert res.approved is True
    assert res.document["meta"]["style_overrides"]["text_color"] == "#FFFFFF"


def test_text_subject_overlap_check_detects_and_repositions() -> None:
    doc = _base_v2_doc()
    packet = _make_context_packet(x=0.2, y=0.2, w=0.5, h=0.35)

    # Initial text at y=0.65 does not overlap subject at y=[0.2, 0.55]
    assert check_text_subject_overlap(doc, context_packet=packet) == []

    # Move text directly over subject face
    doc["scene"][1]["transform"] = {"x": 0.15, "y": 0.25, "w": 0.6, "h": 0.12, "z": 2}
    issues = check_text_subject_overlap(doc, context_packet=packet)
    assert len(issues) == 1
    assert issues[0].category == "overlap"
    assert issues[0].severity == "blocker"
    assert issues[0].suggested_patches

    res = run_bounded_refinement(doc, context_packet=packet, max_iterations=2)
    assert res.approved is True
    assert check_text_subject_overlap(res.document, context_packet=packet) == []


def test_duration_fps_alignment_check_snaps_off_grid_timestamps() -> None:
    doc = _base_v2_doc()
    assert check_duration_fps_alignment(doc) == []

    # 1.25s is not on 30fps grid (37.5 frames)
    doc["scene"][1]["t1"] = 1.25
    issues = check_duration_fps_alignment(doc)
    assert len(issues) == 1
    assert issues[0].category == "timing"
    assert issues[0].path == "$.scene[1].t1"

    res = run_bounded_refinement(doc, max_iterations=2)
    assert res.approved is True
    assert check_duration_fps_alignment(res.document) == []
    assert validate_edit_document(res.document) == []


def test_run_deterministic_checks_combines_all_four_checks() -> None:
    doc = _base_v2_doc()
    doc["scene"][1]["t1"] = 1.25
    doc["scene"][1]["transform"] = {"x": 0.2, "y": 0.85, "w": 0.6, "h": 0.1, "z": 2}
    doc["meta"]["style_overrides"] = {"text_color": "#333333", "bg_color": "#111111"}
    packet = _make_context_packet(x=0.2, y=0.75, w=0.5, h=0.2)

    issues = run_deterministic_checks(doc, context_packet=packet)
    categories = {i.category for i in issues}
    assert categories == {"safe_zone", "contrast", "overlap", "timing"}


# --------------------------------------------------------------------------- #
# Pluggable Haiku callback + bounded refinement loop
# --------------------------------------------------------------------------- #


def test_haiku_critique_callback_parses_gateway_response() -> None:
    captured: List[Dict[str, Any]] = []

    def fake_request(
        url: str, headers: Any, payload: Dict[str, Any], timeout: float
    ) -> Dict[str, Any]:
        captured.append({"url": url, "payload": payload})
        return {
            "content": [
                {
                    "type": "text",
                    "text": (
                        '{"approved": false, "score": 6.5, "summary": "Move title higher", '
                        '"issues": [{"issue_id": "haiku:framing", "category": "framing", '
                        '"severity": "warning", "path": "$.scene[1].transform.y", '
                        '"message": "Title sits too low", '
                        '"suggested_patches": [{"op": "set", "path": "$.scene[1].transform.y", "value": 0.6}]}], '
                        '"patch_ops": []}'
                    ),
                }
            ],
            "usage": {"input_tokens": 120, "output_tokens": 45},
        }

    gateway = DirectorModelGateway(
        DirectorModelConfig.claude_haiku(api_key="test-key"),
        request_fn=fake_request,
    )
    cb = make_haiku_critique_callback(gateway=gateway)
    doc = _base_v2_doc()
    critique = cb(doc, 1, [])
    assert isinstance(critique, StructuredCritique)
    assert critique.approved is False
    assert critique.issues[0].source == "haiku"
    assert critique.issues[0].category == "framing"
    assert len(captured) == 1


def test_bounded_refinement_with_haiku_callback_converges() -> None:
    calls = 0

    def mock_haiku(
        doc: Dict[str, Any], iteration: int, det_issues: List[CritiqueIssue]
    ) -> Dict[str, Any]:
        nonlocal calls
        calls += 1
        if iteration == 1:
            return {
                "approved": False,
                "score": 7.0,
                "summary": "Nudge text slightly higher",
                "issues": [
                    {
                        "issue_id": "haiku:1",
                        "category": "typography",
                        "severity": "warning",
                        "source": "haiku",
                        "path": "$.scene[1].transform.y",
                        "message": "Nudge y to 0.62",
                        "suggested_patches": [
                            {"op": "set", "path": "$.scene[1].transform.y", "value": 0.62}
                        ],
                    }
                ],
                "patch_ops": [],
            }
        return {
            "approved": True,
            "score": 9.2,
            "summary": "Looks sharp",
            "issues": [],
            "patch_ops": [],
        }

    res = run_bounded_refinement(_base_v2_doc(), critique_fn=mock_haiku, max_iterations=4)
    assert res.approved is True
    assert res.stopped_reason == "approved"
    assert res.iterations_run == 2
    assert calls == 2
    assert res.document["scene"][1]["transform"]["y"] == 0.62


def test_bounded_refinement_stops_at_max_iterations() -> None:
    def stubborn_haiku(
        doc: Dict[str, Any], iteration: int, det_issues: List[CritiqueIssue]
    ) -> StructuredCritique:
        return StructuredCritique(
            approved=False,
            score=6.0,
            summary=f"Still unhappy at iter {iteration}",
            issues=[
                CritiqueIssue(
                    issue_id=f"haiku:iter_{iteration}",
                    category="pacing",
                    severity="warning",
                    source="haiku",
                    message="Keep tweaking",
                    suggested_patches=[
                        {"op": "set", "path": "$.scene[1].transform.y", "value": 0.6 + 0.01 * iteration}
                    ],
                )
            ],
        )

    res = run_bounded_refinement(_base_v2_doc(), critique_fn=stubborn_haiku, max_iterations=2)
    assert res.approved is False
    assert res.stopped_reason == "max_iterations"
    assert res.iterations_run == 2


def test_bounded_refinement_edge_cases() -> None:
    with pytest.raises(ValueError):
        run_bounded_refinement(_base_v2_doc(), max_iterations=0)

    # No patches emitted -> stops cleanly with no_patches
    def no_patch_haiku(
        doc: Dict[str, Any], iteration: int, det_issues: List[CritiqueIssue]
    ) -> StructuredCritique:
        return StructuredCritique(
            approved=False,
            score=6.0,
            summary="No patch",
            issues=[
                CritiqueIssue(
                    category="other",
                    severity="blocker",
                    source="haiku",
                    message="Unfixable",
                )
            ],
        )

    res = run_bounded_refinement(_base_v2_doc(), critique_fn=no_patch_haiku, max_iterations=3)
    assert res.approved is False
    assert res.stopped_reason == "no_patches"
    assert res.iterations_run == 1

    # Invalid patch path -> stops cleanly with patch_failed
    def bad_patch_haiku(
        doc: Dict[str, Any], iteration: int, det_issues: List[CritiqueIssue]
    ) -> StructuredCritique:
        return StructuredCritique(
            approved=False,
            score=6.0,
            summary="Bad patch",
            patch_ops=[{"op": "set", "path": "$.nonexistent.deep", "value": 1}],
        )

    res2 = run_bounded_refinement(_base_v2_doc(), critique_fn=bad_patch_haiku, max_iterations=3)
    assert res2.approved is False
    assert res2.stopped_reason == "patch_failed"
    assert res2.iterations_run == 1
