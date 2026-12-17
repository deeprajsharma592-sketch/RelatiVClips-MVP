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
