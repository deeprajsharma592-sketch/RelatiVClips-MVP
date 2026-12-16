import importlib.util
import subprocess
import threading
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
    monkeypatch.setattr(transcript_fetcher, "get_cookie_args", forbidden)
    monkeypatch.setattr(transcript_fetcher, "_try_innertube_transcript", forbidden)
    monkeypatch.setattr(surgical, "_ytdlp_section_url", forbidden)
    monkeypatch.setattr(surgical, "_ytdlp_video_section_url", forbidden)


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
    if failure == "busy":
        # Exercise all bounded retries without spending nine seconds sleeping.
        monkeypatch.setattr(loq.time, "sleep", lambda _: None)
    http = MagicMock(return_value=media_response(429 if failure == "busy" else 200))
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
    attempts = 3 if failure == "busy" else 1
    assert http.call_count == (0 if failure in {"missing_url", "missing_token"} else 3 * attempts)
    for request_index, call in enumerate(http.call_args_list):
        index = request_index // attempts
        assert call.args == ("https://loq.invalid/residential/download",)
        assert call.kwargs["headers"]["X-RelatiV-Proxy-Token"] == "test-token"
        connect, read = call.kwargs["timeout"]
        assert connect == 5 and 0 < read <= 45
        if request_index % attempts == 0:
            assert read == 45
        assert not call.kwargs["allow_redirects"]
        params = call.kwargs["params"]
        assert params["url"] == URL
        assert params.get("format_spec") == (loq.AUDIO_FORMAT if index < 2 else None)
        if index:
            assert float(params["start"]) == 0
            assert float(params["end"]) == 20 + surgical.SURGICAL_BUFFER_SECONDS
    assert len(list(tmp_path.iterdir())) == (0 if failure else 3)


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


def test_free_stays_local_even_with_residential_config(monkeypatch):
    monkeypatch.setenv("PIPELINE_ROLE", "free")
    monkeypatch.setattr(loq, "download_video", forbidden)
    monkeypatch.setattr(loq, "download_audio", forbidden)
    monkeypatch.setattr(transcript_fetcher, "get_cookie_args", lambda: [])
    monkeypatch.setattr(ytagent_downloader, "download_high_quality_source", MagicMock(side_effect=RuntimeError()))
    direct = MagicMock(return_value=None)
    monkeypatch.setattr(transcript_fetcher, "_run_with_retry", direct)
    assert transcript_fetcher._download_audio(URL, "task", lambda message: None) is None
    direct.assert_called_once()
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


@pytest.mark.parametrize("method,path", [("GET", "/health"), ("GET", "/download"), ("POST", "/segment")])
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


def test_service_download_section_cli_and_cleanup(server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "_supports_bounded_http", lambda: False)
    def run(command, **kwargs):
        if "-show_entries" in command:
            return subprocess.CompletedProcess(command, 0, stdout="23.50")
        assert "--downloader-args" not in command
        assert command[-2:] == ["--", CANONICAL]
        assert command[command.index("--download-sections") + 1] == "*0.000-23.500"
        assert command[command.index("-f") + 1] == loq.AUDIO_FORMAT
        assert 0 < kwargs["timeout"] <= server.DOWNLOAD_TIMEOUT
        Path(command[command.index("-o") + 1].replace("%(ext)s", "m4a")).write_bytes(b"audio")
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(subprocess, "run", run)
    with TestClient(server.app, headers=HEADERS) as client:
        response = client.get("/download", params={"url": URL, "start": 0, "end": 23.5, "format_spec": loq.AUDIO_FORMAT})
        assert response.status_code == 200 and response.content == b"audio"
        assert response.headers["content-type"] == "audio/mp4"
    assert not list(tmp_path.iterdir())


def test_service_discards_partial_subprocess_outputs(server, monkeypatch, tmp_path):
    def failed(command, **kwargs):
        output = Path(command[command.index("-o") + 1].replace("%(ext)s", "mp4"))
        output.write_bytes(b"partial output")
        output.with_suffix(".part").write_bytes(b"fragment")
        return subprocess.CompletedProcess(command, 1, stderr="sensitive error")

    monkeypatch.setattr(subprocess, "run", failed)
    with TestClient(server.app, headers=HEADERS) as client:
        response = client.get("/download", params={"url": CANONICAL})
        assert response.status_code == 502
        assert "sensitive error" not in response.text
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


def test_section_video_uses_fast_accurate_cut_with_default_fallback(server, monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(server, "_supports_bounded_http", lambda: False)
    monkeypatch.setattr(server, "_video_height", lambda path: 1080)

    def run(command, **kwargs):
        commands.append(command)
        if len(commands) == 1:
            return subprocess.CompletedProcess(command, 1)
        Path(command[command.index("-o") + 1].replace("%(ext)s", "mp4")).write_bytes(b"video")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", run)
    assert server.download_video(URL, tmp_path / "out.mp4", 3000, 3030).read_bytes() == b"video"
    first, retry = commands
    assert all("--force-keyframes-at-cuts" in cmd and "*3000.000-3030.000" in cmd for cmd in commands)
    assert "-preset veryfast" in first[first.index("--downloader-args") + 1]
    assert "--downloader-args" not in retry


def test_format_prefers_hd_over_lower_resolution_avc(server):
    yt_dlp = pytest.importorskip("yt_dlp")
    formats = [
        dict(format_id="audio", ext="m4a", vcodec="none", acodec="mp4a.40.2"),
        dict(format_id="sd", height=360, ext="mp4", vcodec="avc1", acodec="none"),
        dict(format_id="hd", height=1080, ext="webm", vcodec="vp9", acodec="none"),
    ]
    for item in formats:
        item["url"] = "https://example.invalid/" + item["format_id"]
    with yt_dlp.YoutubeDL({"quiet": True}) as client:
        for spec in (server._HIGH_RES_FORMAT, ytagent_downloader._DEFAULT_FORMAT):
            choose = client.build_format_selector(spec)
            selected, = choose(dict(formats=formats, has_merged_format=False, incomplete_formats=False))
            assert selected["format_id"] == "hd+audio"


@pytest.mark.parametrize("retry_height, expected", [(1080, 1080), (240, 360), (None, 360)])
def test_section_retries_low_resolution_and_keeps_best_available(server, monkeypatch, tmp_path,
                                                                  retry_height, expected):
    monkeypatch.setattr(server, "COOKIES_PATH", None)
    attempts = []

    def download(url, path, fmt, start, end, **options):
        assert (start, end) == (40, 75)
        height = retry_height if attempts else 360
        attempts.append(path)
        if height is None:
            raise subprocess.TimeoutExpired("download", 1)
        path.write_text(str(height))
        return path

    def probe(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stdout=Path(command[-1]).read_text())

    monkeypatch.setattr(server, "_download_attempt", download)
    monkeypatch.setattr(subprocess, "run", probe)
    path = server.download_video(URL, tmp_path / "test.mp4", 40, 75)
    assert path.read_text() == str(expected)
    assert len(attempts) == 2


@pytest.mark.parametrize("heights, expected", [([360, 1080], 1080), ([360, 480, 240, 360], 480)])
def test_free_worker_retry_does_not_reuse_first_sd_file(monkeypatch, tmp_path, heights, expected):
    cv2 = pytest.importorskip("cv2")
    monkeypatch.setenv("PIPELINE_ROLE", "free")
    monkeypatch.setattr(ytagent_downloader, "download_segment", MagicMock(side_effect=RuntimeError()))
    monkeypatch.setattr(surgical, "_ytdlp_video_section_url", lambda *a, **kw: ["yt-dlp"])
    monkeypatch.setattr(surgical.time, "sleep", lambda seconds: None)
    output = tmp_path / "section.mp4"
    pending = iter(heights)

    def run(command, **kwargs):
        # yt-dlp treats an existing output as a completed download.
        if not output.exists():
            output.write_text(str(next(pending)).ljust(2048))
        return subprocess.CompletedProcess(command, 0, stderr=b"")

    def capture(path):
        height = int(Path(path).read_text())
        cap = MagicMock()
        cap.get.side_effect = lambda prop: height if prop == cv2.CAP_PROP_FRAME_HEIGHT else 1
        return cap

    monkeypatch.setattr(cv2, "VideoCapture", capture)
    monkeypatch.setattr(subprocess, "run", run)
    result = surgical._download_one_video_segment(
        URL, 10, 45, output, lambda msg: None, 0, 1, threading.Lock(),
    )
    assert int(Path(result["video_path"]).read_text()) == expected
    assert not output.with_suffix(".fallback.mp4").exists()


@pytest.mark.parametrize("duration,chunk", [(180, 4194304), (1800, 8388608)])
def test_audio_sections_use_bounded_requests(server, monkeypatch, tmp_path, duration, chunk):
    def run(cmd, **kwargs):
        if "protocol=http" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout=(
                "-initial_request_size -request_size -short_seek_size -multiple_requests"))
        if "-show_entries" in cmd:
            assert "a:0" in cmd
            return subprocess.CompletedProcess(cmd, 0, stdout=str(duration + 0.02))
        assert f"*4200.000-{4200 + duration}.000" in cmd
        options = cmd[cmd.index("--downloader-args") + 1]
        assert f"-request_size {chunk}" in options and f"-short_seek_size {chunk}" in options
        assert "--force-keyframes-at-cuts" not in cmd
        Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "m4a")).write_bytes(b"section")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(server, "_run_bounded_download", lambda cmd, timeout: run(cmd, timeout=timeout).returncode)
    result = server.download_video(URL, tmp_path / "out.mp4", 4200, 4200 + duration, loq.AUDIO_FORMAT)
    assert result.read_bytes() == b"section"


@pytest.mark.parametrize("bad", ["0", "", "NaN", "45", "300", "timeout", "failed"])
def test_audio_fallback_keeps_window_and_rejects_false_success(server, monkeypatch, tmp_path, bad):
    monkeypatch.setattr(server, "_supports_bounded_http", lambda: True)
    attempts = []

    def run(cmd, **kwargs):
        if "-show_entries" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout=bad if len(attempts) == 1 else "180.01")
        attempts.append(cmd)
        assert "*4200.000-4380.000" in cmd
        if len(attempts) == 1:
            assert "--downloader-args" in cmd
            if bad == "timeout":
                raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
            if bad == "failed":
                return subprocess.CompletedProcess(cmd, 1)
        else:
            assert "--downloader-args" not in cmd
        Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "m4a")).write_bytes(b"media")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(server, "_run_bounded_download", lambda cmd, timeout: run(cmd, timeout=timeout).returncode)
    result = server.download_video(URL, tmp_path / "out.mp4", 4200, 4380, loq.AUDIO_FORMAT)
    assert len(attempts) == 2 and list(tmp_path.iterdir()) == [result]

def test_bounded_timeout_stops_ffmpeg_before_retry(server, monkeypatch):
    proc = MagicMock(pid=1234)
    proc.wait.side_effect = subprocess.TimeoutExpired("yt-dlp", 5)
    popen = MagicMock()
    popen.return_value.__enter__.return_value = proc
    monkeypatch.setattr(subprocess, "Popen", popen)
    kill_group = MagicMock()
    monkeypatch.setattr(server.os, "killpg", kill_group, raising=False)
    taskkill = MagicMock()
    monkeypatch.setattr(subprocess, "run", taskkill)
    with pytest.raises(subprocess.TimeoutExpired):
        server._run_bounded_download(["yt-dlp"], 5)
    if server.os.name == "posix":
        assert popen.call_args.kwargs["start_new_session"]
        kill_group.assert_called_once_with(1234, server.signal.SIGKILL)
    else:
        assert "/T" in taskkill.call_args.args[0]


def test_full_audio_uses_8mb_http_chunk_size(server, monkeypatch, tmp_path):
    commands = []

    def run(cmd, **kwargs):
        commands.append(cmd)
        Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "m4a")).write_bytes(b"audio")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", run)
    result = server.download_video(URL, tmp_path / "out.mp4", None, None, loq.AUDIO_FORMAT)
    assert result.read_bytes() == b"audio"
    assert len(commands) == 1
    idx = commands[0].index("--http-chunk-size")
    assert commands[0][idx + 1] == "8388608"


def test_video_section_uses_bounded_8mb_requests_with_fallback(server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "_supports_bounded_http", lambda: True)
    monkeypatch.setattr(server, "_video_height", lambda path: 1080)
    commands = []

    def run(cmd, **kwargs):
        commands.append(cmd)
        if len(commands) == 1:
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "mp4")).write_bytes(b"video")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(server, "_run_bounded_download", lambda cmd, timeout: run(cmd, timeout=timeout).returncode)
    result = server.download_video(URL, tmp_path / "out.mp4", 4211, 4257)
    assert result.read_bytes() == b"video"
    first, retry = commands
    assert "-request_size 8388608" in first[first.index("--downloader-args") + 1]
    assert "--force-keyframes-at-cuts" in first
    assert "--force-keyframes-at-cuts" in retry
    assert "-request_size" not in " ".join(retry)
