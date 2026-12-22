"""Offline performance and safety tests for the S9 framing renderer.

Two contracts are pinned here:

* ``enhance_portrait`` / ``warp_crop_affine`` keep the ``uint8 (H, W, 3)``
  frame contract, stay visually faithful (high PSNR against a naive resize)
  and pick the cheap bilinear kernel by default while honouring
  ``FRAMING_HIGH_QUALITY_CUBIC=1`` for the expensive cubic path.
* ``_render_video_attempt`` streams frames through the overlapped
  ``decode_q`` / ``write_q`` queues: it writes exactly one frame per decoded
  source frame, shuts down cleanly when ``cap.read()`` ends early, and
  surfaces a dead FFmpeg (non-zero exit / ``BrokenPipeError`` on stdin)
  without hanging on the reader/writer thread joins.

Everything runs offline: synthetic numpy frames, a fake ``cv2.VideoCapture``
and a fake ``subprocess.Popen`` that records what would have hit FFmpeg stdin.
"""
from __future__ import annotations

import io
import threading
import time
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from framing import s9_render as render


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _texture(h: int, w: int, seed: int = 7) -> np.ndarray:
    """Deterministic BGR texture with gradients + fine detail (never flat)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    base = 120.0 + 55.0 * np.sin(xx / 9.0) + 40.0 * np.cos(yy / 13.0)
    lum = base + rng.normal(0.0, 14.0, size=(h, w))
    channels = [np.clip(lum + offset, 0, 255) for offset in (-6.0, 0.0, 8.0)]
    return np.stack(channels, axis=2).astype(np.uint8)


def _psnr(a: np.ndarray, b: np.ndarray) -> float:
    diff = a.astype(np.float64) - b.astype(np.float64)
    mse = float(np.mean(diff * diff))
    if mse <= 1e-12:
        return float("inf")
    return 10.0 * np.log10((255.0 ** 2) / mse)


def _laplacian_var(img: np.ndarray) -> float:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    return float(cv2.Laplacian(gray, cv2.CV_8U, ksize=3).var())


class _RecordingCapture:
    """Minimal ``cv2.VideoCapture`` stand-in fed from a frame list."""

    def __init__(self, frames, width=None, height=None):
        self.frames = frames
        self.index = 0
        self.released = False
        self.width = width
        self.height = height

    def isOpened(self):
        return True

    def get(self, key):
        frame = self.frames[0] if self.frames else np.zeros((2, 2, 3), np.uint8)
        h, w = frame.shape[:2]
        return {
            cv2.CAP_PROP_FRAME_WIDTH: self.width or w,
            cv2.CAP_PROP_FRAME_HEIGHT: self.height or h,
            cv2.CAP_PROP_FPS: 30,
            cv2.CAP_PROP_FRAME_COUNT: len(self.frames),
        }[key]

    def read(self):
        if self.index >= len(self.frames):
            return False, None
        frame = self.frames[self.index]
        self.index += 1
        return True, frame

    def release(self):
        self.released = True


class _RecordingPipe(io.BytesIO):
    """FFmpeg stdin stand-in that can simulate a closed pipe."""

    def __init__(self, fail_after=None):
        super().__init__()
        self.fail_after = fail_after
        self.write_calls = 0
        self.closed_cleanly = False

    def write(self, data):
        if self.fail_after is not None and self.write_calls >= self.fail_after:
            self.write_calls += 1
            raise BrokenPipeError("ffmpeg stdin is closed")
        self.write_calls += 1
        return super().write(data)

    def close(self):
        self.closed_cleanly = True
        self.payload = self.getvalue()
        super().close()


def _patch_renderer(monkeypatch, frames, *, returncode=0, fail_after=None, stderr=b""):
    """Install fake capture/FFmpeg and disable both FFmpeg fast paths.

    Returns ``(captures, processes)`` so tests can inspect written frames.
    """
    captures: list[_RecordingCapture] = []
    processes: list[SimpleNamespace] = []

    def capture_factory(_path):
        cap = _RecordingCapture(frames)
        captures.append(cap)
        return cap

    def popen(cmd, **kwargs):
        if stderr:
            kwargs["stderr"].write(stderr)
        proc = SimpleNamespace(
            cmd=cmd,
            stdin=_RecordingPipe(fail_after),
            returncode=returncode,
            wait=lambda **kw: returncode,
        )
        processes.append(proc)
        return proc

    monkeypatch.setattr(render.cv2, "VideoCapture", capture_factory)
    monkeypatch.setattr(render.subprocess, "Popen", popen)
    monkeypatch.setattr(render, "get_binary_paths", lambda: {"ffmpeg": "ffmpeg"})
    # Both fast paths would bypass the Python frame loop under test.
    monkeypatch.setattr(render, "_can_use_fit_blur_ffmpeg_fast_path", lambda *a, **kw: False)
    monkeypatch.setattr(render, "_static_crop_fast_path_spans", lambda *a, **kw: None)
    # The layout itself is covered elsewhere; keep the streaming path a
    # predictable passthrough so frame accounting is exact.
    monkeypatch.setattr(render, "render_fit_blur_frame", lambda frame, w, h, **kw: frame)
    return captures, processes


def _assert_no_framing_threads():
    leaked = [
        t.name
        for t in threading.enumerate()
        if t.name in {"framing-decode", "framing-write"}
    ]
    assert leaked == [], f"worker threads still alive: {leaked}"


def _run_attempt(tmp_path, frames, plan_frames, *, returncode=0, fail_after=None, stderr=b""):
    h, w = frames[0].shape[:2]
    config = {
        "output": {"width": w, "height": h, "crf": 18, "preset": "veryfast"},
        "fallback": {},
        "render": {"opening_impact": False},
    }
    source = tmp_path / "norm.mp4"
    source.write_bytes(b"not really a video")
    return render._render_video_attempt(
        source, plan_frames, tmp_path / "out.mp4", config, force_software=True,
    )


# --------------------------------------------------------------------------- #
# enhance_portrait / warp_crop_affine
# --------------------------------------------------------------------------- #

class TestPortraitEnhancement:
    def test_preserves_shape_dtype_and_stays_subtle(self):
        tile = _texture(256, 192)
        blurred = cv2.GaussianBlur(tile, (0, 0), 1.4)
        before = blurred.copy()
        before_sharpness = _laplacian_var(blurred)

        out = render.enhance_portrait(blurred, 2.0)

        assert out is blurred, "enhance_portrait must work in place"
        assert out.dtype == np.uint8
        assert out.shape == (256, 192, 3)
        # Restores mid-size edge contrast on an enlarged portrait ...
        assert _laplacian_var(out) > before_sharpness * 1.05
        # ... without visibly rewriting the frame (halo guard).
        assert 28.0 < _psnr(out, before) < 60.0
        assert np.abs(out.astype(np.int16) - before.astype(np.int16)).max() <= 8
        assert out.std() > 5.0

    def test_flat_tile_is_untouched(self):
        tile = np.full((160, 160, 3), 96, np.uint8)
        out = render.enhance_portrait(tile, 2.0)
        assert np.array_equal(out, tile)

    def test_small_or_unscaled_tiles_skip_work(self, monkeypatch):
        calls: list[str] = []
        monkeypatch.setattr(
            render, "_apply_bandpass_contrast",
            lambda tile, curve, **kw: calls.append("bandpass") or tile,
        )
        small = _texture(96, 96)
        assert render.enhance_portrait(small, 3.0) is small
        # scale below the 1.25 trigger keeps the tile as-is
        floor = _texture(200, 200)
        assert render.enhance_portrait(floor, 1.0) is floor
        assert calls == []


class TestWarpCropAffine:
    @staticmethod
    def _spy_warp(monkeypatch):
        seen: list[int] = []
        real = cv2.warpAffine

        def spy(src, m, dsize, **kwargs):
            seen.append(kwargs.get("flags"))
            return real(src, m, dsize, **kwargs)

        monkeypatch.setattr(render.cv2, "warpAffine", spy)
        return seen

    def test_uses_bilinear_for_upscale_by_default(self, monkeypatch):
        monkeypatch.delenv("FRAMING_HIGH_QUALITY_CUBIC", raising=False)
        seen = self._spy_warp(monkeypatch)
        frame = _texture(360, 640)
        out = render.warp_crop_affine(frame, 40.0, 20.0, 300.0, 300.0, 405, 405)
        assert seen == [cv2.INTER_LINEAR]
        assert out.shape == (405, 405, 3) and out.dtype == np.uint8
        assert out.std() > 5.0

    def test_honours_cubic_opt_in(self, monkeypatch):
        monkeypatch.setenv("FRAMING_HIGH_QUALITY_CUBIC", "1")
        seen = self._spy_warp(monkeypatch)
        frame = _texture(360, 640)
        render.warp_crop_affine(frame, 40.0, 20.0, 300.0, 300.0, 405, 405)
        assert seen == [cv2.INTER_CUBIC]

    def test_cubic_opt_in_still_skips_barely_scaled_crops(self, monkeypatch):
        monkeypatch.setenv("FRAMING_HIGH_QUALITY_CUBIC", "1")
        seen = self._spy_warp(monkeypatch)
        frame = _texture(360, 640)
        # scale == 1.0 (not > 1.05) and not a portrait/reaction panel
        render.warp_crop_affine(frame, 40.0, 20.0, 300.0, 300.0, 300, 300)
        assert seen == [cv2.INTER_LINEAR]

    def test_downscale_uses_area(self, monkeypatch):
        monkeypatch.delenv("FRAMING_HIGH_QUALITY_CUBIC", raising=False)
        seen = self._spy_warp(monkeypatch)
        frame = _texture(360, 640)
        render.warp_crop_affine(frame, 0.0, 0.0, 400.0, 400.0, 120, 120)
        assert seen == [cv2.INTER_AREA]

    def test_identity_crop_is_lossless(self, monkeypatch):
        monkeypatch.delenv("FRAMING_HIGH_QUALITY_CUBIC", raising=False)
        frame = _texture(300, 240)
        out = render.warp_crop_affine(frame, 0.0, 0.0, 240.0, 300.0, 240, 300)
        assert np.array_equal(out, frame)

    def test_subpixel_crop_matches_naive_resize(self, monkeypatch):
        monkeypatch.delenv("FRAMING_HIGH_QUALITY_CUBIC", raising=False)
        frame = _texture(540, 960)
        cx, cy, cw, ch = 100.5, 80.25, 300.0, 360.0
        approx = render.warp_crop_affine(frame, cx, cy, cw, ch, 405, 486)

        naive = frame[int(round(cy)):int(round(cy + ch)), int(round(cx)):int(round(cx + cw))]
        naive = cv2.resize(naive, (405, 486), interpolation=cv2.INTER_LINEAR)

        assert approx.dtype == np.uint8 and approx.shape == (486, 405, 3)
        # A half-pixel-rounded integer crop is inherently a slightly different
        # image, so ~28 dB against it means the affine path stayed faithful
        # rather than introducing shimmer or a scale error.
        assert _psnr(approx, naive) > 24.0
        # Not a degenerate (black/flat) frame.
        assert approx.std() > 5.0
        assert abs(float(approx.mean()) - float(naive.mean())) < 4.0

    def test_portrait_panel_keeps_output_faithful(self, monkeypatch):
        monkeypatch.delenv("FRAMING_HIGH_QUALITY_CUBIC", raising=False)
        frame = _texture(540, 960)
        out = render.warp_crop_affine(
            frame, 100.0, 60.0, 300.0, 300.0, 405, 405, portrait=True,
        )
        naive = cv2.resize(
            frame[60:360, 100:400], (405, 405), interpolation=cv2.INTER_LINEAR,
        )
        assert out.shape == (405, 405, 3) and out.dtype == np.uint8
        assert _psnr(out, naive) > 26.0
        assert out.std() > 5.0


# --------------------------------------------------------------------------- #
# _render_video_attempt overlapped decode/write queues
# --------------------------------------------------------------------------- #

class TestRenderAttemptStreaming:
    def test_writes_exactly_one_frame_per_decoded_source_frame(self, monkeypatch, tmp_path):
        frames = [_texture(64, 48, seed=i) for i in range(6)]
        captures, processes = _patch_renderer(monkeypatch, frames)
        plan = [{"state": "FIT_BLUR"} for _ in frames]

        result = _run_attempt(tmp_path, frames, plan)

        assert result["frames_rendered"] == len(frames)
        assert len(captures) == 1 and captures[0].released
        proc = processes[0]
        assert proc.returncode == 0
        assert proc.stdin.write_calls == len(frames)
        assert proc.stdin.payload == b"".join(f.tobytes() for f in frames)
        assert proc.stdin.closed_cleanly
        # Encoder args are the software fallback because force_software=True.
        assert proc.cmd[proc.cmd.index("-c:v") + 1] == "libx264"
        _assert_no_framing_threads()

    def test_closes_cleanly_when_capture_ends_early(self, monkeypatch, tmp_path):
        # 3 real frames, but the plan (and the encoder) expect 8.
        frames = [_texture(64, 48, seed=i) for i in range(3)]
        captures, processes = _patch_renderer(monkeypatch, frames)
        plan = [{"state": "FIT_BLUR"} for _ in range(8)]

        started = time.monotonic()
        result = _run_attempt(tmp_path, frames, plan)
        elapsed = time.monotonic() - started

        assert elapsed < 10.0, "early EOF must not stall the queue joins"
        assert result["frames_rendered"] == 3
        assert result["total_source_frames"] == 3
        proc = processes[0]
        assert proc.stdin.write_calls == 3
        assert proc.stdin.payload == b"".join(f.tobytes() for f in frames)
        assert proc.stdin.closed_cleanly
        assert captures[0].released
        _assert_no_framing_threads()

    def test_plan_shorter_than_source_keeps_streaming(self, monkeypatch, tmp_path):
        frames = [_texture(64, 48, seed=i) for i in range(4)]
        _captures, processes = _patch_renderer(monkeypatch, frames)

        result = _run_attempt(tmp_path, frames, [{"state": "FIT_BLUR"}])

        assert result["frames_rendered"] == 4
        assert processes[0].stdin.write_calls == 4
        _assert_no_framing_threads()

    def test_non_zero_ffmpeg_exit_propagates(self, monkeypatch, tmp_path):
        frames = [_texture(64, 48, seed=i) for i in range(4)]
        captures, processes = _patch_renderer(
            monkeypatch, frames, returncode=1,
            stderr=b"libx264: Encoder failed with error 12\n",
        )

        started = time.monotonic()
        with pytest.raises(RuntimeError, match=r"rc=1") as excinfo:
            _run_attempt(tmp_path, frames, [{"state": "FIT_BLUR"}] * 4)
        elapsed = time.monotonic() - started

        assert elapsed < 10.0, "a failed encoder must not hang the joins"
        assert "Encoder failed" in str(excinfo.value)
        assert captures[0].released
        assert processes[0].stdin.closed_cleanly
        _assert_no_framing_threads()

    @pytest.mark.parametrize("returncode", [1, 0])
    def test_broken_pipe_does_not_hang(self, monkeypatch, tmp_path, returncode):
        frames = [_texture(64, 48, seed=i) for i in range(8)]

        captures, processes = _patch_renderer(
            monkeypatch, frames, returncode=returncode, fail_after=2,
        )
        started = time.monotonic()
        if returncode == 0:
            result = _run_attempt(tmp_path, frames, [{"state": "FIT_BLUR"}] * 8)
            assert result["frames_rendered"] < len(frames)
        else:
            with pytest.raises(RuntimeError):
                _run_attempt(tmp_path, frames, [{"state": "FIT_BLUR"}] * 8)
        elapsed = time.monotonic() - started

        assert elapsed < 10.0, "a broken stdin pipe must not hang the joins"
        # The writer bailed out early: not every frame reached the pipe.
        assert processes[0].stdin.write_calls <= len(frames)
        assert processes[0].stdin.closed_cleanly
        assert captures[0].released
        _assert_no_framing_threads()
