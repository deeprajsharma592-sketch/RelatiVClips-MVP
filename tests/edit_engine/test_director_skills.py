"""Unit tests for Phase 6 director_skills package."""

from __future__ import annotations

from pathlib import Path

import pytest

from director_skills import (
    AUDIO_MIX_DEFAULTS,
    MIN_HERO_TO_CAPTION_RATIO,
    EditingSkill,
    SkillNotFoundError,
    clamp_to_safe_zone,
    compute_ducked_gain_db,
    contrast_ratio,
    get_pacing_profile,
    get_safe_zone,
    get_typography_tier,
    is_within_safe_zone,
    list_skills,
    load_skill,
    lufs_to_linear_gain,
    meets_wcag_aa,
    meets_wcag_aaa,
    pick_accessible_text_color,
    rank_skills_for_context,
    relative_luminance,
    safe_anchor_for_zone,
    select_skills_for_context,
    shared_design_prompt_block,
    validate_audio_mix,
    validate_beat_duration,
    validate_typography_hierarchy,
)
from schemas.media_context import (
    AudioContext,
    CreativeContextPacket,
    HookPayoffSpan,
    HookPayoffSummary,
    MediaMetadata,
    SemanticBeat,
    SilenceRegion,
    SubjectTrack,
    VisualSceneDescriptor,
)


class TestSafeZones:
    def test_vertical_safe_zone_matches_1080x1920_contract(self) -> None:
        zone = get_safe_zone("vertical_9_16")
        assert zone.canvas_width == 1080
        assert zone.canvas_height == 1920
        assert zone.left == 65
        assert zone.right == 1015
        assert zone.top == 115
        assert zone.bottom == 1498
        assert zone.width == 950
        assert zone.height == 1383

    def test_within_and_clamp_safe_zone(self) -> None:
        assert is_within_safe_zone(100, 200, 400, 120)
        assert not is_within_safe_zone(10, 200, 400, 120)
        assert not is_within_safe_zone(100, 1450, 400, 120)

        cx, cy = clamp_to_safe_zone(10, 1800, 400, 120)
        assert cx == 65
        assert cy == 1378
        assert is_within_safe_zone(cx, cy, 400, 120)

    def test_safe_anchor_and_unknown_platform(self) -> None:
        x_pct, y_pct = safe_anchor_for_zone("bottom")
        assert 40.0 <= x_pct <= 60.0
        assert 50.0 <= y_pct <= 70.0
        with pytest.raises(KeyError):
            get_safe_zone("square_1_1")
        with pytest.raises(KeyError):
            safe_anchor_for_zone("diagonal")


class TestTypographyAndPacing:
    def test_typography_tiers_and_hierarchy_validation(self) -> None:
        hero = get_typography_tier("hero")
        caption = get_typography_tier("caption")
        assert hero.default_size_px / caption.default_size_px >= MIN_HERO_TO_CAPTION_RATIO
        assert validate_typography_hierarchy(hero.default_size_px, caption.default_size_px, 96) == []

        issues = validate_typography_hierarchy(120, 60, 50)
        assert len(issues) == 2  # ratio < 3.0 and headline <= caption

    def test_pacing_profiles_and_beat_validation(self) -> None:
        high = get_pacing_profile("high")
        low = get_pacing_profile("low")
        assert high.visual_change_interval_s < low.visual_change_interval_s
        assert validate_beat_duration(1.5, energy="high")
        assert not validate_beat_duration(5.0, energy="high")
        assert validate_beat_duration(5.0, energy="low")
        with pytest.raises(KeyError):
            get_pacing_profile("ultra")


class TestColorContrast:
    def test_wcag_luminance_and_contrast(self) -> None:
        assert relative_luminance("#000000") == pytest.approx(0.0)
        assert relative_luminance("#FFFFFF") == pytest.approx(1.0)
        assert contrast_ratio("#FFFFFF", "#000000") == pytest.approx(21.0)
        assert meets_wcag_aa("#FFFFFF", "#111827")
        assert meets_wcag_aaa("#FFFFFF", "#000000")
        assert not meets_wcag_aa("#777777", "#888888")
        assert pick_accessible_text_color("#10141D") == "#FFFFFF"
        assert pick_accessible_text_color("#F8FAFC") == "#0B0D12"

    def test_invalid_hex_raises(self) -> None:
        with pytest.raises(ValueError):
            contrast_ratio("not-a-hex", "#FFFFFF")


class TestAudioMixing:
    def test_audio_ducking_gain_and_validation(self) -> None:
        assert compute_ducked_gain_db(True) == AUDIO_MIX_DEFAULTS.music_ducked_lufs
        assert compute_ducked_gain_db(False) == AUDIO_MIX_DEFAULTS.music_bed_lufs
        assert lufs_to_linear_gain(-16.0) == pytest.approx(1.0)
        assert lufs_to_linear_gain(-28.0) < 0.3

        assert validate_audio_mix(-16.0, -30.0, -16.0) == []
        issues = validate_audio_mix(-16.0, -18.0, -10.0)
        assert len(issues) == 2

    def test_shared_design_prompt_block(self) -> None:
        block = shared_design_prompt_block()
        assert "Safe Zone" in block
        assert "Typography Hierarchy" in block
        assert "Audio Mixing" in block


class TestSkillLoader:
    def test_list_and_load_initial_skills(self) -> None:
        names = list_skills()
        assert names == [
            "aeos",
            "aurora",
            "billboard",
            "depth_typography",
            "eclipse",
            "editorial_explainer",
            "explainer",
            "gaming",
            "irl_streaming",
            "layercut",
            "podcast_educational",
            "premium_typography",
            "retro",
            "spiral",
            "storytelling",
            "vox_collage",
            "wine",
        ]

        for name in names:
            skill = load_skill(name)
            assert isinstance(skill, EditingSkill)
            assert skill.name == name
            assert len(skill.prompt) > 40
            assert len(skill.rules) >= 4
            assert len(skill.component_hints) >= 4
            rendered = skill.render_prompt_block(include_shared_design=True)
            assert skill.title in rendered
            assert "Shared Design Rules" in rendered

    def test_load_skill_errors_and_custom_dir(self, tmp_path: Path) -> None:
        with pytest.raises(SkillNotFoundError):
            load_skill("nonexistent_skill")
        with pytest.raises(SkillNotFoundError):
            load_skill("../secret")

        bad_skill = tmp_path / "broken.md"
        bad_skill.write_text("---\nname: broken\n---\n\n## Prompt\nOnly prompt, no rules.\n", encoding="utf-8")
        with pytest.raises(ValueError):
            load_skill("broken", skills_dir=tmp_path)


class TestContextSelection:
    @pytest.mark.parametrize(
        "name",
        [
            "aeos",
            "billboard",
            "layercut",
            "spiral",
            "vox_collage",
            "eclipse",
            "explainer",
            "gaming",
            "wine",
            "aurora",
            "retro",
            "storytelling",
            "irl_streaming",
            "podcast_educational",
        ],
    )
    def test_explicit_preset_name_tag_selects_that_skill(self, name: str) -> None:
        selected = select_skills_for_context({"summary_tags": [name]}, max_skills=1)
        assert selected[0].name == name

    def test_depth_typography_selected_for_subject_reveal_packet(self) -> None:
        packet = CreativeContextPacket(
            clip_id="clip_depth_01",
            media=MediaMetadata(duration_s=18.0, width=1080, height=1920),
            subjects=[SubjectTrack(track_id=1, is_primary=True, t0=0.0, t1=18.0, safe_text_zone="bottom")],
            primary_subject_id=1,
            hook_payoff=HookPayoffSummary(
                hook=HookPayoffSpan(t0=0.0, t1=2.2, text="STOP DOING THIS", strength=0.9),
                has_valley_to_peak=True,
                arc_score=0.88,
            ),
            semantic_beats=[
                SemanticBeat(beat_id="b1", t0=0.0, t1=2.5, role="hook", text="Stop doing this", energy_level="high"),
                SemanticBeat(beat_id="b2", t0=2.5, t1=6.0, role="reveal", text="Here is why", energy_level="medium"),
            ],
            audio=AudioContext(
                speech_ratio=0.6,
                silences=[SilenceRegion(t0=2.2, t1=2.6, duration_s=0.4, depth=0.7, kind="dramatic_pause")],
            ),
            summary_tags=["depth", "portrait", "speaker"],
        )

        selected = select_skills_for_context(packet, max_skills=2)
        assert len(selected) == 2
        assert selected[0].name == "depth_typography"

    def test_gaming_skill_defines_layout_modes_and_hud_safety(self) -> None:
        skill = load_skill("gaming")
        rendered = skill.render_prompt_block()
        assert "reaction-led" in rendered
        assert "gameplay-led" in rendered
        assert "pure highlight" in rendered
        assert "HUD" in rendered
        assert "crosshair" in rendered
        assert "competitive truth" in rendered

    def test_gameplay_context_selects_gaming_skill(self) -> None:
        selected = select_skills_for_context(
            {"summary_tags": ["gameplay", "competitive", "facecam"]},
            max_skills=1,
        )
        assert selected[0].name == "gaming"

    def test_podcast_educational_skill_defines_modes_and_truth_rules(self) -> None:
        skill = load_skill("podcast_educational")
        rendered = skill.render_prompt_block()
        assert "banter / reaction" in rendered
        assert "reference / story" in rendered
        assert "insight / educational" in rendered
        assert "topic banner/pill" in rendered
        assert "mid-qualifier" in rendered

    def test_podcast_and_educational_context_selects_podcast_educational(self) -> None:
        banter_packet = CreativeContextPacket(
            clip_id="clip_podcast_banter",
            media=MediaMetadata(duration_s=31.0),
            subjects=[
                SubjectTrack(track_id=1, is_primary=True, t0=0.0, t1=31.0, safe_text_zone="bottom"),
                SubjectTrack(track_id=2, is_primary=False, t0=0.0, t1=31.0, safe_text_zone="bottom"),
            ],
            primary_subject_id=1,
            audio=AudioContext(speech_ratio=0.82),
            summary_tags=["multi_speaker", "podcast", "banter"],
        )
        selected_banter = select_skills_for_context(banter_packet, max_skills=1)
        assert selected_banter[0].name == "podcast_educational"

        insight_packet = CreativeContextPacket(
            clip_id="clip_podcast_insight",
            media=MediaMetadata(duration_s=35.0),
            audio=AudioContext(speech_ratio=0.78),
            transcript_text="93% of graduates are unemployable while housing inflation hits 5% to 7% and CEO salaries jump 80x.",
            word_count=19,
            summary_tags=["podcast", "educational", "insights"],
        )
        selected_insight = select_skills_for_context(insight_packet, max_skills=1)
        assert selected_insight[0].name == "podcast_educational"

    def test_editorial_explainer_selected_for_analytical_multi_beat_packet(self) -> None:
        packet = CreativeContextPacket(
            clip_id="clip_editorial_01",
            media=MediaMetadata(duration_s=28.0),
            semantic_beats=[
                SemanticBeat(beat_id="b1", t0=0.0, t1=5.0, role="setup", text="Revenue grew 42%", energy_level="medium"),
                SemanticBeat(beat_id="b2", t0=5.0, t1=12.0, role="info", text="ARR hit $12M", energy_level="medium"),
                SemanticBeat(beat_id="b3", t0=12.0, t1=20.0, role="escalation", text="Margins jumped 3x", energy_level="medium"),
            ],
            visual_scenes=[
                VisualSceneDescriptor(scene_id="s1", t0=0.0, t1=28.0, motion_intensity=0.25),
            ],
            transcript_text="Revenue grew 42% while ARR hit $12M and margins jumped 3x.",
            word_count=11,
            summary_tags=["editorial", "explainer", "finance"],
        )

        selected = select_skills_for_context(packet, max_skills=2)
        assert selected[0].name == "editorial_explainer"

    def test_premium_typography_selected_for_speech_heavy_kinetic_dict(self) -> None:
        packet_dict = {
            "clip_id": "clip_kinetic_01",
            "audio": {"speech_ratio": 0.85},
            "word_count": 65,
            "semantic_beats": [
                {"beat_id": "b1", "t0": 0.0, "t1": 2.0, "role": "hook", "energy_level": "high"},
                {"beat_id": "b2", "t0": 2.0, "t1": 5.0, "role": "payoff", "energy_level": "high"},
            ],
            "summary_tags": ["talking_head", "punchy", "captions"],
        }

        ranked = rank_skills_for_context(packet_dict)
        assert ranked[0].skill.name == "premium_typography"
        assert ranked[0].reasons

        selected = select_skills_for_context(packet_dict, max_skills=1)
        assert [s.name for s in selected] == ["premium_typography"]

    def test_empty_context_graceful_fallback(self) -> None:
        assert select_skills_for_context({}, max_skills=0) == []
        selected = select_skills_for_context(None, max_skills=2)
        assert len(selected) == 2
        assert selected[0].name == "premium_typography"
