import os
import json

import pytest

from backend.utils import ytagent_downloader as adapter


class _ProbeResult:
    def __init__(self, payload, returncode=0):
        self.returncode = returncode
        self.stdout = json.dumps(payload)
        self.stderr = ""


def test_only_direct_verified_methods_are_allowed():
    assert set(adapter.SAFE_METHOD_NAMES) == {
        "transcript_probe",
        "ytdlp_default",
        "ytdlp_jsless",
        "ytdlp_ios",
    }
    assert "socks5_farm" not in adapter.SAFE_METHOD_NAMES
    assert "cobalt_community" not in adapter.SAFE_METHOD_NAMES
    assert "github_actions_farm" not in adapter.SAFE_METHOD_NAMES


def test_probe_requires_high_quality_video_and_audio(monkeypatch, tmp_path):
    results = iter([
        _ProbeResult({"streams": [{"codec_type": "video", "width": 1920, "height": 1080, "codec_name": "h264"}]}),
        _ProbeResult({"streams": [{"codec_name": "aac"}]}),
    ])
    monkeypatch.setattr(adapter.subprocess, "run", lambda *args, **kwargs: next(results))

    meta = adapter._probe_video(tmp_path / "source.mp4")

    assert meta["width"] == 1920
    assert meta["height"] == 1080
    assert meta["audio_codec"] == "aac"


def test_probe_rejects_silent_video(monkeypatch, tmp_path):
    results = iter([
        _ProbeResult({"streams": [{"codec_type": "video", "width": 1920, "height": 1080, "codec_name": "h264"}]}),
        _ProbeResult({"streams": []}),
    ])
    monkeypatch.setattr(adapter.subprocess, "run", lambda *args, **kwargs: next(results))

    with pytest.raises(adapter.YtAgentError, match="no audio stream"):
        adapter._probe_video(tmp_path / "silent.mp4")


def test_probe_rejects_low_resolution_fallback(monkeypatch, tmp_path):
    results = iter([
        _ProbeResult({"streams": [{"codec_type": "video", "width": 640, "height": 360, "codec_name": "h264"}]}),
        _ProbeResult({"streams": [{"codec_name": "aac"}]}),
    ])
    monkeypatch.setattr(adapter.subprocess, "run", lambda *args, **kwargs: next(results))

    with pytest.raises(adapter.YtAgentError, match="minimum accepted quality"):
        adapter._probe_video(tmp_path / "low.mp4")


def test_cache_only_lookup_skips_invalid_media_without_removing_it(monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace

    video_id = "abcdefghijk"
    cached = tmp_path / f"{video_id}.mp4"
    cached.write_bytes(b"0" * 1_000_000)
    monkeypatch.setattr(adapter, "YTAGENT_ENABLED", True)
    monkeypatch.setattr(adapter, "_SOURCE_DIR", tmp_path)
    monkeypatch.setitem(sys.modules, "ytagent.utils.ids", SimpleNamespace(to_video_id=lambda url: video_id))

    def reject(path):
        raise adapter.YtAgentError("no audio")

    monkeypatch.setattr(adapter, "_probe_video", reject)
    assert adapter.get_cached_source(f"https://youtu.be/{video_id}") is None
    assert cached.exists()


def test_audio_range_uses_verified_source(monkeypatch, tmp_path):
    monkeypatch.setattr(adapter, "download_high_quality_source", lambda *a, **k: {"path": "verified.mp4"})
    audio = tmp_path / "test.m4a"

    def run(cmd, **kwargs):
        assert cmd[0] == adapter.FFMPEG_PATH
        assert cmd[cmd.index("-i") + 1] == "verified.mp4"
        assert cmd[cmd.index("-ss") + 1] == "3"
        assert cmd[cmd.index("-t") + 1] == "7"
        audio.write_bytes(b"x" * 2048)

    monkeypatch.setattr(adapter.subprocess, "run", run)
    adapter.download_audio("url", audio, 3, 10)
    assert audio.exists()


@pytest.mark.parametrize("suffix", [".part", ".tmp"])
def test_partial_source_is_never_served(monkeypatch, tmp_path, suffix):
    partial = tmp_path / ("abcdefghijk" + suffix)
    partial.write_bytes(b"0" * 1_000_000)
    monkeypatch.setattr(adapter, "_SOURCE_DIR", tmp_path)
    monkeypatch.setattr(adapter, "_probe_video", lambda _: pytest.fail("partial file was probed"))
    assert adapter._cached_source("abcdefghijk") is None


def test_cookie_opts_use_configured_jar(tmp_path, monkeypatch):
    from backend.utils import ytagent_downloader as yd

    jar = tmp_path / "cookies.txt"
    jar.write_text("# Netscape HTTP Cookie File\n")
    monkeypatch.setenv("COOKIES_PATH", str(jar))
    opts = yd._apply_cookie_opts({"no_cookies": True, "extractor_args": {"youtube": {"player_client": ["android_vr"]}}})
    assert "player_client" not in opts["extractor_args"]["youtube"]
    assert opts["cookiefile"].read() == jar.read_text()
    opts["cookiefile"].truncate(0)
    assert jar.read_text() == "# Netscape HTTP Cookie File\n"
    assert opts["no_cookies"] is False
    assert opts["nocheckcertificate"] is False
    assert opts["js_runtimes"] == {"node": {}}


def test_node_runtime_only_on_authenticated_method(tmp_path, monkeypatch):
    import yt_dlp
    from ytagent.methods import ytdlp_default, ytdlp_ios, ytdlp_jsless

    jar = tmp_path / "cookies.txt"
    jar.write_text("# Netscape HTTP Cookie File\n")
    monkeypatch.setenv("COOKIES_PATH", str(jar))
    opts = ytdlp_default.build_opts(player_client=["android_vr"], use_bgutil=False)
    with yt_dlp.YoutubeDL(opts) as ydl:
        assert ydl.params["js_runtimes"] == {"node": {}}
        assert "player_client" not in ydl.params["extractor_args"]["youtube"]
    for method in (ytdlp_jsless, ytdlp_ios):
        public = method.build_opts(use_bgutil=False)
        assert not public.get("cookiefile")
        assert "node" not in public.get("js_runtimes", {})


def test_cookie_opts_ignore_missing_jar(monkeypatch):
    from backend.utils import ytagent_downloader as yd

    monkeypatch.setenv("COOKIES_PATH", "/nonexistent/cookies.txt")
    opts = yd._apply_cookie_opts({"no_cookies": True})
    assert "cookiefile" not in opts
    assert opts["no_cookies"] is True
    assert "js_runtimes" not in opts


def test_unavailable_videos_are_not_sign_in_challenges():
    from backend.utils import ytagent_downloader as yd

    assert yd._is_video_unavailable("ERROR: [youtube] x: Video unavailable")
    assert yd._is_video_unavailable("This video is not available")
    assert not yd._is_youtube_blocked("ERROR: [youtube] x: Video unavailable")
    assert yd._is_youtube_blocked("Sign in to confirm you're not a bot")
    assert not yd._is_video_unavailable("Sign in to confirm you're not a bot")


def test_cookie_jar_status_missing(tmp_path, monkeypatch):
    from backend.utils import ytagent_downloader as yd

    monkeypatch.setenv("COOKIES_PATH", str(tmp_path / "nope.txt"))
    status = yd.cookie_jar_status()
    assert status == {"configured": False, "age_days": None, "stale": True}


def test_cookie_jar_status_fresh_and_stale(tmp_path, monkeypatch):
    from backend.utils import ytagent_downloader as yd

    jar = tmp_path / "cookies.txt"
    jar.write_text("# jar\n")
    monkeypatch.setenv("COOKIES_PATH", str(jar))
    monkeypatch.delenv("COOKIE_STALE_DAYS", raising=False)
    os.utime(jar, None)
    fresh = yd.cookie_jar_status()
    assert fresh["configured"] is True and fresh["stale"] is False and fresh["age_days"] < 1
    import time as _time
    week_ago = _time.time() - 8 * 86400
    os.utime(jar, (week_ago, week_ago))
    stale = yd.cookie_jar_status()
    assert stale["stale"] is True and stale["age_days"] > 7

def test_ytagent_retry_values_work_with_python_api(monkeypatch):
    from yt_dlp.utils import RetryManager
    import time
    pauses = []
    monkeypatch.setattr(time, "sleep", pauses.append)
    opts = {"retry_sleep_functions": {"http": "linear=5::30", "fragment": 2.0, "extractor": lambda n: n + 3}}
    adapter._normalize_retry_delays(opts)
    for delay in opts["retry_sleep_functions"].values():
        RetryManager.report_retry(Exception("temporary failure"), 1, 2, sleep_func=delay,
                                  info=lambda _: None, warn=lambda _: None)
    assert pauses == [1.0, 2.0, 3.0]
