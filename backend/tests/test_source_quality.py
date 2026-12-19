"""Exercise the actual yt-dlp format selector without a network request."""
import subprocess

import pytest

from backend.pipeline import cache
from backend.utils import ytagent_downloader as adapter


def video(height, ext="mp4", dynamic_range="SDR"):
    return dict(format_id=str(height), url="https://example.invalid/v", height=height,
                width=round(height*16/9), ext=ext, acodec="none", protocol="https",
                vcodec="av01" if ext == "mp4" else "vp9", dynamic_range=dynamic_range)


@pytest.mark.parametrize("window", [True, False])
@pytest.mark.parametrize("ceiling,streams,expected", [
    (2160, [video(2158), video(1438), video(1080)], 2158),
    (2160, [video(2160, "webm"), video(1440)], 2160),
    (2160, [video(1438, "webm"), video(1080)], 1438),
    (2160, [video(1080), video(2160, dynamic_range="HDR10")], 1080),
    (2160, [video(1080), video(4320)], 1080),
    (2160, [video(720)], 720),
    (2160, [video(1080, "webm"), video(720)], 1080),
    (1440, [video(1440), video(2160)], 1440),
    (1080, [video(1080), video(1440), video(2160)], 1080),
    (2160, [video(480)], None),
])
def test_selector_uses_highest_compatible_tier(window, ceiling, streams, expected):
    ytdlp = pytest.importorskip("yt_dlp")
    audio = dict(format_id="audio", url="https://example.invalid/a", ext="m4a",
                 acodec="mp4a", vcodec="none", protocol="https")
    with ytdlp.YoutubeDL({"quiet": True}) as dl:
        selector = dl.build_format_selector(adapter._video_format(ceiling, 720, window=window))
        matches = dl._select_formats([audio, *streams], selector)
    if expected is None:
        assert not matches
    else:
        assert matches[0]["height"] == expected
        assert matches[0]["acodec"] == "mp4a"


def test_video_cache_uses_quality_profile(monkeypatch):
    def paths():
        return cache.result_cache_path("url"), cache.segment_cache_path("url", 1, 2)
    previous = paths()
    monkeypatch.setattr(cache, "SOURCE_PROFILE", "changed")
    assert all(a != b for a, b in zip(previous, paths()))
    assert adapter._format_key(adapter._video_format(1080, 720)) != adapter._format_key(adapter._video_format(2160, 720))


@pytest.mark.parametrize("av1", [True, False])
def test_slice_retry_is_local_and_only_for_av1(monkeypatch, av1):
    calls = []
    def run(cmd, **kwargs):
        calls.append((cmd, kwargs["timeout"]))
        return subprocess.CompletedProcess(cmd, 1, stderr=b"[av1 @ 0] Failed to get pixel format" if av1 else b"bad input")
    monkeypatch.setattr(subprocess, "run", run)
    command = ["ffmpeg", "-ss", "1", "-i", "test.mp4", "-c:v", "libx264", "out.mp4"]
    adapter.run_video_slice(command, timeout=60)
    assert len(calls) == 1 + av1
    if av1:
        assert calls[1][0] == command[:3] + ["-c:v", "libaom-av1"] + command[3:]
        assert 0 < calls[1][1] <= 60
