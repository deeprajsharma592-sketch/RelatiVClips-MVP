"""Per-block animation proof: a rendered block must actually change pixels.

The bridge can wire everything correctly and still ship a static frame if an
anim.js never registers on the paused timeline. These tests render each block
on its own and assert visible change inside the effect window (except sfx,
which is an audio layer and is asserted structurally instead).
"""

from __future__ import annotations

import json
import shutil

import cv2
import numpy as np
import pytest

from composer import compose
from composer.render import render

pytestmark = pytest.mark.slow

VISUAL_BLOCKS = ("zoom", "popup", "shake", "caption_style")

# Window sampled inside each single-effect EDL (start, mid) in seconds.
SAMPLE_POINTS = {
    "zoom": (0.25, 0.9),
    "popup": (1.8, 2.6),
    "shake": (3.3, 3.7),
    "caption_style": (0.4, 2.2),
}


def _single_block_edl(all_blocks_edl: dict, block: str) -> dict:
    effect = next(e for e in all_blocks_edl["effects"] if e["type"] == block)
    return {
        "clip_id": all_blocks_edl["clip_id"],
        "niche": all_blocks_edl["niche"],
        "schema_version": all_blocks_edl["schema_version"],
        "effects": [effect],
    }


def _frame(mp4: str, ts: float) -> np.ndarray:
    cap = cv2.VideoCapture(mp4)
    assert cap.isOpened(), f"cannot open {mp4}"
    cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000)
    ok, frame = cap.read()
    cap.release()
    assert ok and frame is not None, f"no frame at {ts:.2f}s in {mp4}"
    return cv2.resize(frame, (270, 480))


@pytest.mark.parametrize("block", VISUAL_BLOCKS)
def test_block_changes_pixels_inside_effect_window(
    all_blocks_edl, transcript, sample_clip, tmp_path, block
):
    edl = _single_block_edl(all_blocks_edl, block)
    composed = compose(edl, sample_clip, transcript, out_dir=tmp_path / "proj")
    assert composed.ok, composed.errors

    mp4 = tmp_path / f"{block}.mp4"
    result = render(composed.project_dir, mp4, workers=1)
    assert result.ok, result.error or result.lint_errors

    t0, t1 = SAMPLE_POINTS[block]
    a = _frame(result.mp4_path, t0).astype(np.int16)
    b = _frame(result.mp4_path, t1).astype(np.int16)
    diff = float(np.mean(np.abs(a - b)))
    assert diff > 1.0, (
        f"{block} rendered static: mean |frame diff| = {diff:.3f} between "
        f"{t0}s and {t1}s; anim.js may not be registered on the timeline"
    )


def test_sfx_is_audio_only_and_installed(all_blocks_edl, transcript, sample_clip, tmp_path):
    """sfx never paints pixels; it must install its asset and stay silent visually."""
    edl = _single_block_edl(all_blocks_edl, "sfx")
    composed = compose(edl, sample_clip, transcript, out_dir=tmp_path / "proj")
    assert composed.ok, composed.errors
    html = (tmp_path / "proj" / "index.html").read_text()
    assert "assets/sfx/" in html, "sfx asset was not installed into the project"

    mp4 = tmp_path / "sfx.mp4"
    result = render(composed.project_dir, mp4, workers=1)
    assert result.ok, result.error or result.lint_errors
    # The sfx block's timed element is an <audio>, never a visual overlay.
    assert "<audio" in html


def test_unknown_asset_id_is_substituted_with_warning(
    all_blocks_edl, transcript, sample_clip, tmp_path
):
    """The editor inventing 'sfx_boom' must not kill the composition."""
    edl = _single_block_edl(all_blocks_edl, "sfx")
    edl["effects"][0]["params"]["asset_id"] = "sfx_boom"
    composed = compose(edl, sample_clip, transcript, out_dir=tmp_path / "proj")
    assert composed.ok, composed.errors
    joined = "\n".join(composed.warnings)
    assert "substituted" in joined, composed.warnings
    html = (tmp_path / "proj" / "index.html").read_text()
    assert "assets/sfx/" in html


def test_catalog_lists_available_asset_ids():
    """The editor prompt must tell the model which asset ids exist."""
    from blocks.registry import catalog_text

    catalog = catalog_text()
    assert "AVAILABLE ASSETS" in catalog
    assert "whoosh_soft" in catalog and "impact_boom" in catalog
    assert "reaction_box" in catalog


def _noop():
    return None


def test_asset_fallback_prefers_tag_match(tmp_path):
    from composer.assets import Asset, AssetLibrary

    assets = [
        Asset(id="pop_tick", type="sfx", file="sfx/pop_tick.wav", tags=("popup", "ui")),
        Asset(id="impact_boom", type="sfx", file="sfx/impact_boom.wav", tags=("impact", "hook")),
    ]
    library = AssetLibrary(tmp_path, assets)
    assert library.fallback("sfx", "").id == "pop_tick"  # empty request -> manifest order
    assert library.fallback("sfx", "hook_hit").id == "impact_boom"  # tag "hook" matches
    assert library.fallback("sfx", "sfx_boom").id == "pop_tick"  # no tag match -> manifest order
    assert library.fallback("sfx", "totally_unknown").id == "pop_tick"  # manifest order
