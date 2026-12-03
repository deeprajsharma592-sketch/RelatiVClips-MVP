"""Unit tests for Phase 9: Asset intelligence and B-roll placement."""

from __future__ import annotations

import pytest

from backend.pipeline.asset_intelligence import (
    AssetMetadata,
    BrollPacingConfig,
    BrollPlacement,
    NormalizedBox,
    plan_broll_placements,
    score_asset_relevance,
)
from schemas.media_context import (
    CreativeContextPacket,
    FramingBox,
    MediaMetadata,
    SemanticBeat,
    SubjectTrack,
)


def _rect_iou_area(box: NormalizedBox, subj: FramingBox) -> float:
    ax1, ay1, ax2, ay2 = box.x, box.y, box.x + box.w, box.y + box.h
    bx1, by1, bx2, by2 = subj.x, subj.y, subj.x + subj.w, subj.y + subj.h
    ix = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    iy = max(0.0, min(ay2, by2) - max(ay1, by1))
    return ix * iy


def _make_packet(
    *,
    duration_s: float = 20.0,
    beats: list[SemanticBeat] | None = None,
    subjects: list[SubjectTrack] | None = None,
    primary_subject_id: int | None = None,
) -> CreativeContextPacket:
    return CreativeContextPacket(
        clip_id="clip_test_01",
        media=MediaMetadata(duration_s=duration_s, width=1080, height=1920, fps=30.0),
        semantic_beats=beats or [],
        subjects=subjects or [],
        primary_subject_id=primary_subject_id,
    )


class TestScoreAssetRelevance:
    def test_exact_keyword_and_tag_match_scores_high(self) -> None:
        beat = SemanticBeat(
            beat_id="b1",
            t0=0.0,
            t1=3.0,
            role="reveal",
            text="The secret cost ten million dollars",
            keywords=["secret", "cost", "million", "dollars"],
            energy_level="high",
            score=0.9,
        )
        asset = AssetMetadata(
            asset_id="cash_rain",
            title="Cash and Dollars",
            description="Stacks of million dollar bills",
            tags=["million", "dollars", "cash"],
            energy_level="high",
            preferred_roles=["reveal", "payoff"],
        )
        score = score_asset_relevance(asset, beat)
        assert 0.75 <= score <= 1.0

    def test_stem_prefix_match_works(self) -> None:
        beat = SemanticBeat(
            beat_id="b1",
            t0=0.0,
            t1=2.5,
            text="Look at how the revenue charts climbed",
            keywords=["revenue", "charts"],
        )
        asset = AssetMetadata(
            asset_id="growth_chart",
            title="Revenue Chart",
            tags=["chart", "growth"],
        )
        score = score_asset_relevance(asset, beat)
        assert score >= 0.45

    def test_unrelated_asset_gated_below_min_relevance(self) -> None:
        beat = SemanticBeat(
            beat_id="b1",
            t0=0.0,
            t1=3.0,
            role="reveal",
            text="Our server latency dropped by half",
            keywords=["server", "latency"],
            energy_level="high",
        )
        unrelated = AssetMetadata(
            asset_id="sleeping_cat",
            title="Cute Kitten",
            description="A cat sleeping on a sofa",
            tags=["cat", "pet", "sofa"],
            energy_level="high",
            preferred_roles=["reveal"],
            quality_score=1.0,
        )
        score = score_asset_relevance(unrelated, beat)
        assert score <= 0.15

    def test_role_and_energy_break_ties_between_matching_assets(self) -> None:
        beat = SemanticBeat(
            beat_id="b1",
            t0=0.0,
            t1=3.0,
            role="payoff",
            text="Rocket launch into orbit",
            keywords=["rocket", "launch"],
            energy_level="high",
        )
        aligned = AssetMetadata(
            asset_id="rocket_high",
            tags=["rocket", "launch"],
            energy_level="high",
            preferred_roles=["payoff"],
        )
        misaligned = AssetMetadata(
            asset_id="rocket_low",
            tags=["rocket", "launch"],
            energy_level="low",
            preferred_roles=["setup"],
        )
        assert score_asset_relevance(aligned, beat) > score_asset_relevance(misaligned, beat)


class TestPlanBrollPlacementsSubjectAvoidance:
    def test_avoids_primary_subject_boxes_across_beat(self) -> None:
        subj_boxes = [
            FramingBox(t=0.5, x=0.25, y=0.30, w=0.50, h=0.45),
            FramingBox(t=2.5, x=0.30, y=0.32, w=0.45, h=0.45),
        ]
        primary = SubjectTrack(
            track_id=1,
            is_primary=True,
            t0=0.0,
            t1=10.0,
            boxes=subj_boxes,
            mean_box=subj_boxes[0],
            safe_text_zone="bottom",
        )
        beat = SemanticBeat(
            beat_id="b1",
            t0=0.0,
            t1=3.0,
            role="reveal",
            text="Our revenue chart exploded",
            keywords=["revenue", "chart"],
        )
        packet = _make_packet(duration_s=12.0, beats=[beat], subjects=[primary], primary_subject_id=1)
        assets = [AssetMetadata(asset_id="chart_1", src="/tmp/chart.mp4", tags=["revenue", "chart"])]

        placements = plan_broll_placements(packet, assets)
        assert len(placements) == 1
        p = placements[0]
        assert isinstance(p, BrollPlacement)
        assert p.mode == "pip"
        # Must have strictly zero overlap with every keyframe in the span.
        for fb in subj_boxes:
            assert _rect_iou_area(p.box, fb) == pytest.approx(0.0, abs=1e-6)
        # Subject is at y=0.30..0.77, safe_text_zone="bottom" -> top is free and avoids captions.
        assert p.zone == "top"

    def test_avoids_primary_subject_with_mean_box_only(self) -> None:
        # Subject occupies top-center; bottom is free.
        mean_box = FramingBox(t=0.0, x=0.20, y=0.05, w=0.60, h=0.50)
        primary = SubjectTrack(
            track_id=2,
            is_primary=True,
            t0=0.0,
            t1=8.0,
            boxes=[],
            mean_box=mean_box,
            safe_text_zone="bottom",
        )
        beat = SemanticBeat(
            beat_id="b1",
            t0=1.0,
            t1=4.0,
            text="Code deployment finished",
            keywords=["code", "deployment"],
        )
        packet = _make_packet(duration_s=10.0, beats=[beat], subjects=[primary])
        assets = [AssetMetadata(asset_id="deploy", tags=["code", "deployment"])]

        placements = plan_broll_placements(packet, assets)
        assert len(placements) == 1
        p = placements[0]
        assert _rect_iou_area(p.box, mean_box) == pytest.approx(0.0, abs=1e-6)
        assert p.zone == "bottom"

    def test_uses_safe_text_zone_when_no_boxes_present(self) -> None:
        primary = SubjectTrack(
            track_id=1,
            is_primary=True,
            t0=0.0,
            t1=10.0,
            boxes=[],
            mean_box=None,
            safe_text_zone="top",
        )
        beat = SemanticBeat(
            beat_id="b1",
            t0=0.0,
            t1=2.5,
            text="Stock market crash",
            keywords=["stock", "market"],
        )
        packet = _make_packet(duration_s=10.0, beats=[beat], subjects=[primary])
        assets = [AssetMetadata(asset_id="stocks", tags=["stock", "market"])]

        placements = plan_broll_placements(packet, assets)
        assert len(placements) == 1
        assert placements[0].zone == "top"

    def test_no_active_subject_uses_cutaway_full_frame(self) -> None:
        beat = SemanticBeat(
            beat_id="b1",
            t0=0.0,
            t1=2.5,
            text="Mountain summit sunrise",
            keywords=["mountain", "sunrise"],
        )
        packet = _make_packet(duration_s=10.0, beats=[beat], subjects=[])
        assets = [AssetMetadata(asset_id="summit", tags=["mountain", "sunrise"])]

        placements = plan_broll_placements(packet, assets)
        assert len(placements) == 1
        p = placements[0]
        assert p.mode == "cutaway"
        assert p.zone == "center"
        assert p.box == NormalizedBox(x=0.0, y=0.0, w=1.0, h=1.0)

    def test_full_frame_subject_prevents_overlapping_pip(self) -> None:
        full_box = FramingBox(t=1.0, x=0.02, y=0.02, w=0.96, h=0.96)
        primary = SubjectTrack(
            track_id=1,
            is_primary=True,
            t0=0.0,
            t1=10.0,
            boxes=[full_box],
            mean_box=full_box,
            safe_text_zone="bottom",
        )
        beat = SemanticBeat(
            beat_id="b1",
            t0=0.0,
            t1=3.0,
            text="Server rack closeup",
            keywords=["server", "rack"],
        )
        packet = _make_packet(duration_s=10.0, beats=[beat], subjects=[primary])
        assets = [AssetMetadata(asset_id="rack", tags=["server", "rack"])]

        placements = plan_broll_placements(packet, assets)
        assert placements == []

    def test_graphic_with_alpha_uses_overlay_mode(self) -> None:
        subj = FramingBox(t=1.0, x=0.25, y=0.35, w=0.50, h=0.50)
        primary = SubjectTrack(
            track_id=1,
            is_primary=True,
            t0=0.0,
            t1=10.0,
            boxes=[subj],
            safe_text_zone="bottom",
        )
        beat = SemanticBeat(
            beat_id="b1",
            t0=0.5,
            t1=3.0,
            text="Subscribe badge animation",
            keywords=["subscribe", "badge"],
        )
        packet = _make_packet(duration_s=10.0, beats=[beat], subjects=[primary])
        assets = [
            AssetMetadata(
                asset_id="badge_png",
                kind="graphic",
                has_alpha=True,
                tags=["subscribe", "badge"],
            )
        ]

        placements = plan_broll_placements(packet, assets)
        assert len(placements) == 1
        assert placements[0].mode == "overlay"
        assert _rect_iou_area(placements[0].box, subj) == pytest.approx(0.0, abs=1e-6)


class TestPlanBrollPlacementsPacing:
    def test_respects_min_gap_and_picks_higher_relevance(self) -> None:
        beats = [
            SemanticBeat(beat_id="b1", t0=0.0, t1=2.0, text="Coffee beans roasting", keywords=["coffee", "roasting"]),
            SemanticBeat(beat_id="b2", t0=2.2, t1=4.2, text="Espresso machine pour", keywords=["espresso", "machine"]),
            SemanticBeat(beat_id="b3", t0=5.0, t1=7.5, text="Latte art foam", keywords=["latte", "foam"]),
        ]
        packet = _make_packet(duration_s=20.0, beats=beats)
        assets = [
            AssetMetadata(asset_id="a_coffee", tags=["coffee", "roasting"]),
            AssetMetadata(asset_id="a_espresso", tags=["espresso"]),
            AssetMetadata(asset_id="a_latte", tags=["latte", "foam"]),
        ]

        cfg = BrollPacingConfig(min_gap_s=1.5, max_coverage_ratio=0.8)
        placements = plan_broll_placements(packet, assets, config=cfg)

        # b1 [0.0, 2.0] and b3 [5.0, 7.5] have gap 3.0s >= 1.5s; b2 [2.2, 4.2] is only 0.2s after b1.
        beat_ids = [p.beat_id for p in placements]
        assert beat_ids == ["b1", "b3"]
        assert [p.placement_id for p in placements] == ["broll_001", "broll_002"]

    def test_clamps_duration_to_max_duration_and_asset_duration(self) -> None:
        beat = SemanticBeat(
            beat_id="b1",
            t0=1.0,
            t1=9.0,
            text="Ocean waves crashing",
            keywords=["ocean", "waves"],
        )
        packet = _make_packet(duration_s=20.0, beats=[beat])
        assets = [
            AssetMetadata(asset_id="waves", tags=["ocean", "waves"], duration_s=2.2),
        ]

        cfg = BrollPacingConfig(max_duration_s=3.5)
        placements = plan_broll_placements(packet, assets, config=cfg)
        assert len(placements) == 1
        assert placements[0].t0 == 1.0
        assert placements[0].t1 == 3.2
        assert placements[0].duration_s == pytest.approx(2.2)

    def test_respects_max_coverage_ratio(self) -> None:
        beats = [
            SemanticBeat(beat_id="b1", t0=0.0, t1=3.0, text="Alpha", keywords=["alpha"]),
            SemanticBeat(beat_id="b2", t0=5.0, t1=8.0, text="Beta", keywords=["beta"]),
            SemanticBeat(beat_id="b3", t0=10.0, t1=13.0, text="Gamma", keywords=["gamma"]),
        ]
        packet = _make_packet(duration_s=15.0, beats=beats)
        assets = [
            AssetMetadata(asset_id="a1", tags=["alpha"]),
            AssetMetadata(asset_id="a2", tags=["beta"]),
            AssetMetadata(asset_id="a3", tags=["gamma"]),
        ]

        # 40% of 15s = 6.0s max -> at most 2 placements of 3.0s each.
        cfg = BrollPacingConfig(max_coverage_ratio=0.40, min_gap_s=1.0)
        placements = plan_broll_placements(packet, assets, config=cfg)
        total_dur = sum(p.duration_s for p in placements)
        assert total_dur <= 6.0 + 1e-6
        assert len(placements) == 2

    def test_skips_beats_and_assets_below_min_duration(self) -> None:
        beats = [
            SemanticBeat(beat_id="short_beat", t0=0.0, t1=0.6, text="Quick flash", keywords=["quick"]),
            SemanticBeat(beat_id="long_beat", t0=2.0, t1=5.0, text="City skyline", keywords=["city", "skyline"]),
        ]
        packet = _make_packet(duration_s=10.0, beats=beats)
        assets = [
            AssetMetadata(asset_id="quick_asset", tags=["quick"]),
            AssetMetadata(asset_id="too_short_city", tags=["city", "skyline"], duration_s=0.5),
            AssetMetadata(asset_id="good_city", tags=["city", "skyline"], duration_s=4.0),
        ]

        placements = plan_broll_placements(packet, assets)
        assert len(placements) == 1
        assert placements[0].beat_id == "long_beat"
        assert placements[0].asset_id == "good_city"

    def test_no_asset_reuse_by_default(self) -> None:
        beats = [
            SemanticBeat(beat_id="b1", t0=0.0, t1=2.5, text="Bitcoin price", keywords=["bitcoin"]),
            SemanticBeat(beat_id="b2", t0=5.0, t1=7.5, text="Bitcoin chart", keywords=["bitcoin"]),
        ]
        packet = _make_packet(duration_s=20.0, beats=beats)
        assets = [AssetMetadata(asset_id="btc", tags=["bitcoin"])]

        placements_unique = plan_broll_placements(packet, assets)
        assert len(placements_unique) == 1

        placements_reused = plan_broll_placements(
            packet, assets, config=BrollPacingConfig(allow_asset_reuse=True)
        )
        assert len(placements_reused) == 2

    def test_empty_inputs_return_empty_list(self) -> None:
        packet = _make_packet(duration_s=10.0, beats=[])
        assert plan_broll_placements(packet, []) == []
        assert plan_broll_placements(packet, [AssetMetadata(asset_id="x", tags=["x"])]) == []
