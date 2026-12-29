"""Offline tests for scripts.yt_keeper_health.

Every fixture is synthetic and written to ``tmp_path``. Nothing here starts a
browser, reads real cookies, or touches the network, secrets or production.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

import pytest

from scripts.yt_keeper_health import (
    AWAITING_MANUAL_IMPORT,
    CHECKING,
    DEFAULT_MAX_AGE_SECONDS,
    DEFAULT_STATUS_NAME,
    EXIT_FUTURE,
    EXIT_HEALTHY,
    EXIT_MALFORMED,
    EXIT_MISSING,
    EXIT_STALE,
    EXIT_UNHEALTHY,
    FUTURE_TOLERANCE_SECONDS,
    INCOMPLETE_SESSION,
    KNOWN_STATUSES,
    MANUAL_SIGN_IN_REQUIRED,
    MAX_STATUS_BYTES,
    PROBE_FAILED,
    REASON_FUTURE,
    REASON_HEALTHY,
    REASON_MALFORMED,
    REASON_MISSING,
    REASON_STALE,
    REASON_UNHEALTHY,
    REASON_UNKNOWN_STATUS,
    RUNTIME_UNAVAILABLE,
    STOPPED,
    TIMEOUT,
    VERIFICATION_ERROR,
    VERIFIED,
    StatusReport,
    check_status_file,
    default_status_file,
    main,
)

NOW = 1_700_000_000.0


def wall_clock() -> float:
    """Current epoch, so CLI checks (which use the real clock) stay fresh."""

    return time.time()


def write_status(path: Path, payload: Any, *, raw: bytes | None = None) -> Path:
    """Write a synthetic status document (or raw bytes) and return its path."""

    if raw is not None:
        path.write_bytes(raw)
    elif isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def status(
    ok: bool = True, message: str = VERIFIED, updated_at: float = NOW
) -> dict[str, Any]:
    """A status document shaped exactly like the keeper's ``report()`` output."""

    return {"audio_verified": ok, "ok": ok, "message": message, "updated_at": updated_at}


def check(path: Path, *, max_age_seconds: int = DEFAULT_MAX_AGE_SECONDS) -> StatusReport:
    return check_status_file(path, max_age_seconds=max_age_seconds, now=NOW)


# --------------------------------------------------------------------------- #
# Happy path
# --------------------------------------------------------------------------- #


def test_verified_fresh_status_is_healthy(tmp_path: Path) -> None:
    report = check(write_status(tmp_path / "status.json", status()))

    assert report.healthy is True
    assert report.exit_code == EXIT_HEALTHY
    assert report.reason == REASON_HEALTHY
    assert report.age_seconds == 0


def test_healthy_report_allows_small_age(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status(updated_at=NOW - 90))

    report = check(path)

    assert report.exit_code == EXIT_HEALTHY
    assert report.age_seconds == 90


def test_integer_epoch_is_accepted(tmp_path: Path) -> None:
    path = write_status(
        tmp_path / "status.json",
        {"audio_verified": True, "ok": True, "message": VERIFIED, "updated_at": int(NOW) - 5},
    )

    assert check(path).exit_code == EXIT_HEALTHY


def test_path_may_be_a_string(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status())

    assert check_status_file(str(path), now=NOW).exit_code == EXIT_HEALTHY


def test_status_report_summary_is_log_safe() -> None:
    assert StatusReport(REASON_HEALTHY, EXIT_HEALTHY, 12).summary() == (
        "[yt-keeper-health] healthy age=12s"
    )
    assert StatusReport(REASON_MISSING, EXIT_MISSING).summary() == (
        "[yt-keeper-health] missing"
    )


# --------------------------------------------------------------------------- #
# Missing
# --------------------------------------------------------------------------- #


def test_missing_file_exits_missing(tmp_path: Path) -> None:
    report = check(tmp_path / "absent.json")

    assert report.exit_code == EXIT_MISSING
    assert report.healthy is False
    assert report.reason == REASON_MISSING
    assert report.age_seconds is None


def test_broken_symlink_is_missing(tmp_path: Path) -> None:
    link = tmp_path / "status.json"
    link.symlink_to(tmp_path / "does-not-exist.json")

    assert check(link).exit_code == EXIT_MISSING


# --------------------------------------------------------------------------- #
# Malformed
# --------------------------------------------------------------------------- #

MALFORMED_PAYLOADS: list[Any] = [
    "",
    "not json",
    "{",
    "[]",
    "null",
    "42",
    '"verified"',
    "[1, 2, 3]",
    {"message": VERIFIED, "updated_at": NOW},
    {"ok": True, "updated_at": NOW},
    {"ok": True, "message": VERIFIED},
    {"ok": 1, "message": VERIFIED, "updated_at": NOW},
    {"ok": 0, "message": VERIFIED, "updated_at": NOW},
    {"ok": "true", "message": VERIFIED, "updated_at": NOW},
    {"ok": None, "message": VERIFIED, "updated_at": NOW},
    {"ok": True, "message": 1, "updated_at": NOW},
    {"ok": True, "message": None, "updated_at": NOW},
    {"ok": True, "message": [VERIFIED], "updated_at": NOW},
    {"ok": True, "message": VERIFIED, "updated_at": "1700000000"},
    {"ok": True, "message": VERIFIED, "updated_at": None},
    {"ok": True, "message": VERIFIED, "updated_at": True},
    {"ok": True, "message": VERIFIED, "updated_at": False},
    {"ok": True, "message": VERIFIED, "updated_at": float("nan")},
    {"ok": True, "message": VERIFIED, "updated_at": float("inf")},
    {"ok": True, "message": VERIFIED, "updated_at": float("-inf")},
]


@pytest.mark.parametrize("payload", MALFORMED_PAYLOADS)
def test_malformed_payloads_exit_malformed(tmp_path: Path, payload: Any) -> None:
    report = check(write_status(tmp_path / "status.json", payload))

    assert report.exit_code == EXIT_MALFORMED
    assert report.reason == REASON_MALFORMED
    assert report.healthy is False


def test_non_utf8_file_is_malformed(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", None, raw=b"\xff\xfe{}")

    assert check(path).exit_code == EXIT_MALFORMED


def test_brace_json_with_trailing_garbage_is_malformed(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", '{"ok": true} trailing')

    assert check(path).exit_code == EXIT_MALFORMED


def test_oversized_file_is_malformed(tmp_path: Path) -> None:
    padded = json.dumps(status()) + (" " * MAX_STATUS_BYTES)

    path = write_status(tmp_path / "status.json", padded)

    assert path.stat().st_size > MAX_STATUS_BYTES
    assert check(path).exit_code == EXIT_MALFORMED


def test_directory_instead_of_file_is_malformed(tmp_path: Path) -> None:
    directory = tmp_path / "status.json"
    directory.mkdir()

    report = check(directory)

    assert report.exit_code == EXIT_MALFORMED
    assert report.reason == REASON_MALFORMED


def test_empty_file_is_malformed(tmp_path: Path) -> None:
    path = tmp_path / "status.json"
    path.write_bytes(b"")

    assert check(path).exit_code == EXIT_MALFORMED


def test_unknown_extra_keys_are_ignored(tmp_path: Path) -> None:
    payload = {**status(updated_at=NOW - 1), "cookie": "SID=opaque", "pid": 4242}

    assert check(write_status(tmp_path / "status.json", payload)).exit_code == EXIT_HEALTHY


# --------------------------------------------------------------------------- #
# Future timestamps
# --------------------------------------------------------------------------- #


def test_timestamp_beyond_tolerance_is_future(tmp_path: Path) -> None:
    offset = FUTURE_TOLERANCE_SECONDS + 1
    path = write_status(tmp_path / "status.json", status(updated_at=NOW + offset))

    report = check(path)

    assert report.exit_code == EXIT_FUTURE
    assert report.reason == REASON_FUTURE
    assert report.age_seconds == -offset


def test_far_future_timestamp_is_future(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status(updated_at=NOW + 86400))

    assert check(path).exit_code == EXIT_FUTURE


def test_timestamp_within_tolerance_is_not_future(tmp_path: Path) -> None:
    path = write_status(
        tmp_path / "status.json", status(updated_at=NOW + FUTURE_TOLERANCE_SECONDS)
    )

    report = check(path)

    assert report.exit_code == EXIT_HEALTHY
    assert report.age_seconds == 0


def test_small_clock_jitter_is_clamped_to_zero(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status(updated_at=NOW + 2))

    report = check(path)

    assert report.exit_code == EXIT_HEALTHY
    assert report.age_seconds == 0


# --------------------------------------------------------------------------- #
# Unhealthy keeper statuses
# --------------------------------------------------------------------------- #

UNHEALTHY_MESSAGES = [
    "browser_error",
    CHECKING,
    AWAITING_MANUAL_IMPORT,
    INCOMPLETE_SESSION,
    VERIFICATION_ERROR,
    MANUAL_SIGN_IN_REQUIRED,
    TIMEOUT,
    RUNTIME_UNAVAILABLE,
    PROBE_FAILED,
    STOPPED,
]


@pytest.mark.parametrize("message", UNHEALTHY_MESSAGES)
def test_known_non_verified_messages_are_unhealthy(
    tmp_path: Path, message: str
) -> None:
    path = write_status(tmp_path / "status.json", status(ok=False, message=message))

    report = check(path)

    assert report.exit_code == EXIT_UNHEALTHY
    assert report.reason == REASON_UNHEALTHY
    assert report.healthy is False


def test_verified_message_with_false_ok_is_unhealthy(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status(ok=False))

    assert check(path).exit_code == EXIT_UNHEALTHY


def test_unknown_message_token_is_unhealthy(tmp_path: Path) -> None:
    path = write_status(
        tmp_path / "status.json", status(ok=False, message="unexpected_status")
    )

    report = check(path)

    assert report.exit_code == EXIT_UNHEALTHY
    assert report.reason == REASON_UNKNOWN_STATUS


def test_unknown_message_wins_over_ok_flag(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status(ok=True, message="verified2"))

    report = check(path)

    assert report.exit_code == EXIT_UNHEALTHY
    assert report.reason == REASON_UNKNOWN_STATUS


def test_unhealthy_status_wins_over_staleness(tmp_path: Path) -> None:
    path = write_status(
        tmp_path / "status.json",
        status(ok=False, message=TIMEOUT, updated_at=NOW - DEFAULT_MAX_AGE_SECONDS * 10),
    )

    assert check(path).reason == REASON_UNHEALTHY


def test_all_known_tokens_are_covered() -> None:
    expected = {VERIFIED, *UNHEALTHY_MESSAGES}

    assert KNOWN_STATUSES == expected
    assert len(UNHEALTHY_MESSAGES) == len(set(UNHEALTHY_MESSAGES))


# --------------------------------------------------------------------------- #
# Staleness
# --------------------------------------------------------------------------- #


def test_status_older_than_default_budget_is_stale(tmp_path: Path) -> None:
    path = write_status(
        tmp_path / "status.json",
        status(updated_at=NOW - DEFAULT_MAX_AGE_SECONDS - 1),
    )

    report = check(path)

    assert report.exit_code == EXIT_STALE
    assert report.reason == REASON_STALE
    assert report.age_seconds == DEFAULT_MAX_AGE_SECONDS + 1


def test_status_exactly_at_budget_is_healthy(tmp_path: Path) -> None:
    path = write_status(
        tmp_path / "status.json", status(updated_at=NOW - DEFAULT_MAX_AGE_SECONDS)
    )

    assert check(path).exit_code == EXIT_HEALTHY


def test_default_budget_matches_fifteen_minute_checks() -> None:
    assert DEFAULT_MAX_AGE_SECONDS == 20 * 60


def test_custom_budget_marks_stale(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status(updated_at=NOW - 120))

    assert check(path).exit_code == EXIT_HEALTHY
    assert check(path, max_age_seconds=60).exit_code == EXIT_STALE
    assert check(path, max_age_seconds=121).exit_code == EXIT_HEALTHY


def test_verified_but_stale_is_not_healthy(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status(updated_at=NOW - 15 * 60 + 1))

    assert check(path, max_age_seconds=60).exit_code == EXIT_STALE
    assert check(path).exit_code == EXIT_HEALTHY


# --------------------------------------------------------------------------- #
# Argument validation
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("max_age", [0, -1, -DEFAULT_MAX_AGE_SECONDS, 60.0, True, False])
def test_invalid_max_age_raises(tmp_path: Path, max_age: Any) -> None:
    path = write_status(tmp_path / "status.json", status())

    with pytest.raises(ValueError):
        check_status_file(path, max_age_seconds=max_age, now=NOW)


@pytest.mark.parametrize("now", [float("nan"), float("inf"), "1700000000", True])
def test_invalid_now_raises(tmp_path: Path, now: Any) -> None:
    path = write_status(tmp_path / "status.json", status())

    with pytest.raises(ValueError):
        check_status_file(path, max_age_seconds=60, now=now)


def test_now_defaults_to_wall_clock(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status(updated_at=0))

    # updated_at=0 is 1970: always stale against the real clock.
    assert check_status_file(path, max_age_seconds=60).exit_code == EXIT_STALE


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def test_cli_healthy_exits_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write_status(tmp_path / "status.json", status(updated_at=wall_clock() - 30))

    code = main(["--status-file", str(path), "--max-age-seconds", "60"])

    out = capsys.readouterr().out
    assert code == EXIT_HEALTHY
    assert "[yt-keeper-health] healthy" in out


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (status(ok=False, message=TIMEOUT), EXIT_UNHEALTHY),
        (status(updated_at=NOW - DEFAULT_MAX_AGE_SECONDS - 60), EXIT_STALE),
        (status(updated_at=wall_clock() + 3600), EXIT_FUTURE),
        ("not json", EXIT_MALFORMED),
        (status(ok=1), EXIT_MALFORMED),
    ],
)
def test_cli_exit_codes_are_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], payload: Any, expected: int
) -> None:
    path = write_status(tmp_path / "status.json", payload)

    code = main(["--status-file", str(path)])

    assert code == expected
    assert code != 0
    assert capsys.readouterr().out.strip()


def test_cli_missing_file_is_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "absent.json"

    code = main(["--status-file", str(path)])

    out = capsys.readouterr().out
    assert code == EXIT_MISSING
    assert "missing" in out
    # The probe never echoes the path or any file content into logs.
    assert str(path) not in out


def test_cli_status_file_falls_back_to_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_status(tmp_path / "env-status.json", status(updated_at=wall_clock()))
    monkeypatch.setenv("STATUS_PATH", str(path))

    assert main([]) == EXIT_HEALTHY
    assert "[yt-keeper-health] healthy" in capsys.readouterr().out


def test_cli_reports_stale_in_shared_status_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_status(
        tmp_path / "shared.json", status(updated_at=NOW - DEFAULT_MAX_AGE_SECONDS - 1)
    )
    monkeypatch.setenv("STATUS_PATH", str(path))

    assert main([]) == EXIT_STALE
    assert "stale" in capsys.readouterr().out


def test_default_status_file_honors_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STATUS_PATH", str(tmp_path / "custom.json"))
    assert default_status_file() == tmp_path / "custom.json"

    monkeypatch.delenv("STATUS_PATH")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert default_status_file() == tmp_path / DEFAULT_STATUS_NAME


def test_cli_rejects_non_positive_max_age(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status())

    for value in ("0", "-5", "abc", ""):
        with pytest.raises(SystemExit) as excinfo:
            main(["--status-file", str(path), "--max-age-seconds", value])
        assert excinfo.value.code != 0


def test_cli_rejects_unknown_flags() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--nope"])

    assert excinfo.value.code != 0


def test_cli_never_prints_untrusted_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "SID=super-secret-cookie-value"
    escape = "\x1b[31mFORGED\x1b[0m"
    payload = {
        "ok": True,
        "message": f"{escape} {secret}",
        "updated_at": NOW,
        "cookie": secret,
        "note": "/etc/shadow",
    }
    path = write_status(tmp_path / "status.json", payload)

    code = main(["--status-file", str(path)])

    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == EXIT_UNHEALTHY
    assert secret not in output
    assert "FORGED" not in output
    assert "\x1b" not in output
    assert "/etc/shadow" not in output
    assert str(path) not in output


def test_cli_output_is_a_single_safe_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_status(tmp_path / "status.json", status(updated_at=wall_clock()))

    main(["--status-file", str(path)])

    out = capsys.readouterr().out
    assert out.count("\n") == 1
    assert out.startswith("[yt-keeper-health] ")
    assert all(ch.isascii() for ch in out)


def test_probe_does_not_modify_the_status_file(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status(updated_at=NOW - 5))
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns

    check(path)

    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == mtime


def test_fractional_age_is_rounded(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status(updated_at=NOW - 10.4))

    assert check(path).age_seconds == 10

    path = write_status(tmp_path / "status.json", status(updated_at=NOW - 10.6))

    assert check(path).age_seconds == 11


def test_negative_age_is_reported_for_future(tmp_path: Path) -> None:
    path = write_status(tmp_path / "status.json", status(updated_at=NOW + 7200))

    report = check(path)

    assert report.exit_code == EXIT_FUTURE
    assert report.age_seconds == -7200
    assert math.isfinite(report.age_seconds)


def test_metadata_only_status_cannot_pass(tmp_path):
    legacy = status()
    del legacy["audio_verified"]
    assert check(write_status(tmp_path / "old", legacy)).exit_code == EXIT_UNHEALTHY
