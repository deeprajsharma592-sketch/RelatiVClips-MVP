"""Offline regression checks for session replacement and probe isolation."""
from pathlib import Path
from types import SimpleNamespace
import subprocess
import pytest

from scripts import yt_cookie_keeper as keeper


@pytest.fixture
def session():
    cookies = [dict(name=name, value="synthetic", domain=".youtube.com", path="/",
                    secure=True, httpOnly=True, expires=-1)
               for name in ("SID", "SAPISID", "HSID", "SSID")]
    return SimpleNamespace(cookies=lambda: cookies), SimpleNamespace(
        url="https://www.youtube.com/", evaluate=lambda _: True)


@pytest.mark.parametrize("reason", ["manual_sign_in_required", "probe_failed", "timeout", "runtime_unavailable"])
def test_rejected_candidate_preserves_live(tmp_path, session, reason):
    live = tmp_path / "live"
    live.write_bytes(b"previous")
    def probe(path):
        assert path != live and live.read_bytes() == b"previous"
        assert all(c["httpOnly"] for c in keeper.parse_netscape(path))
        return reason
    assert keeper.publish(*session, live, probe) == reason
    assert live.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [live]


def test_signed_out_or_invalid_origin_never_runs_probe(tmp_path, session):
    ctx, page = session
    for url, flag in [("https://www.youtube.com/", False), ("https://youtube.com.example/", True)]:
        page.url = url
        page.evaluate = lambda _: flag
        assert keeper.publish(ctx, page, tmp_path / "live", pytest.fail) == "manual_sign_in_required"


def test_canary_writes_disposable_copy_only(tmp_path, session, monkeypatch):
    live = tmp_path / "live"
    observed = []
    def run(args, **kw):
        assert args[1:3] == ["-m", "scripts.yt_media_probe"]
        path = Path(args[3])
        observed.append(path)
        path.write_text("rewritten")
        return SimpleNamespace(returncode=0, stdout=b"fixture", stderr=b"")
    monkeypatch.setattr(subprocess, "run", run)
    probe = lambda path: keeper.canary(path, "test", "https://www.youtube.com/", 1)
    assert keeper.publish(*session, live, probe) == "verified"
    assert live.stat().st_mode & 0o777 == 0o400
    assert keeper.valid_auth(keeper.parse_netscape(live))
    assert not observed[0].exists()


def test_mixed_jar_and_invalid_expiration_rejected(tmp_path, session):
    ctx, page = session
    ctx.cookies()[0]["domain"] = ".google.com"
    assert keeper.publish(ctx, page, tmp_path / "live", pytest.fail) == "incomplete_session"
    bad = tmp_path / "bad"
    bad.write_text(".youtube.com\tTRUE\t/\tTRUE\tinvalid\tSID\ttest\n")
    with pytest.raises(ValueError):
        keeper.parse_netscape(bad)


def test_previews_isolated_and_cleaned_on_failure(tmp_path, monkeypatch):
    from backend.utils import config
    live = tmp_path / "live"
    live.write_bytes(b"first")
    monkeypatch.setattr(config, "COOKIES_PATH", live)
    with pytest.raises(TimeoutError):
        with config.preview_cookie_args() as first:
            a = Path(first[1])
            assert a.read_bytes() == b"first"
            a.write_bytes(b"modified")
            assert live.read_bytes() == b"first"
            live.write_bytes(b"updated")
            with config.preview_cookie_args() as second:
                b = Path(second[1])
                assert b != a and b.read_bytes() == b"updated"
                raise TimeoutError()
    assert not a.exists() and not b.exists()
    assert live.read_bytes() == b"updated"
    live.unlink()
    with config.preview_cookie_args() as missing:
        assert missing == []


@pytest.mark.parametrize("code, expected", [(10, "manual_sign_in_required"),
                                            (11, "runtime_unavailable"), (12, "probe_failed")])
def test_media_failure_preserves_session(tmp_path, session, monkeypatch, code, expected):
    live = tmp_path / "live"
    live.write_bytes(b"previous")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=code))
    probe = lambda path: keeper.canary(path, "test", "https://www.youtube.com/", 1)
    assert keeper.publish(*session, live, probe) == expected
    assert live.read_bytes() == b"previous"


def test_audio_required_even_when_downloader_succeeds(tmp_path):
    from scripts.yt_media_probe import decodes_audio
    sample = tmp_path / "sample"
    sample.write_bytes(b"<html>metadata only</html>")
    assert not decodes_audio(sample)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc",
                    "-t", "0.25", "-f", "wav", str(sample)], check=True)
    assert decodes_audio(sample)
