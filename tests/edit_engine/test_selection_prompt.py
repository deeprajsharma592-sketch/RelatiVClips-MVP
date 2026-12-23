"""Selection prompt V3 is golden; the pre-filter is deterministic and tested.

The prompt is a contract: a future edit must not silently drop a rule ID, the
version marker, or the candidate features. The pre-filter is the arithmetic the
LLM is not allowed to do badly: word snapping, IoU dedupe, silence/word gates.
"""

from __future__ import annotations

import pytest

from backend.taste.icl import (
    CANDIDATE_FEATURES,
    RELATIVSAUCE_SYSTEM_PROMPT,
    SCOUT_PROMPT_MARKER,
    SELECTION_PROMPT_MARKER,
    SELECTION_RULE_IDS,
    WORLD_CLASS_CLIPPER_SYSTEM_PROMPT,
    build_relativsauce_prompt,
    build_selection_prompt_v3,
    parse_moment_response,
)
from backend.taste.prefilter import (
    DEDUPE_IOU,
    dedupe_overlapping,
    iou,
    prefilter_candidates,
    snap_candidates_to_words,
)
from backend.taste.selector import prefilter_for_llm

# A synthetic transcript long enough to pass the 6-words-in-3s gate.
WORDS = [
    {"word": "I", "start": 0.00, "end": 0.18},
    {"word": "found", "start": 0.22, "end": 0.62},
    {"word": "the", "start": 0.66, "end": 0.82},
    {"word": "one", "start": 0.86, "end": 1.10},
    {"word": "clip", "start": 1.14, "end": 1.52},
    {"word": "everyone", "start": 1.56, "end": 2.18},
    {"word": "reposts.", "start": 2.22, "end": 2.84},
    {"word": "He", "start": 3.60, "end": 3.82},
    {"word": "explains", "start": 3.86, "end": 4.44},
    {"word": "why", "start": 4.48, "end": 4.70},
    {"word": "the", "start": 4.74, "end": 4.90},
    {"word": "joke", "start": 4.94, "end": 5.30},
    {"word": "lands.", "start": 5.34, "end": 5.92},
    {"word": "But", "start": 6.60, "end": 6.90},
    {"word": "the", "start": 6.94, "end": 7.10},
    {"word": "second", "start": 7.14, "end": 7.60},
    {"word": "punchline", "start": 7.64, "end": 8.30},
    {"word": "is", "start": 8.34, "end": 8.50},
    {"word": "better.", "start": 8.54, "end": 9.10},
]
TRANSCRIPT = {"words": WORDS}


def _candidate(index=1, start=0.0, end=9.1, hook=0.9, energy=0.7, text="I found the one clip everyone reposts."):
    return {
        "index": index,
        "start": start,
        "end": end,
        "hook_score": hook,
        "energy": energy,
        "narrative_unit": 0.8,
        "words_per_second": 3.2,
        "pause_before": 0.4,
        "pause_after": 0.5,
        "snippet": text,
    }


def test_prompt_has_version_marker_and_every_rule_id():
    prompt = build_selection_prompt_v3([_candidate()], {"title": "T", "duration_s": 9.1})
    assert SELECTION_PROMPT_MARKER in prompt
    assert "selection-v3" in prompt
    for rule_id in SELECTION_RULE_IDS:
        assert rule_id in prompt, f"rule {rule_id} missing from the V3 prompt"
    assert len(SELECTION_RULE_IDS) == 7


def test_prompt_passes_candidate_features_not_just_timestamps():
    candidate = _candidate()
    candidate["replay"] = 0.73
    prompt = build_selection_prompt_v3([candidate], {"title": "T", "duration_s": 9.1})
    for feature in CANDIDATE_FEATURES:
        assert feature in prompt, f"feature {feature} missing from the V3 prompt"
    assert "hook_score=0.90" in prompt
    assert "replay=0.73" in prompt
    assert "t=0.00-9.10s" in prompt


def test_prompt_requires_exact_quotes_and_word_boundaries():
    prompt = build_selection_prompt_v3([_candidate()], {"title": "T", "duration_s": 9.1})
    assert "hook_quote" in prompt and "payoff_quote" in prompt
    assert "exact words from the transcript" in prompt
    assert "word-boundary" in prompt


def test_empty_candidates_return_an_empty_picks_contract():
    prompt = build_selection_prompt_v3([], {"title": "T", "duration_s": 10})
    assert "{\"picks\": []}" in prompt


def test_v2_prompt_still_works_for_existing_callers():
    prompt = build_relativsauce_prompt(
        transcript_segments=[{"start": 0.0, "end": 2.0, "text": "hello"}],
        moments=[],
        video_meta={"title": "T", "duration_s": 10},
    )
    assert "TRANSCRIPT:" in prompt
    assert "SELECTION_PROMPT_VERSION" not in prompt
    assert RELATIVSAUCE_SYSTEM_PROMPT


def test_word_boundary_snapping_rejects_mid_word_cuts():
    candidates = [
        _candidate(index=1, start=0.10, end=9.10),   # 0.10 is inside "I"
        _candidate(index=2, start=0.00, end=2.60),   # 2.60 is inside "reposts."
        _candidate(index=3, start=0.40, end=9.10),   # 0.40 is inside "found"
        _candidate(index=4, start=0.00, end=2.84),   # clean edges
    ]
    kept, rejected = snap_candidates_to_words(candidates, WORDS)
    assert [c["index"] for c in kept] == [4]
    reasons = {c["index"]: c["reject_reason"] for c in rejected}
    assert "mid-word" in reasons[1]
    assert "mid-word" in reasons[2]
    assert "mid-word" in reasons[3]


def test_word_boundary_snapping_crosses_short_gaps():
    candidates = [_candidate(index=1, start=2.95, end=3.80)]  # gap 2.84 -> 3.60
    kept, rejected = snap_candidates_to_words(candidates, WORDS)
    assert not rejected
    assert kept[0]["start"] == pytest.approx(3.60)
    assert kept[0]["end"] == pytest.approx(3.82)


def test_iou_and_dedupe_keep_the_higher_hook_window():
    low = _candidate(index=1, start=0.0, end=9.1, hook=0.4)
    high = _candidate(index=2, start=0.2, end=9.0, hook=0.95)
    assert iou(low, high) > DEDUPE_IOU
    kept = dedupe_overlapping([low, high])
    assert [c["index"] for c in kept] == [2]


def test_prefilter_drops_a_silent_window():
    # After the last word (9.10 s) nothing is spoken until the end of the clip.
    silent = _candidate(index=1, start=9.2, end=9.8, text="")
    kept = prefilter_candidates([silent], words=WORDS)
    assert kept == []


def test_prefilter_drops_thin_hooks():
    thin = _candidate(index=1, start=4.48, end=5.92, text="why the joke lands.")
    # Only 4 words start inside the first 3 s of this window.
    kept = prefilter_candidates([thin], words=WORDS)
    assert kept == []


def _long_words(groups: int = 16, group_s: float = 6.0, words_per_group: int = 8) -> list[dict]:
    words: list[dict] = []
    for group in range(groups):
        base = group * group_s
        for index in range(words_per_group):
            start = round(base + index * 0.4, 2)
            words.append({"word": f"w{group}_{index}", "start": start, "end": round(start + 0.3, 2)})
    return words


def test_prefilter_scores_with_the_frozen_weights_and_returns_top_12():
    long_words = _long_words()
    candidates = []
    for index in range(16):
        start = index * 6.0
        candidates.append(
            {
                "index": index + 1,
                "start": round(start, 2),
                "end": round(start + 3.1, 2),
                "hook_score": 0.5 + index * 0.01,
                "energy": 0.3 + index * 0.01,
                "pause_before": 0.5,
                "pause_after": 0.5,
                "snippet": "w w w w w w w w",
            }
        )
    ranked = prefilter_candidates(candidates, words=long_words, top_k=12)
    assert len(ranked) == 12
    components = ranked[0]["score_components"]
    expected = (
        0.35 * components["hook_density"]
        + 0.25 * components["payoff"]
        + 0.20 * components["novelty"]
        + 0.10 * components["energy"]
        + 0.10 * components["pause_quality"]
    )
    assert ranked[0]["prefilter_score"] == pytest.approx(expected, abs=1e-3)
    assert ranked[0]["start"] == pytest.approx(90.0)
    assert ranked[0]["end"] == pytest.approx(93.1)


def test_prefilter_accepts_segment_transcripts():
    seg_transcript = {"segments": [{"start": 0.0, "end": 9.1, "text": "...", "words": WORDS}]}
    ranked = prefilter_candidates([_candidate()], transcript=seg_transcript)
    assert len(ranked) == 1
    assert ranked[0]["end"] == pytest.approx(9.1)


def test_selector_re_exports_the_prefilter_for_the_pipeline():
    ranked = prefilter_for_llm([_candidate()], TRANSCRIPT)
    assert ranked and ranked[0]["index"] == 1


def test_v3_response_parses_with_quotes():
    payload = {
        "status": "ok",
        "prompt_version": "selection-v3",
        "picks": [
            {
                "moment_index": 1,
                "start": 0.0,
                "end": 9.1,
                "hook_quote": "I found the one clip everyone reposts.",
                "payoff_quote": "But the second punchline is better.",
                "confidence": 0.87,
                "title": "SECOND PUNCHLINE",
                "caption": "The second punchline is the real one",
                "hashtags": "#comedy #clips",
                "reason": "R1 and R3: hook then payoff",
            }
        ],
    }
    import json

    picks = parse_moment_response(json.dumps(payload))
    assert len(picks) == 1
    assert picks[0]["start"] == 0.0 and picks[0]["end"] == 9.1
    assert picks[0]["hook_quote"].startswith("I found")
    assert picks[0]["payoff_quote"].startswith("But the second")
    assert picks[0]["title"] == "Second Punchline"  # clean_clip_title normalizes all caps


def test_select_system_prompt_routes_each_contract():
    from backend.taste.icl import (
        CHECK_PASS_LLM_SYSTEM_PROMPT,
        V3_SYSTEM_PROMPT,
        select_system_prompt,
    )

    # Without explicit count headers, base system prompts remain exact.
    assert select_system_prompt(f"{SELECTION_PROMPT_MARKER}\nCANDIDATES (1):") == V3_SYSTEM_PROMPT
    assert select_system_prompt("TRANSCRIPT:\nL0000|0.000|A|hello") == RELATIVSAUCE_SYSTEM_PROMPT

    # With V3 / V2 count headers, system prompt dynamically includes the primary + alternate contract.
    v3 = build_selection_prompt_v3([_candidate()], {"title": "T", "duration_s": 9.1}, max_picks=3, alternate_picks=2)
    v3_sys = select_system_prompt(v3)
    assert v3_sys.startswith(V3_SYSTEM_PROMPT)
    assert "Primary stories requested: 3" in v3_sys
    assert "Qualified alternates requested: up to 2" in v3_sys
    assert "Never pad" in v3_sys
    assert "L0000" not in v3_sys

    v2 = build_relativsauce_prompt([{"start": 0.0, "end": 2.0, "text": "hello"}], [], {"title": "T", "duration_s": 10}, max_picks=4)
    v2_sys = select_system_prompt(v2)
    assert v2_sys.startswith(RELATIVSAUCE_SYSTEM_PROMPT)
    assert "Primary clips requested: 4" in v2_sys
    assert "Never pad" in v2_sys

    assert select_system_prompt("CLIP TO CHECK:\n- Start: 0.00s") == CHECK_PASS_LLM_SYSTEM_PROMPT

    assert select_system_prompt(f"{SCOUT_PROMPT_MARKER}\nReturn strict JSON only") == WORLD_CLASS_CLIPPER_SYSTEM_PROMPT


def test_prompt_preserves_scout_editing_handoff():
    candidate = _candidate()
    candidate.update({
        "content_type": "confession",
        "niche": "founders",
        "story_plan": {"hook": "costly mistake", "payoff": "lesson"},
        "edit_context": {
            "cold_open": "I lost the company",
            "must_keep": ["the failed launch"],
            "caption_anchors": ["lost the company"],
            "risk_flags": ["needs the setup"],
        },
    })
    prompt = build_selection_prompt_v3([candidate], {"title": "T", "duration_s": 9.1})
    assert '"edit_context"' in prompt
    assert "I lost the company" in prompt
    assert "the failed launch" in prompt
