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
