import pytest
from PIL import Image, ImageColor
from backend.pipeline.unified_edit.primitives import render_speaker_camera
from backend.pipeline.unified_edit.readability import SWATCHES, contrast_ratio, readable
from backend.pipeline.unified_edit.schema import CaptionBeat, Scene, UnifiedTimeline
from backend.pipeline.unified_edit.surfaces import FontBank


@pytest.mark.parametrize("key", SWATCHES)
def test_swatch_on_bright_and_dark_frames(key):
    fg, bg = SWATCHES[key]
    assert contrast_ratio(fg, bg) >= 4.5
    params = {"caption_swatch": key, "face_bounds": [.3, .15, .7, .48]}
    scene = Scene("one", "speaker_camera", 0, 2, params)
    tl = UnifiedTimeline(duration=2, scenes=[scene], captions=[CaptionBeat(0, 2, "Fresh", "coffee")])
    for shade in ("black", "white"):
        frame = render_speaker_camera(Image.new("RGB", (540, 960), shade), tl, 1, scene, FontBank())
        pixels = frame.crop((110, 1140, 920, 1450)).getcolors(300000)
        colors = {color for _, color in pixels}
        assert {ImageColor.getrgb(fg), ImageColor.getrgb(bg)} <= colors


def test_dark_title():
    assert contrast_ratio(readable("#141519", "#101010"), "#101010") >= 4.5
