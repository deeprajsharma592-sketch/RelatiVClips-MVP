"""Phase 1 tests: pinned HyperFrames 0.9.104, clean lint, deterministic render, and explicit telemetry."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from composer.edit_document import build_edit_project
from composer.render import lint, render
from composer.style import load_style

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = REPO_ROOT / "data" / "fixtures" / "sample_5s.mp4"


def _sample_document(*, multi_segment: bool = False, duration: float = 1.0) -> dict:
    if multi_segment:
        segments = [
            {
                "t0": 0.0,
                "t1": duration * 0.5,
                "type": "facecam_stack",
                "scene": {"panel": "fit", "position": "bottom"},
                "crops": [{"keyframes": [{"t": 0.0, "x": 0.25, "y": 0.1, "w": 0.5, "h": 0.8}]}],
            },
            {
                "t0": duration * 0.5,
                "t1": duration,
                "type": "stack_2",
                "crops": [
                    {"keyframes": [{"t": duration * 0.5, "x": 0.1, "y": 0.1, "w": 0.4, "h": 0.8}]},
                    {"keyframes": [{"t": duration * 0.5, "x": 0.5, "y": 0.1, "w": 0.4, "h": 0.8}]},
                ],
            },
        ]
    else:
        segments = [
            {
                "t0": 0.0,
                "t1": duration,
                "type": "single_face",
                "crops": [{"keyframes": [{"t": 0.0, "x": 0.25, "y": 0.1, "w": 0.5, "h": 0.8}]}],
            }
        ]
    return {
        "clip_id": "phase1_test",
        "fps": 30,
        "size": [1080, 1920],
        "duration": duration,
        "source": {"path": str(FIXTURE), "sha256": "a" * 64},
        "layout_segments": segments,
        "captions": [
            {
                "t0": 0.1,
                "t1": max(0.4, duration - 0.1),
                "words": [
                    {"w": "PHASE", "t0": 0.1, "t1": 0.25},
                    {"w": "ONE", "t0": 0.25, "t1": 0.4},
                ],
                "emphasis": [1],
            }
        ],
        "fx": [],
        "sfx": [],
    }


def test_hyperframes_pinned_version_installed():
    pkg = REPO_ROOT / "hyperframes" / "node_modules" / "hyperframes" / "package.json"
    assert pkg.is_file(), "run `npm ci` in hyperframes/ to install hyperframes@0.9.104"
    data = json.loads(pkg.read_text(encoding="utf-8"))
    assert data["version"] == "0.9.104"


@pytest.mark.parametrize("multi_segment", [False, True])
def test_edit_document_deterministic_and_lint_clean(tmp_path: Path, monkeypatch, multi_segment: bool):
    local_bin = REPO_ROOT / "hyperframes" / "node_modules" / ".bin" / "hyperframes"
    if local_bin.is_file():
        monkeypatch.setenv("EDIT_HYPERFRAMES_CLI", str(local_bin))
        import engine_config
        engine_config.reset_settings_cache()

    doc = _sample_document(multi_segment=multi_segment, duration=1.0)
    style = load_style("hormozi")

    p1 = tmp_path / "proj_a"
    p2 = tmp_path / "proj_b"
    b1 = build_edit_project(doc, style, str(FIXTURE), out_dir=p1, fps=30, duration_s=1.0)
    b2 = build_edit_project(doc, style, str(FIXTURE), out_dir=p2, fps=30, duration_s=1.0)
    assert b1.ok, b1.errors
    assert b2.ok, b2.errors
    assert (p1 / "index.html").read_bytes() == (p2 / "index.html").read_bytes()

    linted = lint(p1)
    assert linted["ok"], linted["errors"]
    assert linted["errors"] == []
    joined_warnings = "\n".join(linted["warnings"])
    assert "duplicate_media_discovery_risk" not in joined_warnings
    assert "gsap_timeline_set_initial_hide" not in joined_warnings


def test_hyperframes_lint_and_render_smoke(tmp_path: Path, monkeypatch):
    local_bin = REPO_ROOT / "hyperframes" / "node_modules" / ".bin" / "hyperframes"
    if local_bin.is_file():
        monkeypatch.setenv("EDIT_HYPERFRAMES_CLI", str(local_bin))
        import engine_config
        engine_config.reset_settings_cache()

    doc = _sample_document(multi_segment=True, duration=1.0)
    proj = tmp_path / "proj_render"
    built = build_edit_project(doc, load_style("hormozi"), str(FIXTURE), out_dir=proj, fps=30, duration_s=1.0)
    assert built.ok, built.errors

    out_mp4 = tmp_path / "out.mp4"
    result = render(built.project_dir, out_mp4, workers=1, run_lint=True)
    assert result.ok, result.error
    assert result.lint_errors == []
    joined_warnings = "\n".join(result.lint_warnings)
    assert "duplicate_media_discovery_risk" not in joined_warnings
    assert "gsap_timeline_set_initial_hide" not in joined_warnings
    assert out_mp4.is_file() and out_mp4.stat().st_size > 1024


def test_edit_render_telemetry_and_strict_mode(tmp_path: Path, monkeypatch):
    from backend.pipeline import edit_render

    monkeypatch.setenv("EDIT_RENDER_CACHE", "0")
    doc = _sample_document(multi_segment=False, duration=1.0)

    def fail_hf(*args, **kwargs):
        raise RuntimeError("boom-hf")

    def fail_legacy(*args, **kwargs):
        raise RuntimeError("boom-legacy")

    def fake_ffmpeg(source: str, start: float, end: float, output: Path) -> Path:
        output.write_bytes(b"mp4data" * 512)
        return output

    monkeypatch.setattr(edit_render, "_render_with_edit_document", fail_hf)
    monkeypatch.setattr(edit_render, "_render_with_legacy_renderer", fail_legacy)
    monkeypatch.setattr(edit_render, "_fallback_ffmpeg", fake_ffmpeg)

    # Strict mode must raise rather than silently degrade.
    with pytest.raises(RuntimeError, match="Hyperframes render failed"):
        edit_render.render_final_mp4_with_result(
            doc,
            source_path=str(FIXTURE),
            start=0.0,
            end=1.0,
            output_path=tmp_path / "strict.mp4",
            allow_fallback=False,
        )

    # Fallback mode must expose explicit render_path and fallback_reason.
    res = edit_render.render_final_mp4_with_result(
        doc,
        source_path=str(FIXTURE),
        start=0.0,
        end=1.0,
        output_path=tmp_path / "fallback.mp4",
        allow_fallback=True,
    )
    assert res.render_path == "ffmpeg_fallback"
    assert res.fallback_reason is not None
    assert "boom-hf" in res.fallback_reason
    assert edit_render.get_last_render_telemetry() == res
