from copy import deepcopy

import pytest

from backend.pipeline.edit_library import catalog, plan_library, search_library


def doc(skill="th1", duration=12):
    words = [
        {"start": i * 0.5, "end": i * 0.5 + 0.4, "text": w}
        for i, w in enumerate(("revenue grew by 40% per quarter " * 4).split())
        if i * 0.5 < duration
    ]
    plan = {"words": words, "runs": [{"t0": 0, "t1": duration}]}
    return {"duration": duration, "meta": {"style_overrides": {skill: plan}}}


def test_catalog_is_searchable():
    entries = catalog()
    assert len(entries) == len({c["id"] for c in entries}) == 100
    assert len({c["family"] for c in entries}) == 20
    assert all(c["direction"] and c["intent"] and c["duration"] > 0 for c in entries)
    assert search_library("calendar fold", 1)[0]["id"] == "calendar-fold"
    assert search_library("password", 1)[0]["family"] == "shield"
    assert search_library("時間不存在") == []


@pytest.mark.parametrize("skill", ["th1", "th2", "th3", "faceless"])
def test_plan_word_alignment_timing_and_overrides(skill):
    document = doc(skill)
    original = deepcopy(document)
    settings = {"creative": {"motion": "auto", "pace": "fast", "color": "#2200bb", "sound": "off"}}
    cues = plan_library(document, settings)
    assert cues == plan_library(document, settings)
    assert document == original
    assert cues[0]["id"] == "trend-snap"
    assert cues[0]["text"] == "revenue grew by 40% per"
    assert all(c["sound"] == "none" and c["color"] == "#2200bb" and c["start"] % .5 == 0 for c in cues)
    assert all(a["end"] <= b["start"] < b["end"] <= 12 for a, b in zip(cues, cues[1:]))
    assert len(cues) > len(plan_library(document, {"creative": {"pace": "slow"}}))


def test_short_fixed_and_invalid():
    document = doc(duration=.27)
    assert plan_library(document, {"creative": {"motion": "clock-iris"}}) == [
        {"id": "clock-iris", "text": "revenue", "color": "#20A8BE",
         "sound": "shutter", "start": 0.0, "end": .27}
    ]
    for creative in (None, {"motion": "off"}, {"motion": "unknown"}):
        assert not plan_library(document, {"creative": creative})
    assert not plan_library({"duration": 4}, {"creative": {}})


def test_run_boundary_and_retimed_words():
    document = doc(duration=10)
    plan = document["meta"]["style_overrides"]["th1"]
    plan["runs"] = [{"t0": 0, "t1": 1.5}, {"t0": 1.5, "t1": 10}]
    plan["words"] = [
        {"text": "hello", "start": .2, "end": .5},
        {"text": "now", "start": 6.3, "end": 7.4},
    ]
    cues = plan_library(document, {"creative": {"motion": "idea-fold", "color": "url(bad)"}})
    assert cues[0]["text"] == "hello" and cues[0]["end"] == 1.5
    assert cues[1]["start"] == 6.3 and cues[1]["color"] == "#EDAA31"


def test_older_title_only_runs_can_use_an_explicit_reference():
    document = doc(duration=1.3)
    plan = document["meta"]["style_overrides"]["th1"]
    plan.pop("words")
    plan["runs"][0]["title"] = "Three steps"
    cues = plan_library(document, {"creative": {"motion": "chapter-snap"}})
    assert len(cues) == 1 and cues[0]["text"] == "Three steps"
