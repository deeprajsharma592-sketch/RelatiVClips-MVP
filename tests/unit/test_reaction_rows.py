"""No video exports. Exercise shot planning and geometry on synthetic pixels."""
import numpy as np
import pytest

from composer.edit_document import _layout_segment_html
from framing.layout_engine import build_edit_segments, edit_json_segments
from framing.output_audit import _regions
from framing.s9_render import render_grid


def _track(i, x, y, start=0, end=17):
    return dict(track_id=i, shot_id=0, identity_id=i, samples=[
        dict(t=j/8, box=[x, y, 120, 140], mouth=.01) for j in range(start, end)])


def _plan(tracks, **kwargs):
    hint = dict(preserve_collage=True, reaction_box=[.25, .5, .5, .5], mode="auto")
    hint.update(kwargs)
    return build_edit_segments(tracks, [dict(shot_id=0, start_s=0, end_s=2)],
                               1920, 1080, 30, {}, content_hints={"by_shot": {0: hint}})["planned"]


@pytest.mark.parametrize("count", [2, 3])
def test_host_strip_and_enlarged_stage_share_geometry(count):
    tracks = [_track(1, 180, 150), _track(2, 1590, 150), _track(3, 900, 680)]
    if count == 3:
        tracks.append(_track(4, 900, 150))
    planned = _plan(tracks)
    item, = planned
    assert item["segment"].reason == "reaction_rows"
    assert len(item["panels"]) == count
    assert 3 not in item["segment"].track_ids
    doc, = edit_json_segments(planned)
    assert doc["scene"]["crop"]["y"] == .5
    _, panels = _layout_segment_html(0, doc, duration=2, video_src=None, style={}, fade=0,
                                     src_w=1920, src_h=1080)
    assert doc["scene"]["host_strip"]
    assert all(p["w"] == 1080 // count for p in panels[:-1])
    assert len({p["h"] for p in panels[:-1]}) == 1
    assert panels[-1]["w"] == 1080
    assert 607 < panels[-1]["h"] <= 788
    assert panels[-1]["base"]["w"] < .5
    assert 1080 / (1920 * panels[-1]["base"]["w"]) <= 1.651


def test_reacquisition_and_uncertain_hosts():
    tracks = [_track(1, 160, 140), _track(2, 1580, 120, 0, 8), _track(3, 1530, 150, 8)]
    assert len(_plan(tracks)[0]["panels"]) == 2
    assert _plan(tracks[:2])[0]["segment"].reason == "preserve_scene"
    assert _plan(tracks, mode="fit")[0]["segment"].reason == "explicit_fit"
    assert _plan(tracks, reaction_box=None)[0]["segment"].reason == "preserve_scene"
    assert _plan(tracks + [_track(4, 1750, 700)])[0]["segment"].reason == "preserve_scene"


@pytest.mark.parametrize("position", ["top", "bottom"])
def test_audit_and_pixels_use_the_same_inset(position):
    src = np.zeros((120, 240, 3), np.uint8)
    src[:60, :120] = 40
    src[:60, 120:] = 90
    src[60:, 60:180] = 180
    plan = dict(state="STACK", scene_height=60, scene_crop=[60, 60, 120, 60],
                context_position=position, panels=[dict(crop=[0, 0, 120, 60]),
                                                dict(crop=[120, 0, 240, 60])])
    pixels = render_grid(src, plan, 120, 180, {})
    for (x, y, w, h), value in zip(_regions(plan, 120, 180, 0), [40, 90, 180]):
        assert (pixels[y:y+h, x:x+w] == value).all()


def test_caption_projection_includes_the_stage_and_both_hosts():
    from framing.run import _caption_geometry
    plan = dict(t=0, state="STACK", scene_height=600, scene_crop=[400, 480, 1080, 600],
                scene_faces=[[500, 580, 100, 120]], panels=[
                    dict(crop=[x, 0, x + 540, 330], face_box=[x + 90, 40, 80, 100])
                    for x in (0, 1200)])
    transitions, faces = _caption_geometry([plan], 1920, 1080, 1080, 1920)
    assert transitions[0][1] == 600
    assert len(faces) == 3
    assert [int(f["face_box"][1]) for f in faces] == [85, 656, 1316]


@pytest.mark.parametrize("position", ["top", "bottom"])
def test_strip_caption_clearance_and_stage_edges(position):
    from framing.run import _caption_geometry
    src = np.zeros((1080, 1920, 3), np.uint8)
    src[:540,:540] = 60
    src[:540,1380:] = 120
    src[540:,420:1500] = 200
    plan = dict(t=0, state="STACK", scene_height=540, scene_crop=[420,540,1080,540],
                host_strip=True, context_position=position, panels=[
                    dict(crop=dict(x1=x, y1=0, w=540, h=540)) for x in (0,1380)])
    transitions, _ = _caption_geometry([plan], 1920, 1080, 1080, 1920)
    assert transitions[0][1] == 960
    pixels = render_grid(src, plan, 1080, 1920, {})
    for (x, y, w, h), val in zip(_regions(plan, 1080, 1920, 0), [60,120,200]):
        assert y+h <= 788 or y >= 1132
        assert (pixels[y:y+h, x:x+w] == val).all()


def test_stage_crop_preserves_widely_separated_panelists():
    item, = _plan([_track(1,180,150), _track(2,1590,150),
                   _track(3,490,680), _track(4,1310,680)])
    x, _, w, _ = item["scene_crop"]
    assert x <= 490 and x+w >= 1430
