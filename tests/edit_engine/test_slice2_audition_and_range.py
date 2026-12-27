"""Slice 2 proof: audition variants, density subset, surgical range edits, history."""

from __future__ import annotations

import copy
import json

from backend.pipeline.graphic_direction import plan_graphics_for_clip
from backend.pipeline.look_audition import (
    DENSITY_REMOVAL_ORDER,
    EditRunHistory,
    apply_density_to_document,
    apply_range_edit,
    build_audition_variants,
    filter_cues_by_density,
    select_audition_passage,
)
from backend.pipeline.story_beats import build_story_beats, numbered_words
from schemas.edit import validate_edit_document


def _transcript(sentences: list[str], *, step: float = 0.30, pause_after: float = 0.65) -> dict:
    """Build a source-time transcript with sentence pauses but no pauses inside."""
    words: list[dict] = []
    t = 0.0
    for s_index, sentence in enumerate(sentences):
        if s_index > 0:
            t += pause_after
        for token in sentence.split():
            words.append(
                {
                    "word": token,
                    "start": round(t, 3),
                    "end": round(t + step * 0.85, 3),
                }
            )
            t += step
    text = " ".join(sentences)
    return {
        "words": words,
        "segments": [
            {
                "start": words[0]["start"],
                "end": words[-1]["end"],
                "text": text,
                "words": words,
            }
        ],
    }


def _captions_from_words(words: list[dict], duration: float) -> list[dict]:
    captions: list[dict] = []
    for start_index in range(0, len(words), 3):
        chunk = words[start_index : start_index + 3]
        if not chunk:
            continue
        t0 = max(0.0, float(chunk[0]["t0"]))
        t1 = min(duration, max(float(chunk[-1]["t1"]), t0 + 0.25))
        if t1 <= t0:
            continue
        if captions and t0 < float(captions[-1]["t1"]) + 0.005:
            t0 = min(duration - 0.25, float(captions[-1]["t1"]) + 0.005)
            t1 = max(t1, t0 + 0.25)
        cleaned_words = []
        cursor = t0
        for word in chunk:
            wt0 = max(cursor, min(float(word["t0"]), t1 - 0.01))
            wt1 = max(wt0 + 0.01, min(float(word["t1"]), t1))
            cleaned_words.append({"w": word["w"], "t0": round(wt0, 3), "t1": round(wt1, 3)})
            cursor = wt1
        captions.append(
            {
                "t0": round(t0, 3),
                "t1": round(t1, 3),
                "words": cleaned_words,
                "emphasis": [0],
                "anim": "pop",
                "style": "clean",
            }
        )
    return captions


def _make_document(transcript: dict, *, duration: float, locks: list | None = None) -> dict:
    words = numbered_words(transcript, duration=duration)
    beats = build_story_beats(words, duration)
    layout = [
        {
            "t0": 0.0,
            "t1": duration,
            "type": "single_face",
            "crops": [
                {
                    "track_id": 1,
                    "keyframes": [
                        {"t": 0.0, "x": 0.3, "y": 0.1, "w": 0.4, "h": 0.7},
                        {"t": duration, "x": 0.3, "y": 0.1, "w": 0.4, "h": 0.7},
                    ],
                }
            ],
        }
    ]
    plan = plan_graphics_for_clip(
        transcript,
        layout_segments=layout,
        duration=duration,
        density=3,
    )
    assert plan["errors"] == []
    assert len(plan["graphics"]) == 3
    overrides = {
        "graphics": plan["graphics"],
        "story_beats": plan["beats"],
        "graphics_source": "heuristic",
    }
    if locks:
        overrides["locks"] = locks
    document = {
        "style": "clean",
        "clip_id": "slice2_audition_12s",
        "fps": 30,
        "size": [1080, 1920],
        "duration": round(duration, 3),
        "source": {"path": "/tmp/slice2_fixture.mp4", "sha256": "0" * 64},
        "layout_segments": layout,
        "captions": _captions_from_words(words, duration),
        "matte_ranges": [],
        "hero_text": [],
        "fx": [],
        "sfx": [
            {"t": 0.2, "id": "hit", "lufs": -16.0},
            {"t": round(4.3, 3), "id": "whoosh", "lufs": -18.0},
        ],
        "meta": {
            "schema_version": "1.0.0",
            "niche": "education",
            "style_reason": "test",
            "style_overrides": overrides,
            "hashes": {},
        },
    }
    assert validate_edit_document(document) == []
    return document


def _twelve_second_fixture() -> tuple[dict, float, list[dict]]:
    transcript = _transcript(
        [
            "Now I mark the claim, find the proof, then cut the rest.",
            "First I write the hook, record the proof, then polish the cut.",
            "Then I test the hook, fix the pacing, then ship the edit.",
        ]
    )
    duration = max(float(w["end"]) for w in transcript["words"]) + 0.35
    words = numbered_words(transcript, duration=duration)
    beats = build_story_beats(words, duration)
    assert [beat["intent"] for beat in beats] == ["sequence", "sequence", "sequence"]
    return transcript, duration, beats


def test_deleting_middle_sentence_removes_attached_reveals_and_keeps_locked_neighbour():
    transcript, duration, beats = _twelve_second_fixture()
    first_beat, middle_beat, last_beat = beats
    middle_start = float(middle_beat["t0"])
    middle_end = float(middle_beat["t1"])
    middle_word_ids = set(middle_beat["word_ids"])

    document = _make_document(
        transcript,
        duration=duration,
        locks=[[0.0, float(first_beat["t1"])]],
    )
    initial_cues = document["meta"]["style_overrides"]["graphics"]
    assert any(
        reveal["word_id"] in middle_word_ids
        for cue in initial_cues
        for reveal in cue["reveals"]
    )
    locked_cue_before = next(
        cue
        for cue in initial_cues
        if any(reveal["word_id"] in first_beat["word_ids"] for reveal in cue["reveals"])
    )
    last_cue_before = next(
        cue
        for cue in initial_cues
        if any(reveal["word_id"] in last_beat["word_ids"] for reveal in cue["reveals"])
    )

    updated_words = [
        dict(word)
        for word in transcript["words"]
        if not (middle_start <= float(word["start"]) < middle_end)
    ]
    assert len(updated_words) < len(transcript["words"])
    updated_transcript = {
        "words": updated_words,
        "segments": [
            {
                "start": updated_words[0]["start"],
                "end": updated_words[-1]["end"],
                "text": " ".join(word["word"] for word in updated_words),
                "words": updated_words,
            }
        ],
    }

    edited = apply_range_edit(
        document,
        t0=middle_start,
        t1=middle_end,
        updated_transcript=updated_transcript,
        cut_map={"deletions": [[middle_start, middle_end]]},
        locked_spans=[[0.0, float(first_beat["t1"])]],
    )

    assert validate_edit_document(edited) == []
    expected_duration = duration - (middle_end - middle_start)
    assert abs(float(edited["duration"]) - expected_duration) < 0.08

    cues = edited["meta"]["style_overrides"]["graphics"]
    # No reveal anchored to a deleted middle-sentence word survives.
    all_new_word_ids = {
        reveal["word_id"] for cue in cues for reveal in cue.get("reveals") or []
    }
    assert not (middle_word_ids & all_new_word_ids)
    assert not any(
        "write the hook" in " ".join((cue.get("slots") or {}).values())
        for cue in cues
    )

    # Locked neighbour keeps its exact cue content (reveals/slots) and start time.
    locked_after = next(
        cue
        for cue in cues
        if cue.get("slots") == locked_cue_before.get("slots")
    )
    assert locked_after["reveals"] == locked_cue_before["reveals"]
    assert abs(float(locked_after["t0"]) - float(locked_cue_before["t0"])) < 1e-3

    # The later neighbour survives and its output times are recomputed after the cut.
    last_after = next(
        cue
        for cue in cues
        if cue.get("slots") == last_cue_before.get("slots")
    )
    shift = middle_end - middle_start
    assert last_after["t0"] < last_cue_before["t0"]
    assert abs(
        float(last_after["t0"]) - (float(last_cue_before["t0"]) - shift)
    ) < 0.08
    # Cue windows stay inside the shortened output timeline.
    for cue in cues:
        assert 0.0 <= cue["t0"] < cue["t1"] <= edited["duration"] + 1e-6
    # The deleted middle SFX is gone; surviving SFX were remapped.
    sfx_times = [cue["t"] for cue in edited["sfx"]]
    assert all(t <= edited["duration"] + 1e-6 for t in sfx_times)
    assert 0.2 in sfx_times
    assert not any(abs(t - 4.3) < 0.01 for t in sfx_times)


def test_density_reduction_produces_strict_subset_removing_in_order():
    cues = [
        {"id": "gfx_0", "spec_id": "gfx_list_reveal", "t0": 0.0, "t1": 3.0},
        {"id": "gfx_1", "spec_id": "gfx_kinetic_stat", "t0": 4.0, "t1": 6.0},
        {"id": "gfx_2", "spec_id": "gfx_chapter_card", "t0": 7.0, "t1": 10.0},
        {"id": "gfx_3", "spec_id": "gfx_callout_arrow", "t0": 11.0, "t1": 12.0},
    ]
    full = filter_cues_by_density(cues, 1.0)
    medium = filter_cues_by_density(cues, 0.6)
    low = filter_cues_by_density(cues, 0.3)
    zero = filter_cues_by_density(cues, 0.0)

    full_ids = {cue["spec_id"] for cue in full}
    medium_ids = {cue["spec_id"] for cue in medium}
    low_ids = {cue["spec_id"] for cue in low}
    zero_ids = {cue["spec_id"] for cue in zero}

    assert full_ids == {
        "gfx_list_reveal",
        "gfx_kinetic_stat",
        "gfx_chapter_card",
        "gfx_callout_arrow",
    }
    assert medium_ids < full_ids
    assert low_ids < medium_ids
    assert zero_ids < low_ids
    # Removal order: list -> stat -> chapter, factual callout always preserved.
    assert "gfx_list_reveal" not in medium_ids
    assert "gfx_kinetic_stat" in medium_ids
    assert "gfx_list_reveal" not in low_ids and "gfx_kinetic_stat" not in low_ids
    assert "gfx_chapter_card" in low_ids
    assert zero_ids == {"gfx_callout_arrow"}
    assert DENSITY_REMOVAL_ORDER == (
        "gfx_list_reveal",
        "gfx_kinetic_stat",
        "gfx_chapter_card",
    )
    # Filtering never mutates the input cue list.
    assert len(cues) == 4

    transcript, duration, _beats = _twelve_second_fixture()
    document = _make_document(transcript, duration=duration)
    reduced = apply_density_to_document(document, 0.3)
    original_cues = document["meta"]["style_overrides"]["graphics"]
    reduced_cues = reduced["meta"]["style_overrides"]["graphics"]
    original_ids = {cue["id"] for cue in original_cues}
    reduced_ids = {cue["id"] for cue in reduced_cues}
    assert reduced_ids < original_ids
    assert len(reduced_cues) < len(original_cues)
    assert validate_edit_document(reduced) == []


def test_audition_returns_three_look_variants_on_same_ten_to_fifteen_second_range():
    transcript, duration, beats = _twelve_second_fixture()
    document = _make_document(transcript, duration=duration)

    passage = select_audition_passage(transcript, duration=duration, beats=beats)
    assert 10.0 - 1e-6 <= passage["t1"] - passage["t0"] <= 15.0 + 1e-6
    assert passage["beats"]

    result = build_audition_variants(
        document,
        transcript=transcript,
        duration=duration,
    )
    assert result["range"] == {"t0": result["passage"]["t0"], "t1": result["passage"]["t1"]}
    assert 10.0 - 1e-6 <= result["range"]["t1"] - result["range"]["t0"] <= 15.0 + 1e-6
    variants = result["variants"]
    assert [variant["look"] for variant in variants] == [
        "original",
        "quiet",
        "illustrated",
    ]
    assert len(variants) == 3
    for variant in variants:
        assert variant["t0"] == result["range"]["t0"]
        assert variant["t1"] == result["range"]["t1"]
        assert variant["delta"]["range"] == result["range"]
        tokens = variant["tokens"]
        assert set(tokens) >= {
            "palette",
            "type_scale",
            "easing",
            "sfx_palette",
            "graphic_density",
        }
        assert 0.0 <= float(tokens["graphic_density"]) <= 1.0
        assert validate_edit_document(variant["document"]) == []
    # Quiet is a strict subset of original cues; illustrated keeps the full set.
    original_cues = variants[0]["document"]["meta"]["style_overrides"]["graphics"]
    quiet_cues = variants[1]["document"]["meta"]["style_overrides"]["graphics"]
    illustrated_cues = variants[2]["document"]["meta"]["style_overrides"]["graphics"]
    assert len(quiet_cues) < len(original_cues)
    assert len(illustrated_cues) == len(original_cues)
    assert variants[0]["tokens"]["palette"] != variants[2]["tokens"]["palette"]
    assert variants[1]["tokens"]["easing"] != variants[0]["tokens"]["easing"]


def test_snapshot_push_and_undo_restores_previous_document():
    transcript, duration, _beats = _twelve_second_fixture()
    first = _make_document(transcript, duration=duration)
    second = copy.deepcopy(first)
    second["duration"] = round(duration - 1.0, 3)
    second["layout_segments"][0]["t1"] = second["duration"]
    second["captions"] = [
        caption for caption in second["captions"] if caption["t1"] <= second["duration"]
    ]

    first_copy = copy.deepcopy(first)
    history = EditRunHistory()
    assert history.undo_snapshot("run_a") is None
    first_snap = history.push_snapshot("run_a", first, label="initial", action="run")
    second_snap = history.push_snapshot("run_a", second, label="range edit", action="range_edit")
    assert second_snap["sequence"] == 2
    assert first_snap["doc_hash"] != second_snap["doc_hash"]
    # Signature/other runs are isolated.
    assert history.list_snapshots("run_b") == []

    restored = history.undo_snapshot("run_a")
    assert restored is not None
    assert restored["document"] == first_copy
    assert restored["doc_hash"] == first_snap["doc_hash"]
    snapshots = history.list_snapshots("run_a")
    assert len(snapshots) == 1
    # Snapshots are JSON-serialisable and deep-copied at the boundary.
    encoded = json.dumps(snapshots)
    assert json.loads(encoded)[0]["document"]["clip_id"] == first_copy["clip_id"]
    first["duration"] = 99.0
    assert snapshots[0]["document"]["duration"] != 99.0
    # A fresh push after undo becomes the new top again.
    history.push_snapshot("run_a", second, label="retry", action="range_edit")
    assert len(history.list_snapshots("run_a")) == 2
    assert history.undo_snapshot("run_a")["document"] == first_copy
