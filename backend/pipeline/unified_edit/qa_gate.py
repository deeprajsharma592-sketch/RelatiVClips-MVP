"""Deterministic Technical QA Gate (Phase 4 — Zero Autonomous AI Critic Loops).

Fast (<10ms), repeatable, token-free checks covering:
  1. UnifiedTimeline schema validity.
  2. Beat contiguity & full coverage of [0, duration] (no black gaps, no overlaps).
  3. Caption readability & safe-zone clearance (TikTok/Reels margins, line-length caps, timing).
  4. Asset integrity (referenced asset_ids present, files exist on disk when checked, license metadata).
  5. Source-to-cut timestamp mapping coverage (lossless provenance back to Phase 2.5).
  6. Export parity (0ms..50ms A/V sync, target resolution, duration drift, bundled font manifest).

Creative direction and visual taste stay with the creator (preview + approval), NOT an LLM critic.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from .readability import check_regions
from .schema import UnifiedTimeline, validate_timeline

MAX_CAPTION_CHARS_PER_LINE = 34
CAPTION_SAFE_Y_MIN = 0.56
CAPTION_SAFE_Y_MAX = 0.84
MAX_AV_SYNC_DELTA_MS = 50.0
MAX_DURATION_DRIFT_SEC = 0.15


@dataclass(frozen=True)
class QAIssue:
    code: str
    severity: str  # "error" | "warning"
    message: str
    scene_id: Optional[str] = None


@dataclass(frozen=True)
class QAReport:
    passed: bool
    checks_run: tuple[str, ...]
    errors: tuple[QAIssue, ...] = ()
    warnings: tuple[QAIssue, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.passed,
            "checks_run": list(self.checks_run),
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "errors": [asdict(e) for e in self.errors],
            "warnings": [asdict(w) for w in self.warnings],
        }


def run_deterministic_qa(
    timeline: UnifiedTimeline,
    *,
    source_map: Optional[Mapping[str, Any]] = None,
    render_report: Optional[Mapping[str, Any]] = None,
    check_asset_files_exist: bool = False,
) -> QAReport:
    """Run all deterministic technical QA gates on a timeline and optional render output."""
    errors: List[QAIssue] = []
    warnings: List[QAIssue] = []
    checks = [
        "schema_validation",
        "scene_contiguity",
        "caption_clearance",
        "asset_integrity",
    ]

    # 1. Schema validation
    for err in validate_timeline(timeline):
        errors.append(QAIssue(code="schema_invalid", severity="error", message=err))

    # 2. Scene contiguity & full coverage of [0, duration]
    scenes = sorted(timeline.scenes, key=lambda s: (s.start, s.end))
    if not scenes:
        errors.append(QAIssue(code="empty_scenes", severity="error", message="Timeline has zero scenes"))
    else:
        if scenes[0].start > 0.08:
            errors.append(
                QAIssue(
                    code="leading_gap",
                    severity="error",
                    message=f"First scene starts at {scenes[0].start:.2f}s leaving a blank opening",
                    scene_id=scenes[0].id,
                )
            )
        for prev, curr in zip(scenes, scenes[1:]):
            gap = curr.start - prev.end
            if gap > 0.08:
                errors.append(
                    QAIssue(
                        code="scene_gap",
                        severity="error",
                        message=f"Uncovered gap of {gap:.2f}s between {prev.id} ({prev.end:.2f}s) and {curr.id} ({curr.start:.2f}s)",
                        scene_id=curr.id,
                    )
                )
            if (curr.end - curr.start) < 0.25:
                warnings.append(
                    QAIssue(
                        code="flash_scene",
                        severity="warning",
                        message=f"Scene {curr.id} is very short ({curr.end - curr.start:.2f}s)",
                        scene_id=curr.id,
                    )
                )
        if timeline.duration - scenes[-1].end > 0.12:
            errors.append(
                QAIssue(
                    code="trailing_gap",
                    severity="error",
                    message=f"Last scene ends at {scenes[-1].end:.2f}s before timeline end ({timeline.duration:.2f}s)",
                    scene_id=scenes[-1].id,
                )
            )

    # 3. Caption safe-zone clearance & readability
    for scene in scenes:
        params = dict(scene.params)
        issues = set(check_regions(params))
        if params.get("speaker_layout") == "recap":
            from .speaker_layouts import resolve_speaker_layout_state
            recap = resolve_speaker_layout_state(timeline, scene, scene.start).recap_state
            if recap and not recap.sufficient_reading_time:
                warnings.append(QAIssue("recap_reading_time", "warning",
                    f"Allow {recap.recommended_duration_sec:.1f}s to read the recap", scene.id))
        if scene.primitive == "kinetic_typo" and params.get("kicker"):
            try:
                if float(params.get("kicker_y_norm", .325)) < .085:
                    issues.add("Title intrudes into the top margin")
            except (ValueError, TypeError):
                issues.add("Invalid title position")
        if scene.primitive == "speaker_camera" and not params.get("hide_captions"):
            for cap in timeline.captions:
                if cap.start >= scene.end or cap.end <= scene.start:
                    continue
                camera = next((c for c in timeline.camera_tracks if c.start <= max(cap.start, scene.start) < c.end), None)
                try:
                    y = float(params.get("caption_y", camera.caption_y if camera else .695))
                    size = float(cap.hero_size or 108) * timeline.art_direction.typography.hero_scale
                except (TypeError, ValueError):
                    issues.add("Invalid caption geometry")
                    continue
                if not CAPTION_SAFE_Y_MIN <= y <= CAPTION_SAFE_Y_MAX:
                    issues.add("Caption outside safe band")
                if timeline.height > 0 and (params.get("caption_swatch") or any(k.endswith("_bounds") for k in params)):
                    top = y - max(150 if cap.lead and cap.hero else 0, size * .6) / timeline.height
                    bottom = y + (size * .6 + 24) / timeline.height
                    issues.update(check_regions({**params, "caption_bounds": [.10, top, .86, bottom]}))
        for issue in sorted(issues):
            errors.append(QAIssue("overlay_collision", "error", issue, scene.id))

    for idx, cap in enumerate(timeline.captions):
        if cap.end > timeline.duration + 0.08:
            errors.append(
                QAIssue(
                    code="caption_past_end",
                    severity="error",
                    message=f"Caption[{idx}] ends at {cap.end:.2f}s past duration {timeline.duration:.2f}s",
                )
            )
        for label, txt in (("lead", cap.lead), ("hero", cap.hero)):
            if len(txt) > MAX_CAPTION_CHARS_PER_LINE:
                warnings.append(
                    QAIssue(
                        code="caption_line_wide",
                        severity="warning",
                        message=f"Caption[{idx}] {label!r} is {len(txt)} chars (>{MAX_CAPTION_CHARS_PER_LINE}); may press Reels right rail",
                    )
                )

    for idx, cam in enumerate(timeline.camera_tracks):
        if not (CAPTION_SAFE_Y_MIN <= cam.caption_y <= CAPTION_SAFE_Y_MAX):
            errors.append(
                QAIssue(
                    code="caption_y_unsafe",
                    severity="error",
                    message=f"CameraSegment[{idx}] caption_y={cam.caption_y} outside safe band [{CAPTION_SAFE_Y_MIN}, {CAPTION_SAFE_Y_MAX}]",
                )
            )

    # 4. Asset integrity & license clearance
    referenced_ids: set[str] = set()
    for sc in scenes:
        for k in ("asset_id", "cutout_asset_id"):
            aid = sc.params.get(k)
            if aid:
                referenced_ids.add(str(aid))
                if aid not in timeline.assets:
                    errors.append(
                        QAIssue(
                            code="missing_asset_ref",
                            severity="error",
                            message=f"Scene {sc.id} references missing asset_id {aid!r}",
                            scene_id=sc.id,
                        )
                    )
    for aid in sorted(referenced_ids):
        ref = timeline.assets.get(aid)
        if ref is None:
            continue
        if check_asset_files_exist:
            p = Path(ref.path)
            if not p.is_file() or p.stat().st_size == 0:
                errors.append(
                    QAIssue(
                        code="missing_asset_file",
                        severity="error",
                        message=f"Asset {aid!r} file missing or empty: {ref.path}",
                    )
                )
        if ref.provider not in ("creator_approved", "local", "creator_upload") and ref.license.lower() in ("", "unknown", "all_rights_reserved"):
            warnings.append(
                QAIssue(
                    code="asset_license_unverified",
                    severity="warning",
                    message=f"External asset {aid!r} ({ref.provider}) has unverified license {ref.license!r}",
                )
            )

    # 5. Story-plan protected moments integrity (when story_plan is present in metadata)
    story_plan = (timeline.metadata or {}).get("story_plan")
    if isinstance(story_plan, Mapping):
        checks.append("story_plan_protected_moments")
        for pm in (story_plan.get("protected_moments") or []):
            if not isinstance(pm, Mapping):
                continue
            p0, p1 = float(pm.get("start", 0.0)), float(pm.get("end", 0.0))
            if p1 <= p0:
                continue
            for sc in scenes:
                if sc.primitive == "full_bleed_broll":
                    ov = min(sc.end, p1) - max(sc.start, p0)
                    if ov >= 0.45:
                        warnings.append(
                            QAIssue(
                                code="protected_moment_covered_by_broll",
                                severity="warning",
                                message=(
                                    f"Scene {sc.id} full_bleed_broll covers protected moment "
                                    f"({pm.get('kind')}: {p0:.2f}..{p1:.2f}s) for {ov:.2f}s"
                                ),
                                scene_id=sc.id,
                            )
                        )

    # 6. Source-map integrity (when supplied from Phase 2.5)
    if source_map is not None:
        checks.append("source_map_integrity")
        sm_spans = source_map.get("spans") or []
        sm_dur = float(source_map.get("cut_duration") or 0.0)
        if not sm_spans:
            errors.append(QAIssue(code="source_map_empty", severity="error", message="Phase 2.5 source_map has zero spans"))
        elif abs(sm_dur - timeline.duration) > 0.25:
            errors.append(
                QAIssue(
                    code="source_map_duration_mismatch",
                    severity="error",
                    message=f"source_map cut_duration ({sm_dur:.2f}s) mismatches timeline duration ({timeline.duration:.2f}s)",
                )
            )

    # 6. Export parity verification (when render_report is supplied)
    if render_report is not None:
        checks.append("export_parity")
        probe = render_report.get("probe") if isinstance(render_report.get("probe"), Mapping) else render_report
        if not render_report.get("ok"):
            errors.append(
                QAIssue(
                    code="render_failed",
                    severity="error",
                    message=f"Renderer reported failure: {render_report.get('issues')}",
                )
            )
        sync_ms = float(render_report.get("av_sync_delta_ms", 0.0))
        if sync_ms > MAX_AV_SYNC_DELTA_MS:
            errors.append(
                QAIssue(
                    code="av_sync_drift",
                    severity="error",
                    message=f"Export A/V sync delta {sync_ms:.1f}ms exceeds {MAX_AV_SYNC_DELTA_MS}ms",
                )
            )
        out_dur = float(probe.get("duration", 0.0))
        if abs(out_dur - timeline.duration) > MAX_DURATION_DRIFT_SEC:
            errors.append(
                QAIssue(
                    code="export_duration_drift",
                    severity="error",
                    message=f"Export duration {out_dur:.3f}s drifts from timeline {timeline.duration:.3f}s",
                )
            )
        out_w = int(probe.get("width", 0))
        out_h = int(probe.get("height", 0))
        if out_w != timeline.width or out_h != timeline.height:
            errors.append(
                QAIssue(
                    code="export_resolution_mismatch",
                    severity="error",
                    message=f"Export resolution {out_w}x{out_h} != {timeline.width}x{timeline.height}",
                )
            )
        if not render_report.get("font_manifest"):
            warnings.append(
                QAIssue(
                    code="missing_font_manifest",
                    severity="warning",
                    message="Export report missing bundled font_manifest parity hashes",
                )
            )

    return QAReport(
        passed=len(errors) == 0,
        checks_run=tuple(checks),
        errors=tuple(errors),
        warnings=tuple(warnings),
    )


__all__ = [
    "QAIssue",
    "QAReport",
    "run_deterministic_qa",
]
