"""Tests for the conservative, fail-open visual gate."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import engine_config
import judge.frames
import judge.llm_vision
from backend.pipeline import visual_gate


class _Frame:
    def data_url(self):
        return "data:image/jpeg;base64,AAAA"


class _FrameSet:
    frames = [_Frame(), _Frame(), _Frame()]


class _Config:
    configured = True
    model = "vision-test"
    endpoint = "https://example.invalid/v1/chat/completions"
    api_key = "test"
    temperature = 0.0
    max_tokens = 160
    timeout_s = 30


def _patch_frames(monkeypatch):
    monkeypatch.setattr(
        judge.frames,
        "extract_frames_at",
        lambda *args, **kwargs: _FrameSet(),
    )
    monkeypatch.setattr(engine_config, "llm_config", lambda _stage: _Config())


def _vision(responses):
    class FakeVision:
        calls = 0

        def __init__(self, config=None):
            pass

        def chat(self, messages, **kwargs):
            text = responses[min(self.calls, len(responses) - 1)]
            type(self).calls += 1
            return SimpleNamespace(text=text)

    return FakeVision


def test_rejects_when_two_of_three_frames_are_static(monkeypatch):
    _patch_frames(monkeypatch)
    monkeypatch.setattr(judge.llm_vision, "VisionClient", _vision([
        '{"static": true, "kind": "graphic", "reason": "org chart"}',
        '{"static": true, "kind": "graphic", "reason": "diagram"}',
        '{"static": false, "kind": "talking_head", "reason": "speaker"}',
    ]))
    result = visual_gate.assess_segment("segment.mp4", 42.0)
    assert result["usable"] is False
    assert "static" in result["reason"]


def test_rejects_static_hook_even_when_rest_is_live(monkeypatch):
    _patch_frames(monkeypatch)
    monkeypatch.setattr(judge.llm_vision, "VisionClient", _vision([
        '{"static": true, "kind": "text", "reason": "article intro"}',
        '{"static": false, "kind": "talking_head", "reason": "speaker"}',
        '{"static": false, "kind": "talking_head", "reason": "speaker"}',
    ]))
    result = visual_gate.assess_segment("segment.mp4", 42.0)
    assert result["usable"] is False
    assert "hook" in result["reason"]


def test_accepts_when_hook_and_two_frames_are_live(monkeypatch):
    _patch_frames(monkeypatch)
    monkeypatch.setattr(judge.llm_vision, "VisionClient", _vision([
        '{"static": false, "kind": "talking_head", "reason": "speaker"}',
        '{"static": true, "kind": "graphic", "reason": "lower third"}',
        '{"static": false, "kind": "talking_head", "reason": "speaker"}',
    ]))
    assert visual_gate.assess_segment("segment.mp4", 42.0)["usable"] is True


def test_fails_open_on_bad_json(monkeypatch):
    _patch_frames(monkeypatch)
    monkeypatch.setattr(judge.llm_vision, "VisionClient", _vision(["not json"]))
    result = visual_gate.assess_segment("segment.mp4", 42.0)
    assert result["usable"] is True


def test_fails_open_when_endpoint_raises(monkeypatch):
    _patch_frames(monkeypatch)

    class FakeVision:
        def __init__(self, config=None):
            pass

        def chat(self, messages, **kwargs):
            raise RuntimeError("network down")

    monkeypatch.setattr(judge.llm_vision, "VisionClient", FakeVision)
    assert visual_gate.assess_segment("segment.mp4", 42.0)["usable"] is True


def test_fails_open_when_judge_is_unconfigured(monkeypatch):
    monkeypatch.setattr(
        engine_config, "llm_config",
        lambda _stage: SimpleNamespace(configured=False),
    )
    assert visual_gate.assess_segment("segment.mp4", 42.0)["usable"] is True


@pytest.mark.parametrize("text,usable", [
    ('{"static": false, "kind": "action"}', True),
    ('```json\n{"static": true, "kind": "end_card"}\n```', False),
    ('{"usable": false, "kind": "text"}', False),
])
def test_parse_supports_per_frame_and_legacy_shapes(text, usable):
    assert visual_gate._parse(text)["usable"] is usable
