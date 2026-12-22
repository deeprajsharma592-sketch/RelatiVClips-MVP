"""Exercise runtime encoder failures after the raw frame pipe has opened."""
import io
from types import SimpleNamespace

import numpy as np
import pytest

from framing import s9_render as render


@pytest.mark.parametrize("broken_pipe", [True, False])
def test_hardware_failure_replays_full_framing_and_subtitles(monkeypatch, tmp_path, broken_pipe):
    frames = [np.full((8, 8, 3), value, dtype=np.uint8) for value in (30, 120)]
    captures, processes = [], []

    class Capture:
        def __init__(self, _path):
            self.index = 0
            self.released = False
            captures.append(self)

        def isOpened(self):
            return True

        def get(self, key):
            return {render.cv2.CAP_PROP_FRAME_WIDTH: 8, render.cv2.CAP_PROP_FRAME_HEIGHT: 8,
                    render.cv2.CAP_PROP_FPS: 30, render.cv2.CAP_PROP_FRAME_COUNT: 2}[key]

        def read(self):
            if self.index == len(frames):
                return False, None
            frame = frames[self.index]
            self.index += 1
            return True, frame

        def release(self):
            self.released = True

    class Pipe(io.BytesIO):
        def write(self, data):
            if broken_pipe and len(processes) == 1:
                raise BrokenPipeError()
            return super().write(data)

        def close(self):
            self.payload = self.getvalue()
            super().close()

    def popen(cmd, **kwargs):
        hardware = cmd[cmd.index('-c:v') + 1] == 'h264_nvenc'
        if hardware:
            kwargs['stderr'].write(b'h264_nvenc OpenEncodeSessionEx failed: unsupported device')
        proc = SimpleNamespace(cmd=cmd, stdin=Pipe(), returncode=1 if hardware else 0,
                               wait=lambda **kw: None)
        processes.append(proc)
        return proc

    monkeypatch.setattr(render, '_BEST_H264_ENCODER', 'nvenc')
    monkeypatch.setattr(render.cv2, 'VideoCapture', Capture)
    monkeypatch.setattr(render.subprocess, 'Popen', popen)
    monkeypatch.setattr(render, 'get_binary_paths', lambda: {'ffmpeg': 'ffmpeg'})
    subtitles = tmp_path / 'captions.ass'
    subtitles.write_text('[Script Info]\n' + 'caption content\n' * 10)
    result = render.render_video(tmp_path / 'norm.mp4', [{'state': 'FIT_BLUR'}] * 2,
                                 tmp_path / 'out.mp4', {'output': {'width': 8, 'height': 8}},
                                 subtitle_path=subtitles)
    assert result['frames_rendered'] == 2
    assert len(processes) == len(captures) == 2
    assert all(c.released for c in captures)
    assert processes[1].cmd[processes[1].cmd.index('-c:v') + 1] == 'libx264'
    assert processes[0].cmd[processes[0].cmd.index('-vf') + 1] == processes[1].cmd[processes[1].cmd.index('-vf') + 1]
    assert processes[1].stdin.payload == b''.join(f.tobytes() for f in frames)
    assert render._BEST_H264_ENCODER == 'libx264'


def test_software_failure_is_not_retried(monkeypatch):
    calls = []

    def fail(*args, **kwargs):
        calls.append(kwargs)
        raise RuntimeError('software encoder failed')

    monkeypatch.setattr(render, '_render_video_attempt', fail)
    with pytest.raises(RuntimeError, match='software encoder failed'):
        render.render_video('in.mp4', [], 'out.mp4', {})
    assert len(calls) == 1


def test_forced_software_encoder_env(monkeypatch):
    monkeypatch.setenv("FFMPEG_ENCODER", "libx264")
    monkeypatch.setattr(render, "_BEST_H264_ENCODER", "nvenc")
    args = render._get_h264_encoder_args("ffmpeg")
    assert args[args.index("-c:v") + 1] == "libx264"


def test_nvenc_probe_uses_encoder_safe_frame_size(monkeypatch):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        if "-encoders" in cmd:
            return SimpleNamespace(stdout="Encoders:\n h264_nvenc\n", returncode=0)
        return SimpleNamespace(stdout="", returncode=0)

    monkeypatch.delenv("FFMPEG_ENCODER", raising=False)
    monkeypatch.setattr(render, "_BEST_H264_ENCODER", None)
    monkeypatch.setattr(render.subprocess, "run", run)
    args = render._get_h264_encoder_args("ffmpeg", crf=18, preset="veryfast")
    assert args[args.index("-c:v") + 1] == "h264_nvenc"
    probe = next(cmd for cmd in calls if "-i" in cmd)
    assert "s=256x256" in probe[probe.index("-i") + 1]
    assert probe[probe.index("-pix_fmt") + 1] == "yuv420p"
    assert probe[probe.index("-preset") + 1] == "p4"


def test_nvenc_probe_failure_falls_back_to_libx264(monkeypatch):
    def run(cmd, **kwargs):
        if "-encoders" in cmd:
            return SimpleNamespace(stdout="Encoders:\n h264_nvenc\n", returncode=0)
        return SimpleNamespace(stdout="", returncode=234)

    monkeypatch.delenv("FFMPEG_ENCODER", raising=False)
    monkeypatch.setattr(render, "_BEST_H264_ENCODER", None)
    monkeypatch.setattr(render.subprocess, "run", run)
    args = render._get_h264_encoder_args("ffmpeg", crf=18, preset="veryfast")
    assert args[args.index("-c:v") + 1] == "libx264"
    assert render._BEST_H264_ENCODER == "libx264"
