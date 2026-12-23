"""Exercise the real keeper loop with synthetic files and a fake browser."""
import json
import os
import sys

import pytest

from scripts import yt_cookie_keeper as keeper


def jar(value):
    return keeper.serialize([
        dict(name=name, value=value, domain=".youtube.com", path="/",
             secure=True, httpOnly=True, expires=-1)
        for name in ("SID", "SAPISID", "HSID", "SSID")
    ])


@pytest.fixture
def service(monkeypatch, tmp_path):
    status = tmp_path / "status.json"
    incoming = tmp_path / "incoming"
    live = tmp_path / "live"
    for key, path in (("STATUS_PATH", status), ("COOKIES_PATH", live), ("IMPORT_PATH", incoming)):
        monkeypatch.setenv(key, str(path))
    monkeypatch.setattr(sys, "argv", ["keeper", "--loop"])
    monkeypatch.setattr(keeper.signal, "signal", lambda *_: None)
    old_mask = os.umask(0o077)
    try:
        yield status, incoming, live
    finally:
        os.umask(old_mask)


def test_relaunch_reads_latest_published_session(service, monkeypatch):
    status, incoming, live = service
    incoming.write_text(jar("initial"))
    seen = []

    def browser(cookies, live, probe, args, stopping, report, incoming):
        seen.append(cookies[0]["value"])
        if len(seen) == 1:
            live.write_text(jar("renewed"))
            report("verified")
            report("browser_error")
            return "browser_error"
        stopping.set()
        return "stopped"

    monkeypatch.setattr(keeper, "verify_loop", browser)
    monkeypatch.setattr(keeper, "interruptible_wait", lambda *_: "elapsed")
    assert keeper.main() == 0
    assert seen == ["initial", "renewed"]


def test_rejection_after_publication_disarms_restart(service, monkeypatch):
    status, incoming, live = service
    incoming.write_text(jar("initial"))

    def browser(cookies, live, probe, args, stopping, report, incoming):
        live.write_text(jar("renewed"))
        report("verified")
        report("manual_sign_in_required")
        return "manual_sign_in_required"

    monkeypatch.setattr(keeper, "verify_loop", browser)
    monkeypatch.setattr(keeper, "interruptible_wait", lambda stopping, *_: stopping.set())
    assert keeper.main() == 0
    assert not keeper.live_is_trusted(json.loads(status.read_text()), live)
    assert live.read_text() == jar("renewed")


def test_retry_budget_and_restart(service, monkeypatch):
    status, incoming, live = service
    live.write_text(jar("verified"))
    status.write_text(json.dumps(dict(ok=True, message="verified", updated_at=keeper.time.time())))
    waits = []

    def wait(stopping, seconds, *_):
        waits.append(seconds)
        if len(waits) >= 3:
            stopping.set()
        return "elapsed"

    def browser(cookies, live, probe, args, stopping, report, incoming):
        report("timeout")
        return "timeout"

    monkeypatch.setattr(keeper, "verify_loop", browser)
    monkeypatch.setattr(keeper, "interruptible_wait", wait)
    assert keeper.main() == 0
    assert waits == [30, 60, 900]
    assert keeper.live_is_trusted(json.loads(status.read_text()), live)
    live.write_text(jar("replaced"))
    assert not keeper.live_is_trusted(json.loads(status.read_text()), live)
