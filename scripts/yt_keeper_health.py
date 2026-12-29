#!/usr/bin/env python3
"""Read-only health check for the ``yt_cookie_keeper`` status file.

``scripts/yt_cookie_keeper.py`` atomically republishes a small JSON document
after every verification attempt::

    {"audio_verified": bool, "ok": bool, "message": str, "updated_at": float}   # updated_at = epoch seconds

``message`` is one of the keeper's own status tokens (``verified``,
``checking``, ``awaiting_manual_import``, ``incomplete_session``,
``verification_error``, ``manual_sign_in_required``, ``timeout``,
``runtime_unavailable``, ``probe_failed``, ``stopped``); ``ok`` is only true
for ``verified``. The keeper is expected to run on a short cadence (every
15 minutes), so the default freshness budget here is 20 minutes.

This probe is offline by design: it reads one small file, never starts a
browser, never touches the network, never reads cookies, and never prints any
value taken from the status document. Only locally derived numbers (status
age) and fixed reason tokens appear in the output, so a poisoned or garbage
status file cannot leak text, credentials or terminal escapes into logs.

Exit codes (all failures are non-zero)::

    0   healthy   - verified, fresh, and published within the skew tolerance
    10  missing   - the status file does not exist (or is a broken symlink)
    11  malformed - unreadable, too large, not UTF-8 JSON, or wrong shape/types
    12  future    - updated_at is far in the future (bad clock or forged file)
    13  unhealthy - keeper reported a non-verified status, or an unknown token
    14  stale     - still "verified" but older than --max-age-seconds

Usage::

    scripts/yt_keeper_health.py --status-file ~/.relativ-yt-status.json
    scripts/yt_keeper_health.py --max-age-seconds 600

``--status-file`` falls back to ``$STATUS_PATH`` and then to the keeper's
default of ``~/.relativ-yt-status.json``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from dataclasses import dataclass
from pathlib import Path

# Status tokens the keeper can publish (see scripts/yt_cookie_keeper.py).
VERIFIED = "verified"
CHECKING = "checking"
AWAITING_MANUAL_IMPORT = "awaiting_manual_import"
INCOMPLETE_SESSION = "incomplete_session"
VERIFICATION_ERROR = "verification_error"
MANUAL_SIGN_IN_REQUIRED = "manual_sign_in_required"
TIMEOUT = "timeout"
RUNTIME_UNAVAILABLE = "runtime_unavailable"
PROBE_FAILED = "probe_failed"
STOPPED = "stopped"

KNOWN_STATUSES = frozenset(
    {
        VERIFIED,
        CHECKING,
        AWAITING_MANUAL_IMPORT,
        INCOMPLETE_SESSION,
        VERIFICATION_ERROR,
        "browser_error",
        MANUAL_SIGN_IN_REQUIRED,
        TIMEOUT,
        RUNTIME_UNAVAILABLE,
        PROBE_FAILED,
        STOPPED,
    }
)

REASON_HEALTHY = "healthy"
REASON_MISSING = "missing"
REASON_MALFORMED = "malformed"
REASON_FUTURE = "future"
REASON_UNHEALTHY = "unhealthy"
REASON_UNKNOWN_STATUS = "unknown_status"
REASON_STALE = "stale"

EXIT_HEALTHY = 0
EXIT_MISSING = 10
EXIT_MALFORMED = 11
EXIT_FUTURE = 12
EXIT_UNHEALTHY = 13
EXIT_STALE = 14

# 15-minute keeper cadence plus five minutes for probe delays.
DEFAULT_MAX_AGE_SECONDS = 20 * 60
# Small clock differences between the writer and this probe are harmless.
FUTURE_TOLERANCE_SECONDS = 5 * 60
# The keeper writes ~60 bytes; anything larger is not a real status document.
MAX_STATUS_BYTES = 4096

DEFAULT_STATUS_NAME = ".relativ-yt-status.json"


@dataclass(frozen=True)
class StatusReport:
    """Outcome of one status check. Contains no data copied from the file."""

    reason: str
    exit_code: int
    age_seconds: int | None = None

    @property
    def healthy(self) -> bool:
        return self.exit_code == EXIT_HEALTHY

    def summary(self) -> str:
        """Return a log-safe one-line summary (fixed tokens and digits only)."""

        if self.age_seconds is None:
            return f"[yt-keeper-health] {self.reason}"
        return f"[yt-keeper-health] {self.reason} age={self.age_seconds}s"


def default_status_file() -> Path:
    """Return the keeper's status path, honoring ``$STATUS_PATH``."""

    override = os.getenv("STATUS_PATH")
    if override:
        return Path(override)
    return Path.home() / DEFAULT_STATUS_NAME


def _finite_number(value: object) -> float | None:
    """Return ``value`` as a float, or None when it is not a finite number."""

    # bool is an int subclass, but True/False are not timestamps.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    try:
        return float(value)
    except OverflowError:
        return None


def _load(path: Path) -> tuple[dict[str, object] | None, str]:
    """Read and validate the document.

    Returns ``(payload, "")`` on success, else ``(None, reason)`` where reason
    is :data:`REASON_MISSING` or :data:`REASON_MALFORMED`. Nothing read from the
    file is ever returned for display.
    """

    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_STATUS_BYTES + 1)
    except (FileNotFoundError, NotADirectoryError):
        return None, REASON_MISSING
    except OSError:
        return None, REASON_MALFORMED

    if len(raw) > MAX_STATUS_BYTES:
        return None, REASON_MALFORMED
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None, REASON_MALFORMED
    if not isinstance(payload, dict):
        return None, REASON_MALFORMED

    ok = payload.get("ok")
    message = payload.get("message")
    if type(ok) is not bool:
        return None, REASON_MALFORMED
    if not isinstance(message, str):
        return None, REASON_MALFORMED
    if _finite_number(payload.get("updated_at")) is None:
        return None, REASON_MALFORMED
    return payload, ""


def check_status_file(
    status_file: str | os.PathLike[str],
    *,
    max_age_seconds: int = DEFAULT_MAX_AGE_SECONDS,
    now: float | None = None,
) -> StatusReport:
    """Classify the keeper's status document without touching the network.

    ``max_age_seconds`` must be a positive integer; ``now`` is injectable for
    tests and otherwise comes from :func:`time.time`. The check is fail-closed:
    anything unrecognized is classified as ``malformed`` or ``unhealthy`` and
    never as healthy. Only ``ok is True`` with ``message == "verified"`` and a
    confirmed audio and a fresh timestamp count as healthy.
    """

    if isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int):
        raise ValueError("max_age_seconds must be a positive integer")
    if max_age_seconds <= 0:
        raise ValueError("max_age_seconds must be a positive integer")

    moment = time.time() if now is None else _finite_number(now)
    if moment is None:
        raise ValueError("now must be a finite epoch timestamp")

    payload, reason = _load(Path(status_file))
    if payload is None:
        code = EXIT_MISSING if reason == REASON_MISSING else EXIT_MALFORMED
        return StatusReport(reason=reason, exit_code=code)

    updated_at = _finite_number(payload.get("updated_at"))
    if updated_at is None:  # pragma: no cover - _load already rejected this
        return StatusReport(reason=REASON_MALFORMED, exit_code=EXIT_MALFORMED)

    age = moment - updated_at
    age_seconds = int(round(age))
    if age_seconds < 0 and age >= -FUTURE_TOLERANCE_SECONDS:
        # A few seconds of jitter is not a stale or forged document.
        age_seconds = 0

    if age < -FUTURE_TOLERANCE_SECONDS:
        return StatusReport(REASON_FUTURE, EXIT_FUTURE, age_seconds)

    message = payload["message"]
    if message not in KNOWN_STATUSES:
        # An unrecognized token is a contract violation: never echo it.
        return StatusReport(REASON_UNKNOWN_STATUS, EXIT_UNHEALTHY, age_seconds)
    if payload.get("ok") is not True or message != VERIFIED or payload.get("audio_verified") is not True:
        return StatusReport(REASON_UNHEALTHY, EXIT_UNHEALTHY, age_seconds)
    if age > max_age_seconds:
        return StatusReport(REASON_STALE, EXIT_STALE, age_seconds)
    return StatusReport(REASON_HEALTHY, EXIT_HEALTHY, age_seconds)


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer") from None
    if value <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail when the YouTube cookie keeper status is missing, "
        "stale or not verified (offline; no browser or network).",
        epilog="exit codes: 0 healthy, 10 missing, 11 malformed, 12 future, "
        "13 unhealthy, 14 stale",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--status-file",
        type=Path,
        default=default_status_file(),
        help="keeper status JSON (default: $STATUS_PATH or "
        f"~/{DEFAULT_STATUS_NAME})",
    )
    parser.add_argument(
        "--max-age-seconds",
        type=_positive_int,
        default=DEFAULT_MAX_AGE_SECONDS,
        help=f"maximum age of a verified status (default: "
        f"{DEFAULT_MAX_AGE_SECONDS}s for 15-minute checks)",
    )
    args = parser.parse_args(argv)

    report = check_status_file(
        args.status_file, max_age_seconds=args.max_age_seconds
    )
    print(report.summary(), flush=True)
    return report.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
