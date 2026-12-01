"""LLM output is JSON-only, geometry is code-owned, invalid answers are retried."""

from __future__ import annotations

import copy
import json

from backend.pipeline.edit_llm import (
    build_hero_text_prompt,
    generate_edit_document,
    generate_hero_text,
    parse_hero_text_response,
)
from tests.edit_engine.test_edit_document import valid_document


def base_document() -> dict:
    doc = valid_document()
    doc["captions"] = []
    doc["fx"] = []
    doc["sfx"] = []
    doc["meta"]["hashes"] = {}
    return doc


def model_answer() -> dict:
    doc = base_document()
    doc["captions"] = [
        {
            "t0": 0.18,
            "t1": 0.86,
            "words": [
                {"w": "nobody", "t0": 0.18, "t1": 0.44},
                {"w": "told", "t0": 0.44, "t1": 0.66},
            ],
            "emphasis": [0],
            "anim": "pop",
        }
    ]
    doc["fx"] = [{"t": 0.2, "type": "shake", "intensity": 0.5, "dur": 0.4, "seed": 7}]
    doc["sfx"] = [{"t": 0.2, "id": "hit", "lufs": -16}]
    return doc


def test_invalid_answer_is_repaired_and_layout_is_never_model_owned():
    base = base_document()
    good = model_answer()
    # The model tries to move/redraw the layout; code must override it.
    good["layout_segments"] = copy.deepcopy(base["layout_segments"])
    good["layout_segments"][0]["crops"][0]["keyframes"][0]["x"] = 0.99
    bad = copy.deepcopy(good)
    # Caption shorter than the 0.25s minimum; the repair turn must see this.
    bad["captions"][0]["t1"] = 0.30

    answers = [json.dumps(bad), "```json\n" + json.dumps(good) + "\n```"]
    prompts = []

    def request(prompt: str) -> str:
        prompts.append(prompt)
        return answers.pop(0)

    result = generate_edit_document(request, {"base": base, "transcript": {"segments": []}})
    assert result.ok is True
    assert len(result.attempts) == 2
    assert result.attempts[0].ok is False
    assert result.attempts[1].ok is True
    assert ">= 0.25s" in result.attempts[0].errors[0]
    assert "previous answer was rejected" in prompts[1]
    # Geometry came from the base, not from the model's 0.99.
    assert result.document["layout_segments"][0]["crops"][0]["keyframes"][0]["x"] == 0.31
    assert result.document["captions"][0]["anim"] == "pop"


def test_missing_optional_fields_are_filled_without_inventing_geometry():
    base = base_document()
    answer = model_answer()
    del answer["meta"]
    del answer["sfx"]
    del answer["fps"]
    del answer["size"]

    result = generate_edit_document(lambda prompt: json.dumps(answer), {"base": base})
    assert result.ok is True
    assert result.document["fps"] == 30
    assert result.document["size"] == [1080, 1920]
    assert result.document["sfx"] == []
    assert result.document["meta"]["schema_version"] == "1.0.0"
    assert result.document["layout_segments"] == base["layout_segments"]


def test_attempts_exhausted_returns_errors_and_no_document():
    calls = {"n": 0}

    def request(prompt: str) -> str:
        calls["n"] += 1
        return "{not json"

    result = generate_edit_document(request, {"base": base_document()}, max_attempts=2)
    assert result.ok is False
    assert result.document is None
    assert calls["n"] == 2
    assert len(result.attempts) == 2
    assert all("invalid JSON" in attempt.errors[0] for attempt in result.attempts)


def test_hero_prompt_and_parser_are_json_only_and_exact():
    prompt = build_hero_text_prompt({"transcript": {"words": []}, "layout_segments": []})
    assert "Return JSON only" in prompt
    raw = '{"hero_text":[{"t0":0.1,"t1":1.0,"word":"BUILD","anim":"slam_scale","color_idx":0}]}'
    assert parse_hero_text_response(raw) == [
        {"t0": 0.1, "t1": 1.0, "word": "BUILD", "anim": "slam_scale", "color_idx": 0}
    ]

    try:
        parse_hero_text_response('{"hero_text":[{"t0":0.1,"t1":1,"word":"BUILD","anim":"slam_scale","color_idx":0,"html":"<b>"}]}')
    except ValueError as error:
        assert "exactly" in str(error)
    else:
        raise AssertionError("extra LLM fields must be rejected")


def test_generate_hero_text_repairs_layout_timing_and_spacing_violations():
    context = {
        "duration": 6.0,
        "layout_segments": [
            {"t0": 0.0, "t1": 4.2, "type": "single_face"},
            {"t0": 4.2, "t1": 6.0, "type": "stack_2"},
        ],
        "transcript": {
            "words": [
                {"word": "Build", "start": 0.20, "end": 0.45},
                {"word": "faster", "start": 1.50, "end": 1.80},
                {"word": "Scale", "start": 3.30, "end": 3.60},
                {"word": "stack", "start": 4.50, "end": 4.90},
            ]
        },
    }
    bad = {
        "hero_text": [
            {"t0": 0.80, "t1": 1.40, "word": "Build", "anim": "slam_scale", "color_idx": 0},
            {"t0": 4.50, "t1": 5.20, "word": "stack", "anim": "swipe_up", "color_idx": 1},
        ]
    }
    good = {
        "hero_text": [
            {"t0": 0.20, "t1": 1.00, "word": "Build", "anim": "slam_scale", "color_idx": 0},
            {"t0": 3.30, "t1": 4.10, "word": "Scale", "anim": "blur_scale", "color_idx": 1},
        ]
    }
    prompts: list[str] = []
    answers = [json.dumps(bad), json.dumps(good)]

    def request(prompt: str) -> str:
        prompts.append(prompt)
        return answers.pop(0)

    heroes = generate_hero_text(request, context, fps=30, max_attempts=3)
    assert len(prompts) == 2
    assert "previous answer was rejected" in prompts[1]
    assert heroes is not None
    assert [h["word"] for h in heroes] == ["BUILD", "SCALE"]
    assert all(h["enabled"] is True and h["width_pct"] == 90.0 for h in heroes)

    assert generate_hero_text(lambda _: "not json", context, max_attempts=2) is None
