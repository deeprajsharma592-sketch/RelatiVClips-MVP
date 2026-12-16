"""Total story rejection must still return one deterministic best-effort span."""
from backend.segmentation import build_narrative_units
from backend.segmentation.recovery import select_checked_stories, transcript_reserves


def test_total_rejection_keeps_one_best_effort_span():
    transcript = {"segments": [
        {"start": 0.0, "end": 12.0, "text": "I left home with no money and walked toward the scout house."},
        {"start": 12.0, "end": 24.0, "text": "The guard said I could not enter without a pass."},
        {"start": 24.0, "end": 36.0, "text": "I found work at the dock and earned the pass by sunset."},
    ]}
    units = build_narrative_units(transcript)
    reserves = transcript_reserves([{
        "start": 0.0, "end": 36.0,
        "snippet": "I left home with no money and walked toward the scout house. "
                   "I found work at the dock and earned the pass by sunset.",
    }])
    selected = select_checked_stories(
        reserves, units, target=1, window=None, duration=36.0,
        max_duration=None, report=lambda _message: None,
    )
    assert len(selected) == 1
    assert selected[0]["best_effort"] is True
    assert 0.0 <= selected[0]["start"] < selected[0]["end"] <= 36.0
