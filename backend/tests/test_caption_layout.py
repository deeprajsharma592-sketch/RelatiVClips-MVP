from pathlib import Path

import pytest

from framing.run import _caption_geometry, _subject_safe_subtitle


def _render(tmp_path, bodies, transitions=None, track=None, output=(1080, 1920)):
    source = tmp_path / "original.ass"
    header = (
        "[Script Info]\nPlayResX: 1080\nPlayResY: 1920\n"
        "Style: Default,Montserrat ExtraBold,64,&H0,&H0,&H0,&H0,-1,0,0,0,100,100,0,0,1,5,2,2,60,60,340,1\n"
        "[Events]\nComment: untouched\n"
    )
    source.write_text(
        header
        + "".join(
            f"Dialogue: 2,0:00:{start},0:00:{end},Default,host,1,2,3,,{text}\n"
            for start, end, text in bodies
        ),
        encoding="utf-8",
    )
    path, layout = _subject_safe_subtitle(source, tmp_path, track or [], transitions, output)
    text = Path(path).read_text(encoding="utf-8")
    assert text.startswith(header)
    return [line for line in text.splitlines() if line.startswith("Dialogue:")], layout


def test_split_at_exact_frame_layout_changes(tmp_path):
    frames = [
        {"t": 0, "state": "SINGLE"},
        {"t": 0.534, "state": "CONTEXT_STACK", "scene_crop": [10, 20, 1600, 800]},
        {"t": 1.25, "state": "STACK", "scene_height": 310, "context_position": "bottom"},
        {"t": 1.82, "state": "FIT_BLUR"},
    ]
    transitions, track = _caption_geometry(frames, 1920, 1080, 540, 960)
    lines, layout = _render(
        tmp_path,
        [("00.20", "02.00", r"{\an2\pos(0,0)\b1}Hi, {\c&HFFFF&}there")],
        transitions,
        track,
        (540, 960),
    )
    assert [line.split(",")[1:3] for line in lines] == [
        ["0:00:00.20", "0:00:00.53"],
        ["0:00:00.53", "0:00:01.25"],
        ["0:00:01.25", "0:00:01.82"],
        ["0:00:01.82", "0:00:02.00"],
    ]
    assert [p["y"] for p in layout] == [1190, 540, 1300, 1190]
    for line in lines:
        assert line.count(r"\pos(") == line.count(r"\an") == 1
        assert r"{\b1}Hi, {\c&HFFFF&}there" in line
        assert ",Default,host,1,2,3,," in line


@pytest.mark.parametrize(
    "effect",
    [
        r"{\k50}hey{\kf150}you",
        r"{\fad(40,60)}hello",
        r"{\t(0,100,\fscx108)}hello",
    ],
)
def test_timed_overrides_do_not_restart_at_cut(tmp_path, effect):
    lines, layout = _render(tmp_path, [("00.00", "02.00", effect)], {100: ("stack", 960)})
    assert len(lines) == len(layout) == 1
    assert lines[0].endswith(effect)
    assert "0:00:00.00,0:00:02.00" in lines[0]


def test_highlight_group_avoids_late_face_and_keeps_position(tmp_path):
    track = [{"t": 0.75, "face_box": [160, 940, 880, 1400]}]
    lines, layout = _render(
        tmp_path,
        [
            ("00.00", "00.50", r"{\fs70\c&H0000FF&}hello"),
            ("00.50", "01.00", r"{\fs88\c&HFFFFFF&}hello"),
            ("01.00", "01.50", "world"),
        ],
        track=track,
    )
    assert len(layout) == 2
    assert layout[0]["face_overlap"] == 0
    assert layout[0]["y"] == layout[1]["y"] != 1190
    assert all(rf"\pos(540,{layout[0]['y']})" in line for line in lines)


@pytest.mark.parametrize("text", ["नमस्ते दुनिया", "پاکستان کی کہانی", "你好世界", "தமிழ் மொழி"])
def test_multilingual_bounds_scale_inside_platform_safe_area(tmp_path, text):
    body = r"{\fs104\fscx88\t(0,90,\fscx108)}" + text * 4 + r"\N" + text
    lines, (pos,) = _render(tmp_path, [("00.00", "02.00", body)])
    assert 0 < pos["scale"] < 1
    assert pos["x"] - pos["width"] / 2 >= 0.08 * 1080
    assert pos["x"] + pos["width"] / 2 <= 0.85 * 1080
    assert pos["y"] + pos["height"] / 2 <= 0.78 * 1920
    assert pos["y"] - pos["height"] / 2 >= 0.10 * 1920
    assert text * 4 + r"\N" + text in lines[0]
    assert r"\t(0,90,\fscx108)" not in lines[0]


def test_project_grid_and_fit_faces():
    panel = {"crop": [0, 0, 100, 100], "face_box": [25, 25, 50, 50]}
    frames = [
        {"t": 0, "state": "STACK", "panels": [panel, panel], "scene_height": 400},
        {"t": 0.04, "state": "FIT_BLUR", "faces": [[25, 25, 50, 50]]},
    ]
    _, track = _caption_geometry(frames, 100, 100, 1000, 2000)
    assert [sample["face_box"] for sample in track] == [
        [95, 704, 405, 1696],
        [595, 704, 905, 1696],
        [190, 690, 810, 1310],
    ]
