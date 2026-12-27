"""Pass 2 direction: word anchors, grounding, repair loop and safe fallbacks."""

from __future__ import annotations

import json
from pathlib import Path

from backend.pipeline.edit_cache import EditCache
from backend.pipeline.edit_stages import ClipWindow, Providers, run_edit_stages
from backend.pipeline.events import EventBus
from backend.pipeline.graphic_direction import (
    build_direction_context,
    build_graphic_direction_prompt,
    generate_graphic_direction,
    parse_direction_response,
    plan_graphics_for_clip,
    validate_and_build_cues,
)
from backend.pipeline.story_beats import build_story_beats, numbered_words
from schemas.edit import validate_edit_document

FIXTURE = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "sample_5s.mp4"


def transcript(text: str, *, step: float = 0.32) -> dict:
    words = []
    t = 0.0
    for token in text.split():
        words.append({"word": token, "start": round(t, 3), "end": round(t + step * 0.85, 3)})
        t += step
    return {
        "words": words,
        "segments": [{"start": 0.0, "end": words[-1]["end"], "text": text, "words": words}],
    }


SINGLE_FACE_LAYOUT = [
    {
        "t0": 0.0,
        "t1": 10.0,
        "type": "single_face",
        "crops": [{"track_id": 1, "keyframes": [{"t": 0.0, "x": 0.3, "y": 0.1, "w": 0.4, "h": 0.7}]}],
    }
]

STACKED_LAYOUT = [
    {
        "t0": 0.0,
        "t1": 10.0,
        "type": "stack_2",
        "crops": [
            {"track_id": 1, "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 0.4, "h": 0.5}]},
            {"track_id": 2, "keyframes": [{"t": 0.0, "x": 0.5, "y": 0.0, "w": 0.4, "h": 0.5}]},
        ],
    }
]


def list_transcript() -> dict:
    return transcript("Now I mark the claim, find the proof, then cut the rest.")


def context_for(raw: dict, *, duration: float = 5.0, layout=None) -> dict:
    words = numbered_words(raw, duration=duration)
    beats = build_story_beats(words, duration)
    return build_direction_context(
        words=words,
        beats=beats,
        duration=duration,
        layout_segments=layout if layout is not None else SINGLE_FACE_LAYOUT,
    )


def test_heuristic_builds_word_anchored_list_reveal_and_settle():
    raw = list_transcript()
    result = plan_graphics_for_clip(raw, layout_segments=SINGLE_FACE_LAYOUT, duration=5.0)
    assert result["source"] == "heuristic"
    assert result["errors"] == []
    assert len(result["graphics"]) == 1
    cue = result["graphics"][0]
    assert cue["spec_id"] == "gfx_list_reveal"
    assert cue["slots"] == {
        "item_1": "mark the claim",
        "item_2": "find the proof",
        "item_3": "cut the rest",
    }
    assert [r["slot"] for r in cue["reveals"]] == ["item_1", "item_2", "item_3"]
    assert [r["word_id"] for r in cue["reveals"]] == ["w2", "w5", "w9"]
    assert [r["t"] for r in cue["reveals"]] == sorted(r["t"] for r in cue["reveals"])
    assert cue["reveals"][0]["t"] == cue["t0"]
    # Reading settle: static hold after the last entrance animation.
    assert cue["motion"]["settle_s"] >= 0.45
    assert cue["t1"] - cue["t0"] >= 3.0  # catalog minimum duration
    assert cue["t1"] <= 5.0
    assert cue["anchor"] == "top"
    box = cue["box"]
    assert box["y"] + box["h"] <= 0.82 + 1e-6  # clear of the caption band
    assert box["x"] >= 0.06 - 1e-6


def test_invented_figure_is_rejected_by_grounding_gate():
    ctx = context_for(transcript("Here is the exact change that saved 90 percent of my time."), duration=6.0)
    decisions = [
        {
            "beat": ctx["beats"][0]["id"],
            "intent": "stat",
            "graphic": "gfx_kinetic_stat",
            "slots": {"value": "42%", "label": "my time"},
            "reveals": [{"slot": "value", "word_id": "w7"}],
            "reason": "invented figure",
        }
    ]
    cues, _skipped, errors = validate_and_build_cues(
        decisions,
        beats=ctx["beats"],
        words_by_id=ctx["words_by_id"],
        duration=ctx["duration"],
        layout_segments=ctx["layout_segments"],
    )
    assert cues == []
    assert any("invents the figure" in error for error in errors)


def test_reaction_and_confession_cannot_be_covered_by_a_graphic():
    raw = transcript("I used to lose whole mornings to revisions.")
    ctx = context_for(raw, duration=5.0)
    decision = {
        "beat": ctx["beats"][0]["id"],
        "intent": "hook",
        "graphic": "gfx_hook_card",
        "slots": {"headline": "lose whole mornings"},
        "reveals": [],
        "reason": "wrong",
    }
    cues, _skipped, errors = validate_and_build_cues(
        [decision],
        beats=ctx["beats"],
        words_by_id=ctx["words_by_id"],
        duration=ctx["duration"],
        layout_segments=ctx["layout_segments"],
    )
    assert cues == []
    assert any("must stay on the speaker" in error for error in errors)


def test_model_repair_turn_fixes_errors_then_accepts_valid_json():
    ctx = context_for(list_transcript(), duration=5.0)
    valid = {
        "decisions": [
            {
                "beat": "b0",
                "intent": "list",
                "graphic": "gfx_list_reveal",
                "slots": {"item_1": "mark the claim", "item_2": "find the proof"},
                "reveals": [
                    {"slot": "item_1", "word_id": "w2"},
                    {"slot": "item_2", "word_id": "w5"},
                ],
                "reason": "Two spoken actions.",
            }
        ]
    }
    unknown = {
        "decisions": [
            {
                "beat": "b0",
                "intent": "list",
                "graphic": "gfx_made_up",
                "slots": {"item_1": "mark the claim"},
                "reveals": [],
                "reason": "bad id",
            }
        ]
    }
    prompts: list[str] = []
    answers = [json.dumps(unknown), json.dumps(valid)]

    def request(prompt: str) -> str:
        prompts.append(prompt)
        return answers.pop(0)

    result = generate_graphic_direction(request, ctx, max_attempts=2)
    assert result["source"] == "llm"
    assert [a["ok"] for a in result["attempts"]] == [False, True]
    assert "previous answer was rejected" in prompts[1]
    assert "unknown graphic" in prompts[1]
    assert len(result["graphics"]) == 1
    assert result["graphics"][0]["slots"] == {
        "item_1": "mark the claim",
        "item_2": "find the proof",
    }
    assert result["graphics"][0]["source"] == "llm"


def test_exhausted_repair_falls_back_to_deterministic_heuristic():
    ctx = context_for(list_transcript(), duration=5.0)
    calls = {"n": 0}

    def broken_request(_prompt: str) -> str:
        calls["n"] += 1
        return "not json at all"

    result = generate_graphic_direction(broken_request, ctx, max_attempts=2)
    assert calls["n"] == 2
    assert result["source"] == "heuristic"
    assert result["fallback_reason"].startswith("llm_failed_after_2")
    assert len(result["graphics"]) == 1
    assert result["graphics"][0]["spec_id"] == "gfx_list_reveal"


def test_stacked_layout_and_locked_spans_skip_gracefully():
    raw = list_transcript()
    stacked = plan_graphics_for_clip(raw, layout_segments=STACKED_LAYOUT, duration=5.0)
    assert stacked["graphics"] == []
    assert any(item["reason"] == "stacked_layout" for item in stacked["skipped"])

    ctx = context_for(raw, duration=5.0)
    cues, skipped, errors = validate_and_build_cues(
        [
            {
                "beat": "b0",
                "intent": "list",
                "graphic": "gfx_list_reveal",
                "slots": {"item_1": "mark the claim", "item_2": "find the proof"},
                "reveals": [
                    {"slot": "item_1", "word_id": "w2"},
                    {"slot": "item_2", "word_id": "w5"},
                ],
                "reason": "locked",
            }
        ],
        beats=ctx["beats"],
        words_by_id=ctx["words_by_id"],
        duration=5.0,
        layout_segments=SINGLE_FACE_LAYOUT,
        locked_spans=[(0.0, 5.0)],
    )
    assert cues == []
    assert errors == []
    assert skipped and skipped[0]["reason"] == "overlaps_locked_span"


def test_density_dial_can_remove_all_cues():
    raw = transcript(
        "Now I mark the claim, find the proof, then cut the rest. "
        "That saved 90 percent of my time."
    )
    full = plan_graphics_for_clip(raw, layout_segments=SINGLE_FACE_LAYOUT, duration=12.0)
    quiet = plan_graphics_for_clip(
        raw, layout_segments=SINGLE_FACE_LAYOUT, duration=12.0, density=0.0
    )
    assert len(full["graphics"]) >= 1
    assert quiet["graphics"] == []
    assert quiet["skipped"] and all(item["reason"] == "density_cap" for item in quiet["skipped"])


def test_prompt_contains_numbered_words_catalog_and_repair_errors():
    ctx = context_for(list_transcript(), duration=5.0)
    prompt = build_graphic_direction_prompt(ctx)
    assert "w2 " in prompt and "mark" in prompt
    assert "gfx_list_reveal" in prompt
    assert "never invent" in prompt.lower() or "never invent" in prompt
    repair = build_graphic_direction_prompt(ctx, repair_errors=["slot 'value' invents 42%"])
    assert "previous answer was rejected" in repair
    assert "invents 42%" in repair


def test_parse_direction_response_is_strict_about_shape():
    import pytest

    assert parse_direction_response('{"decisions":[]}') == []
    with pytest.raises(ValueError):
        parse_direction_response("[]")
    with pytest.raises(ValueError):
        parse_direction_response('{"decisions":[{"beat":"b0","graphic":"gfx_hook_card","extra":1}]}')


def fake_transcript_provider() -> dict:
    words = []
    text = "Now I mark the claim, find the proof, then cut the rest."
    t = 0.2
    for token in text.split():
        words.append({"word": token, "start": round(t, 3), "end": round(t + 0.25, 3)})
        t += 0.3
    return {
        "language": "en",
        "duration_s": 5.0,
        "segments": [{"start": 0.1, "end": words[-1]["end"], "text": text, "words": words}],
    }


def fake_layout(clip, _transcript, _progress) -> dict:
    return {
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": clip.duration,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [
                            {"t": 0.0, "x": 0.32, "y": 0.08, "w": 0.36, "h": 0.62},
                            {"t": clip.duration, "x": 0.32, "y": 0.08, "w": 0.36, "h": 0.62},
                        ],
                    }
                ],
            }
        ],
        "detections": [{"track_id": 1, "confidence": 0.9}],
        "provenance": "test",
    }


def test_edit_stages_attach_cached_graphics_and_validate_document(tmp_path):
    if not FIXTURE.is_file():
        import pytest

        pytest.skip("run python scripts/make_fixtures.py first")
    clip = ClipWindow(
        clip_id="demo_gfx",
        source_path=str(FIXTURE),
        start=0.0,
        end=5.0,
        proxy_path=str(FIXTURE),
    )
    providers = Providers(
        transcript=lambda _clip, _progress: fake_transcript_provider(),
        layout=fake_layout,
    )
    cache = EditCache(tmp_path / "cache")
    bus = EventBus()
    cold = run_edit_stages(clip, run_id="cold_gfx", cache=cache, bus=bus, providers=providers)
    assert cold.ok is True, cold.errors
    assert validate_edit_document(cold.document) == []
    overrides = cold.document["meta"]["style_overrides"]
    assert overrides["graphics_source"] == "heuristic"
    cues = overrides["graphics"]
    assert len(cues) == 1
    assert cues[0]["spec_id"] == "gfx_list_reveal"
    assert cues[0]["reveals"][0]["word_id"] == "w2"
    assert overrides["story_beats"]
    preview_event = [e for e in bus.history("cold_gfx") if e.stage == "preview_ready"][-1]
    assert preview_event.payload["graphics"] == 1
    assert preview_event.payload["story_beats"] >= 1
    assert cold.hashes.get("graphics")

    warm = run_edit_stages(clip, run_id="warm_gfx", cache=cache, bus=EventBus(), providers=providers)
    assert warm.ok is True
    assert warm.document == cold.document
    assert warm.hashes["graphics"] == cold.hashes["graphics"]
