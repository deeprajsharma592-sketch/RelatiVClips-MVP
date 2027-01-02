import pytest
from PIL import Image, ImageColor
from backend.pipeline.unified_edit.primitives import render_speaker_camera
from backend.pipeline.unified_edit.readability import SWATCHES, contrast_ratio, readable, check_regions
from backend.pipeline.unified_edit.qa_gate import run_deterministic_qa
from backend.pipeline.unified_edit.schema import CaptionBeat, Scene, UnifiedTimeline
from backend.pipeline.unified_edit.surfaces import FontBank


@pytest.mark.parametrize("key", SWATCHES)
def test_swatch_on_bright_and_dark_frames_and_face_guard(key):
    fg, bg = SWATCHES[key]
    assert contrast_ratio(fg, bg) >= 4.5
    params = {"caption_swatch": key, "face_bounds": [.3, .15, .7, .48]}
    scene = Scene("one", "speaker_camera", 0, 2, params)
    tl = UnifiedTimeline(duration=2, scenes=[scene], captions=[CaptionBeat(0, 2, "Fresh", "coffee")])
    assert not any(e.code == "overlay_collision" for e in run_deterministic_qa(tl).errors)
    for shade in ("black", "white"):
        frame = render_speaker_camera(Image.new("RGB", (540, 960), shade), tl, 1, scene, FontBank())
        pixels = frame.crop((110, 1140, 920, 1450)).getcolors(300000)
        colors = {color for _, color in pixels}
        assert {ImageColor.getrgb(fg), ImageColor.getrgb(bg)} <= colors
    params["face_bounds"] = [.25, .61, .62, .73]
    assert any("overlaps face" in e.message for e in run_deterministic_qa(tl).errors)


def test_titles_and_chapters_protect_content_and_top_margin():
    assert contrast_ratio(readable("#141519", "#101010"), "#101010") >= 4.5
    for region in ("screen", "card", "product", "face", "chapter"):
        assert any("overlaps" in e for e in check_regions({
            "title_bounds": [.1, .08, .9, .22], region + "_bounds": [.2, .2, .5, .45]}))
    assert list(check_regions({"chapter_bounds": [.12, .01, .88, .15]}))
