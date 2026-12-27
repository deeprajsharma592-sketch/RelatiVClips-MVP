"""Unit tests for the edit taste ledger core (docs/EDIT-PIVOT.md §2).

Pure library tests: no database, no network, no clock, no model calls.
"""

from __future__ import annotations

import copy
import json

import pytest

from backend.services import edit_taste
from backend.services.edit_taste import (
    CORRECTION_KINDS,
    apply_rules,
    diff_documents,
    document_diff_events,
    extract_rules,
    normalize_event,
    reject_absolute_time_predicate,
    rule_to_json,
    rules_as_json,
    rules_from_json,
)

SHA = "a" * 64


# --------------------------------------------------------------------------- #
# Fixtures (hand-built documents, never produced by a pipeline)
# --------------------------------------------------------------------------- #


def _caption_doc(*, y_pct: float | None = 78.0, text: str = "hello") -> dict:
    caption: dict = {
        "t0": 1.0,
        "t1": 2.0,
        "words": [
            {"w": text, "t0": 1.0, "t1": 1.5},
            {"w": "world", "t0": 1.5, "t1": 2.0},
        ],
        "anim": "pop",
    }
    if y_pct is not None:
        caption["y_pct"] = y_pct
    return {
        "clip_id": "clip_1",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 12.0,
        "source": {"path": "/tmp/source.mp4", "sha256": SHA},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 12.0,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 0,
                        "keyframes": [{"t": 0.0, "x": 0.2, "y": 0.1, "w": 0.6, "h": 0.5}],
                    }
                ],
            }
        ],
        "captions": [caption],
        "meta": {"schema_version": "1.0.0"},
    }


def _v2_doc() -> dict:
    return {
        "clip_id": "clip_2",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 10.0,
        "source": {"path": "/tmp/source.mp4", "sha256": SHA},
        "tracks": [
            {
                "id": "v",
                "kind": "video",
                "clips": [{"id": "c1", "t0": 0.0, "t1": 5.0, "node_ids": ["n1"]}],
            },
            {"id": "o", "kind": "overlay", "clips": []},
        ],
        "scene": [{"id": "n1", "kind": "video", "t0": 0.0, "t1": 5.0, "src": "a.mp4"}],
        "transitions": [{"type": "cut", "t": 5.0, "dur": 0.0}],
        "captions": [],
        "fx": [],
        "meta": {"schema_version": "2.0.0"},
    }


def _caption_move_event(y: float, *, t: float = 1.0, beat_type: str | None = None) -> dict:
    scene_ref: dict = {"kind": "caption", "index": 0, "t0": t}
    if beat_type is not None:
        scene_ref["beat_type"] = beat_type
    return {
        "kind": "caption_move",
        "scene_ref": scene_ref,
        "before": {"y_pct": 78.0},
        "after": {"y_pct": y},
        "t_on_timeline": t,
        "actor": "user",
        "model_id": None,
    }


def _second_caption() -> dict:
    return {
        "t0": 3.0,
        "t1": 4.0,
        "words": [{"w": "new", "t0": 3.0, "t1": 3.5}],
        "anim": "pop",
        "y_pct": 80.0,
    }


def _audio_cue(**overrides: object) -> dict:
    cue: dict = {
        "id": "bed",
        "kind": "music",
        "t0": 0.0,
        "dur": 10.0,
        "src": "music_a.mp3",
        "lufs": -18.0,
        "fade_in": 0.5,
        "fade_out": 1.0,
        "loop": True,
    }
    cue.update(overrides)
    return cue


def _hero_doc(*, enabled: bool = True) -> dict:
    doc = _v2_doc()
    doc["hero_text"] = [
        {"t0": 1.0, "t1": 2.0, "word": "MONEY", "anim": "pop", "enabled": enabled}
    ]
    return doc


def _zoom_off_event(
    t: float, *, beat_type: str | None = "sad", duration: float | None = None
) -> dict:
    scene_ref: dict = {"kind": "fx", "fx": "punch_zoom", "t": t}
    if beat_type is not None:
        scene_ref["beat_type"] = beat_type
    if duration is not None:
        # Writers stamp the clip duration so a no-beat row can be scoped to a
        # fraction of the clip instead of a second offset.
        scene_ref["duration"] = duration
    return {
        "kind": "zoom_toggle",
        "scene_ref": scene_ref,
        "before": {"enabled": True},
        "after": {"enabled": False},
        "t_on_timeline": t,
        "actor": "user",
        "model_id": None,
    }


# --------------------------------------------------------------------------- #
# 2.1 — the closed set
# --------------------------------------------------------------------------- #


def test_correction_kinds_match_charter_exactly() -> None:
    # Charter §2.1 as amended on 2026-12-27 (21 kinds: caption add/delete,
    # audio swap and hero toggle closed the V2 gaps).
    assert CORRECTION_KINDS == (
        "caption_move",
        "caption_text",
        "caption_style",
        "caption_add",
        "caption_delete",
        "cut_in",
        "cut_out",
        "graphic_add",
        "graphic_swap",
        "graphic_move",
        "graphic_delete",
        "transition_swap",
        "zoom_toggle",
        "broll_swap",
        "audio_swap",
        "matte_disable",
        "hero_toggle",
        "layer_order",
        "accept",
        "reject",
        "export",
    )
    assert len(CORRECTION_KINDS) == 21
    assert len(set(CORRECTION_KINDS)) == len(CORRECTION_KINDS)
    assert set(edit_taste.CORRECTION_KIND_SET) == set(CORRECTION_KINDS)


# --------------------------------------------------------------------------- #
# diff_documents — minimal payloads, one event per change
# --------------------------------------------------------------------------- #


def test_caption_y_change_emits_exactly_one_minimal_caption_move() -> None:
    before = _caption_doc(y_pct=78.0)
    after = _caption_doc(y_pct=88.0)

    events = diff_documents(before, after)

    assert len(events) == 1
    event = events[0]
    assert event["kind"] == "caption_move"
    assert event["before"] == {"y_pct": 78.0}
    assert event["after"] == {"y_pct": 88.0}
    assert event["t_on_timeline"] == 1.0
    # Minimal subtree: never the caption, never the document.
    assert "words" not in event["before"] and "words" not in event["after"]
    assert "captions" not in event["before"] and "clip_id" not in event["before"]


def test_identical_documents_emit_no_events() -> None:
    doc = _caption_doc()
    assert diff_documents(doc, copy.deepcopy(doc)) == []


def test_diff_is_deterministic_and_pure() -> None:
    before = _caption_doc(y_pct=78.0)
    after = _caption_doc(y_pct=88.0)
    snapshot = copy.deepcopy(before), copy.deepcopy(after)

    first = diff_documents(before, after)
    second = diff_documents(before, after)

    assert first == second
    assert (before, after) == snapshot


def test_caption_retime_is_a_move_not_a_text_edit() -> None:
    """Dragging a caption moves its words too; that is not a text edit."""
    before = _caption_doc()
    after = copy.deepcopy(before)
    for field in ("t0", "t1"):
        after["captions"][0][field] += 0.4
    for word in after["captions"][0]["words"]:
        word["t0"] += 0.4
        word["t1"] += 0.4

    events = diff_documents(before, after)

    assert [event["kind"] for event in events] == ["caption_move"]
    # Interval and word timings arrive as one fragment, not two rows.
    assert events[0]["before"] == {
        "t0": 1.0,
        "t1": 2.0,
        "words": before["captions"][0]["words"],
    }


def test_caption_text_and_style_are_separate_events() -> None:
    before = _caption_doc(text="hello")
    after = _caption_doc(text="hey")
    after["captions"][0]["anim"] = "bounce_scale"

    kinds = [event["kind"] for event in diff_documents(before, after)]

    assert kinds == ["caption_text", "caption_style"]
    by_kind = {event["kind"]: event for event in diff_documents(before, after)}
    assert by_kind["caption_text"]["before"] == {"words": before["captions"][0]["words"]}
    assert by_kind["caption_style"]["after"] == {"anim": "bounce_scale"}


def test_caption_add_emits_exactly_one_minimal_caption_add() -> None:
    before = _caption_doc()
    after = copy.deepcopy(before)
    after["captions"].append(_second_caption())

    events = diff_documents(before, after)

    assert [event["kind"] for event in events] == ["caption_add"]
    event = events[0]
    assert event["before"] is None
    # Minimal subtree: one caption, never the caption list or the document.
    assert event["after"] == _second_caption()
    assert "captions" not in event["after"]
    assert "clip_id" not in event["after"]
    assert event["t_on_timeline"] == 3.0


def test_caption_delete_emits_exactly_one_minimal_caption_delete() -> None:
    before = _caption_doc()
    after = copy.deepcopy(before)
    after["captions"] = []

    events = diff_documents(before, after)

    assert [event["kind"] for event in events] == ["caption_delete"]
    event = events[0]
    assert event["after"] is None
    assert event["before"] == before["captions"][0]
    assert "captions" not in event["before"]
    assert "clip_id" not in event["before"]
    assert event["t_on_timeline"] == 1.0


def test_cut_in_and_cut_out_from_layout_segments() -> None:
    before = _caption_doc()
    after = copy.deepcopy(before)
    after["layout_segments"][0]["t0"] = 0.5
    after["layout_segments"][0]["t1"] = 11.5

    events = diff_documents(before, after)
    by_kind = {event["kind"]: event for event in events}

    assert set(by_kind) == {"cut_in", "cut_out"}
    assert by_kind["cut_in"]["before"] == {"t0": 0.0}
    assert by_kind["cut_in"]["after"] == {"t0": 0.5}
    assert by_kind["cut_out"]["before"] == {"t1": 12.0}
    assert by_kind["cut_out"]["after"] == {"t1": 11.5}


def test_v2_graphics_transitions_zoom_matte_and_layers() -> None:
    before = _v2_doc()

    after = copy.deepcopy(before)
    # A text graphic appears.
    after["scene"].append(
        {"id": "g1", "kind": "text", "t0": 1.0, "t1": 2.0, "text": "lower third",
         "transform": {"x": 0.1, "y": 0.7, "w": 0.5, "h": 0.1}}
    )
    # b-roll swapped on the video node.
    after["scene"][0]["src"] = "b.mp4"
    # Transition type swapped at the cut.
    after["transitions"][0] = {"type": "cross_dissolve", "t": 5.0, "dur": 0.4}
    # A punch zoom turns on.
    after["fx"] = [{"t": 3.0, "type": "punch_zoom", "intensity": 0.4, "dur": 0.3, "seed": 0}]
    # Tracks reordered.
    after["tracks"] = [after["tracks"][1], after["tracks"][0]]
    # Track clip start moved.
    after["tracks"][1]["clips"][0]["t0"] = 0.5

    kinds = [event["kind"] for event in diff_documents(before, after)]

    assert "graphic_add" in kinds
    assert "broll_swap" in kinds
    assert "transition_swap" in kinds
    assert "zoom_toggle" in kinds
    assert "layer_order" in kinds
    assert "cut_in" in kinds

    add = next(e for e in diff_documents(before, after) if e["kind"] == "graphic_add")
    assert add["before"] is None
    assert add["after"]["id"] == "g1"

    swap = next(e for e in diff_documents(before, after) if e["kind"] == "broll_swap")
    assert swap["before"] == {"src": "a.mp4"}
    assert swap["after"] == {"src": "b.mp4"}

    zoom = next(e for e in diff_documents(before, after) if e["kind"] == "zoom_toggle")
    assert zoom["before"] == {"enabled": False}
    assert zoom["after"] == {"enabled": True}
    assert zoom["t_on_timeline"] == 3.0


def test_matte_disable_emits_matte_disable() -> None:
    before = _caption_doc()
    before["matte_ranges"] = [
        {"t0": 1.0, "t1": 2.0, "enabled": True, "cutout_path": "/tmp/c.png",
         "qc": {"accepted": True}}
    ]
    after = copy.deepcopy(before)
    after["matte_ranges"][0]["enabled"] = False

    events = diff_documents(before, after)

    assert [event["kind"] for event in events] == ["matte_disable"]
    assert events[0]["before"] == {"enabled": True}
    assert events[0]["after"] == {"enabled": False}


def test_matte_disable_does_not_double_emit_a_hero_toggle() -> None:
    """Disabling is ``matte_disable``; turning it back on is ``hero_toggle``."""
    before = _caption_doc()
    before["matte_ranges"] = [{"t0": 1.0, "t1": 2.0, "enabled": True}]
    disabled = copy.deepcopy(before)
    disabled["matte_ranges"][0]["enabled"] = False

    off = diff_documents(before, disabled)
    assert [event["kind"] for event in off] == ["matte_disable"]
    assert all(event["kind"] != "hero_toggle" for event in off)

    on = diff_documents(disabled, before)
    assert [event["kind"] for event in on] == ["hero_toggle"]
    assert on[0]["before"] == {"enabled": False}
    assert on[0]["after"] == {"enabled": True}


def test_hero_text_toggle_emits_hero_toggle_exactly_once() -> None:
    before = _hero_doc(enabled=True)
    after = copy.deepcopy(before)
    after["hero_text"][0]["enabled"] = False

    events = diff_documents(before, after)

    assert [event["kind"] for event in events] == ["hero_toggle"]
    assert events[0]["before"] == {"enabled": True}
    assert events[0]["after"] == {"enabled": False}
    assert events[0]["scene_ref"] == {"kind": "hero_text", "t0": 1.0, "word": "MONEY"}
    assert events[0]["t_on_timeline"] == 1.0

    back = diff_documents(after, before)
    assert [event["kind"] for event in back] == ["hero_toggle"]
    assert back[0]["before"] == {"enabled": False}
    assert back[0]["after"] == {"enabled": True}


def test_v2_audio_cue_change_emits_one_audio_swap() -> None:
    before = _v2_doc()
    before["audio_cues"] = [_audio_cue()]
    after = copy.deepcopy(before)
    after["audio_cues"][0]["src"] = "music_b.mp3"

    events = diff_documents(before, after)

    assert [event["kind"] for event in events] == ["audio_swap"]
    assert events[0]["before"] == {"src": "music_a.mp3"}
    assert events[0]["after"] == {"src": "music_b.mp3"}
    assert events[0]["scene_ref"] == {"kind": "audio", "cue_id": "bed", "t0": 0.0}


def test_v2_audio_cue_add_and_remove_emit_one_audio_swap_each() -> None:
    before = _v2_doc()
    after = copy.deepcopy(before)
    after["audio_cues"] = [
        _audio_cue(id="sting", kind="sfx", src="sting.mp3", t0=3.0, dur=0.6)
    ]

    added = diff_documents(before, after)
    assert [event["kind"] for event in added] == ["audio_swap"]
    assert added[0]["before"] is None
    assert added[0]["after"] == after["audio_cues"][0]
    assert added[0]["t_on_timeline"] == 3.0

    removed = diff_documents(after, before)
    assert [event["kind"] for event in removed] == ["audio_swap"]
    assert removed[0]["after"] is None
    assert removed[0]["before"] == added[0]["after"]


# --------------------------------------------------------------------------- #
# normalize_event
# --------------------------------------------------------------------------- #


def test_unknown_kind_raises() -> None:
    with pytest.raises(ValueError) as excinfo:
        normalize_event({"kind": "caption_slide", "before": {}, "after": {}})
    assert "caption_slide" in str(excinfo.value)
    assert "caption_move" in str(excinfo.value)

    with pytest.raises(ValueError):
        normalize_event({"scene_ref": {}})  # no kind at all


def test_normalize_event_stamps_actor_and_clamps() -> None:
    event = normalize_event(
        {
            "kind": " CAPTION_MOVE ",
            "creator_id": "creator_1",
            "run_id": "edit_abc",
            "scene_ref": {"kind": "caption", "beats": "ignored", "t0": -3, "beat_type": "Sad"},
            "before": {"y_pct": -12.0},
            "after": {"y_pct": 250.0},
            "t_on_timeline": -4,
            "ignored_field": "dropped",
        }
    )

    assert event["kind"] == "caption_move"
    assert event["actor"] == "user"  # stamped default
    assert event["model_id"] is None
    assert event["before"] == {"y_pct": 5.0}
    assert event["after"] == {"y_pct": 95.0}
    assert event["t_on_timeline"] == 0.0
    assert event["scene_ref"]["t0"] == 0.0
    assert event["scene_ref"]["beat_type"] == "sad"
    assert "ignored_field" not in event


@pytest.mark.parametrize("bad", ["not-a-hash", "Z" * 64, "a" * 63])
def test_normalize_event_rejects_bad_doc_hash(bad: str) -> None:
    with pytest.raises(ValueError):
        normalize_event({"kind": "accept", "doc_hash_after": bad})


def test_scene_ref_carries_an_explicit_null_beat() -> None:
    """Charter §2.1: ``scene_ref.beat_type`` is null, not absent, with no beats."""
    event = normalize_event(
        {"kind": "audio_swap", "scene_ref": {"kind": "audio", "cue_id": "bed"}}
    )
    assert event["scene_ref"]["beat_type"] is None

    annotated = normalize_event(
        {"kind": "audio_swap", "scene_ref": {"kind": "audio", "beat_type": ""}}
    )
    assert annotated["scene_ref"]["beat_type"] is None


def test_document_diff_events_merges_context() -> None:
    before = _caption_doc(y_pct=78.0)
    after = _caption_doc(y_pct=88.0)

    events = document_diff_events(
        before, after, run_id="edit_abc", creator_id="creator_1", actor="user"
    )

    assert len(events) == 1
    assert events[0]["run_id"] == "edit_abc"
    assert events[0]["creator_id"] == "creator_1"
    assert events[0]["kind"] == "caption_move"


# --------------------------------------------------------------------------- #
# extract_rules
# --------------------------------------------------------------------------- #


def test_two_identical_events_below_min_support_produce_no_rule() -> None:
    events = [_caption_move_event(88.0, t=1.0), _caption_move_event(88.0, t=3.0)]

    assert extract_rules(events, "creator_1", min_support=3) == []


def test_repeated_events_at_min_support_produce_one_deterministic_rule() -> None:
    events = [
        _caption_move_event(88.0, t=1.0),
        _caption_move_event(90.0, t=3.0),
        _caption_move_event(86.0, t=5.0),
    ]

    rules = extract_rules(events, "creator_1")

    assert len(rules) == 1
    rule = rules[0]
    assert rule["predicate"] == {"type": "caption_y", "band": "bottom", "y_pct": 88.0}
    assert rule["support"] == 3
    assert rule["confidence"] == 1.0
    assert rule["version"] == edit_taste.RULE_VERSION
    assert rule["id"].startswith("rule_")
    assert "bottom third" in rule["human_text"]
    assert extract_rules(events, "creator_1") == rules  # deterministic
    assert extract_rules(list(reversed(events)), "creator_1") == rules  # order-free


def test_rules_are_attributed_per_creator() -> None:
    events = [_caption_move_event(88.0, t=float(index)) for index in range(3)]

    mine = extract_rules(events, "creator_1")
    theirs = extract_rules(events, "creator_2")

    assert mine and theirs
    assert mine[0]["creator_id"] == "creator_1"
    assert mine[0]["id"] != theirs[0]["id"]


def test_ban_fx_rule_needs_repeated_removals_in_one_beat() -> None:
    events = [
        _zoom_off_event(1.0, beat_type="sad"),
        _zoom_off_event(1.2, beat_type="sad"),
        _zoom_off_event(1.4, beat_type="sad"),
        # A single removal on another beat is not a preference yet.
        _zoom_off_event(5.0, beat_type="hype"),
    ]

    rules = extract_rules(events, "creator_1")
    bans = [rule for rule in rules if rule["predicate"]["type"] == "ban_fx"]

    assert len(bans) == 1
    predicate = bans[0]["predicate"]
    assert predicate["fx"] == "punch_zoom"
    assert predicate["beat_type"] == "sad"
    # No absolute learned window any more: the beat is the transferable scope.
    assert "ranges" not in predicate
    assert reject_absolute_time_predicate(predicate) is False
    assert bans[0]["basis"] == "beat"
    assert bans[0]["support"] == 3
    assert bans[0]["confidence"] == 0.75  # 3 of the 4 punch-zoom removals
    assert bans[0]["support_ratio"] == 0.75


def test_beat_scope_yields_basis_beat() -> None:
    events = [_zoom_off_event(t, beat_type="sad") for t in (1.0, 1.2, 1.4)]

    rule = extract_rules(events, "creator_1")[0]

    assert rule["basis"] == "beat"
    assert rule["confidence"] == 1.0
    assert rule["predicate"] == {"type": "ban_fx", "fx": "punch_zoom", "beat_type": "sad"}
    assert "sad beats" in rule["human_text"]


def test_no_beat_scope_yields_a_low_confidence_relative_window() -> None:
    """No beats → a fraction of the clip, never "at 1.2 s", and marked low."""
    events = [
        _zoom_off_event(t, beat_type=None, duration=12.0) for t in (1.0, 1.2, 1.4)
    ]

    rule = extract_rules(events, "creator_1")[0]

    assert rule["basis"] == "relative-window"
    assert rule["confidence"] == "low"
    assert rule["support_ratio"] == 1.0
    assert rule["support"] == 3
    assert rule["predicate"] == {
        "type": "ban_fx",
        "fx": "punch_zoom",
        "position": "first_third",
        "relative_window": [0.0, 0.333],
    }
    assert "low confidence" in rule["human_text"]
    assert reject_absolute_time_predicate(rule["predicate"]) is False


def test_extract_rules_never_returns_an_absolute_time_predicate() -> None:
    # These are exactly the rows that used to become "no zoom at 0.5-1.9 s".
    events = [_zoom_off_event(t, beat_type=None) for t in (0.4, 1.0, 4.2)]

    rules = extract_rules(events, "creator_1")

    assert rules  # the signal is kept — only the absolute scope is refused
    for rule in rules:
        assert reject_absolute_time_predicate(rule["predicate"]) is False
        text = json.dumps(rule["predicate"])
        for banned in ('"ranges"', '"at"', '"t_on_timeline"', '"seconds"'):
            assert banned not in text
    assert rules[0]["predicate"]["fx"] == "punch_zoom"
    assert rules[0]["basis"] == "relative-window"
    # No duration was stamped, so the scope cannot be a third: it is clip-wide.
    assert rules[0]["predicate"]["position"] == "whole_clip"


def test_absolute_time_predicates_are_refused_at_every_door() -> None:
    bad = [
        {"type": "ban_fx", "fx": "punch_zoom", "ranges": [[0.5, 1.9]]},
        {"type": "ban_fx", "fx": "punch_zoom", "at": 4.2},
        {"type": "ban_fx", "fx": "punch_zoom", "t_on_timeline": 4.2},
        # A fraction field holding seconds fails the 0..1 scale check…
        {"type": "ban_fx", "fx": "punch_zoom", "relative_window": [0.0, 4.2]},
        # …and an unknown key is not a loophole.
        {"type": "ban_fx", "fx": "punch_zoom", "start_s": 4.2},
        {"type": "ban_fx", "fx": "punch_zoom", "position": "0.35"},
    ]
    for predicate in bad:
        assert reject_absolute_time_predicate(predicate) is True

    good = [
        {"type": "ban_fx", "fx": "punch_zoom", "beat_type": "sad"},
        {
            "type": "ban_fx",
            "fx": "punch_zoom",
            "position": "middle",
            "relative_window": [0.333, 0.667],
        },
        {"type": "caption_y", "band": "bottom", "y_pct": 88.0},
    ]
    for predicate in good:
        assert reject_absolute_time_predicate(predicate) is False

    # A stored row cannot smuggle one back in, and it is never applied.
    rule = extract_rules([_zoom_off_event(t) for t in (1.0, 1.2, 1.4)], "creator_1")[0]
    smuggled = copy.deepcopy(rule)
    smuggled["predicate"] = {"type": "ban_fx", "fx": "punch_zoom", "ranges": [[0.5, 1.9]]}

    with pytest.raises(ValueError):
        rule_to_json(smuggled)
    with pytest.raises(ValueError):
        rules_from_json(json.dumps([smuggled]))

    document = _v2_doc()
    document["fx"] = [{"t": 1.0, "type": "punch_zoom", "intensity": 0.4, "dur": 0.3, "seed": 0}]
    assert apply_rules(document, [smuggled])["fx"] == document["fx"]


def test_extract_rules_rejects_missing_creator() -> None:
    with pytest.raises(ValueError):
        extract_rules([], "")


# --------------------------------------------------------------------------- #
# apply_rules — pure and idempotent
# --------------------------------------------------------------------------- #


def test_apply_rules_is_pure() -> None:
    document = _caption_doc(y_pct=None)
    snapshot = copy.deepcopy(document)
    rules = extract_rules([_caption_move_event(88.0, t=float(i)) for i in range(3)], "creator_1")

    applied = apply_rules(document, rules)

    assert document == snapshot  # input untouched
    assert applied is not document
    assert applied["captions"][0]["y_pct"] == 88.0


def test_apply_rules_is_idempotent() -> None:
    document = _caption_doc(y_pct=None)
    rules = extract_rules([_caption_move_event(88.0, t=float(i)) for i in range(3)], "creator_1")

    once = apply_rules(document, rules)
    twice = apply_rules(once, rules)

    assert once == twice


def test_apply_rules_is_idempotent_for_ban_and_transition_rules() -> None:
    document = _v2_doc()
    document["fx"] = [
        {"t": 1.0, "type": "punch_zoom", "intensity": 0.4, "dur": 0.3, "seed": 0},
        {"t": 0.4, "type": "shake", "intensity": 0.5, "dur": 0.2, "seed": 7},
    ]
    document["transitions"] = [
        {"type": "cut", "t": 5.0, "dur": 0.0},
        {"type": "cut", "t": 9.0, "dur": 0.0},
    ]
    rules = extract_rules(
        [_zoom_off_event(1.0, beat_type="sad"), _zoom_off_event(1.1, beat_type="sad"),
         _zoom_off_event(1.2, beat_type="sad")],
        "creator_1",
    ) + extract_rules(
        [
            # ``duration`` lets the no-beat rule scope itself to the middle of
            # the clip instead of the second the cut happens at.
            {"kind": "transition_swap",
             "scene_ref": {"kind": "transition", "t": 5.0, "duration": 10.0},
             "before": {"type": "cut"}, "after": {"type": "cross_dissolve"}, "t_on_timeline": 5.0}
        ]
        * 3,
        "creator_1",
    )
    assert any(rule["predicate"]["type"] == "ban_fx" for rule in rules)
    assert any(rule["predicate"]["type"] == "transition" for rule in rules)

    snapshot = copy.deepcopy(document)
    once = apply_rules(document, rules)
    twice = apply_rules(once, rules)

    assert document == snapshot
    assert once == twice
    assert [entry["type"] for entry in once["fx"]] == ["shake"]
    assert once["transitions"][0]["type"] == "cross_dissolve"
    assert once["transitions"][0]["dur"] == 0.4
    assert once["transitions"][1]["type"] == "cut"  # outside the relative window


def test_apply_rules_ignores_unknown_predicates() -> None:
    document = _caption_doc()
    applied = apply_rules(document, [{"predicate": {"type": "future_rule"}}])
    assert applied == edit_taste.apply_rules(document, [])


def test_apply_rules_never_writes_an_unknown_enum() -> None:
    """A hand-written rule must not be able to invalidate a document."""
    document = _v2_doc()
    document["transitions"] = [{"type": "cut", "t": 5.0, "dur": 0.0}]

    applied = apply_rules(
        document,
        [{"predicate": {"type": "transition", "transition": "star_wipe", "dur": 0.4}}],
    )

    assert applied["transitions"][0] == {"type": "cut", "t": 5.0, "dur": 0.0}


# --------------------------------------------------------------------------- #
# Rule JSON round-trip (the ledger stores rules as JSON)
# --------------------------------------------------------------------------- #


def test_rules_round_trip_through_json() -> None:
    events = [_caption_move_event(88.0, t=1.0)] * 3 + [
        _zoom_off_event(2.0 + index * 0.1) for index in range(3)
    ]
    rules = extract_rules(events, "creator_1")

    decoded = json.loads(rules_as_json(rules))

    assert decoded == rules
    assert extract_rules(events, "creator_1") == rules
    expected_keys = {
        "id",
        "creator_id",
        "predicate",
        "confidence",
        "support_ratio",
        "support",
        "basis",
        "human_text",
        "version",
    }
    for rule in decoded:
        assert set(rule) == expected_keys


def test_rule_json_round_trips_with_version() -> None:
    events = (
        [_caption_move_event(88.0, t=1.0)] * 3
        + [_zoom_off_event(2.0 + index * 0.1) for index in range(3)]
        + [
            _zoom_off_event(6.0 + index * 0.1, beat_type=None, duration=10.0)
            for index in range(3)
        ]
    )
    rules = extract_rules(events, "creator_1")

    # One rule of each basis, so the round-trip is exercised on all three.
    assert {rule["basis"] for rule in rules} == {"global", "beat", "relative-window"}

    for rule in rules:
        assert rule["version"] == edit_taste.RULE_VERSION
        assert rules_from_json(rule_to_json(rule)) == [rule]

    assert rules_from_json(rules_as_json(rules)) == rules
    # ``confidence`` is a label on the low-confidence fallback and a number
    # elsewhere; the number always survives in ``support_ratio``.
    for rule in rules:
        assert isinstance(rule["support_ratio"], float)
        if rule["basis"] == "relative-window":
            assert rule["confidence"] == "low"
        else:
            assert rule["confidence"] == rule["support_ratio"]

    # A version-less or wrong-version row cannot come back out of the table.
    without_version = {key: value for key, value in rules[0].items() if key != "version"}
    with pytest.raises(ValueError):
        rules_from_json(json.dumps([without_version]))

    stale = dict(rules[0], version="1.0.0")
    with pytest.raises(ValueError):
        rules_from_json(json.dumps([stale]))
