"""Cross-agent contract tests: layout -> schema -> Hyperframes project.

These are the seams the four agents share, so they stay fast and do not render:
the schema must accept the layout engine's additive fields, the composer must
place Agent 1's one-crop ``facecam_stack`` as two 50% panels, and the source
copy must be fast-start (a non-faststart MP4 is the black-frame bug).
"""

from __future__ import annotations

from pathlib import Path

from composer.assets import copy_source_video
from composer.edit_document import build_edit_project
from composer.style import load_style
from schemas.edit import EditValidationError, parse_edit_document

FIXTURE = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "sample_5s.mp4"


def _document() -> dict:
    return {
        "clip_id": "integration",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 5.0,
        "source": {"path": str(FIXTURE), "sha256": "a" * 64},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 5.0,
                "type": "facecam_stack",
                "scene": {"panel": "fit", "position": "bottom"},
                "crops": [
                    {
                        "track_id": 4,
                        "keyframes": [
                            {"t": 0.0, "x": 0.60, "y": 0.05, "w": 0.30, "h": 0.30},
                            {"t": 5.0, "x": 0.61, "y": 0.05, "w": 0.30, "h": 0.30},
                        ],
                    }
                ],
            }
        ],
        "captions": [],
        "fx": [],
        "sfx": [],
        "layout_diagnostics": {"min_dwell_s": 1.5, "reasons": ["corner_facecam"]},
        "meta": {
            "schema_version": "1.0.0",
            # Agent 1 hashes with md5; the contract accepts any content hash.
            "hashes": {"layout": "4f53cda18c2baa0c0354bb5f9a3ecbe5"},
            "producer": "agent1-vision-layout",
            "source_size": [1080, 1920],
        },
    }


def test_schema_accepts_layout_engine_extensions():
    doc = parse_edit_document(_document())
    dumped = doc.model_dump(mode="json")
    assert dumped["layout_segments"][0]["scene"] == {"panel": "fit", "position": "bottom"}
    assert dumped["layout_diagnostics"]["min_dwell_s"] == 1.5
    assert "producer" not in dumped["meta"] or dumped["meta"]["producer"]


def test_schema_still_rejects_unknown_fields():
    payload = _document()
    payload["mystery"] = 1
    try:
        parse_edit_document(payload)
    except EditValidationError as error:
        assert any("mystery" in message for message in error.errors)
    else:  # pragma: no cover - the contract must stay strict
        raise AssertionError("unknown field was accepted")


def test_facecam_one_crop_composes_as_two_stacked_panels(tmp_path):
    built = build_edit_project(
        _document(),
        load_style("hormozi"),
        str(FIXTURE),
        out_dir=tmp_path / "project",
        fps=30,
        duration_s=5.0,
    )
    assert built.ok, built.errors
    html = (Path(built.project_dir) / "index.html").read_text()
    assert 'id="seg-0-p0-in"' in html and 'id="seg-0-p1-in"' in html
    assert html.count("height:50%") >= 2
    assert html.count("panel-video") >= 2
    assert "scene-video" in html


def test_source_copy_is_faststart(tmp_path):
    rel = copy_source_video(FIXTURE, tmp_path, name="source.mp4")
    data = (tmp_path / rel).read_bytes()[:2_000_000]
    moov, mdat = data.find(b"moov"), data.find(b"mdat")
    assert moov >= 0 and mdat >= 0
    assert moov < mdat, "moov must precede mdat or Hyperframes captures black frames"


def test_render_cache_reuses_unchanged_document(tmp_path, monkeypatch):
    from backend.pipeline import edit_render

    monkeypatch.setenv("EDIT_RENDER_CACHE_DIR", str(tmp_path / "render_cache"))
    monkeypatch.setenv("EDIT_RENDER_CACHE", "1")
    calls = {"n": 0}

    def fake_render(document, *, source_path, start, end, output, run_id, workers=1):
        calls["n"] += 1
        Path(output).write_bytes(b"rendered" * 1024)
        return Path(output)

    monkeypatch.setattr(edit_render, "_render_with_edit_document", fake_render)
    doc = {"clip_id": "cache", "duration": 2.0, "source": {"path": "/tmp/source.mp4", "sha256": "b" * 64}}
    first = edit_render.render_final_mp4(doc, source_path="/tmp/source.mp4", start=0.0, end=2.0, output_path=tmp_path / "a.mp4")
    second = edit_render.render_final_mp4(doc, source_path="/tmp/source.mp4", start=0.0, end=2.0, output_path=tmp_path / "b.mp4")
    assert calls["n"] == 1
    assert first.read_bytes() == second.read_bytes()
    edit_render.render_final_mp4(doc, source_path="/tmp/source.mp4", start=0.0, end=2.0, output_path=tmp_path / "c.mp4", use_cache=False)
    assert calls["n"] == 2
