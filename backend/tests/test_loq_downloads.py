import importlib.util
import subprocess
import threading

_REAL_SUBPROCESS_RUN = subprocess.run
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests
from fastapi.testclient import TestClient

from backend.pipeline import surgical, transcript_fetcher
from backend.utils import residential_downloader as loq, ytagent_downloader


URL = "https://youtu.be/abcdefghijk?t=3"
CANONICAL = "https://www.youtube.com/watch?v=abcdefghijk"
HEADERS = {"X-RelatiV-Proxy-Token": "test-token"}
BACKEND = Path(__file__).resolve().parents[1]


def forbidden(*args, **kwargs):
    pytest.fail("Unexpected network, subprocess, or local downloader call")


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("PIPELINE_ROLE", "premium")
    monkeypatch.setattr(loq, "BASE_URL", "https://loq.invalid/residential")
    monkeypatch.setattr(loq, "RESIDENTIAL_DOWNLOAD_TOKEN", "test-token")
    monkeypatch.setattr(loq, "RESIDENTIAL_DOWNLOAD_TIMEOUT", 45)
    monkeypatch.setattr(surgical, "TEMP_DIR", tmp_path)
    monkeypatch.setattr(transcript_fetcher, "TEMP_DIR", tmp_path)
    monkeypatch.setattr(requests.Session, "request", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(ytagent_downloader, "download_segment", forbidden)
    monkeypatch.setattr(ytagent_downloader, "download_high_quality_source", forbidden)
    monkeypatch.setattr(ytagent_downloader, "get_cached_source", forbidden)
    monkeypatch.setattr(transcript_fetcher, "_try_innertube_transcript", forbidden)


def media_response(status=200):
    response = MagicMock(status_code=status, headers={"Content-Type": "video/mp4"})
    response.__enter__.return_value = response
    response.iter_content.return_value = [b"video"]
    return response


def fake_ffmpeg(command, **kwargs):
    assert command[0] == loq.FFMPEG_PATH
    assert Path(command[command.index("-i") + 1]).read_bytes() == b"video"
    assert kwargs["timeout"] <= 300
    if command[-1].endswith(".wav"):
        assert command[command.index("-ar") + 1] == "16000"
        assert command[command.index("-ac") + 1] == "1"
    Path(command[-1]).write_bytes(b"a" * 2048)
    return subprocess.CompletedProcess(command, 0)


@pytest.mark.parametrize("failure", [None, "timeout", "missing_url", "missing_token", "busy"])
def test_premium_only_uses_loq(monkeypatch, tmp_path, failure):
    http = MagicMock(return_value=media_response(429 if failure == "busy" else 200))
    if failure == "busy":
        http.return_value.headers["Retry-After"] = "60"
    monkeypatch.setattr(requests, "get", http)
    if failure == "timeout":
        http.side_effect = requests.Timeout()
    elif failure == "missing_url":
        monkeypatch.setattr(loq, "BASE_URL", "")
    elif failure == "missing_token":
        monkeypatch.setattr(loq, "RESIDENTIAL_DOWNLOAD_TOKEN", "")
    if not failure:
        monkeypatch.setattr(subprocess, "run", fake_ffmpeg)
    messages = []
    assert transcript_fetcher._try_ytdlp_transcript(URL, "task", messages.append) is None
    audio = transcript_fetcher._download_audio(URL, "task", messages.append)
    assert bool(audio) == (not failure)
    for download, key in (
        (surgical.surgical_download_youtube, "audio_path"),
        (surgical.surgical_download_video_youtube, "video_path"),
    ):
        callback = MagicMock()
        result, = download(URL, [{"start": 2, "end": 20}], "task", messages.append, callback)
        callback.assert_called_once_with(0, 1, not failure)
        if failure:
            assert result[key] is None
            assert (result["source_start"], result["source_end"]) == (2, 20)
        else:
            assert Path(result[key]).is_file()
            assert result["source_start"] == 0
            assert result["source_end"] == 20 + surgical.SURGICAL_BUFFER_SECONDS
    assert http.call_count == (0 if failure in {"missing_url", "missing_token"} else 3)
    for index, call in enumerate(http.call_args_list):
        assert call.args == ("https://loq.invalid/residential/download",)
        assert call.kwargs["headers"]["X-RelatiV-Proxy-Token"] == "test-token"
        assert call.kwargs["timeout"] == (5, 45)
        assert not call.kwargs["allow_redirects"]
        params = call.kwargs["params"]
        assert params["url"] == URL
        assert params.get("format_spec") == (loq.AUDIO_FORMAT if index < 2 else None)
        if index:
            assert float(params["start"]) == 0
            assert float(params["end"]) == 20 + surgical.SURGICAL_BUFFER_SECONDS
    assert len(list(tmp_path.iterdir())) == (0 if failure else 3)


@pytest.mark.parametrize("status", [408, 429, 502, 503, 504])
def test_transient_status_retries_with_remaining_budget(monkeypatch, tmp_path, status):
    temporary = media_response(status)
    temporary.headers["Retry-After"] = "5"
    http = MagicMock(side_effect=[temporary, media_response()])
    monkeypatch.setattr(requests, "get", http)
    clock = MagicMock()
    clock.monotonic.side_effect = [0, 2, 2, 7, 8, 9] if status == 503 else [0, 2, 7, 8, 9]
    clock.sleep.side_effect = lambda delay: temporary.__exit__.assert_called_once()
    monkeypatch.setattr(loq, "time", clock)
    target = tmp_path / "media.mp4"
    assert loq.download_video(URL, str(target), 1, 3, loq.AUDIO_FORMAT) == str(target)
    clock.sleep.assert_called_once_with(5)
    first, second = http.call_args_list
    assert second.kwargs == {**first.kwargs, "timeout": (5, 38)}
    assert not second.kwargs["allow_redirects"]
    assert target.read_bytes() == b"video"
    assert list(tmp_path.iterdir()) == [target]


def test_retries_are_bounded_and_honor_http_date(monkeypatch, tmp_path):
    busy = media_response(429)
    busy.headers["Retry-After"] = "Thu, 01 Jan 1970 00:01:05 GMT"
    unavailable = media_response(502)
    unavailable.headers["Retry-After"] = "invalid"
    http = MagicMock(side_effect=[busy, unavailable, media_response(504)])
    monkeypatch.setattr(requests, "get", http)
    clock = MagicMock()
    clock.time.return_value = 60
    clock.monotonic.return_value = 0
    monkeypatch.setattr(loq, "time", clock)
    with pytest.raises(RuntimeError, match="HTTP 504"):
        loq.download_video(URL, str(tmp_path / "media.mp4"))
    assert [call.args for call in clock.sleep.call_args_list] == [(5,), (2,)]
    assert http.call_count == 3
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("status", [301, 307, 400, 401, 403, 404, 422, 503])
def test_permanent_failures_do_not_retry(monkeypatch, tmp_path, status):
    response = media_response(status)
    response.headers["Retry-After"] = "1"
    response.iter_content.return_value = [b'{"detail":"Residential downloader ', b'token not configured"}']
    http = MagicMock(return_value=response)
    monkeypatch.setattr(requests, "get", http)
    monkeypatch.setattr(loq, "time", MagicMock(monotonic=lambda: 0, sleep=forbidden))
    with pytest.raises(RuntimeError, match=f"HTTP {status}"):
        loq.download_video(URL, str(tmp_path / "media.mp4"))
    http.assert_called_once()
    assert not http.call_args.kwargs["allow_redirects"]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("times", [[0, 43, 45], [0, 42, 43, 44, 45]])
def test_retry_cannot_outlive_original_deadline(monkeypatch, tmp_path, times):
    http = MagicMock(side_effect=[media_response(429), media_response()])
    monkeypatch.setattr(requests, "get", http)
    clock = MagicMock()
    clock.monotonic.side_effect = times
    monkeypatch.setattr(loq, "time", clock)
    target = tmp_path / "old.mp4"
    target.write_bytes(b"old")
    with pytest.raises(RuntimeError, match="timed out"):
        loq.download_video(URL, str(target))
    clock.sleep.assert_called_once_with(1)
    assert http.call_count == (1 if len(times) == 3 else 2)
    assert target.read_bytes() == b"old"
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("failure", ["empty", "short", "html", "interrupt", "redirect"])
def test_failed_stream_does_not_publish_partial_file(monkeypatch, tmp_path, failure):
    response = media_response(302 if failure == "redirect" else 200)
    if failure == "empty":
        response.iter_content.return_value = []
    elif failure == "short":
        response.headers["Content-Length"] = "1024"
    elif failure == "html":
        response.headers["Content-Type"] = "text/html"
    elif failure == "interrupt":
        def interrupt():
            yield b"partial"
            raise requests.ConnectionError()
        response.iter_content.return_value = interrupt()
    monkeypatch.setattr(requests, "get", MagicMock(return_value=response))
    target = tmp_path / "old.mp4"
    target.write_bytes(b"old")
    with pytest.raises(RuntimeError, match="LOQ"):
        loq.download_video(URL, str(target))
    assert target.read_bytes() == b"old"
    assert list(tmp_path.iterdir()) == [target]


def test_stream_deadline_and_configuration_cap(monkeypatch, tmp_path):
    monkeypatch.setattr(loq, "RESIDENTIAL_DOWNLOAD_TIMEOUT", 100000)
    response = media_response()
    response.iter_content.return_value = [b"first", b"late"]
    http = MagicMock(return_value=response)
    monkeypatch.setattr(requests, "get", http)
    monkeypatch.setattr(loq, "time", MagicMock(monotonic=MagicMock(side_effect=[0, 100, 901])))
    with pytest.raises(RuntimeError, match="timed out"):
        loq.download_video(URL, str(tmp_path / "media.mp4"))
    assert http.call_args.kwargs["timeout"] == (5, 900)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("method", ["cache", "ytdlp_jsless"])
def test_free_audio_prefers_ytagent_with_cookies(monkeypatch, tmp_path, method):
    monkeypatch.setenv("PIPELINE_ROLE", "free")
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    fetch = MagicMock(return_value={"path": str(source), "method": method})
    monkeypatch.setattr(ytagent_downloader, "download_high_quality_source", fetch)

    def extract(command, **kwargs):
        assert command[0] == transcript_fetcher.FFMPEG_PATH
        assert command[command.index("-i") + 1] == str(source)
        Path(command[-1]).write_bytes(b"a" * 2048)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", extract)
    assert transcript_fetcher._download_audio(URL, "task", print) == str(tmp_path / "task_audio.wav")
    fetch.assert_called_once()


def test_free_stays_local_even_with_residential_config(monkeypatch):
    monkeypatch.setenv("PIPELINE_ROLE", "free")
    monkeypatch.setattr(loq, "download_video", forbidden)
    monkeypatch.setattr(loq, "download_audio", forbidden)
    monkeypatch.setattr(ytagent_downloader, "download_high_quality_source", MagicMock(side_effect=RuntimeError()))
    assert transcript_fetcher._download_audio(URL, "task", lambda message: None) is None
    assert not loq.is_configured()

    def local_segment(url, path, **kwargs):
        path.write_bytes(b"local")
        return {"width": 1280, "height": 720}

    monkeypatch.setattr(ytagent_downloader, "download_segment", local_segment)
    result, = surgical.surgical_download_video_youtube(URL, [{"start": 10, "end": 15}], "task")
    assert Path(result["video_path"]).read_bytes() == b"local"


def test_legacy_prefers_ytagent_then_residential(monkeypatch):
    monkeypatch.delenv("PIPELINE_ROLE")
    local = MagicMock(side_effect=RuntimeError())
    monkeypatch.setattr(ytagent_downloader, "download_segment", local)
    http = MagicMock(return_value=media_response())
    monkeypatch.setattr(requests, "get", http)
    result, = surgical.surgical_download_video_youtube(URL, [{"start": 10, "end": 15}], "task")
    local.assert_called_once()
    http.assert_called_once()
    assert Path(result["video_path"]).read_bytes() == b"video"


@pytest.fixture
def server(monkeypatch, tmp_path):
    monkeypatch.setenv("RESIDENTIAL_DOWNLOAD_TOKEN", "test-token")
    monkeypatch.setenv("RESIDENTIAL_MAX_DOWNLOADS", "1")
    monkeypatch.setenv("TEMP", str(tmp_path))
    spec = importlib.util.spec_from_file_location("loq_service", BACKEND / "ytdlp-server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "_YTAGENT_AVAILABLE", False)
    return module


def test_standalone_windows_service_matches_loopback_service():
    assert (BACKEND / "ytdlp-server.py").read_bytes() == (BACKEND / "ytdlp-server-windows.py").read_bytes()


@pytest.mark.parametrize("method,path", [("GET", "/health"), ("GET", "/preview"), ("GET", "/download"), ("POST", "/segment")])
def test_service_fails_closed_without_auth(server, monkeypatch, method, path):
    with TestClient(server.app) as client:
        params = {"url": URL, "start": 1, "end": 2}
        assert client.request(method, path, params=params).status_code == 401
        monkeypatch.setattr(server, "PROXY_TOKEN", "")
        assert client.request(method, path, params=params, headers=HEADERS).status_code == 503


@pytest.mark.parametrize("params", [
    {"url": "http://127.0.0.1/x"}, {"url": "https://youtu.be.evil.invalid/abcdefghijk"},
    {"url": "https://evil@youtube.com/watch?v=abcdefghijk"}, {"url": "https://youtube.com:8443/watch?v=abcdefghijk"},
    {"url": "https://youtube.com/redirect?q=http://localhost"}, {"url": CANONICAL + "&v=abcdefghijk"},
    {"url": "https://youtube.com/playlist?list=123"}, {"url": "https://youtu.be/abc"},
    {"start": -1}, {"end": "inf"}, {"start": "nan"}, {"end": 1}, {"format_spec": "--exec"},
])
def test_rejects_invalid_downloads_before_fetch(server, params):
    query = {"url": URL, "start": 1, "end": 5, **params}
    with TestClient(server.app, headers=HEADERS) as client:
        assert client.get("/download", params=query).status_code in {400, 422}
        assert client.post("/segment", params=query).status_code in {400, 422}


@pytest.mark.parametrize("audio", [True, False])
def test_cold_request_fetches_verified_source_then_slices(server, monkeypatch, tmp_path, audio):
    source = tmp_path / "verified.mp4"
    source.write_bytes(b"original")
    fetch = MagicMock(return_value={"path": str(source)})
    monkeypatch.setattr(server, "_YTAGENT_AVAILABLE", True)
    monkeypatch.setattr(server, "get_cached_source", lambda _: None, raising=False)
    monkeypatch.setattr(server, "download_high_quality_source", fetch, raising=False)

    def run(command, **kwargs):
        assert command[0] == server.FFMPEG_CMD
        assert command[command.index("-i") + 1] == str(source)
        assert float(command[command.index("-t") + 1]) == 23.5
        Path(command[-1]).write_bytes(b"a" * 2048)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", run)
    params = {"url": URL, "start": 0, "end": 23.5}
    if audio:
        params["format_spec"] = loq.AUDIO_FORMAT
    with TestClient(server.app, headers=HEADERS) as client:
        response = client.get("/download", params=params)
        assert response.status_code == 200 and len(response.content) == 2048
    fetch.assert_called_once_with(CANONICAL)
    assert list(tmp_path.iterdir()) == [source]


def test_long_window_uses_full_source(server, monkeypatch, tmp_path):
    source = tmp_path / "verified.mp4"
    source.write_bytes(b"original")
    full = MagicMock(return_value={"path": str(source)})
    window = MagicMock(side_effect=AssertionError("long window must not fetch a window"))
    monkeypatch.setattr(server, "_YTAGENT_AVAILABLE", True)
    monkeypatch.setattr(server, "get_cached_source", lambda _: None, raising=False)
    monkeypatch.setattr(server, "download_high_quality_source", full, raising=False)
    monkeypatch.setattr(server, "download_window_source", window, raising=False)

    def run(command, **kwargs):
        Path(command[-1]).write_bytes(b"a" * 2048)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", run)
    with TestClient(server.app, headers=HEADERS) as client:
        response = client.get(
            "/download", params={"url": URL, "start": 10, "end": 1000, "window": 1},
        )
        assert response.status_code == 200
    window.assert_not_called()
    full.assert_called_once_with(CANONICAL)


def test_service_fails_closed_without_ytagent(server, tmp_path):
    with TestClient(server.app, headers=HEADERS) as client:
        assert client.get("/download", params={"url": URL}).status_code == 502
    assert not list(tmp_path.iterdir())


def test_cached_audio_skips_network_and_keeps_source(server, monkeypatch, tmp_path):
    source = tmp_path / "verified.mp4"
    source.write_bytes(b"original")
    monkeypatch.setattr(server, "_YTAGENT_AVAILABLE", True)
    monkeypatch.setattr(server, "get_cached_source", lambda url: source, raising=False)

    def extract(command, **kwargs):
        assert command[0] == server.FFMPEG_CMD
        assert command[command.index("-i") + 1] == str(source)
        assert "-vn" in command
        Path(command[-1]).write_bytes(b"audio")

    monkeypatch.setattr(subprocess, "run", extract)
    with TestClient(server.app, headers=HEADERS) as client:
        response = client.get("/download", params={"url": URL, "format_spec": loq.AUDIO_FORMAT})
        assert response.status_code == 200 and response.content == b"audio"
    assert list(tmp_path.iterdir()) == [source]


def test_cached_video_section_uses_local_slice_without_deleting_source(server, monkeypatch, tmp_path):
    source = tmp_path / "verified.mp4"
    source.write_bytes(b"original")
    monkeypatch.setattr(server, "_YTAGENT_AVAILABLE", True)
    cache = MagicMock(return_value=source)
    monkeypatch.setattr(server, "get_cached_source", cache, raising=False)

    def slice_video(command, **kwargs):
        assert command[0] == server.FFMPEG_CMD
        assert command[command.index("-i") + 1] == str(source)
        assert command[command.index("-t") + 1] == "2.500"
        Path(command[-1]).write_bytes(b"v" * 2048)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", slice_video)
    with TestClient(server.app, headers=HEADERS) as client:
        params = {"url": "https://m.youtube.com/shorts/abcdefghijk", "start": 4, "end": 6.5}
        response = client.post("/segment", params=params)
        assert response.status_code == 200 and response.content == b"v" * 2048
    cache.assert_called_once_with(CANONICAL)
    assert list(tmp_path.iterdir()) == [source]


def test_service_busy_health_and_timeout_recovery(server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "_YTAGENT_AVAILABLE", True)
    monkeypatch.setattr(server, "get_cached_source", lambda _: tmp_path / "source.mp4", raising=False)
    started = threading.Event()
    finish = threading.Event()

    def slow(command, **kwargs):
        started.set()
        assert finish.wait(timeout=5)
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", slow)
    params = {"url": URL, "start": 1, "end": 3}
    with TestClient(server.app, headers=HEADERS) as client, ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(client.post, "/segment", params=params)
        try:
            assert started.wait(timeout=3)
            assert client.get("/health").status_code == 200
            assert client.get("/download", params=params).status_code == 429
        finally:
            finish.set()
        assert pending.result(timeout=3).status_code == 504
        assert client.post("/segment", params=params).status_code == 504
    assert not list(tmp_path.iterdir())


def test_agent_failure_never_invokes_cli(server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "_YTAGENT_AVAILABLE", True)
    monkeypatch.setattr(server, "get_cached_source", lambda _: None, raising=False)
    fetch = MagicMock(side_effect=RuntimeError("private source details"))
    monkeypatch.setattr(server, "download_high_quality_source", fetch, raising=False)
    with TestClient(server.app, headers=HEADERS) as client:
        response = client.post("/segment", params={"url": URL, "start": 1, "end": 2})
        assert response.status_code == 502
        assert "private source details" not in response.text
    fetch.assert_called_once_with(CANONICAL)
    assert not list(tmp_path.iterdir())


def test_router_video_calls_match_segment_signature():
    import ast
    import inspect

    router = ast.parse((BACKEND / "routers/youtube_router.py").read_text())
    calls = [n for n in ast.walk(router) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute)
             and n.func.attr == "surgical_download_video_youtube"]
    assert calls
    for call in calls:
        inspect.signature(surgical.surgical_download_video_youtube).bind(
            *call.args, **{kw.arg: kw.value for kw in call.keywords}
        )


def test_private_render_slice_cache_exact_bytes_only(server, monkeypatch, tmp_path):
    from backend.services import loq_segments
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(server, "PORT", 8766)
    monkeypatch.setattr(server, "_YTAGENT_AVAILABLE", True)
    monkeypatch.setattr(server, "get_cached_source", lambda _: tmp_path / "verified.mp4", raising=False)

    def encode(command, **kwargs):
        assert command[command.index("-preset") + 1] == "veryfast"
        assert command[command.index("-crf") + 1] == "18"
        Path(command[-1]).write_bytes(b"frame" * 500)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", encode)
    with TestClient(server.app, headers=HEADERS) as client:
        response = client.get("/download", params={"url": URL, "start": 1, "end": 3})
        assert response.status_code == 200
        assert int(response.headers["X-Relativ-Prepare-Ms"]) >= 0
    import hashlib
    key = hashlib.sha256(response.content).hexdigest()
    dest = tmp_path / "local.mp4"
    assert not loq_segments.reuse("../invalid", dest)
    assert loq_segments.reuse(key, dest)
    assert dest.read_bytes() == response.content
    dest.write_bytes(b"corrupted")
    dest.unlink()
    assert not loq_segments.reuse(key, dest)
    assert not dest.exists()
    monkeypatch.setattr(loq_segments, "TTL_SECONDS", -1)
    loq_segments._expire(loq_segments._root() / (key + ".mp4"))
    assert not list(loq_segments._root().glob("*.mp4"))


def test_sign_in_challenge_reaches_worker_without_retry(server, monkeypatch):
    monkeypatch.setattr(server, "_ytagent_source", MagicMock(side_effect=loq.YouTubeSignInRequired()))
    with TestClient(server.app, headers=HEADERS) as client:
        response = client.get("/download", params={"url": URL})
    assert response.status_code == 422
    blocked = media_response(422)
    blocked.headers = response.headers
    http = MagicMock(return_value=blocked)
    monkeypatch.setattr(requests, "get", http)
    with pytest.raises(loq.YouTubeSignInRequired, match="^YOUTUBE_AUTH_EXPIRED"):
        transcript_fetcher._download_audio(URL, "blocked", lambda _: None)
    http.assert_called_once()


@pytest.mark.parametrize("reason,kind,code", [
    ("HTTP Error 403: Forbidden; transcript_probe: Video unavailable; Requested format is not available",
     loq.YouTubeMediaUnavailable, "youtube_media_forbidden"),
    ("Requested format is not available", loq.YouTubeMediaUnavailable, "youtube_format_unavailable"),
    ("Video unavailable", loq.VideoUnavailable, "video_unavailable"),
    ("HTTP Error 403; Sign in to confirm you're not a bot", loq.YouTubeSignInRequired, "youtube_sign_in"),
])
def test_ytagent_failure_round_trip(server, monkeypatch, reason, kind, code):
    def fail(*args, **kwargs):
        ytagent_downloader._raise_source_failure(reason)
    monkeypatch.setattr(server, "_ytagent_source", fail)
    with TestClient(server.app, headers=HEADERS) as client:
        response = client.get("/download", params={"url": URL})
    assert response.status_code == 422 and response.headers["X-RelatiV-Error"] == code
    blocked = media_response(422)
    blocked.headers = response.headers
    http = MagicMock(return_value=blocked)
    monkeypatch.setattr(requests, "get", http)
    with pytest.raises(kind):
        transcript_fetcher._download_audio(URL, "source_failure", lambda _: None)
    http.assert_called_once()


def test_plain_download_timeout_is_not_sign_in():
    assert not ytagent_downloader._is_youtube_blocked("ytdlp_jsless: method timed out after 240s")


@pytest.mark.parametrize("cpu", [False, True])
def test_cpu_segment_filter_is_opt_in(server, monkeypatch, tmp_path, cpu):
    def run(command, **kwargs):
        assert ("-vf" in command) is cpu
        if cpu:
            assert "force_original_aspect_ratio=decrease" in command[command.index("-vf") + 1]
        Path(command[-1]).write_bytes(b"x" * 2048)
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(subprocess, "run", run)
    server._slice_video(tmp_path / "full.mp4", tmp_path / "cut.mp4", 1, 3, cpu_segment=cpu)


def test_cpu_query_only_for_video_segments(monkeypatch, tmp_path):
    monkeypatch.setenv("LOQ_CPU_SEGMENTS", "1")
    http = MagicMock(side_effect=lambda *args, **kwargs: media_response())
    monkeypatch.setattr(requests, "get", http)
    for i, options in enumerate(({}, {"start": 1, "end": 5, "format_spec": loq.AUDIO_FORMAT},
                                 {"start": 1, "end": 5})):
        loq.download_video(URL, str(tmp_path / str(i)), **options)
        assert ("cpu_segment" in http.call_args.kwargs["params"]) == (i == 2)


def test_preview_only_accepts_video_id(server, monkeypatch):
    from backend.services import youtube_preview
    monkeypatch.setattr(youtube_preview, "watch_page", lambda vid: {"video_id": vid, "duration": 797})
    with TestClient(server.app) as client:
        assert client.get("/preview", params={"video_id": URL}, headers=HEADERS).status_code == 422
        response = client.get("/preview", params={"video_id": "abcdefghijk"}, headers=HEADERS)
        assert response.json() == {"video_id": "abcdefghijk", "duration": 797}



def test_run_cancellable_subprocess_kills_child_on_cancel(monkeypatch):
    import sys
    import threading
    import time
    import pytest
    from backend.utils import ytagent_downloader as ytd

    monkeypatch.setattr(subprocess, "run", _REAL_SUBPROCESS_RUN)
    cancel_event = threading.Event()
    timer = threading.Timer(0.1, cancel_event.set)
    timer.start()
    started = time.monotonic()
    try:
        with pytest.raises(ytd.ClientDisconnectedError):
            ytd.run_cancellable_subprocess(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                timeout=10.0,
                cancel_event=cancel_event,
            )
    finally:
        timer.cancel()

    assert time.monotonic() - started < 3.0


def test_ytdlp_server_disconnect_cancels_and_releases_slot(monkeypatch, tmp_path):
    import asyncio
    import importlib.util
    import threading
    from pathlib import Path
    from fastapi import HTTPException
    from backend.utils import ytagent_downloader as ytd

    server_path = Path(__file__).resolve().parents[1] / "ytdlp-server.py"
    spec = importlib.util.spec_from_file_location("ytdlp_server_disconnect_test", server_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    observed = {}
    slot_sem = threading.BoundedSemaphore(1)
    monkeypatch.setattr(mod, "DOWNLOAD_SLOTS", slot_sem)
    monkeypatch.setattr(mod, "_YTAGENT_AVAILABLE", True)
    full_sentinel = object()
    cached_sentinel = object()
    monkeypatch.setattr(mod, "_ORIG_GET_CACHED_SOURCE", cached_sentinel)
    monkeypatch.setattr(mod, "_ORIG_DOWNLOAD_FULL", full_sentinel)
    monkeypatch.setattr(mod, "download_high_quality_source", full_sentinel, raising=False)
    monkeypatch.setattr(mod, "get_cached_source", lambda url, cancel_event=None: None, raising=False)

    def _fake_worker(mode, url, *, start=None, end=None, format_spec=None, timeout=60, cancel_event=None):
        observed["cancel_event"] = cancel_event
        observed["slot_held_inside"] = not slot_sem.acquire(blocking=False)
        assert cancel_event is not None
        assert cancel_event.wait(3.0)
        raise ytd.ClientDisconnectedError("client disconnected")

    monkeypatch.setattr(mod, "run_source_worker", _fake_worker)
    monkeypatch.setattr(ytd, "run_source_worker", _fake_worker)

    checks = {"count": 0}

    class _FakeRequest:
        async def is_disconnected(self):
            checks["count"] += 1
            return checks["count"] >= 2

    async def _call():
        try:
            await mod._run_cancellable_media(
                _FakeRequest(),
                "https://youtube.com/watch?v=dQw4w9WgXcQ",
                10.0,
                20.0,
                "bestvideo+bestaudio",
                "video",
            )
            return None
        except HTTPException as exc:
            return exc.status_code

    status_code = asyncio.run(_call())
    assert status_code == 499
    assert observed["slot_held_inside"] is True
    assert observed["cancel_event"].is_set()
    assert slot_sem.acquire(blocking=False)
    slot_sem.release()


def test_ytdlp_server_window_timeout_falls_back_to_full_source(monkeypatch, tmp_path):
    import importlib.util
    import subprocess
    import threading
    from pathlib import Path
    from backend.utils import ytagent_downloader as ytd

    server_path = Path(__file__).resolve().parents[1] / "ytdlp-server.py"
    spec = importlib.util.spec_from_file_location("ytdlp_server_window_fallback_test", server_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    full_file = tmp_path / "full.mp4"
    full_file.write_bytes(b"full-source")
    calls = []

    def _fake_worker(mode, url, *, start=None, end=None, format_spec=None, timeout=60, cancel_event=None):
        calls.append((mode, timeout))
        if mode == "window":
            raise subprocess.TimeoutExpired(["window"], timeout)
        return {"path": str(full_file)}

    win_sentinel = object()
    full_sentinel = object()
    monkeypatch.setenv("RESIDENTIAL_WINDOW_TIMEOUT_SECONDS", "0.1")
    monkeypatch.setattr(mod, "_YTAGENT_AVAILABLE", True)
    monkeypatch.setattr(mod, "_ORIG_DOWNLOAD_WINDOW", win_sentinel)
    monkeypatch.setattr(mod, "download_window_source", win_sentinel, raising=False)
    monkeypatch.setattr(mod, "_ORIG_DOWNLOAD_FULL", full_sentinel)
    monkeypatch.setattr(mod, "download_high_quality_source", full_sentinel, raising=False)
    monkeypatch.setattr(mod, "get_cached_source", lambda url, cancel_event=None: None, raising=False)
    monkeypatch.setattr(mod, "run_source_worker", _fake_worker)
    monkeypatch.setattr(ytd, "run_source_worker", _fake_worker)

    source, media_start = mod._ytagent_source(
        "https://youtube.com/watch?v=dQw4w9WgXcQ",
        10.0,
        40.0,
        "bestvideo+bestaudio",
        allow_window=True,
        cancel_event=threading.Event(),
    )
    assert Path(source) == full_file
    assert media_start is None
    assert calls[0] == ("window", 0.1)
    assert calls[1][0] == "full"


def test_residential_downloader_waits_through_many_429_and_surfaces_status(monkeypatch, tmp_path):
    import requests
    import pytest
    from backend.utils import residential_downloader as rd

    monkeypatch.setenv("RESIDENTIAL_BASE_URL", "http://127.0.0.1:8766")
    monkeypatch.setenv("RESIDENTIAL_PROXY_TOKEN", "tok")
    monkeypatch.setattr(rd.time, "sleep", lambda s: None)

    class _FakeResp:
        def __init__(self, status_code, headers=None, chunks=None, text=""):
            self.status_code = status_code
            self.headers = headers or {}
            self._chunks = chunks or [b"video-bytes"]
            self.text = text

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def iter_content(self, chunk_size=65536):
            return iter(self._chunks)

        def close(self):
            pass

    attempts = {"count": 0}

    def _fake_request(self, method, url, **kwargs):
        attempts["count"] += 1
        if attempts["count"] <= 6:
            return _FakeResp(429, headers={"Retry-After": "1"}, text="busy")
        return _FakeResp(200, headers={"X-Relativ-Source-Kind": "full"}, chunks=[b"ok-mp4"])

    monkeypatch.setattr(requests.Session, "request", _fake_request)
    out = tmp_path / "clip.mp4"
    meta = {}
    res = rd.download_video(
        "https://youtube.com/watch?v=dQw4w9WgXcQ",
        str(out),
        start=5.0,
        end=25.0,
        meta=meta,
    )
    assert res == str(out)
    assert out.read_bytes() == b"ok-mp4"
    assert attempts["count"] == 7

    calls = {"n": 0}

    def _always_429(self, method, url, **kwargs):
        calls["n"] += 1
        return _FakeResp(429, headers={"Retry-After": "0"}, text="busy")

    monkeypatch.setattr(requests.Session, "request", _always_429)
    with pytest.raises(rd.ResidentialDownloadError) as exc_info:
        rd.download_video(
            "https://youtube.com/watch?v=dQw4w9WgXcQ",
            str(tmp_path / "busy.mp4"),
            start=5.0,
            end=25.0,
        )
    assert exc_info.value.status_code == 429
    assert calls["n"] == rd._MAX_BUSY_ATTEMPTS


def test_residential_downloader_429_wait_aborts_promptly_on_cancel(monkeypatch, tmp_path):
    import threading
    import time
    import requests
    import pytest
    from backend.utils import residential_downloader as rd

    monkeypatch.setenv("RESIDENTIAL_BASE_URL", "http://127.0.0.1:8766")
    monkeypatch.setenv("RESIDENTIAL_PROXY_TOKEN", "tok")

    class _FakeResp:
        def __init__(self, status_code, headers=None, text=""):
            self.status_code = status_code
            self.headers = headers or {}
            self.text = text

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def close(self):
            pass

    cancel_event = threading.Event()
    monkeypatch.setattr(
        requests.Session,
        "request",
        lambda self, method, url, **kwargs: _FakeResp(429, headers={"Retry-After": "30"}, text="busy"),
    )
    timer = threading.Timer(0.05, cancel_event.set)
    timer.start()
    started = time.monotonic()
    try:
        with pytest.raises(rd.ResidentialDownloadError, match="cancel"):
            rd.download_video(
                "https://youtube.com/watch?v=dQw4w9WgXcQ",
                str(tmp_path / "cancelled.mp4"),
                start=5.0,
                end=25.0,
                cancel_event=cancel_event,
            )
    finally:
        timer.cancel()
    assert time.monotonic() - started < 2.0


def test_surgical_video_preserves_error_codes_and_logs_warning(monkeypatch, tmp_path, caplog):
    import logging
    from backend.pipeline import surgical
    from backend.utils import residential_downloader as rd

    monkeypatch.setenv("PIPELINE_ROLE", "premium")
    monkeypatch.setattr(surgical, "TEMP_DIR", tmp_path)

    cases = [
        (rd.ResidentialDownloadError("http 429 busy", status_code=429), "RATE_LIMITED", True),
        (TimeoutError("read timed out"), "TIMEOUT", True),
        (rd.YouTubeSignInRequired(), "YOUTUBE_AUTH_EXPIRED", False),
        (rd.VideoUnavailable(), "VIDEO_UNAVAILABLE", False),
    ]

    for exc, expected_code, expected_retryable in cases:
        caplog.clear()

        def _raise(*args, _exc=exc, **kwargs):
            raise _exc

        monkeypatch.setattr(rd, "download_video", _raise)
        with caplog.at_level(logging.WARNING, logger="backend.pipeline.surgical"):
            res = surgical.surgical_download_video_youtube(
                "https://youtube.com/watch?v=dQw4w9WgXcQ",
                [{"start": 10.0, "end": 30.0}],
                task_id="task-err-code",
            )
        assert len(res) == 1
        assert res[0]["video_path"] is None
        assert res[0]["error_code"] == expected_code
        assert res[0]["retryable"] is expected_retryable
        assert any(
            rec.levelno == logging.WARNING and expected_code in rec.getMessage() and "task-err-code" in rec.getMessage()
            for rec in caplog.records
        )


def test_windowed_audio_request_uses_audio_only_source_even_for_long_trims(server, monkeypatch, tmp_path):
    """Trimmed audio requests on long videos must fetch audio-only, never the full 4K video."""
    audio_file = tmp_path / "audio.m4a"
    audio_file.write_bytes(b"a" * 4096)
    audio_fetch = MagicMock(return_value={"path": str(audio_file)})
    full_fetch = MagicMock(side_effect=AssertionError("must not download full video for audio-only trim"))
    window_fetch = MagicMock(side_effect=AssertionError("must not use HLS window for audio-only trim"))

    monkeypatch.setattr(server, "_YTAGENT_AVAILABLE", True)
    monkeypatch.setattr(server, "get_cached_source", lambda *a, **kw: None, raising=False)
    monkeypatch.setattr(server, "download_audio_only_source", audio_fetch, raising=False)
    monkeypatch.setattr(server, "download_high_quality_source", full_fetch, raising=False)
    monkeypatch.setattr(server, "download_window_source", window_fetch, raising=False)

    def run(command, **kwargs):
        assert command[0] == server.FFMPEG_CMD
        assert command[command.index("-i") + 1] == str(audio_file)
        assert float(command[command.index("-ss") + 1]) == 1200.0
        assert float(command[command.index("-t") + 1]) == 1800.0
        Path(command[-1]).write_bytes(b"m" * 2048)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", run)
    with TestClient(server.app, headers=HEADERS) as client:
        response = client.get(
            "/download",
            params={
                "url": URL,
                "start": 1200,
                "end": 3000,
                "format_spec": loq.AUDIO_FORMAT,
                "window": 1,
            },
        )
        assert response.status_code == 200 and len(response.content) == 2048
    audio_fetch.assert_called_once_with(CANONICAL, format_spec=loq.AUDIO_FORMAT)
    full_fetch.assert_not_called()
    window_fetch.assert_not_called()


@pytest.mark.parametrize("end", [60, 3466])
@pytest.mark.parametrize("error,status,code", [
    (loq.YouTubeSignInRequired(), 422, "youtube_sign_in"),
    (loq.YouTubeMediaUnavailable("youtube_media_forbidden"), 422, "youtube_media_forbidden"),
    (ytagent_downloader.YtAgentError("timeout"), 502, None),
])
def test_audio_failure_never_starts_video_download(server, monkeypatch, end, error, status, code):
    monkeypatch.setattr(server, "_YTAGENT_AVAILABLE", True)
    monkeypatch.setattr(server, "get_cached_source", lambda *a, **kw: None, raising=False)
    monkeypatch.setattr(server, "download_audio_only_source", server._ORIG_DOWNLOAD_AUDIO, raising=False)
    worker = MagicMock(side_effect=error)
    monkeypatch.setattr(server, "run_source_worker", worker)
    with TestClient(server.app, headers=HEADERS) as client:
        response = client.get("/download", params={
            "url": URL, "start": 0, "end": end, "format_spec": loq.AUDIO_FORMAT, "window": 1,
        })
    assert response.status_code == status
    assert response.headers.get("X-RelatiV-Error") == code
    assert [call.args[0] for call in worker.call_args_list] == ["audio"]


def test_residential_downloader_enables_window_for_audio_and_short_video_sections(monkeypatch, tmp_path):
    """Even with WINDOW_FETCH_ENABLED=0, audio-only and <=600s video clips request window=1."""
    monkeypatch.setattr(loq, "WINDOW_FETCH_ENABLED", False)
    http = MagicMock(side_effect=lambda *a, **kw: media_response())
    monkeypatch.setattr(requests, "get", http)

    # 1. Trimmed audio (30 min) -> sends window=1
    loq.download_video(URL, str(tmp_path / "a1.m4a"), start=1200, end=3000, format_spec=loq.AUDIO_FORMAT)
    assert http.call_args.kwargs["params"].get("window") == "1"

    # 2. Untrimmed audio -> sends window=1
    loq.download_video(URL, str(tmp_path / "a2.m4a"), format_spec=loq.AUDIO_FORMAT)
    assert http.call_args.kwargs["params"].get("window") == "1"

    # 3. Short surgical video clip (65s) -> sends window=1
    loq.download_video(URL, str(tmp_path / "v1.mp4"), start=1520, end=1585)
    assert http.call_args.kwargs["params"].get("window") == "1"

    # 4. Long video section (>600s) with WINDOW_FETCH_ENABLED=0 -> no window=1
    loq.download_video(URL, str(tmp_path / "v2.mp4"), start=10, end=1000)
    assert "window" not in http.call_args.kwargs["params"]
