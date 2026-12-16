"""
Tests for backend.utils.yt_dlp_bgutil — yt-dlp background download + proxy.

The actual live tests (hitting a real bgutil server) are skipped by default
because datacenter IPs are rate-limited by YouTube.  Run with
SKIP_BGUTIL_LIVE=0 to enable them.
"""
import os
import subprocess
from unittest.mock import MagicMock

import pytest


def test_default_no_proxy():
    """Without YT_PROXY, the default proxy string is empty."""
    from backend.utils import config
    assert config.YT_PROXY == "", f"default should be empty, got: {config.YT_PROXY!r}"


def test_proxy_env_read(monkeypatch):
    """YT_PROXY env var is picked up by the config module."""
    saved = os.environ.get("YT_PROXY")
    try:
        monkeypatch.setenv("YT_PROXY", "socks5://127.0.0.1:1080")
        import importlib
        from backend.utils import config
        importlib.reload(config)
        assert config.YT_PROXY == "socks5://127.0.0.1:1080"
    finally:
        if saved is not None:
            os.environ["YT_PROXY"] = saved


def test_ingestion_uses_verified_source_without_direct_downloader(monkeypatch, tmp_path):
    from backend.pipeline import ingestion
    from backend.utils import ytagent_downloader
    monkeypatch.setenv("PIPELINE_ROLE", "free")
    monkeypatch.setattr(ingestion, "TEMP_DIR", tmp_path)
    source = tmp_path / "original.mp4"
    source.write_bytes(b"verified")
    fetch = MagicMock(return_value={"path": str(source)})
    monkeypatch.setattr(ytagent_downloader, "download_high_quality_source", fetch)

    def run(cmd, **kwargs):
        assert cmd[0] in (ingestion.FFMPEG_PATH, ingestion.FFPROBE_PATH)
        return subprocess.CompletedProcess(cmd, 0, stdout="codec_type=audio")

    monkeypatch.setattr(subprocess, "run", run)
    result = ingestion.download_video("https://www.youtube.com/watch?v=jNQXAC9IVRw", "test_task")
    fetch.assert_called_once()
    assert result["video_path"] != str(source)
    assert source.read_bytes() == b"verified"


@pytest.mark.skipif(
    os.getenv("SKIP_BGUTIL_LIVE", "1") == "1",
    reason="Skips live bgutil HTTP test by default (host IP may be rate-limited). "
           "Set SKIP_BGUTIL_LIVE=0 to actually hit the local server.",
)
def test_live_bgutil_http_reachable():
    """If bgutil container is running locally, /ping should return JSON."""
    import httpx
    r = httpx.get("http://127.0.0.1:4416/ping", timeout=5)
    assert r.status_code == 200
    data = r.json()
    assert "version" in data
