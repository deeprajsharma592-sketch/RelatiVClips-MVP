"""Tests for ~0.3s sentence lead-in and first-3-seconds standalone validation."""

from __future__ import annotations

from backend.segmentation.check_pass import (
    check_first_three_seconds_standalone,
    run_clip_check_pass,
)
from backend.segmentation.refinement import (
    check_opening_standalone,
    refine_clip_candidate,
)
from backend.segmentation.units import NarrativeUnit
from backend.taste.selector import snap_to_sentence_boundary


def test_sentence_snap_applies_300ms_lead_in_without_clipping_prior_word():
    transcript = {
        "segments": [
            {"start": 1.0, "end": 8.2, "text": "Previous unrelated joke ended here."},
            {"start": 9.0, "end": 28.0, "text": "Nobody in the Sidemen knew who sent that TikTok."},
            {"start": 28.1, "end": 46.0, "text": "And when they revealed it was his cousin everyone lost it."},
        ]
    }
    start, end = snap_to_sentence_boundary(9.4, 45.0, transcript, 120.0, lead_in_s=0.30)
    assert start == 8.70
    assert end == 46.0

    # When previous sentence ended flush at 8.95s (only 0.05s gap), clamp lead-in so prior word is excluded
    tight_transcript = {
        "segments": [
            {"start": 1.0, "end": 8.95, "text": "Flush previous ending."},
            {"start": 9.0, "end": 46.0, "text": "This new story stands completely alone."},
        ]
    }
    tight_start, _ = snap_to_sentence_boundary(9.2, 45.0, tight_transcript, 120.0, lead_in_s=0.30)
    assert 8.97 <= tight_start <= 9.0


def test_refine_clip_candidate_adds_lead_in_and_salvages_bad_opening_unit():
    units = [
        NarrativeUnit(0, 1.0, 8.0, "Earlier context about another challenge."),
        NarrativeUnit(1, 10.0, 12.2, "Oh bro wait what?! Haha no way!"),  # 2.2s pure reaction noise
        NarrativeUnit(2, 12.5, 28.0, "Twenty creators tried to guess which twin grew up in Mumbai."),
        NarrativeUnit(3, 28.1, 48.0, "The final reveal tricked all four judges at once."),
    ]
    refined, reason = refine_clip_candidate(
        {
            "start": 10.0,
            "end": 48.0,
            "hook_text": "Twenty creators tried to guess which twin grew up in Mumbai",
        },
        units,
    )
    assert reason is None and refined is not None
    # Bad first 3s reaction unit skipped to unit 2 (12.5s), then 0.30s lead-in applied carefully -> ~12.23s..12.5s
    assert 12.20 <= refined["start"] <= 12.50
    assert refined["end"] == 48.0


def test_opening_3s_standalone_rejects_fragments_and_dangling_context():
    ok_frag, _ = check_opening_standalone("because they all assumed it was edited.")
    assert ok_frag is False

    ok_filler, _ = check_opening_standalone("Wait what bro haha no way!")
    assert ok_filler is False

    ok_dangling, _ = check_opening_standalone("Wait so what he did after that shocked them.")
    assert ok_dangling is False

    # Callbacks still unblock intentional callback setups
    ok_cb, _ = check_opening_standalone("That is why he walked out.", has_callbacks=True)
    assert ok_cb is True

    ok_good, _ = check_opening_standalone("Sixty percent of viewers missed the hidden clue on screen.")
    assert ok_good is True


def test_check_pass_rejects_non_standalone_opening_when_unrecoverable():
    units = [
        NarrativeUnit(0, 0.0, 2.5, "so then he looked at the second clip right after"),
        NarrativeUnit(1, 2.6, 36.0, "and it turned out nobody checked the scoreboard properly."),
    ]
    cand = {
        "start": 0.0,
        "end": 36.0,
        "duration_s": 36.0,
        "snapped_text": "so then he looked at the second clip right after and it turned out nobody checked the scoreboard properly.",
        "hook_text": "",
    }
    ok, issue, sug = check_first_three_seconds_standalone(cand, units)
    assert ok is False
    assert issue in {"needs_setup", "cut_mid_context"}
    assert sug is None
    passed, _ = run_clip_check_pass(cand, units, llm_callable=None)
    assert passed is False


def test_check_pass_resnaps_to_standalone_sentence_when_recoverable():
    units = [
        NarrativeUnit(0, 0.0, 2.2, "And anyway like I said before"),
        NarrativeUnit(1, 2.5, 20.0, "The Sidemen reaction format fails whenever subtitles collide on mobile screens."),
        NarrativeUnit(2, 20.2, 42.0, "Relocating the text box into an empty band makes every frame readable."),
    ]
    cand = {
        "start": 0.0,
        "end": 42.0,
        "duration_s": 42.0,
        "snapped_text": "And anyway like I said before The Sidemen reaction format fails whenever subtitles collide on mobile screens.",
        "hook_text": "Why subtitles collide on mobile screens",
    }
    passed, out = run_clip_check_pass(cand, units, llm_callable=None)
    assert passed is True
    assert out.get("check_pass_resnapped") is True
    assert 2.2 <= out["start"] <= 2.5
