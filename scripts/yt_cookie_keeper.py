#!/usr/bin/env python3
"""Validate operator-provided YouTube sessions before atomic publication on LOQ."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlsplit

if __package__:
    from .yt_session_validation import valid_auth, valid_domain
else:
    from yt_session_validation import valid_auth, valid_domain


def parse_netscape(path):
    result = []
    for line in path.read_text(encoding="utf-8").splitlines():
        http_only = line.startswith("#HttpOnly_")
        if not line.strip() or (line.startswith("#") and not http_only):
            continue
        domain, flag, scope, secure, expiry, name, value = line.removeprefix("#HttpOnly_").split("\t")
        if not valid_domain(domain):
            continue
        if (flag not in ("TRUE", "FALSE") or secure not in ("TRUE", "FALSE")
                or not expiry.isascii() or not expiry.isdecimal()):
            raise ValueError("Malformed cookie metadata")
        result.append(dict(domain=domain.lower(), path=scope, secure=secure == "TRUE",
                           expires=int(expiry) or -1, name=name, value=value, httpOnly=http_only))
    return result


def serialize(cookies):
    lines = ["# Netscape HTTP Cookie File"]
    for item in cookies:
        domain = item["domain"]
        if not valid_domain(domain):
            continue
        fields = [("#HttpOnly_" if item.get("httpOnly") else "") + domain,
                  str(domain.startswith(".")).upper(), item["path"],
                  str(bool(item.get("secure"))).upper(), str(max(0, int(item["expires"]))),
                  item["name"], item["value"]]
        if any(any(ch in field for ch in "\r\n\t\x00") for field in fields):
            raise ValueError("Invalid cookie field")
        lines.append("\t".join(fields))
    return "\n".join(lines) + "\n"


def atomic_write(path, text, mode=0o600):
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        staged = Path(directory) / "pending"
        staged.write_text(text, encoding="utf-8")
        staged.chmod(mode)
        staged.replace(path)


def signed_in(page):
    origin = urlsplit(page.url)
    return (origin.scheme == "https" and origin.hostname == "www.youtube.com"
            and page.evaluate("() => window.ytcfg?.get?.('LOGGED_IN') === true") is True)


def canary(candidate, executable, url, timeout):
    # The CLI saves its jar on exit. Only a disposable copy is writable.
    with tempfile.TemporaryDirectory() as directory:
        probe = Path(directory) / "probe.txt"
        shutil.copyfile(candidate, probe)
        try:
            result = subprocess.run(
                [str(executable), "--ignore-config", "--cookies", str(probe), "--no-playlist",
                 "--simulate", "--retries", "0", "--extractor-retries", "0", "--print", "%(id)s", url],
                capture_output=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return "timeout"
        except OSError:
            return "runtime_unavailable"
        error = result.stderr.lower()
        if b"not a bot" in error or b"sign in" in error:
            return "manual_sign_in_required"
        if b"no supported javascript runtime" in error:
            return "runtime_unavailable"
        if result.returncode or not result.stdout.strip():
            return "probe_failed"
        return "verified"


def publish(context, page, live, probe, *, refresh=True):
    if not signed_in(page):
        return "manual_sign_in_required"
    fresh = [item for item in context.cookies() if valid_domain(item.get("domain"))]
    if not valid_auth(fresh):
        return "incomplete_session"
    with tempfile.TemporaryDirectory(dir=live.parent) as directory:
        candidate = Path(directory) / "candidate"
        candidate.write_text(serialize(fresh), encoding="utf-8")
        candidate.chmod(0o400)
        if not valid_auth(parse_netscape(candidate)):
            return "incomplete_session"
        status = probe(candidate)
        if status == "verified" and refresh:
            candidate.replace(live)
        return status


def verify_loop(cookies, live, probe, args, stopping, report):
    from playwright.sync_api import sync_playwright
    # Start clean so a previous account cannot make an invalid import appear signed in.
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        try:
            context = browser.new_context()
            context.add_cookies(cookies)
            page = context.new_page()
            next_export = next_check = 0
            while not stopping.is_set():
                page.goto("https://www.youtube.com/", wait_until="domcontentloaded", timeout=45000)
                refresh = time.monotonic() >= next_export
                status = publish(context, page, live, probe, refresh=refresh)
                report(status)
                if status != "verified" or not args.loop:
                    return status
                now = time.monotonic()
                if refresh:
                    next_export = now + args.export_interval
                next_check = now + args.canary_interval
                stopping.wait(max(1, min(next_check, next_export) - now))
        finally:
            browser.close()
    return "stopped"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--loop", action="store_true")
    for name, default in (("export_interval", 21600), ("canary_interval", 3600),
                          ("import_poll", 30), ("canary_timeout", 90)):
        parser.add_argument("--" + name.replace("_", "-"), type=int,
                            default=int(os.getenv(name.upper(), str(default))))
    args = parser.parse_args()
    if min(args.export_interval, args.canary_interval, args.import_poll, args.canary_timeout) <= 0:
        parser.error("Intervals must be positive")
    os.umask(0o077)
    root = Path(os.getenv("RELATIV_ROOT", Path(__file__).resolve().parents[1]))
    live = Path(os.getenv("COOKIES_PATH", root / "cookies.txt"))
    incoming = Path(os.getenv("IMPORT_PATH", root / "cookies.import.txt"))
    status_file = Path(os.getenv("STATUS_PATH", Path.home() / ".relativ-yt-status.json"))
    if len({p.resolve() for p in [live, incoming, status_file]}) != 3:
        parser.error("Session, import and status paths must be distinct")
    wrapper = root / "scripts/free_worker_ytdlp.sh"
    url = os.getenv("CANARY_URL", "https://www.youtube.com/watch?v=jNQXAC9IVRw")
    stopping = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopping.set())

    def report(status):
        atomic_write(status_file, json.dumps(dict(ok=status == "verified", message=status,
                                                  updated_at=time.time())))
        print("[yt-keeper]", status, flush=True)

    def probe(candidate):
        return canary(candidate, wrapper, url, args.canary_timeout)

    with status_file.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            previous = json.loads(status_file.read_text())
            allow_live = previous.get("ok") is True and previous.get("message") == "verified"
        except (OSError, ValueError, AttributeError):
            allow_live = False
        if not allow_live or not live.is_file():
            report("awaiting_manual_import")
        while not stopping.is_set():
            try:
                if incoming.is_file() and not incoming.is_symlink():
                    with tempfile.TemporaryDirectory(dir=incoming.parent) as tmp:
                        candidate = Path(tmp) / "import"
                        incoming.replace(candidate)
                        cookies = parse_netscape(candidate)
                elif allow_live and live.is_file():
                    cookies = parse_netscape(live)
                else:
                    if not args.loop:
                        return 1
                    stopping.wait(args.import_poll)
                    continue
                allow_live = False
                if not valid_auth(cookies):
                    report("incomplete_session")
                else:
                    report("checking")
                    result = verify_loop(cookies, live, probe, args, stopping, report)
                    if result == "verified":
                        return 0
            except Exception:
                # Neither browser exceptions nor CLI output are safe for journald.
                allow_live = False
                report("verification_error")
            if not args.loop:
                return 1
            stopping.wait(args.import_poll)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
