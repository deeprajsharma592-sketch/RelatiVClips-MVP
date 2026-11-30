"""Frozen edit.json contract tests (AGENTIC_EDIT section 0.1)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from schemas.edit import (
    EditValidationError,
    edit_document_json_schema,
    parse_edit_document,
    parse_edit_json,
    validate_edit_document,
)
from schemas.validate import validate_document

HASH = "a" * 64


def valid_document() -> dict:
    return {
        "clip_id": "demo_01",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 10.0,
        "source": {"path": "data/fixtures/sample_5s.mp4", "sha256": HASH},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 4.0,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [
                            {"t": 0.0, "x": 0.31, "y": 0.08, "w": 0.34, "h": 0.60},
                            {"t": 4.0, "x": 0.30, "y": 0.07, "w": 0.35, "h": 0.62},
                        ],
                    }
                ],
            },
            {
                "t0": 4.0,
                "t1": 10.0,
                "type": "stack_2",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [{"t": 4.0, "x": 0.04, "y": 0.10, "w": 0.40, "h": 0.70}],
                    },
                    {
                        "track_id": 2,
                        "keyframes": [{"t": 4.0, "x": 0.56, "y": 0.12, "w": 0.40, "h": 0.70}],
                    },
                ],
            },
        ],
        "captions": [
            {
                "t0": 0.18,
                "t1": 0.86,
                "words": [
                    {"w": "nobody", "t0": 0.18, "t1": 0.44},
                    {"w": "told", "t0": 0.44, "t1": 0.66},
                ],
                "emphasis": [0],
                "anim": "pop",
            },
            {
                "t0": 1.2,
                "t1": 1.9,
                "words": [{"w": "me", "t0": 1.2, "t1": 1.5}],
                "emphasis": [],
                "anim": "swipe_up",
                "style": "hormozi",
            },
        ],
        "fx": [
            {"t": 0.2, "type": "shake", "intensity": 0.5, "dur": 0.4, "seed": 7},
            {"t": 2.0, "type": "punch_zoom", "intensity": 0.35, "dur": 0.3, "seed": 0},
        ],
        "sfx": [
            {"t": 0.2, "id": "hit", "lufs": -16},
            {"t": 2.0, "id": "whoosh", "lufs": -18},
        ],
        "meta": {"schema_version": "1.0.0", "hashes": {"transcript": HASH}},
    }


def errors(doc: dict) -> list[str]:
    return validate_edit_document(doc)


def test_valid_document_parses_and_round_trips():
    doc = valid_document()
    assert errors(doc) == []
    parsed = parse_edit_document(doc)
    assert parsed.clip_id == "demo_01"
    assert parsed.layout_segments[1].crops[1].track_id == 2
    dumped = parsed.model_dump(mode="json")
    assert dumped["size"] == [1080, 1920]
    assert validate_edit_document(dumped) == []


def test_validator_is_used_by_generic_validate_document():
    assert validate_document(valid_document(), "EditDocument") == []
    assert validate_document(valid_document(), "edit_document") == []


def test_keyframe_w_zero_message_is_path_precise():
    doc = valid_document()
    doc["layout_segments"][0]["crops"][0]["keyframes"][1]["w"] = 0
    messages = errors(doc)
    assert (
        "$.layout_segments[0].crops[0].keyframes[1].w: must be > 0 (got 0)" in messages
    )


def test_normalised_bounds_reject_crop_outside_source_frame():
    doc = valid_document()
    doc["layout_segments"][0]["crops"][0]["keyframes"][1]["x"] = 0.9
    doc["layout_segments"][0]["crops"][0]["keyframes"][1]["w"] = 0.3
    messages = errors(doc)
    assert any("x + w must be <= 1" in message for message in messages)
    assert any("keyframes are normalised" in message for message in messages)


def test_layout_must_be_sorted_gap_free_and_cover_the_clip():
    gap = valid_document()
    gap["layout_segments"][0]["t1"] = 3.0
    assert any("leaves a gap" in message for message in errors(gap))

    overlap = valid_document()
    overlap["layout_segments"][1]["t0"] = 3.5
    overlap["layout_segments"][1]["t1"] = 10.0
    assert any("overlaps" in message for message in errors(overlap))

    short = valid_document()
    short["layout_segments"][1]["t1"] = 9.0
    assert any("must equal duration" in message for message in errors(short))

    late_start = valid_document()
    late_start["layout_segments"][0]["t0"] = 0.5
    assert any("must start at 0" in message for message in errors(late_start))


def test_stack_2_requires_two_panels_and_single_face_one():
    doc = valid_document()
    doc["layout_segments"][1]["crops"] = doc["layout_segments"][1]["crops"][:1]
    assert any("needs exactly 2 crop panel" in message for message in errors(doc))

    single = valid_document()
    single["layout_segments"][0]["crops"].append(copy.deepcopy(single["layout_segments"][0]["crops"][0]))
    assert any("needs exactly 1 crop panel" in message for message in errors(single))


def test_keyframes_must_be_ordered_and_inside_segment():
    doc = valid_document()
    doc["layout_segments"][0]["crops"][0]["keyframes"][1]["t"] = 0.0
    assert any("strictly increasing" in message for message in errors(doc))

    outside = valid_document()
    outside["layout_segments"][0]["crops"][0]["keyframes"][1]["t"] = 7.0
    assert any("after the segment end" in message for message in errors(outside))


def test_captions_do_not_overlap_and_keep_min_display_time():
    overlap = valid_document()
    overlap["captions"][1]["t0"] = 0.5
    overlap["captions"][1]["t1"] = 1.9
    assert any("captions must not overlap" in message for message in errors(overlap))

    short = valid_document()
    short["captions"][1]["t1"] = 1.30
    assert any(">= 0.25s" in message for message in errors(short))


def test_emphasis_indexes_are_validated():
    doc = valid_document()
    doc["captions"][0]["emphasis"] = [5]
    assert any("not a valid word index" in message for message in errors(doc))

    duplicate = valid_document()
    duplicate["captions"][0]["emphasis"] = [0, 0]
    assert any("duplicated" in message for message in errors(duplicate))


def test_shake_needs_nonzero_seed_and_stays_in_first_two_seconds():
    zero_seed = valid_document()
    zero_seed["fx"][0]["seed"] = 0
    assert any("shake needs a non-zero integer seed" in message for message in errors(zero_seed))

    late = valid_document()
    late["fx"][0]["t"] = 2.5
    assert any("first 2s" in message for message in errors(late))


def test_heavy_camera_moves_must_not_overlap():
    doc = valid_document()
    doc["fx"][1]["t"] = 0.3
    doc["fx"][0]["dur"] = 0.5
    assert any("overlaps fx[0]" in message for message in errors(doc))


def test_size_is_pinned_to_1080x1920():
    doc = valid_document()
    doc["size"] = [720, 1280]
    assert any("must be [1080, 1920]" in message for message in errors(doc))


def test_unknown_fields_are_rejected_with_a_path():
    doc = valid_document()
    doc["layout_segments"][0]["crops"][0]["keyframes"][0]["zoom"] = 2
    messages = errors(doc)
    assert any("unknown field 'zoom'" in message for message in messages)


def test_schema_version_and_duration_are_required():
    doc = valid_document()
    doc["meta"]["schema_version"] = "2.0.0"
    assert any("meta.schema_version" in message for message in errors(doc))

    doc = valid_document()
    del doc["duration"]
    assert any("$.duration: required field is missing" in message for message in errors(doc))


def test_parse_edit_json_accepts_fences_and_rejects_prose():
    doc = valid_document()
    parsed = parse_edit_json("```json\n" + json.dumps(doc) + "\n```")
    assert parsed.clip_id == "demo_01"
    with pytest.raises(EditValidationError) as caught:
        parse_edit_json("not json")
    assert "invalid JSON" in caught.value.errors[0]


def test_json_schema_export_contains_edit_document():
    schema = edit_document_json_schema()
    assert schema["title"] == "EditDocument"
    assert schema["properties"]["size"]["type"] == "array"
    assert schema["properties"]["meta"]["$ref"].endswith("/Meta")
    compiled = Path(__file__).resolve().parents[2] / "schemas" / "json" / "edit_document.schema.json"
    assert compiled.is_file()
    loaded = json.loads(compiled.read_text())
    assert loaded["title"] == "EditDocument"
    # meta.schema_version is pinned to the frozen contract version.
    assert loaded["$defs"]["Meta"]["properties"]["schema_version"]["const"] == "1.0.0"
