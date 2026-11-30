"""LLM output is JSON-only, geometry is code-owned, invalid answers are retried."""

from __future__ import annotations

import copy
import json

from backend.pipeline.edit_llm import generate_edit_document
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
