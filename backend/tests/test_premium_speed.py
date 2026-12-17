import httpx
import pytest

from backend import overflow
from backend.pipeline.cache import audio_transcript_path
from backend.services import clip_storage as storage


def test_verified_audio_reuse(tmp_path):
    path = tmp_path / "input.wav"
    path.write_bytes(b"speech")
    original = "https://www.youtube.com/watch?v=abcdefghijk"
    key = audio_transcript_path(original, path, "premium")
    assert key == audio_transcript_path(original + "&si=example", path, "premium")
    assert key == audio_transcript_path("https://youtu.be/abcdefghijk", path, "premium")
    assert key != audio_transcript_path(original, path, "free")
    path.write_bytes(b"edited")
    assert key != audio_transcript_path(original, path, "premium")


def test_active_download_allows_render_only_with_headroom(tmp_path, monkeypatch):
    monkeypatch.setattr(overflow.os, "getloadavg", lambda: (0, 0, 0))
    monkeypatch.setattr(overflow.os, "sched_getaffinity", lambda _: set(range(16)), raising=False)
    monkeypatch.setenv("OVERFLOW_JOB_MIB", "6144")
    (tmp_path / "meminfo").write_text("MemAvailable: 9000000 kB")
    (tmp_path / "net").mkdir()
    (tmp_path / "net/tcp").write_text("header\n0: 00000000:223E remote 01")
    assert not overflow.resources_ok(tmp_path)
    assert overflow.resources_ok(tmp_path, render_only=True)
    (tmp_path / "meminfo").write_text("MemAvailable: 100000 kB")
    assert not overflow.resources_ok(tmp_path, render_only=True)


@pytest.mark.parametrize("failure", ["timeout", "503", "403", "slow"])
def test_r2_dns_retry_preserves_signature_and_body(tmp_path, monkeypatch, failure):
    host = "account.r2.cloudflarestorage.com"
    monkeypatch.setenv("R2_UPLOAD_PREFERRED_IPV4", "192.0.2.2")
    monkeypatch.setattr(storage.socket, "gethostbyname_ex", lambda _: (host, [], ["192.0.2.1", "192.0.2.2"]))
    path = tmp_path / "media"
    path.write_bytes(b"a" * 2**21)
    seen = []

    class Client:
        def put(self, url, *, headers, content, extensions, timeout):
            assert headers["Host"] == host == extensions["sni_hostname"]
            seen.append(url.host)
            if len(seen) == 1:
                next(content)
                if failure == "slow":
                    with monkeypatch.context() as m:
                        now = storage.time.monotonic()
                        m.setattr(storage.time, "monotonic", lambda: now + 13)
                        next(content)
                if failure == "timeout":
                    raise httpx.WriteTimeout("test")
                return httpx.Response(int(failure))
            assert b"".join(content) == path.read_bytes()
            return httpx.Response(200)

    response = storage.put_worker_file(Client(), "https://" + host + "/a", {"Host": host}, path)
    assert seen == (["192.0.2.2"] if failure == "403" else ["192.0.2.2", "192.0.2.1"])
    assert response.status_code == (403 if failure == "403" else 200)
