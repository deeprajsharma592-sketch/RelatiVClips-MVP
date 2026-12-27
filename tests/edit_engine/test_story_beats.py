"""Pass 1 story beats: word IDs, sentence/pause splits and conservative intents."""

from __future__ import annotations

from backend.pipeline.story_beats import (
    build_story_beats,
    chapter_for_beat,
    list_items_for_beat,
    numbered_words,
    stat_for_beat,
)


def transcript(lines: list[str], *, step: float = 0.32) -> dict:
    words = []
    t = 0.0
    for text in lines:
        for token in text.split():
            words.append({"word": token, "start": round(t, 3), "end": round(t + step * 0.85, 3)})
            t += step
    return {
        "words": words,
        "segments": [{"start": 0.0, "end": words[-1]["end"], "text": " ".join(lines), "words": words}],
    }


def test_numbered_words_assign_stable_clip_relative_ids():
    raw = transcript(["hello there world"])
    words = numbered_words(raw, duration=5.0)
    assert [word["id"] for word in words] == ["w0", "w1", "w2"]
    assert [word["w"] for word in words] == ["hello", "there", "world"]
    assert words[0]["t0"] == 0.0 and words[-1]["t1"] > 0
    # Words past the clip window are dropped.
    shifted = {
        "words": [
            {"word": "late", "start": 2.0, "end": 2.2},
            {"word": "later", "start": 3.0, "end": 3.2},
        ]
    }
    assert numbered_words(shifted, duration=1.5) == []


def test_beats_split_on_sentences_and_classify_confession_as_hold():
    raw = transcript(
        [
            "I used to lose whole mornings to revisions.",
            "Now I mark the claim, find the proof, then cut the rest.",
        ]
    )
    duration = max(w["end"] for w in raw["words"]) + 1.0
    words = numbered_words(raw, duration=duration)
    beats = build_story_beats(words, duration)
    assert [beat["intent"] for beat in beats] == ["confession", "sequence"]
    assert beats[0]["hold_on_speaker"] is True
    assert beats[1]["hold_on_speaker"] is False
    # Evidence IDs are real word IDs inside the beat.
    words_by_id = {word["id"]: word for word in words}
    for beat in beats:
        for word_id in beat["evidence_word_ids"]:
            assert word_id in words_by_id
            assert word_id in beat["word_ids"]


def test_sequence_extracts_ordered_word_anchored_items():
    raw = transcript(["Now I mark the claim, find the proof, then cut the rest."])
    duration = max(w["end"] for w in raw["words"]) + 1.0
    words = numbered_words(raw, duration=duration)
    worlds = {word["id"]: word for word in words}
    beat = build_story_beats(words, duration)[0]
    assert beat["intent"] == "sequence"
    items = list_items_for_beat(beat, worlds)
    assert [item["label"] for item in items] == ["mark the claim", "find the proof", "cut the rest"]
    assert [item["word_id"] for item in items] == ["w2", "w5", "w9"]
    # Anchors are in spoken order.
    anchors = [worlds[item["word_id"]]["t0"] for item in items]
    assert anchors == sorted(anchors)


def test_stat_keeps_literal_figure_and_unit():
    raw = transcript(["Here is the exact change that saved 90 percent of my time."])
    duration = max(w["end"] for w in raw["words"]) + 1.0
    words = numbered_words(raw, duration=duration)
    worlds = {word["id"]: word for word in words}
    beat = build_story_beats(words, duration)[0]
    assert beat["intent"] == "stat"
    stat = stat_for_beat(beat, worlds)
    assert stat is not None
    assert stat["value"] == "90%"
    assert stat["word_id"] == "w7"
    assert len(stat["label"]) <= 28


def test_chapter_marker_needs_a_title():
    raw = transcript(["Chapter two the pricing mistake."])
    duration = max(w["end"] for w in raw["words"]) + 1.0
    words = numbered_words(raw, duration=duration)
    worlds = {word["id"]: word for word in words}
    beat = build_story_beats(words, duration)[0]
    assert beat["intent"] == "chapter"
    chapter = chapter_for_beat(beat, worlds)
    assert chapter == {"number": "02", "title": "pricing mistake", "word_id": "w0"}


def test_reaction_holds_on_speaker_and_plain_explanation_has_no_structure():
    raw = transcript(["That is crazy.", "The weather was fine."])
    duration = max(w["end"] for w in raw["words"]) + 1.0
    words = numbered_words(raw, duration=duration)
    beats = build_story_beats(words, duration)
    assert beats[0]["intent"] == "reaction" and beats[0]["hold_on_speaker"] is True
    assert beats[1]["intent"] == "explain" and beats[1]["hold_on_speaker"] is False
