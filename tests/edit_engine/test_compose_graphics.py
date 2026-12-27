"""HyperFrames composer renders catalog graphics with word-anchored reveals."""

from __future__ import annotations

from pathlib import Path

from backend.pipeline.graphic_direction import plan_graphics_for_clip
from composer.edit_document import build_edit_project


def transcript(text: str) -> dict:
    words = []
    t = 0.0
    for token in text.split():
        words.append({"word": token, "start": round(t, 3), "end": round(t + 0.27, 3)})
        t += 0.32
    return {
        "words": words,
        "segments": [{"start": 0.0, "end": words[-1]["end"], "text": text, "words": words}],
    }


def test_composer_emits_graphics_dom_and_word_anchored_reveals(tmp_path: Path):
    raw = transcript("Now I mark the claim, find the proof, then cut the rest.")
    layout = [
        {
            "t0": 0.0,
            "t1": 5.0,
            "type": "single_face",
            "crops": [{"track_id": 1, "keyframes": [{"t": 0.0, "x": 0.3, "y": 0.1, "w": 0.4, "h": 0.7}]}],
        }
    ]
    plan = plan_graphics_for_clip(raw, layout_segments=layout, duration=5.0)
    cues = plan["graphics"]
    assert len(cues) == 1
    cue = cues[0]
    document = {
        "clip_id": "gfx_compose_01",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 5.0,
        "style": "p3",
        "source": {"path": "", "sha256": "0" * 64},
        "layout_segments": layout,
        "captions": [],
        "meta": {
            "schema_version": "1.0.0",
            "style_overrides": {
                "graphics": cues,
                # Legacy director overlay overlapping the catalog cue window must
                # not render twice.
                "director_overlays": [
                    {
                        "kind": "hook_title",
                        "text": "LEGACY OVERLAP",
                        "t0": cue["t0"] + 0.1,
                        "t1": cue["t0"] + 1.5,
                    }
                ],
            },
        },
    }
    out = tmp_path / "hf_gfx"
    built = build_edit_project(document, style="p3", out_dir=out)
    assert built.ok, built.errors
    html = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="gfx-0"' in html
    # HyperFrames only compiles timed .clip elements; without class/data-start the
    # catalog graphics disappear from the final render even though the page
    # shows them in a plain browser.
    assert 'class="clip hf-gfx-stage"' in html
    assert f'data-start="{cue["t0"]}"' in html
    assert 'data-spec="gfx_list_reveal"' in html
    assert "mark the claim" in html and "find the proof" in html and "cut the rest" in html
    # Each item reveals at its word-anchored timestamp from the cue.
    for index, reveal in enumerate(cue["reveals"], start=1):
        expected = f"tl.fromTo('#gfx-0-item-{index}'"
        assert expected in html
        line = next(line for line in html.splitlines() if expected in line)
        assert f", {reveal['t']});" in line
    # The overlapping legacy overlay was suppressed.
    assert "LEGACY OVERLAP" not in html
    # Exit fade stays inside the cue window.
    assert "tl.set('#gfx-0', {opacity:0}" in html
