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


def test_select_checked_stories_enforces_max_duration_cap():
    """Under a 59s copyright cap, a >59s candidate is trimmed/recovered instead of dropped."""
    transcript = {
        "segments": [
            {"start": float(i * 10), "end": float((i + 1) * 10), "text": f"Sentence number {i + 1} explains a real step clearly."}
            for i in range(8)
        ]
    }
    units = build_narrative_units(transcript)
    picks = [{
        "start": 0.0,
        "end": 75.0,
        "score": 82,
        "chosen": True,
        "verified": True,
        "confidence": 0.9,
        "snippet": " ".join(s["text"] for s in transcript["segments"]),
    }]
    selected = select_checked_stories(
        picks, units, target=1, window=None, duration=80.0,
        max_duration=59.0, report=lambda _message: None,
    )
    assert len(selected) == 1
    assert (selected[0]["end"] - selected[0]["start"]) <= 59.0
