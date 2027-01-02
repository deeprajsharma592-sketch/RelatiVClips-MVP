import pytest

from backend.pipeline.unified_edit.cutaway_pacing import pace_cutaways
from backend.pipeline.unified_edit.director import DirectorBrief


def plan():
    return dict(assets={"a": {"path": "same"}, "d": {"path": "same"}}, scenes=[
        dict(id=k, start=i, end=i+1, primitive="full_bleed_broll", params=dict(asset_id=k))
        for i, k in enumerate("abcd")
    ])


def test_return_and_duplicate_preserve_timing():
    timeline = plan()
    assert pace_cutaways(timeline, DirectorBrief()) == [
        {"scene_id": "c", "reason": "speaker_return"}, {"scene_id": "d", "reason": "duplicate"}]
    assert [s["start"] for s in timeline["scenes"]] == [0, 1, 2, 3]
    assert timeline["scenes"][-1]["primitive"] == "speaker_camera"


@pytest.mark.parametrize("brief", [DirectorBrief(prompt="Repeat the art"), DirectorBrief(content_type="product_showcase")])
def test_explicit_or_demo(brief):
    assert not pace_cutaways(plan(), brief)


def test_callback_can_reuse_asset():
    timeline = plan()
    timeline["scenes"][-1]["params"]["callback_of"] = "a"
    assert len(pace_cutaways(timeline, DirectorBrief())) == 1
