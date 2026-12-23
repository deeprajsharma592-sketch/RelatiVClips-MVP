"""Focused reliability tests for caption output-language localization.

Offline only: every provider call is replaced by a deterministic fake, and the
media path points at a missing file so sync uses the original transcript timing.
"""
import json

import pytest

from backend.captioning.ass_builder import normalize_words
from backend.captioning.hinglish import romanize_devanagari_text
from backend.captioning.output_language import (
    CaptionLanguageError,
    _ordered_phrases,
    localize_clip,
)


def hindi_source():
    """Two phrases (2 words then 3 words) with a 1 s pause between them."""
    return dict(
        start=40,
        end=46,
        viral_title="आज रात",
        caption="पार्टी",
        clip_id="test",
        transcript={
            "language": "hi",
            "segments": [
                dict(start=40, end=42, text="आज रात", speaker="guest"),
                dict(start=43, end=46, text="एक पार्टी है"),
            ],
        },
    )


def test_hinglish_leftover_devanagari_is_romanized_without_retry(tmp_path):
    clip = hindi_source()
    expected = normalize_words(
        {**hindi_source(), "style": {"overrides": {"language": "source"}}},
        target_language="source",
    )
    prompts = []

    def generate(prompt):
        prompts.append(prompt)
        return json.dumps(
            {
                "phrases": ["Aaj रात", "Ek party hai"],
                "title": "Aaj रात Ki Party",
                "description": "Aaj रात ek party hai.",
                "hashtags": ["#पार्टी"],
            },
            ensure_ascii=False,
        )

    localize_clip(clip, "hinglish", tmp_path / "missing", "job", 1, generate=generate)

    assert len(prompts) == 1, "a romanizable phrase must not burn the retry budget"
    assert clip["language"] == "hinglish"
    assert clip["transcript"]["segments"][0]["text"] == "Aaj raat"
    assert not any("\u0900" <= ch <= "\u097F" for ch in json.dumps(clip, ensure_ascii=False))
    assert clip["title"].startswith("Aaj ") and clip["title"].endswith("Ki Party")
    assert clip["hashtags"].startswith("#")
    # Same token count per phrase => exact source timings are preserved.
    assert [w["start"] for w in clip["words"]] == [w["start"] for w in expected]
    assert [w["end"] for w in clip["words"]] == [w["end"] for w in expected]
    assert clip["words"][-1]["end"] == pytest.approx(6)


def test_romanize_helper_keeps_word_count_and_drops_devanagari():
    text = "रेस्टोरेंट बहुत आत्मनिर्भरता है।"
    roman = romanize_devanagari_text(text)
    parts = roman.split()
    assert not any("\u0900" <= ch <= "\u097F" for ch in roman)
    assert len(parts) == len(text.split()) == 4
    assert parts[0] == "restaurant"
    assert parts[1] == "bahut"
    assert parts[3] == "hai."


def test_truncated_response_salvages_complete_phrases_and_copy(tmp_path):
    clip = hindi_source()
    raw = (
        '{"phrases":["Tonight","there is a party"],'
        '"title":"Party Tonight","description":"A party is happening"'
    )  # object never closes; the phrase array does

    localize_clip(clip, "en", tmp_path / "missing", "job", 1, generate=lambda _: raw)

    assert [seg["text"] for seg in clip["transcript"]["segments"]] == [
        "Tonight",
        "there is a party",
    ]
    assert clip["title"] == "Party Tonight"
    assert clip["description"] == "A party is happening"
    assert clip["hashtags"] == ""


def test_truncated_phrase_array_never_publishes_and_stops_after_two_attempts(tmp_path):
    original = hindi_source()
    clip = dict(original)
    prompts = []

    def generate(prompt):
        prompts.append(prompt)
        return '{"phrases":["Tonight"'  # one of two phrases, array never closes

    with pytest.raises(CaptionLanguageError):
        localize_clip(clip, "en", tmp_path / "missing", "job", 1, generate=generate)

    assert len(prompts) == 2
    assert "IMPORTANT RETRY" in prompts[1]
    assert "Return STRICT JSON only" in prompts[1]
    assert clip == original, "a failed localization must not mutate the clip"


def test_missing_copy_is_rebuilt_from_translation_not_source(tmp_path):
    clip = hindi_source()

    def generate(_):
        # No title/description/hashtags at all; the source title is Hindi.
        return json.dumps({"phrases": ["Tonight", "there is a party"]})

    localize_clip(clip, "en", tmp_path / "missing", "job", 1, generate=generate)

    assert clip["title"] == "Tonight there is a party"
    assert "आज" not in clip["title"] + clip["description"] + json.dumps(
        clip["transcript"], ensure_ascii=False
    )


def test_bare_phrase_array_is_accepted_and_copy_rebuilt(tmp_path):
    clip = hindi_source()

    localize_clip(
        clip,
        "en",
        tmp_path / "missing",
        "job",
        1,
        generate=lambda _: '["Tonight","there is a party"]',
    )

    assert [seg["text"] for seg in clip["transcript"]["segments"]] == [
        "Tonight",
        "there is a party",
    ]
    assert clip["title"] == "Tonight there is a party"
    assert clip["hashtags"] == ""


def test_hindi_target_stays_strict_instead_of_accepting_latin(tmp_path):
    original = hindi_source()
    clip = dict(original)

    def generate(_):
        return json.dumps(
            {
                "phrases": ["Aaj raat", "Ek party hai"],
                "title": "Aaj Raat Ki Party",
                "description": "Aaj raat ek party hai.",
                "hashtags": ["#Party"],
            }
        )

    with pytest.raises(CaptionLanguageError):
        localize_clip(clip, "hi", tmp_path / "missing", "job", 1, generate=generate)

    assert clip == original


def test_zero_based_phrase_mapping_is_accepted():
    assert _ordered_phrases({"0": "a", "1": "b"}, 2) == ["a", "b"]
    assert _ordered_phrases({"1": "a", "2": "b"}, 2) == ["a", "b"]
    assert _ordered_phrases({"1": "a"}, 2) is None


def test_provider_fallback_runs_once_per_attempt(tmp_path, monkeypatch):
    clip = hindi_source()
    calls = {"director": 0, "fallback": 0}

    def director(_):
        calls["director"] += 1
        raise RuntimeError("primary down")

    def fallback(_):
        calls["fallback"] += 1
        return (
            json.dumps(
                {
                    "phrases": ["Tonight", "there is a party"],
                    "title": "Party Tonight",
                    "description": "A party is happening.",
                    "hashtags": ["#Party"],
                }
            ),
            "fallback",
        )

    monkeypatch.setattr("backend.taste.staged_selection.director_generate", director)
    monkeypatch.setattr("backend.llm.chain.call_with_fallback", fallback)

    localize_clip(clip, "en", tmp_path / "missing", "job", 1)

    assert calls == {"director": 1, "fallback": 1}
    assert clip["title"] == "Party Tonight"


def test_total_provider_outage_fails_after_bounded_attempts(tmp_path, monkeypatch):
    original = hindi_source()
    clip = dict(original)
    calls = {"director": 0, "fallback": 0}

    def director(_):
        calls["director"] += 1
        raise RuntimeError("primary down")

    def fallback(_):
        calls["fallback"] += 1
        return None, None

    monkeypatch.setattr("backend.taste.staged_selection.director_generate", director)
    monkeypatch.setattr("backend.llm.chain.call_with_fallback", fallback)

    with pytest.raises(CaptionLanguageError):
        localize_clip(clip, "en", tmp_path / "missing", "job", 1)

    assert calls == {"director": 2, "fallback": 2}
    assert clip == original
