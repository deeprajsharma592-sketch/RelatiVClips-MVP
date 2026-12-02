"""Unit tests for the motion layer: presets, edit.json builder, seeded FX.

The slow render proof lives in ``test_motion_render.py``; these tests are the
fast contract checks that keep the registry, the builder and the renderer
fallback from drifting apart.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from blocks import registry as blocks
from composer import compose, presets
from composer.edit_document import build_edit_project, edit_sha
from composer.style import load_style


def _edit(anim: str = "swipe_up", *, layout: bool = True) -> dict:
    edit = {
        "clip_id": "motion_test",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 3.0,
        "captions": [
            {
                "t0": 0.1,
                "t1": 0.9,
                "words": [
                    {"w": "make", "t0": 0.1, "t1": 0.4},
                    {"w": "it", "t0": 0.4, "t1": 0.6},
                    {"w": "loud", "t0": 0.6, "t1": 0.85},
                ],
                "emphasis": [2],
                "anim": anim,
            }
        ],
        "fx": [{"t": 0.1, "type": "shake", "intensity": 0.5, "dur": 0.5, "seed": 7}],
        "sfx": [{"t": 0.1, "id": "hit", "lufs": -16}],
    }
    if layout:
        edit["layout_segments"] = [
            {
                "t0": 0.0,
                "t1": 1.5,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [
                            {"t": 0.0, "x": 0.31, "y": 0.08, "w": 0.34, "h": 0.60},
                            {"t": 1.5, "x": 0.29, "y": 0.07, "w": 0.35, "h": 0.62},
                        ],
                    }
                ],
            },
            {
                "t0": 1.5,
                "t1": 3.0,
                "type": "stack_2",
                "crops": [
                    {"track_id": 1, "keyframes": [{"t": 1.5, "x": 0.04, "y": 0.10, "w": 0.40, "h": 0.70}]},
                    {"track_id": 2, "keyframes": [{"t": 1.5, "x": 0.56, "y": 0.12, "w": 0.40, "h": 0.70}]},
                ],
            },
        ]
    return edit


def test_seven_presets_have_in_hold_out_and_sane_timing():
    assert list(presets.TEXT_PRESETS) == [
        "swipe_up",
        "swipe_down",
        "swipe_left",
        "swipe_right",
        "bounce_scale",
        "blur_scale",
        "pop",
    ]
    for name, preset in presets.TEXT_PRESETS.items():
        assert 0.18 <= preset.in_dur <= 0.35, name
        assert preset.out_dur > 0, name
        assert preset.ease in {"power3.out", "expo.out", "back.out(2.2)", "back.out(1.7)"}, name
        assert preset.enter and preset.exit, name


def test_js_registry_matches_python_registry():
    js = blocks.load_shared_anim()
    for name in presets.TEXT_PRESETS:
        assert f"{name}:" in js, f"{name} missing from blocks/animation/presets.js"
    assert "Math.random(" not in js
    assert "Date.now(" not in js
    assert "setTimeout(" not in js
    assert "tl.set(sel, { opacity: 0 }, 0)" in js


def test_caption_block_ships_registry_and_animates_word_stagger():
    js = blocks.load_anim("caption_style")
    assert "window.HF_ANIM" in js and "animateGroup" in js
    assert "applyEmphasis" in js


@pytest.mark.parametrize("anim", list(presets.TEXT_PRESETS))
def test_every_preset_builds_a_deterministic_composition(anim, tmp_path):
    style = load_style("hormozi")
    first = build_edit_project(_edit(anim), style, None, out_dir=tmp_path / f"{anim}-a")
    second = build_edit_project(_edit(anim), style, None, out_dir=tmp_path / f"{anim}-b")
    assert first.ok and second.ok, (first.errors, second.errors)
    a = (tmp_path / f"{anim}-a" / "index.html").read_text()
    b = (tmp_path / f"{anim}-b" / "index.html").read_text()
    assert a == b, "same edit.json must produce byte-identical HTML"
    assert f'"anim": "{anim}"' in a
    assert "HF_ANIM.animateGroup" in a
    assert "paused: true" in a and '__timelines["main"]' in a
    assert "Math.random(" not in a and "Date.now(" not in a


def test_edit_hash_is_stable_and_layout_transitions_crossfade(tmp_path):
    edit = _edit("pop")
    assert edit_sha(edit) == edit_sha(json.loads(json.dumps(edit)))
    result = build_edit_project(edit, load_style("hormozi"), None, out_dir=tmp_path / "proj")
    assert result.ok, result.errors
    html = (tmp_path / "proj" / "index.html").read_text()
    assert "tl.fromTo('#layout-1', { opacity: 0 }" in html
    assert "tl.to('#layout-0', { opacity: 0" in html
    assert "tl.set('#layout-1', { opacity: 0 }, 0)" in html
    assert html.count("layout-seg") >= 2


def test_caption_safe_zone_keeps_text_above_bottom_ui(tmp_path):
    style = load_style("hormozi")
    zone = presets.caption_safe_zone(style)
    y = presets.caption_center_y(style)
    assert zone.bottom == int(round(presets.CANVAS_H * 0.78))
    assert zone.top < y < zone.bottom
    result = build_edit_project(_edit("pop"), style, None, out_dir=tmp_path / "safe")
    assert result.ok, result.errors


def test_sfx_map_covers_swipes_and_scales():
    assert presets.sfx_for_text_preset("swipe_up") == "whoosh_soft"
    assert presets.sfx_for_text_preset("bounce_scale") == "pop_tick"
    assert presets.sfx_for_fx("shake") == "impact_boom"
    assert presets.sfx_for_fx("punch_zoom") == "whoosh_soft"


def _shake_edl(seed: int) -> dict:
    return {
        "clip_id": "seed_test",
        "niche": "livestream_comedy",
        "schema_version": "1.0.0",
        "effects": [
            {
                "id": "shake_hook",
                "type": "shake",
                "start": 0.2,
                "end": 0.9,
                "params": {"intensity": 0.5, "frequency": 7, "decay": 0.7, "seed": seed},
                "rationale": "hook impact on the first word",
            }
        ],
    }


def test_shake_is_seeded_not_random(sample_clip, tmp_path):
    first = compose(_shake_edl(11), sample_clip, None, out_dir=tmp_path / "a")
    same = compose(_shake_edl(11), sample_clip, None, out_dir=tmp_path / "b")
    other = compose(_shake_edl(12), sample_clip, None, out_dir=tmp_path / "c")
    assert first.ok and same.ok and other.ok, (first.errors, same.errors, other.errors)
    a = (tmp_path / "a" / "index.html").read_text()
    b = (tmp_path / "b" / "index.html").read_text()
    c = (tmp_path / "c" / "index.html").read_text()
    assert a == b
    assert a != c
    assert '"seed":11' in a
    assert "Math.random(" not in a


def test_renderer_prefers_bridge_payload_when_caption_words_were_wiped(tmp_path, monkeypatch):
    """The ASS caption builder empties clip['caption_words']; HF must still run."""
    import importlib

    import composer
    from backend.pipeline import renderer

    render_module = importlib.import_module("composer.render")
    seen: dict = {}

    def fake_compose(edl, video, transcript, **kwargs):
        seen["transcript"] = transcript
        seen["edl"] = edl
        return SimpleNamespace(ok=True, project_dir=str(tmp_path), edl=edl)

    def fake_render(project, output, **kwargs):
        seen["rendered"] = True
        return SimpleNamespace(ok=True)

    monkeypatch.setattr(composer, "compose", fake_compose)
    monkeypatch.setattr(render_module, "render", fake_render)
    monkeypatch.setattr(renderer, "_hyperframes_cli_problem", lambda: None)

    clip = {
        "start": 0,
        "end": 4,
        "use_mock": True,
        "caption_words": [],  # wiped by generate_viral_ass_subtitles
        "caption_words_relative": True,
        "edit_engine": {
            "transcript": {
                "words": [
                    {"word": "nobody", "start": 0.2, "end": 0.5},
                    {"word": "told", "start": 0.5, "end": 0.8},
                ]
            },
            "story_plan": {
                "clip_id": "demo",
                "duration_s": 4.0,
                "segments": [{"start": 0, "end": 4, "role": "hook", "text": "nobody told me"}],
                "schema_version": "1.0.0",
            },
            "niche": "livestream_comedy",
            "style_direction": "punchy",
        },
    }
    renderer._render_framed_hyperframes(clip, "demo", 4.0, "framed.mp4", "out.mp4", tmp_path)
    assert seen.get("rendered") is True
    assert [w["w"] for w in seen["transcript"]["words"]] == ["nobody", "told"]
    assert clip["hyperframes_rendered"] is True


def test_edit_document_path_is_used_when_present(tmp_path, monkeypatch):
    import importlib

    from backend.pipeline import renderer
    edit_document = importlib.import_module("composer.edit_document")
    composer_render = importlib.import_module("composer.render")

    seen: dict = {}

    def fake_build(edit, style, video, **kwargs):
        seen["edit"] = edit
        seen["style"] = style
        return SimpleNamespace(
            ok=True, project_dir=str(tmp_path), html_path=str(tmp_path / "index.html"),
            to_dict=lambda: {"ok": True},
        )

    def fake_render(project, output, **kwargs):
        seen["rendered"] = True
        return SimpleNamespace(ok=True)

    monkeypatch.setattr(edit_document, "build_edit_project", fake_build)
    monkeypatch.setattr(composer_render, "render", fake_render)
    clip = {"edit_document": _edit("pop"), "style_name": "hormozi"}
    renderer._render_framed_hyperframes(clip, "demo", 3.0, "framed.mp4", "out.mp4", tmp_path)
    assert seen["rendered"] is True
    assert seen["edit"]["clip_id"] == "motion_test"
    assert clip["hyperframes_rendered"] is True


def test_hero_presets_js_and_text_behind_parallax_composition(tmp_path):
    assert "slam_scale" in presets.HERO_PRESETS
    for name in presets.HERO_PRESET_NAMES:
        assert name in presets.HERO_PRESETS
    assert presets.resolve_hero_preset("slam_scale").ease == "expo.out"

    js = blocks.load_shared_anim()
    assert "HERO_PRESETS" in js and "heroPresetFor" in js and "slam_scale:" in js

    cutout = tmp_path / "cutout.webm"
    cutout.write_bytes(b"cutout")
    dummy_vid = tmp_path / "src.mp4"
    dummy_vid.write_bytes(b"video")
    doc = _edit("pop")
    doc["fx"] = []
    doc["hero_text"] = [
        {"t0": 0.2, "t1": 1.1, "word": "LOUD", "anim": "slam_scale", "color_idx": 0}
    ]
    doc["matte_ranges"] = [
        {
            "t0": 0.2,
            "t1": 1.1,
            "cutout_path": str(cutout),
            "content_hash": "c" * 64,
            "qc": {"accepted": True, "reason": "ok", "sampled_frames": 27, "processing_seconds": 0.2},
        }
    ]
    built = build_edit_project(doc, "text-behind", dummy_vid, out_dir=tmp_path / "tb")
    assert built.ok
    html = Path(built.html_path).read_text(encoding="utf-8")
    assert 'id="hero-0-text"' in html
    assert "#layout-0" in html and "#hero-0-cutout" in html and "1.022" in html
    assert 'id="seg-1-p0-video"' in html and 'data-media-start="1.5"' in html
