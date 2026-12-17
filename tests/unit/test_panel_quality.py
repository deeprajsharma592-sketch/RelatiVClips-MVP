"""Offline coverage for panel geometry, quality budgets and decoded QA."""
import cv2
import numpy as np

from framing.crop_planner import quality_floor
from framing.grid import panel_rects
from framing.output_audit import _foreground_faces, _quality_flags, _regions
from framing.s9_render import render_grid, warp_crop_affine
from framing.vision import Detection


def test_equal_rows_match_audit_and_render():
    frame = np.repeat(np.array([25, 80, 150], np.uint8), 64)
    frame = np.broadcast_to(frame[:, None, None], (192, 108, 3)).copy()
    plan = dict(state="STACK", balanced=True, panels=[
        dict(crop=dict(x1=0, y1=i*64, w=108, h=64)) for i in range(3)])
    assert _regions(plan, 108, 192, 0) == [(0, i*64, 108, 64) for i in range(3)]
    assert panel_rects(3, 108, 192)[0] == (0, 0, 108, 96)
    assert np.array_equal(render_grid(frame, plan, 108, 192, {}), frame)


def test_source_budget_and_bounded_detail():
    assert quality_floor(1080, 960, .23) == 480/1080
    assert quality_floor(720, 1920, .9) == 1
    flat = np.full((90, 90, 3), 103, np.uint8)
    assert (warp_crop_affine(flat, 0, 0, 90, 90, 180, 180) == 103).all()
    frame = np.random.default_rng(3).integers(0, 256, flat.shape, dtype=np.uint8)
    base = cv2.warpAffine(frame, np.float32([[2,0,0],[0,2,0]]), (180,180),
                          flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT101)
    delta = cv2.absdiff(base, warp_crop_affine(frame, 0, 0, 90, 90, 180, 180))
    assert 0 < delta.max() <= 4


def test_qa_flags_repeated_risks_without_confusing_a_balanced_group():
    plan = dict(speaker="P2", panels=[dict(label=p, crop=[0, 0, 20, 20])
                                      for p in ("P1", "P2", "P3")])
    frame = np.zeros((192, 108, 3), np.uint8)
    flags = _quality_flags(frame, [Detection(5, 5, 60, 80, .9)], panel_rects(3,108,192), plan)
    assert {"speaker_mismatch", "oversized_face", "excessive_upscale", "blank_panel"} <= flags
    plan["balanced"] = True
    assert "speaker_mismatch" not in _quality_flags(frame, [], [], plan)


def test_background_reflections_are_not_caption_collisions():
    faces = [Detection(540, y, 80, 90, .9) for y in (780, 1120, 1320)]
    assert _foreground_faces(faces, dict(state="FIT_BLUR"), 1080, 1920, 608) == faces[:2]
    assert _foreground_faces(faces, dict(state="SINGLE"), 1080, 1920, 608) == faces


def test_edit_document_matches_neutral_and_featured_layouts():
    from composer.edit_document import _balanced_rows
    kf = dict(w=540/1920, h=320/1080)
    segment = dict(type="stack_n", crops=[dict(keyframes=[kf])] * 3)
    assert _balanced_rows(segment, 1920, 1080)
    kf["h"] = 480/1080
    assert not _balanced_rows(segment, 1920, 1080)


def test_reaction_detail_is_bounded_and_stage_has_its_own_upscale_check():
    frame = np.random.default_rng(8).integers(0, 256, (120,120,3), dtype=np.uint8)
    base = warp_crop_affine(frame, 0, 0, 120, 120, 168, 168)
    enhanced = warp_crop_affine(frame, 0, 0, 120, 120, 168, 168, reaction=True)
    assert 0 < cv2.absdiff(base, enhanced).max() <= 4
    plan = dict(host_strip=True, scene_crop=[15, 20, 30, 30], panels=[])
    assert "excessive_upscale" in _quality_flags(frame, [], [(0, 0, 120, 120)], plan)
