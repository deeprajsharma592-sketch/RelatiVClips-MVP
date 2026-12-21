"""Explicit clip requests must be honored by topping up unassessed candidates."""

from backend.segmentation.recovery import (
    select_checked_stories,
    unassessed_reserves,
)
from backend.segmentation.units import NarrativeUnit


def _units():
    texts = [
        "Mo shows the first secret car in the garage.",
        "The collection is worth more than one hundred million dollars.",
        "Mo explains how the family keeps the cars hidden.",
        "The final reveal shows the rarest car in the collection.",
        "He closes the garage door at the end of the tour.",
        "The camera pans across the full garage floor.",
        "Mo explains the maintenance schedule for the cars.",
        "The tour ends with a wide shot of the building.",
    ]
    return [
        NarrativeUnit(index=i, start=i * 45.0, end=i * 45.0 + 40.0, text=text)
        for i, text in enumerate(texts)
    ]


def test_unassessed_reserves_keep_global_indices_and_skip_assessed():
    candidates = [
        {"start": 10.0, "end": 45.0, "snippet": "first story"},
        {"start": 60.0, "end": 95.0, "snippet": "second story"},
        {"start": 120.0, "end": 160.0, "snippet": "third story"},
        {"start": 200.0, "end": 240.0, "snippet": ""},
    ]
    reserves = unassessed_reserves(candidates, assessed_indices={1})
    assert [r["moment_index"] for r in reserves] == [2, 3]
    assert all(r["chosen"] is False and r["best_effort"] is True for r in reserves)
    assert reserves[0]["start"] == 60.0
    assert reserves[0]["snapped_text"] == "second story"


def test_unassessed_reserves_skip_ranges_covering_existing_picks():
    candidates = [
        {"start": 10.0, "end": 45.0, "snippet": "overlaps chosen"},
        {"start": 60.0, "end": 95.0, "snippet": "fresh moment"},
    ]
    reserves = unassessed_reserves(
        candidates, assessed_indices=set(), exclude_ranges=[(12.0, 44.0)],
    )
    assert [r["moment_index"] for r in reserves] == [2]


def test_select_checked_stories_fills_explicit_target_from_reserves():
    units = _units()
    chosen = [
        {"moment_index": 1, "start": 0.0, "end": 40.0, "chosen": True,
         "score": 82.0, "confidence": 0.9, "verified": True},
        {"moment_index": 2, "start": 45.0, "end": 85.0, "chosen": True,
         "score": 76.0, "confidence": 0.9, "verified": True},
    ]
    candidates = [
        {"start": i * 45.0, "end": i * 45.0 + 40.0, "snippet": units[i].text}
        for i in range(4)
    ]
    spare = unassessed_reserves(candidates, assessed_indices={1, 2})
    assert [r["moment_index"] for r in spare] == [3, 4]
    reports = []
    selected = select_checked_stories(
        chosen + spare, units, target=4, window=None, duration=400.0,
        max_duration=None, report=reports.append,
    )
    assert len(selected) == 4
    assert sum(1 for item in selected if item.get("best_effort")) >= 1


def test_select_checked_stories_never_exceeds_available_material():
    units = _units()[:3]
    spare = unassessed_reserves(
        [{"start": 0.0, "end": 40.0, "snippet": units[0].text},
         {"start": 45.0, "end": 85.0, "snippet": units[1].text},
         {"start": 90.0, "end": 130.0, "snippet": units[2].text}],
        assessed_indices=set(),
    )
    selected = select_checked_stories(
        spare, units, target=4, window=None, duration=400.0,
        max_duration=None, report=lambda _: None,
    )
    assert len(selected) == 3


def test_selection_top_up_ignores_missing_chosen_flags():
    """V2 picks carry no chosen flag; the top-up must key on validated output."""
    from backend.segmentation.recovery import selection_top_up

    candidates = [
        {"start": i * 45.0, "end": i * 45.0 + 40.0, "snippet": f"story {i}"}
        for i in range(4)
    ]
    # Director assessed all four but validation kept only two (no chosen flags).
    v2_picks = [
        {"start": 0.0, "end": 40.0},
        {"start": 45.0, "end": 85.0},
    ]
    selected = [
        {"start": 0.0, "end": 40.0},
        {"start": 45.0, "end": 85.0},
    ]
    spare = selection_top_up(selected, v2_picks, candidates, 4)
    assert [r["moment_index"] for r in spare] == [3, 4]


def test_selection_top_up_stops_at_target():
    from backend.segmentation.recovery import selection_top_up

    candidates = [{"start": 0.0, "end": 40.0, "snippet": "story"}]
    selected = [{"start": 0.0, "end": 40.0}, {"start": 45.0, "end": 85.0}]
    assert selection_top_up(selected, [], candidates, 2) == []


def test_selection_top_up_excludes_selected_and_assessed_ranges():
    from backend.segmentation.recovery import selection_top_up

    candidates = [
        {"start": 0.0, "end": 40.0, "snippet": "kept story"},
        {"start": 45.0, "end": 85.0, "snippet": "assessed reject"},
        {"start": 90.0, "end": 130.0, "snippet": "fresh reserve"},
    ]
    assessed = [{"moment_index": 2, "start": 45.0, "end": 85.0}]
    selected = [{"start": 0.0, "end": 40.0}]
    spare = selection_top_up(selected, assessed, candidates, 3)
    assert [r["moment_index"] for r in spare] == [3]


def test_fill_remaining_clips_honors_explicit_target_from_rejected_candidates():
    from backend.segmentation.recovery import fill_remaining_clips

    units = _units()
    selected = [{"start": 0.0, "end": 40.0}]
    candidates = [
        {"start": 0.0, "end": 40.0, "snippet": "Mo shows the first secret car in the garage."},
        {"start": 45.0, "end": 85.0, "snippet": "Mo explains how the family keeps the cars hidden."},
        {"start": 90.0, "end": 130.0, "snippet": "The final reveal shows the rarest car in the collection."},
    ]
    out = fill_remaining_clips(
        selected, candidates, units, target=3, window=None, duration=360.0,
        max_duration=None, report=lambda _message: None,
    )
    assert len(out) == 3
    assert [round(c["start"]) for c in out] == [0, 45, 90]
    assert out[1]["best_effort"] and out[2]["best_effort"]


def test_fill_remaining_clips_does_not_duplicate_covered_ranges():
    from backend.segmentation.recovery import fill_remaining_clips

    units = _units()
    selected = [{"start": 0.0, "end": 40.0}, {"start": 45.0, "end": 85.0}]
    candidates = [
        {"start": 0.0, "end": 40.0, "snippet": "Mo shows the first secret car in the garage."},
        {"start": 45.0, "end": 85.0, "snippet": "Mo explains how the family keeps the cars hidden."},
        {"start": 50.0, "end": 80.0, "snippet": "A near-duplicate of the second story."},
    ]
    out = fill_remaining_clips(
        selected, candidates, units, target=3, window=None, duration=360.0,
        max_duration=None, report=lambda _message: None,
    )
    assert len(out) == 2
