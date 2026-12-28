"""Slow proof: every text preset visibly animates and renders identically twice."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from composer import media
from composer.edit_document import build_edit_project
from composer.presets import TEXT_PRESETS
from composer.render import render
from composer.style import load_style

pytestmark = pytest.mark.slow

SLOT = 1.25
LEAD = 0.12


def _edit() -> dict:
    duration = round(len(TEXT_PRESETS) * SLOT + 0.2, 3)
    captions = []
    for index, name in enumerate(TEXT_PRESETS):
        start = round(index * SLOT + LEAD, 3)
        captions.append(
            {
                "t0": start,
                "t1": round(start + 0.95, 3),
                "words": [
                    {"w": "make", "t0": start, "t1": start + 0.28},
                    {"w": "it", "t0": start + 0.28, "t1": start + 0.52},
                    {"w": "loud", "t0": start + 0.52, "t1": start + 0.82},
                ],
                "emphasis": [2],
                "anim": name,
            }
        )
    return {
        "clip_id": "preset_render_test",
        "fps": 30,
        "duration": duration,
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": duration,
                "type": "blur_fit",
                "crops": [{"track_id": 1, "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}]}],
            }
        ],
        "captions": captions,
        "fx": [],
        "sfx": [],
    }


def _frame(mp4: str, ts: float) -> np.ndarray:
    cap = cv2.VideoCapture(mp4)
    assert cap.isOpened(), mp4
    cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
    ok, frame = cap.read()
    cap.release()
    assert ok and frame is not None
    return cv2.resize(frame, (270, 480))


def test_every_preset_animates_and_two_renders_are_identical(tmp_path):
    edit = _edit()
    project = build_edit_project(edit, load_style("hormozi"), None, out_dir=tmp_path / "proj")
    assert project.ok, project.errors

    first = render(project.project_dir, tmp_path / "first.mp4", quality="draft", workers=1, lossless=True)
    second = render(project.project_dir, tmp_path / "second.mp4", quality="draft", workers=1, lossless=True)
    assert first.ok and second.ok, (first.error, second.error)

    a = media.decoded_frame_hashes(first.mp4_path)
    b = media.decoded_frame_hashes(second.mp4_path)
    assert a.count == b.count and a.count > 0
    assert a.digest == b.digest, "the same edit.json must render identical frames"

    for index, name in enumerate(TEXT_PRESETS):
        start = index * SLOT + LEAD
        early = _frame(first.mp4_path, start + 0.02).astype(np.int16)
        late = _frame(first.mp4_path, start + 0.55).astype(np.int16)
        diff = float(np.mean(np.abs(early - late)))
        assert diff > 0.5, f"{name} rendered static (mean |diff| = {diff:.3f})"
