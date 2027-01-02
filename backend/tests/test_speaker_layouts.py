import pytest
from PIL import Image, ImageDraw
from backend.pipeline.unified_edit.schema import AssetRef, Scene, UnifiedTimeline
from backend.pipeline.unified_edit.speaker_layouts import render_speaker_layout, resolve_speaker_layout_state
from backend.pipeline.unified_edit.surfaces import AssetCache, FontBank


@pytest.mark.parametrize("preset", ["pip", "divider", "presenter_inset", "anchored_screen_steps", "masked_keyword", "recap"])
def test_layout_frames_and_missing_media(tmp_path, preset):
    refs = {}
    for name, color in (("before", "red"), ("after", "blue"), ("mask", "black")):
        path = tmp_path / (name + ".png")
        im = Image.new("RGB", (320, 180), color)
        if name == "mask":
            ImageDraw.Draw(im).rectangle((90, 0, 230, 180), fill="white")
        im.save(path)
        refs[name] = AssetRef(name, str(path), license="owned")
    params = dict(speaker_layout=preset, asset_id="before", mask_asset_id="mask", keyword="Build",
                  screen_steps=["before", "after"], chapter_tabs=["Plan", "Result"], bullets=["One", "Two"])
    scene = Scene("s", "speaker_camera", 0, 6, params)
    tl = UnifiedTimeline(width=540, height=960, duration=6, assets=refs, scenes=[scene])
    fonts, cache = FontBank(), AssetCache(refs, tl.art_direction)
    raw = Image.new("RGB", (360, 640), "green")
    for t in (.1, 3.1, 5.9):
        frame, state = render_speaker_layout(raw, tl, t, scene, fonts, cache)
        assert frame.size == (540, 960)
        assert state.render_mode == preset
        assert state.chapter_bar
        if preset == "anchored_screen_steps":
            assert state.step_state.active_step.asset_id == ("before" if t < 3 else "after")
        if preset == "masked_keyword":
            assert state.mask_applied
    if preset != "recap":
        for ref in refs.values():
            from pathlib import Path
            Path(ref.path).unlink()
        _, state = render_speaker_layout(raw, tl, 1, scene, fonts)
        assert state.fallback_applied and not state.mask_applied


@pytest.mark.parametrize("words", [3, 10, 20])
def test_recap_needs_reading_time(words):
    params = {"speaker_layout": "recap", "bullets": ["Word " * words]}
    s = Scene("s", "speaker_camera", 0, 1, params)
    state = resolve_speaker_layout_state(UnifiedTimeline(duration=1, scenes=[s]), s, .5)
    assert not state.recap_state.sufficient_reading_time
