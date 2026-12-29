#!/usr/bin/env python3
"""Validate operator-provided YouTube sessions before atomic publication on LOQ.

Trust rules, in order of importance:

* A session is only ever published after the browser confirms sign-in *and* a
  decodable audio canary succeeds. The live file is never written from unverified
  state, so a transient failure always leaves the last verified jar intact.
* The keeper only retries the live jar when it was previously verified by this
  keeper (durable marker in the status file plus an unchanged file). An explicit
  auth rejection disarms that marker; it is never restored afterwards.
* Chromium failures are transient. They are retried with capped, interruptible
  exponential backoff. A new operator import always pre-empts a retry, and a
  staged import is picked up while the browser loop is running.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import math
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


# Default canary cadence for the long-running service: every 15 minutes.
DEFAULT_EXPORT_INTERVAL = 21600
DEFAULT_CANARY_INTERVAL = 900
DEFAULT_IMPORT_POLL = 30
DEFAULT_CANARY_TIMEOUT = 210
DEFAULT_RECOVERY_ATTEMPTS = 3
DEFAULT_RECOVERY_BACKOFF = 30
DEFAULT_RECOVERY_BACKOFF_MAX = 600
DEFAULT_RECOVERY_COOLDOWN = 900

# The probe rejected the credentials themselves; never retry the live jar.
AUTH_REJECTIONS = frozenset({"manual_sign_in_required", "incomplete_session"})
# The credentials may still be good; the browser or runtime just failed.
TRANSIENT_FAILURES = frozenset(
    {"probe_failed", "timeout", "runtime_unavailable", "browser_error", "verification_error"}
)
IMPORT_PENDING = "import_pending"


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


def wait_for_login_state(page):
    """Wait for the YouTube account flag. Missing configuration is inconclusive."""
    origin = urlsplit(page.url)
    if origin.scheme != "https" or origin.hostname != "www.youtube.com":
        print("[yt-keeper] browser requires operator verification", flush=True)
        return "manual_sign_in_required"
    try:
        page.wait_for_function(
            "() => typeof window.ytcfg?.get?.('LOGGED_IN') === 'boolean'",
            timeout=15000,
        )
    except Exception:
        print("[yt-keeper] browser login state unavailable", flush=True)
        return "browser_error"
    return None


def canary(candidate, executable, url, timeout):
    with tempfile.TemporaryDirectory() as directory:
        probe = Path(directory) / "probe.txt"
        shutil.copyfile(candidate, probe)
        env = dict(os.environ, PATH=f"{Path.home()}/node22/bin:{os.environ.get('PATH', '')}")
        env.pop("PYTHONPATH", None)
        try:
            result = subprocess.run(
                [str(executable), "-m", "scripts.yt_media_probe", str(probe), url],
                cwd=Path(executable).parent.parent.parent, env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return "timeout"
        except OSError:
            return "runtime_unavailable"
        return {0: "verified", 10: "manual_sign_in_required",
                11: "runtime_unavailable"}.get(result.returncode, "probe_failed")


def publish(context, page, live, probe):
    if not signed_in(page):
        print("[yt-keeper] browser signed out", flush=True)
        return "manual_sign_in_required"
    print("[yt-keeper] browser signed in", flush=True)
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
        if status == "manual_sign_in_required":
            print("[yt-keeper] audio probe requires sign-in", flush=True)
        if status == "verified":
            candidate.replace(live)
        return status


def classify_status(status):
    """Group a keeper status into verified, rejected credentials or transient."""
    if status == "verified":
        return "verified"
    if status in AUTH_REJECTIONS:
        return "rejected"
    if status in TRANSIENT_FAILURES:
        return "transient"
    return "transient"


def backoff_delay(attempt, base=DEFAULT_RECOVERY_BACKOFF,
                  ceiling=DEFAULT_RECOVERY_BACKOFF_MAX):
    """Return the capped delay before retry number ``attempt`` (1-based)."""
    exponent = min(max(0, int(attempt) - 1), 16)
    return max(0, min(int(ceiling), int(base) * (2 ** exponent)))


def interruptible_wait(stopping, seconds, incoming=None):
    """Sleep in short slices, returning early on stop or a staged import."""
    deadline = time.monotonic() + max(0.0, float(seconds))
    while True:
        if stopping.is_set():
            return "stopped"
        if incoming is not None:
            try:
                if incoming.is_file() and not incoming.is_symlink():
                    return IMPORT_PENDING
            except OSError:
                pass
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "elapsed"
        stopping.wait(min(remaining, 5.0))


def _timestamp(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return float(value) if math.isfinite(value) else None
    except OverflowError:
        return None


def read_status(path):
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return payload if isinstance(payload, dict) else {}


def live_identity(live):
    """Track replacement or mutation without storing any session content."""
    try:
        if live.is_symlink() or not live.is_file():
            return None
        stat = live.stat()
        return [stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns]
    except OSError:
        return None


def live_is_trusted(status, live):
    identity = live_identity(live)
    if identity is None:
        return False
    if "verified_file" in status:
        return status["verified_file"] == identity
    # Migrate only an explicitly verified legacy status, never an error state.
    verified = _timestamp(status.get("updated_at"))
    return (status.get("ok") is True and status.get("message") == "verified"
            and verified is not None and live.stat().st_mtime <= verified <= time.time())


def consume_import(incoming):
    """Atomically take a staged operator import, or return None."""
    try:
        if incoming.is_symlink() or not incoming.is_file():
            return None
    except OSError:
        return None
    with tempfile.TemporaryDirectory(dir=incoming.parent) as directory:
        staged = Path(directory) / "import"
        incoming.replace(staged)
        return parse_netscape(staged)


def verify_loop(cookies, live, probe, args, stopping, report, incoming=None):
    from playwright.sync_api import sync_playwright
    # Start clean so a previous account cannot make an invalid import appear signed in.
    published_file = None
    try:
        with sync_playwright() as playwright:
            if args.browser_profile:
                # Dedicated operator profile only. Never point this at a personal browser.
                browser = playwright.chromium.launch_persistent_context(
                    str(Path.home() / ".relativ-youtube-browser"), channel="chrome",
                    headless=False, chromium_sandbox=True,
                    # Keep the same OS credential store as the interactive Chrome launcher.
                    ignore_default_args=["--password-store=basic", "--use-mock-keychain"],
                )
            else:
                browser = playwright.chromium.launch(headless=False)
            try:
                if args.browser_profile:
                    context = browser
                else:
                    context = browser.new_context()
                    context.add_cookies(cookies)
                page = context.new_page()
                while not stopping.is_set():
                    if incoming is not None and incoming.is_file() and not incoming.is_symlink():
                        return IMPORT_PENDING
                    page.goto("https://www.youtube.com/", wait_until="domcontentloaded", timeout=45000)
                    state_error = wait_for_login_state(page)
                    if state_error:
                        report(state_error)
                        return state_error
                    if published_file is not None and live_identity(live) != published_file:
                        report("incomplete_session")
                        return "incomplete_session"
                    status = publish(context, page, live, probe)
                    if status == "verified":
                        published_file = live_identity(live)
                    report(status)
                    if status != "verified" or not args.loop:
                        return status
                    outcome = interruptible_wait(
                        stopping, min(args.canary_interval, args.export_interval), incoming)
                    if outcome == IMPORT_PENDING:
                        return IMPORT_PENDING
                    if outcome == "stopped":
                        break
            finally:
                try:
                    browser.close()
                except Exception:
                    pass
    except Exception:
        # Never surface browser or page text; it can contain account details.
        report("browser_error")
        return "browser_error"
    return "stopped"


def profile_loop(previous, live, probe, args, stopping, report):
    """A completed manual login or an unchanged verified profile authorizes startup."""
    ready = Path.home() / ".relativ-youtube-login-ready"
    profile = Path.home() / ".relativ-youtube-browser"
    if profile.is_symlink() or not profile.is_dir() or profile.stat().st_uid != os.getuid():
        raise RuntimeError("Dedicated YouTube profile missing or unsafe")
    profile.chmod(0o700)
    verified = previous.get("browser_profile") is True and live_is_trusted(previous, live)
    allowed = verified
    attempts = 0
    while not stopping.is_set():
        if ready.is_file() and not ready.is_symlink() and ready.stat().st_uid == os.getuid():
            ready.unlink()
            allowed = True
            attempts = 0
        if not allowed:
            report("manual_sign_in_required")
            if not args.loop:
                return 1
            interruptible_wait(stopping, args.import_poll, ready)
            continue

        def update(status):
            nonlocal verified, attempts
            if status == "verified":
                verified = True
                attempts = 0
            elif status in AUTH_REJECTIONS:
                verified = False
            report(status)

        update("checking")
        result = verify_loop(None, live, probe, args, stopping, update, ready)
        if result == "stopped":
            return 0
        if not args.loop:
            return int(result != "verified")
        if result == IMPORT_PENDING:
            continue
        if result in AUTH_REJECTIONS:
            allowed = False
            continue
        attempts += 1
        if attempts >= args.recovery_attempts:
            allowed = verified
            attempts = 0
            delay = args.recovery_cooldown
        else:
            delay = backoff_delay(attempts, args.recovery_backoff, args.recovery_backoff_max)
        if allowed:
            interruptible_wait(stopping, delay, ready)
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--browser-profile", action="store_true")
    defaults = (("export_interval", DEFAULT_EXPORT_INTERVAL),
                ("canary_interval", DEFAULT_CANARY_INTERVAL),
                ("import_poll", DEFAULT_IMPORT_POLL),
                ("canary_timeout", DEFAULT_CANARY_TIMEOUT),
                ("recovery_attempts", DEFAULT_RECOVERY_ATTEMPTS),
                ("recovery_backoff", DEFAULT_RECOVERY_BACKOFF),
                ("recovery_backoff_max", DEFAULT_RECOVERY_BACKOFF_MAX),
                ("recovery_cooldown", DEFAULT_RECOVERY_COOLDOWN))
    for name, default in defaults:
        parser.add_argument("--" + name.replace("_", "-"), type=int,
                            default=int(os.getenv(name.upper(), str(default))))
    args = parser.parse_args()
    if min(getattr(args, name) for name, _ in defaults) <= 0:
        parser.error("Intervals must be positive")
    os.umask(0o077)
    root = Path(os.getenv("RELATIV_ROOT", Path(__file__).resolve().parents[1]))
    live = Path(os.getenv("COOKIES_PATH", root / "cookies.txt"))
    incoming = Path(os.getenv("IMPORT_PATH", root / "cookies.import.txt"))
    status_file = Path(os.getenv("STATUS_PATH", Path.home() / ".relativ-yt-status.json"))
    if len({p.resolve() for p in [live, incoming, status_file]}) != 3:
        parser.error("Session, import and status paths must be distinct")
    runtime = root / "venv/bin/python"
    url = os.getenv("CANARY_URL", "https://www.youtube.com/watch?v=jNQXAC9IVRw")
    stopping = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopping.set())

    def report(status):
        nonlocal trusted_file, origin, attempts
        if status == "verified":
            trusted_file = live_identity(live)
            origin = "live"
            attempts = 0
        elif status in AUTH_REJECTIONS and origin == "live":
            trusted_file = None
        payload = {"ok": status == "verified", "message": status, "updated_at": time.time(),
                   "verified_file": trusted_file, "audio_verified": status == "verified"}
        if args.browser_profile:
            payload["browser_profile"] = True
        atomic_write(status_file, json.dumps(payload))
        print("[yt-keeper]", status, flush=True)

    def probe(candidate):
        return canary(candidate, runtime, url, args.canary_timeout)

    with status_file.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = read_status(status_file)
        trusted_file = live_identity(live) if live_is_trusted(previous, live) else None
        origin = None
        attempts = 0
        if args.browser_profile:
            origin = "live"
            if previous.get("browser_profile") is not True:
                trusted_file = None
            return profile_loop(previous, live, probe, args, stopping, report)
        if trusted_file is None:
            report("awaiting_manual_import")
        pending = None
        while not stopping.is_set():
            origin = None
            try:
                imported = consume_import(incoming)
            except ValueError:
                origin = "import"
                report("incomplete_session")
                imported = None
            except OSError:
                report("verification_error")
                if not args.loop:
                    return 1
                stopping.wait(args.import_poll)
                continue
            if imported is not None:
                pending = (imported, "import")
                attempts = 0

            if pending is not None:
                cookies, origin = pending
            elif trusted_file is not None and live_identity(live) == trusted_file:
                try:
                    cookies, origin = parse_netscape(live), "live"
                except (OSError, ValueError):
                    trusted_file = None
                    origin = "live"
                    report("incomplete_session")
                    if not args.loop:
                        return 1
                    continue
            else:
                if trusted_file is not None:
                    trusted_file = None
                    report("incomplete_session")
                if not args.loop:
                    return 1
                interruptible_wait(stopping, args.import_poll, incoming)
                continue

            if not valid_auth(cookies):
                report("incomplete_session")
                pending = None
                if origin == "live":
                    trusted_file = None
                if not args.loop:
                    return 1
                interruptible_wait(stopping, args.import_poll, incoming)
                continue

            report("checking")
            try:
                result = verify_loop(cookies, live, probe, args, stopping, report, incoming)
            except Exception:
                # Last resort; verify_loop already sanitizes browser failures.
                report("verification_error")
                result = "verification_error"

            if result == "stopped":
                break
            if result == IMPORT_PENDING:
                pending = None
                continue
            kind = classify_status(result)
            if kind == "verified":
                pending = None
                attempts = 0
                if not args.loop:
                    return 0
                continue
            if kind == "rejected":
                pending = None
                if origin == "live":
                    trusted_file = None
                if not args.loop:
                    return 1
                # Keep serving the last verified jar while waiting for a fix.
                interruptible_wait(stopping, args.import_poll, incoming)
                continue

            # Transient: retry the same verified session, or a just-consumed
            # import, with capped backoff. The live file is never touched.
            attempts += 1
            if not args.loop:
                return 1
            if attempts < args.recovery_attempts:
                pending = (cookies, origin) if origin == "import" else None
                outcome = interruptible_wait(
                    stopping,
                    backoff_delay(attempts, args.recovery_backoff, args.recovery_backoff_max),
                    incoming,
                )
            else:
                # Bounded burst exhausted: cool down, then re-check only a
                # previously verified live jar (never an unverified import).
                attempts = 0
                pending = None
                if not args.loop:
                    return 1
                outcome = interruptible_wait(stopping, args.recovery_cooldown, incoming)
            if outcome == IMPORT_PENDING:
                pending = None
                attempts = 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
