import sys
import types

import pytest

from backend.pipeline import renderer


def _stub_cv2(monkeypatch, fps):
    stub = types.ModuleType("cv2")
    stub.CAP_PROP_FRAME_WIDTH = 3
    stub.CAP_PROP_FRAME_HEIGHT = 4
    stub.CAP_PROP_FPS = 5

    class _Capture:
        def __init__(self, _path):
            pass

        def get(self, prop):
            return {3: 1920, 4: 1080, 5: fps}.get(prop, 0)

        def release(self):
            pass

    stub.VideoCapture = _Capture
    monkeypatch.setitem(sys.modules, "cv2", stub)


def _build(monkeypatch, fps=59.9401):
    _stub_cv2(monkeypatch, fps)
    monkeypatch.setattr(renderer, "FFMPEG_PATH", "ffmpeg")
    monkeypatch.setattr(
        renderer,
        "_h264_encoder_args",
        lambda crf=18, preset="veryfast", *, force_software=False: [
            "-c:v", "libx264", "-crf", str(crf), "-preset", preset, "-pix_fmt", "yuv420p",
        ],
    )
    monkeypatch.setenv("RELATIV_OPENING_IMPACT", "0")
    return renderer.build_ffmpeg_command("input.mp4", "output.mp4", 10.0, 42.6, 0)


def test_legacy_render_caps_high_fps_source_at_30(monkeypatch):
    monkeypatch.delenv("LEGACY_RENDER_FPS_MAX", raising=False)
    cmd = _build(monkeypatch, fps=59.9401)
    vf = cmd[cmd.index("-vf") + 1]
    assert "fps=30" in vf.split(",")


def test_legacy_render_uses_fast_default_encode_settings(monkeypatch):
    for key in ("LEGACY_RENDER_CRF", "LEGACY_RENDER_PRESET", "FFMPEG_PRESET"):
        monkeypatch.delenv(key, raising=False)
    cmd = _build(monkeypatch)
    assert cmd[cmd.index("-crf") + 1] == "18"
    assert cmd[cmd.index("-preset") + 1] == "veryfast"


def test_legacy_render_preserves_lower_fps_and_env_overrides(monkeypatch):
    monkeypatch.setenv("LEGACY_RENDER_FPS_MAX", "24")
    monkeypatch.setenv("LEGACY_RENDER_CRF", "22")
    monkeypatch.setenv("LEGACY_RENDER_PRESET", "ultrafast")
    cmd = _build(monkeypatch, fps=23.976)
    vf = cmd[cmd.index("-vf") + 1]
    assert "fps=23.976" in vf.split(",")
    assert cmd[cmd.index("-crf") + 1] == "22"
    assert cmd[cmd.index("-preset") + 1] == "ultrafast"


def test_legacy_render_ignores_invalid_env_values(monkeypatch):
    monkeypatch.setenv("LEGACY_RENDER_FPS_MAX", "not-a-number")
    monkeypatch.setenv("LEGACY_RENDER_CRF", "999")
    monkeypatch.setenv("LEGACY_RENDER_PRESET", "  ")
    monkeypatch.delenv("FFMPEG_PRESET", raising=False)
    cmd = _build(monkeypatch, fps=60.0)
    vf = cmd[cmd.index("-vf") + 1]
    assert "fps=30" in vf.split(",")
    assert cmd[cmd.index("-crf") + 1] == "18"
    assert cmd[cmd.index("-preset") + 1] == "veryfast"


@pytest.mark.parametrize("key, expected", [("LEGACY_RENDER_FPS_MAX", 30.0)])
def test_legacy_env_helpers_fall_back(monkeypatch, key, expected):
    monkeypatch.setenv(key, "0")
    assert renderer._legacy_render_fps_max() == expected
