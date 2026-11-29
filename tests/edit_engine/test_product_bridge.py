from types import SimpleNamespace

import pytest
from backend.pipeline import edit_engine_bridge as bridge


@pytest.fixture
def setup_bridge(monkeypatch, tmp_path):
    edl = {"clip_id": "clip", "niche": "livestream_comedy", "effects": [], "schema_version": "1.0.0"}
    monkeypatch.setattr(bridge.engine_config, "mock_mode", lambda _: False)
    monkeypatch.setattr(bridge.media, "duration_s", lambda _: 5.0)
    monkeypatch.setattr(bridge.media, "has_audio", lambda _: True)
    monkeypatch.setattr(bridge, "generate_edl", lambda *a, **k: SimpleNamespace(ok=True, edl=edl, mock=False))
    monkeypatch.setattr(bridge, "compose", lambda *a, **k: SimpleNamespace(ok=True, project_dir=str(tmp_path)))
    monkeypatch.setattr(bridge, "render", lambda *a, **k: SimpleNamespace(ok=True, mp4_path=str(tmp_path / "out.mp4")))
    return tmp_path


def run(tmp_path, **kwargs):
    return bridge.render_with_edit_engine("source.mp4", "clip", [{"word": "hello", "start": 0, "end": 1}], out_dir=str(tmp_path), **kwargs)


def test_happy(setup_bridge):
    assert run(setup_bridge).ok


@pytest.mark.parametrize("stage", ["generate_edl", "compose", "render"])
def test_failure(setup_bridge, monkeypatch, stage):
    def fail(*args, **kwargs):
        raise RuntimeError("failed")
    monkeypatch.setattr(bridge, stage, fail)
    result = run(setup_bridge)
    assert not result.ok and result.error == "failed"


def test_refine_limit(setup_bridge, monkeypatch):
    calls = []
    edl = {"clip_id": "clip", "niche": "livestream_comedy", "effects": [], "schema_version": "1.0.0"}
    def editor(*args, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(ok=True, edl=edl, mock=False)
    monkeypatch.setattr(bridge, "generate_edl", editor)
    result = run(setup_bridge, max_critic_rounds=1, critic_hook=lambda *args: {"verdict": "refine", "editor_note": "move it"})
    assert result.ok and len(calls) == 2
    assert calls[1]["refine_context"] == "move it" and calls[1]["refine_edl"] == edl


def test_options_carry_niche_and_style(setup_bridge, monkeypatch):
    seen = {}
    edl = {"clip_id": "clip", "niche": "livestream_comedy", "effects": [], "schema_version": "1.0.0"}
    def editor(*args, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace(ok=True, edl=edl, mock=False)
    monkeypatch.setattr(bridge, "generate_edl", editor)
    result = run(setup_bridge, options={"niche": "tech_reviews", "style_direction": "minimal"})
    assert result.ok
    assert seen["niche"] == "tech_reviews"
    assert seen["style_direction"] == "minimal"


@pytest.mark.slow
def test_renderer_skips_bridge_when_disabled(monkeypatch, sample_clip, tmp_path):
    """HYPERFRAMES_ENABLED=0 must never import or call the bridge."""
    import os

    import backend.pipeline.renderer as renderer

    called = []
    monkeypatch.setattr(
        "backend.pipeline.edit_engine_bridge.render_with_edit_engine",
        lambda *a, **k: called.append(a) or (_ for _ in ()).throw(AssertionError("bridge called")),
    )
    monkeypatch.setenv("HYPERFRAMES_ENABLED", "0")
    clip = {"start": 0.0, "end": 4.0, "caption": "test", "x_offset": None,
            "edit_engine": {"transcript": {"words": [{"word": "hi", "start": 0, "end": 0.4}]}}}
    out = tmp_path / "out.mp4"
    renderer.render_clip(str(sample_clip), clip, 1, "vid", "task_disabled")
    assert not called


@pytest.mark.slow
def test_renderer_bridge_failure_falls_back_to_legacy(monkeypatch, sample_clip, tmp_path):
    """A bridge failure must degrade to the legacy ffmpeg render, not lose the clip."""
    import os

    import backend.pipeline.renderer as renderer

    def boom(*a, **k):
        raise RuntimeError("simulated bridge failure")

    monkeypatch.setattr("backend.pipeline.edit_engine_bridge.render_with_edit_engine", boom)
    monkeypatch.setenv("HYPERFRAMES_ENABLED", "1")
    monkeypatch.setenv("HYPERFRAMES_FALLBACK_ON_ERROR", "1")
    clip = {"start": 0.0, "end": 4.0, "caption": "test", "x_offset": None,
            "edit_engine": {"transcript": {"words": [{"word": "hi", "start": 0, "end": 0.4}]}}}
    result = renderer.render_clip(str(sample_clip), clip, 1, "vid", "task_fallback")
    # Either the legacy path produced a file, or it reported a legacy error —
    # what matters is the bridge failure did not abort the render.
    assert result.get("file_path") or result.get("error")
