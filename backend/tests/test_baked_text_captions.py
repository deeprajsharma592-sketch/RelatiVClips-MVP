"""Tests for baked-in subtitle/logo collision detection, relocation, and suppression."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.captioning.ass_builder import build_ass
from backend.captioning.baked_text import (
    analyze_baked_text_zones,
    resolve_edit_captions_for_baked_text,
)
from composer.edit_document import build_edit_project
from schemas.edit import validate_edit_document


def _write_mp4(path: Path, frames: list[np.ndarray], fps: float = 10.0) -> Path:
    h, w = frames[0].shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    assert writer.isOpened()
    try:
        for f in frames:
            writer.write(f)
    finally:
        writer.release()
    return path


def _draw_outlined_text(img: np.ndarray, text: str, org: tuple[int, int], scale: float = 0.8) -> None:
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 5, cv2.LINE_AA)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 2, cv2.LINE_AA)


def _sample_captions() -> list[dict]:
    return [
        {
            "t0": 0.2,
            "t1": 1.4,
            "words": [
                {"w": "INDIAN", "t0": 0.2, "t1": 0.7},
                {"w": "FEATURES", "t0": 0.7, "t1": 1.35},
            ],
            "emphasis": [1],
            "anim": "pop",
        },
        {
            "t0": 1.6,
            "t1": 2.9,
            "words": [
                {"w": "SINCE", "t0": 1.6, "t1": 2.1},
                {"w": "MOST", "t0": 2.1, "t1": 2.85},
            ],
            "emphasis": [0],
            "anim": "pop",
        },
    ]


def test_clean_video_keeps_default_captions_untouched(tmp_path: Path):
    w, h = 270, 480
    frames = []
    for i in range(6):
        frame = np.full((h, w, 3), 55 + i * 2, dtype=np.uint8)
        # Soft mid-tone scene with no subtitles anywhere
        cv2.circle(frame, (135, 190), 50, (90, 80, 75), -1)
        frames.append(frame)
    vid = _write_mp4(tmp_path / "clean.mp4", frames)
    report = analyze_baked_text_zones(vid, max_samples=6)
    assert report["has_collision"] is False
    resolved = resolve_edit_captions_for_baked_text(_sample_captions(), report)
    assert len(resolved) == 2
    assert all("y_pct" not in c for c in resolved)


def test_baked_bottom_subtitles_relocate_with_dark_pill_in_edit_json_and_ass(tmp_path: Path):
    w, h = 540, 960
    frames = []
    for i in range(6):
        frame = np.full((h, w, 3), 65, dtype=np.uint8)
        # Person torso/shirt mid-frame, empty clean upper sky, baked subs in bottom 35%
        cv2.rectangle(frame, (150, 320), (390, 880), (45, 50, 60), -1)
        _draw_outlined_text(frame, "Indian features", (85, 700), scale=1.15)
        _draw_outlined_text(frame, "since most people", (75, 760), scale=1.05)
        frames.append(frame)
    vid = _write_mp4(tmp_path / "baked_bot.mp4", frames)

    report = analyze_baked_text_zones(vid, max_samples=6)
    assert report["has_collision"] is True
    assert report["default_action"] == "relocate"

    resolved = resolve_edit_captions_for_baked_text(_sample_captions(), report)
    assert len(resolved) == 2
    assert all(c.get("pill_bg") is True for c in resolved)
    assert all(float(c["y_pct"]) < 55.0 for c in resolved)

    doc = {
        "clip_id": "baked_relocate",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 3.5,
        "source": {"path": str(vid), "sha256": "a" * 64},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 3.5,
                "type": "single_face",
                "crops": [{"track_id": 1, "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}]}],
            }
        ],
        "captions": resolved,
        "fx": [],
        "sfx": [],
        "meta": {"schema_version": "1.0.0", "source_size": [w, h]},
    }
    assert validate_edit_document(doc) == []
    proj = build_edit_project(doc, out_dir=tmp_path / "hf_reloc")
    assert proj.ok, proj.errors
    html = Path(proj.html_path).read_text(encoding="utf-8")
    assert "rgba(7,9,13,.88)" in html
    assert f"top:{int(round(1920 * resolved[0]['y_pct'] / 100.0))}px" in html

    # Verify ASS builder also relocates away from bottom ("low") and switches to PillBox style
    clip = {
        "words": [
            {"w": "Indian", "start": 0.2, "end": 0.7},
            {"w": "features", "start": 0.7, "end": 1.35},
        ],
        "caption_baked_zones": report,
    }
    ass_path = tmp_path / "out.ass"
    ass_res = build_ass(clip, ass_path, {"preset": "hormozi"})
    ass_text = ass_path.read_text(encoding="utf-8")
    assert ass_res["layout"][0]["pill_bg"] is True
    assert ass_res["layout"][0]["y"] < 960
    assert ",PillBox," in ass_text


def test_baked_bottom_and_blocked_safe_zones_suppresses_auto_captions(tmp_path: Path):
    w, h = 540, 960
    frames = []
    for _ in range(6):
        frame = np.full((h, w, 3), 50, dtype=np.uint8)
        # Baked-in banner/subs across bottom AND top/upper-mid header/logo!
        _draw_outlined_text(frame, "SIDEMEN XIX", (120, 210), scale=1.3)
        _draw_outlined_text(frame, "REACTIONS LIVE", (105, 340), scale=1.15)
        _draw_outlined_text(frame, "EXTRA HEADER", (115, 470), scale=1.15)
        _draw_outlined_text(frame, "Indian features", (85, 700), scale=1.15)
        _draw_outlined_text(frame, "since most people", (75, 760), scale=1.05)
        frames.append(frame)
    vid = _write_mp4(tmp_path / "baked_everywhere.mp4", frames)

    report = analyze_baked_text_zones(vid, max_samples=6)
    assert report["has_collision"] is True
    assert report["default_action"] == "suppress"

    resolved = resolve_edit_captions_for_baked_text(_sample_captions(), report)
    assert resolved == []
    # Motion-template pipeline never deletes spoken captions on a baked-text
    # false positive (e.g. printed text on clothing); it keeps the lane owned
    # by the template instead.
    kept = resolve_edit_captions_for_baked_text(
        _sample_captions(), report, allow_suppress=False
    )
    assert len(kept) == 2

    # Verify ASS suppresses Dialogue cues when no safe zone exists
    clip = {
        "words": [
            {"w": "Indian", "start": 0.2, "end": 0.7},
            {"w": "features", "start": 0.7, "end": 1.35},
        ],
        "caption_baked_zones": report,
    }
    ass_path = tmp_path / "suppressed.ass"
    build_ass(clip, ass_path, {"preset": "hormozi"})
    ass_text = ass_path.read_text(encoding="utf-8")
    assert "Dialogue:" not in ass_text
