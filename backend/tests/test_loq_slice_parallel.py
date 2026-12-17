"""Offline bridge integration using synthetic video and the actual FFmpeg binary."""
import hashlib
import importlib.util
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
import threading

from fastapi.testclient import TestClient
import pytest

from backend.services import loq_segments


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required")
def test_two_fractional_slices_have_exact_duration_and_can_be_reused(monkeypatch, tmp_path):
    for key, value in dict(TEMP=str(tmp_path), HOME=str(tmp_path), PORT="8766", FFMPEG_CMD="ffmpeg",
                           RESIDENTIAL_MAX_DOWNLOADS="2", RESIDENTIAL_DOWNLOAD_TOKEN="fixture").items():
        monkeypatch.setenv(key, value)
    spec = importlib.util.spec_from_file_location("fixture_server", Path(__file__).parents[1] / "ytdlp-server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    source = tmp_path / "input.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=500", "-t", "12", "-threads", "3",
                    "-c:v", "libx264", "-preset", "veryfast", str(source)], check=True, timeout=30)
    barrier = threading.Barrier(2, timeout=10)

    def cached(_):
        barrier.wait()
        return source

    monkeypatch.setattr(server, "_YTAGENT_AVAILABLE", True)
    monkeypatch.setattr(server, "get_cached_source", cached, raising=False)

    def pull(offset):
        response = client.get("/download", params=dict(url="https://youtu.be/abcdefghijk",
                                                       start=offset + .25, end=offset + 4.25))
        assert response.status_code == 200
        assert int(response.headers["X-Relativ-Slice-Ms"]) > 0
        local = tmp_path / f"slice{offset}.mp4"
        digest = hashlib.sha256(response.content).hexdigest()
        assert loq_segments.reuse(digest, local)
        info = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
            "stream=duration,nb_frames", "-of", "csv=p=0", str(local)], timeout=10).decode().splitlines()
        assert len(info) == 2
        assert info[0].split(",")[1] == "120"
        assert all(abs(float(row.split(",")[0]) - 4) < .01 for row in info)
        return digest

    with TestClient(server.app, headers={"X-RelatiV-Proxy-Token": "fixture"}) as client, ThreadPoolExecutor(2) as pool:
        assert len(set(pool.map(pull, [0, 6]))) == 2


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required")
@pytest.mark.parametrize("fps,start,delay", [(24, .125, 0), (25, .125, 0), (30, .2, .8)])
def test_fractional_seek_preserves_real_stream_delay(monkeypatch, tmp_path, fps, start, delay):
    monkeypatch.setenv("FFMPEG_CMD", "ffmpeg")
    monkeypatch.setenv("RESIDENTIAL_DOWNLOAD_TOKEN", "fixture")
    spec = importlib.util.spec_from_file_location("slice_fixture", Path(__file__).parents[1] / "ytdlp-server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    source, output = tmp_path / "source.mp4", tmp_path / "slice.mp4"
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-itsoffset", str(delay), "-f", "lavfi",
        "-i", f"testsrc2=size=160x90:rate={fps}", "-f", "lavfi", "-i", "sine=frequency=500",
        "-t", "4", "-fps_mode", "passthrough", "-c:v", "libx264", str(source),
    ], check=True, timeout=20)
    server._slice_video(source, output, start, start + 2)
    video, audio = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "stream=start_time,duration,nb_frames",
        "-of", "csv=p=0", str(output),
    ], timeout=10).decode().splitlines()
    offset = max(0, delay - start)
    assert float(video.split(",")[0]) == pytest.approx(offset, abs=.001)
    assert int(video.split(",")[2]) == round(fps * (2 - offset))
    assert float(audio.split(",")[1]) == pytest.approx(2, abs=.01)


@pytest.mark.parametrize("rates", ["30/1,24000/1001,0", "0/0,0/0,0", "N/A", "300/1,300/1,0"])
def test_fractional_seek_leaves_uncertain_frame_rates_alone(monkeypatch, rates):
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: rates)
    assert loq_segments.fractional_seek_options("fixture.mp4", .25) == (["-ss", "0.250"], [])
