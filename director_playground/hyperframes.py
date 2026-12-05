"""Thin, isolated wrappers around the pinned HyperFrames CLI.

The playground never imports the product's backend.  It invokes the same
``npx -y hyperframes@0.9.104`` command the edit engine uses, parses the JSON
envelopes, and turns every failure (missing npx, timeout, non-zero exit, bad
JSON) into a structured result instead of an exception.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

DEFAULT_VERSION = "0.9.104"
CLI_ENV = "DIRECTOR_PLAYGROUND_HYPERFRAMES_CLI"
VERSION_ENV = "DIRECTOR_PLAYGROUND_HYPERFRAMES_VERSION"

_ERROR_SEVERITIES = {"error", "fatal", "critical"}
_WARNING_SEVERITIES = {"warning", "warn"}
_QUALITIES = {"draft", "looks", "delivery", "standard", "high"}
_FORMATS = {"mp4", "webm", "mov", "gif"}


def cli_command() -> list[str]:
    """Return the HyperFrames command, pinned unless explicitly overridden."""
    raw = os.environ.get(CLI_ENV, "").strip()
    if raw:
        return shlex.split(raw)
    version = os.environ.get(VERSION_ENV, DEFAULT_VERSION).strip() or DEFAULT_VERSION
    return ["npx", "-y", f"hyperframes@{version}"]


def cli_description() -> str:
    return " ".join(cli_command())


def cli_available() -> bool:
    command = cli_command()
    return bool(command) and (shutil.which(command[0]) is not None or Path(command[0]).exists())


@dataclass
class CommandResult:
    ok: bool
    command: list[str]
    returncode: int = -1
    stdout: str = ""
    stderr: str = ""
    error: str = ""
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "command": self.command,
            "returncode": self.returncode,
            "seconds": round(self.seconds, 3),
            "error": self.error,
        }


@dataclass
class LintResult:
    ok: bool
    command: list[str] = field(default_factory=list)
    returncode: int = -1
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    info: list[str] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "command": self.command,
            "returncode": self.returncode,
            "errors": self.errors,
            "warnings": self.warnings,
            "info": self.info,
            "findings": self.findings,
            "raw": self.raw,
            "error": self.error,
            "seconds": round(self.seconds, 3),
        }


@dataclass
class SnapshotResult:
    ok: bool
    command: list[str] = field(default_factory=list)
    returncode: int = -1
    output_dir: str = ""
    frames: list[dict[str, Any]] = field(default_factory=list)
    contact_sheets: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str = ""
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "command": self.command,
            "returncode": self.returncode,
            "output_dir": self.output_dir,
            "frames": self.frames,
            "contact_sheets": self.contact_sheets,
            "raw": self.raw,
            "errors": self.errors,
            "warnings": self.warnings,
            "error": self.error,
            "seconds": round(self.seconds, 3),
        }


@dataclass
class RenderResult:
    ok: bool
    command: list[str] = field(default_factory=list)
    returncode: int = -1
    output_path: str = ""
    bytes: int = 0
    duration_s: float = 0.0
    lint_errors: list[str] = field(default_factory=list)
    lint_warnings: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "command": self.command,
            "returncode": self.returncode,
            "output_path": self.output_path,
            "bytes": self.bytes,
            "duration_s": round(self.duration_s, 3),
            "lint_errors": self.lint_errors,
            "lint_warnings": self.lint_warnings,
            "raw": self.raw,
            "error": self.error,
            "seconds": round(self.seconds, 3),
        }


@dataclass
class CheckResult:
    ok: bool
    command: list[str] = field(default_factory=list)
    returncode: int = -1
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    info: list[str] = field(default_factory=list)
    sections: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)
    browser_skipped: bool = False
    error: str = ""
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "command": self.command,
            "returncode": self.returncode,
            "errors": self.errors,
            "warnings": self.warnings,
            "info": self.info,
            "sections": self.sections,
            "raw": self.raw,
            "browser_skipped": self.browser_skipped,
            "error": self.error,
            "seconds": round(self.seconds, 3),
        }


@dataclass
class TimelineResult:
    ok: bool
    command: list[str] = field(default_factory=list)
    returncode: int = -1
    timeline: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "command": self.command,
            "returncode": self.returncode,
            "timeline": self.timeline,
            "raw": self.raw,
            "error": self.error,
            "seconds": round(self.seconds, 3),
        }


def run_command(
    args: Sequence[str],
    *,
    timeout: float = 180.0,
    cwd: str | Path | None = None,
) -> CommandResult:
    """Run the CLI and capture output.  Never raises for CLI/environment errors."""
    command = [str(part) for part in args]
    env = os.environ.copy()
    env.setdefault("NO_COLOR", "1")
    started = time.monotonic()
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            cwd=str(cwd) if cwd else None,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = _as_text(exc.stdout)
        stderr = _as_text(exc.stderr)
        return CommandResult(
            ok=False,
            command=command,
            stdout=stdout,
            stderr=stderr,
            error=f"{command[0]} timed out after {timeout:g}s",
            seconds=time.monotonic() - started,
        )
    except FileNotFoundError as exc:
        return CommandResult(
            ok=False,
            command=command,
            error=f"HyperFrames CLI not found: {exc}",
            seconds=time.monotonic() - started,
        )
    except OSError as exc:
        return CommandResult(
            ok=False,
            command=command,
            error=f"could not start HyperFrames CLI: {exc}",
            seconds=time.monotonic() - started,
        )

    elapsed = time.monotonic() - started
    return CommandResult(
        ok=proc.returncode == 0,
        command=command,
        returncode=proc.returncode,
        stdout=proc.stdout or "",
        stderr=proc.stderr or "",
        error="" if proc.returncode == 0 else _tail(proc.stderr or proc.stdout),
        seconds=elapsed,
    )


def lint(project: str | Path, *, timeout: float = 180.0, verbose: bool = False) -> LintResult:
    """Run ``hyperframes lint --json`` and split findings by severity."""
    command = [*cli_command(), "lint", str(project), "--json"]
    if verbose:
        command.append("--verbose")
    result = run_command(command, timeout=timeout)
    payload = _payload(result)
    if not isinstance(payload, dict):
        return LintResult(
            ok=False,
            command=result.command,
            returncode=result.returncode,
            error=result.error or "lint produced no JSON",
            seconds=result.seconds,
        )

    errors: list[str] = []
    warnings: list[str] = []
    info: list[str] = []
    findings = [item for item in (payload.get("findings") or []) if isinstance(item, Mapping)]
    for finding in findings:
        severity = str(finding.get("severity") or finding.get("level") or "error").lower()
        line = _finding_text(finding)
        if severity in _ERROR_SEVERITIES:
            errors.append(line)
        elif severity in _WARNING_SEVERITIES:
            warnings.append(line)
        else:
            info.append(line)

    if payload.get("errorCount") and not errors:
        errors.append(f"{payload['errorCount']} lint error(s) reported without findings")

    ok = bool(payload.get("ok", not errors)) and not errors
    return LintResult(
        ok=ok,
        command=result.command,
        returncode=result.returncode,
        errors=errors,
        warnings=warnings,
        info=info,
        findings=[dict(item) for item in findings],
        raw=payload,
        error="" if ok else ("; ".join(errors) or result.error),
        seconds=result.seconds,
    )


def snapshot(
    project: str | Path,
    output_dir: str | Path,
    *,
    at: Sequence[float] | str | None = None,
    frames: int | None = None,
    timeout: float = 180.0,
    include_end: bool = True,
    composition: str | None = None,
) -> SnapshotResult:
    """Capture preview PNG frames with ``hyperframes snapshot``.

    ``at`` and ``frames`` are mutually exclusive in practice: when ``at`` is
    present those exact seconds are captured, otherwise ``frames`` evenly
    spaced stills are sampled.
    """
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    command = [*cli_command(), "snapshot", str(project), "--output", str(output), "--json"]
    if at:
        stamps = at if isinstance(at, str) else ",".join(_number(value) for value in at)
        command.extend(["--at", stamps])
    elif frames:
        command.extend(["--frames", str(int(frames))])
    if composition:
        command.extend(["--composition", str(composition)])
    if not include_end:
        command.append("--no-end")

    result = run_command(command, timeout=timeout)
    payload = _payload(result)
    if not isinstance(payload, dict):
        payload = {}

    errors: list[str] = []
    captured: list[dict[str, Any]] = []
    for item in payload.get("frames") or []:
        if not isinstance(item, Mapping):
            continue
        path = Path(str(item.get("path") or "")).expanduser()
        if not path.is_absolute():
            path = output / path
        path = path.resolve()
        captured.append({"path": str(path), "time": item.get("time")})
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"snapshot frame missing or empty: {path}")

    if not captured:
        # Older CLI output or a partial failure: fall back to the files on disk.
        captured = [
            {"path": str(path.resolve()), "time": None}
            for path in sorted(output.glob("*.png"))
        ]

    if captured and not errors:
        missing = [
            item["path"]
            for item in captured
            if not Path(item["path"]).is_file() or Path(item["path"]).stat().st_size == 0
        ]
        errors.extend(f"snapshot frame missing or empty: {path}" for path in missing)

    contact_sheets = [
        str(Path(str(sheet)).resolve()) for sheet in (payload.get("contactSheets") or [])
    ]
    ok = result.returncode == 0 and bool(captured) and not errors
    return SnapshotResult(
        ok=ok,
        command=result.command,
        returncode=result.returncode,
        output_dir=str(output.resolve()),
        frames=captured,
        contact_sheets=contact_sheets,
        raw=payload,
        errors=errors,
        error="" if ok else (result.error or "; ".join(errors) or "snapshot produced no frames"),
        seconds=result.seconds,
    )


def render(
    project: str | Path,
    output_path: str | Path,
    *,
    start: float | None = None,
    end: float | None = None,
    fps: int = 30,
    quality: str = "draft",
    output_format: str = "mp4",
    workers: int = 1,
    timeout: float = 1200.0,
    run_lint: bool = True,
    composition: str | None = None,
) -> RenderResult:
    """Render a short preview MP4 (or another format) with ``hyperframes render``."""
    if quality not in _QUALITIES:
        raise ValueError(f"quality must be one of {sorted(_QUALITIES)}, got {quality!r}")
    if output_format not in _FORMATS:
        raise ValueError(f"format must be one of {sorted(_FORMATS)}, got {output_format!r}")

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    lint_errors: list[str] = []
    lint_warnings: list[str] = []
    if run_lint:
        linted = lint(project)
        lint_errors = list(linted.errors)
        lint_warnings = list(linted.warnings)
        if lint_errors:
            return RenderResult(
                ok=False,
                lint_errors=lint_errors,
                lint_warnings=lint_warnings,
                error="lint failed; render skipped",
            )

    command = [
        *cli_command(),
        "render",
        str(project),
        "--output",
        str(target),
        "--fps",
        str(int(fps)),
        "--quality",
        quality,
        "--format",
        output_format,
        "--workers",
        str(max(1, int(workers))),
        "--quiet",
    ]
    if start is not None:
        command.extend(["--start", _number(start)])
    if end is not None:
        command.extend(["--end", _number(end)])
    if composition:
        command.extend(["-c", str(composition)])

    result = run_command(command, timeout=timeout)
    payload = _payload(result)
    if not isinstance(payload, dict):
        payload = {}

    size = target.stat().st_size if target.is_file() else 0
    ok = result.returncode == 0 and size > 0
    error = ""
    if not ok:
        error = result.error or f"render failed ({result.returncode}) for {target}"
    return RenderResult(
        ok=ok,
        command=result.command,
        returncode=result.returncode,
        output_path=str(target.resolve()),
        bytes=size,
        duration_s=_probe_duration(target) if ok else 0.0,
        lint_errors=lint_errors,
        lint_warnings=lint_warnings,
        raw=payload,
        error=error,
        seconds=result.seconds,
    )


def check(project: str | Path, *, timeout: float = 300.0, no_cache: bool = True) -> CheckResult:
    """Run ``hyperframes check --json`` (lint + runtime + layout)."""
    command = [*cli_command(), "check", str(project), "--json"]
    if no_cache:
        command.append("--no-cache")
    result = run_command(command, timeout=timeout)
    payload = _payload(result)
    if not isinstance(payload, dict):
        return CheckResult(
            ok=False,
            command=result.command,
            returncode=result.returncode,
            error=result.error or "check produced no JSON",
            seconds=result.seconds,
        )

    errors: list[str] = []
    warnings: list[str] = []
    info: list[str] = []
    sections: dict[str, Any] = {}
    for name in ("lint", "runtime", "layout", "motion", "contrast", "craft", "audio", "hdr"):
        section = payload.get(name)
        if not isinstance(section, Mapping):
            continue
        sections[name] = {
            "ok": section.get("ok"),
            "errorCount": section.get("errorCount", 0),
            "warningCount": section.get("warningCount", 0),
            "infoCount": section.get("infoCount", 0),
        }
        for finding in section.get("findings") or []:
            if not isinstance(finding, Mapping):
                continue
            severity = str(finding.get("severity") or "error").lower()
            line = _finding_text(finding)
            if severity in _ERROR_SEVERITIES:
                errors.append(f"{name}: {line}")
            elif severity in _WARNING_SEVERITIES:
                warnings.append(f"{name}: {line}")
            else:
                info.append(f"{name}: {line}")

    ok = bool(payload.get("ok")) and not errors
    return CheckResult(
        ok=ok,
        command=result.command,
        returncode=result.returncode,
        errors=errors,
        warnings=warnings,
        info=info,
        sections=sections,
        raw=payload,
        browser_skipped=bool(payload.get("browserSkipped")),
        error="" if ok else ("; ".join(errors) or result.error or "check failed"),
        seconds=result.seconds,
    )


def timeline(project: str | Path, *, timeout: float = 180.0) -> TimelineResult:
    """Read the project's tracks and clips via ``hyperframes timeline --json``."""
    command = [*cli_command(), "timeline", str(project), "--json"]
    result = run_command(command, timeout=timeout)
    payload = _payload(result)
    timeline_payload = payload.get("timeline") if isinstance(payload, dict) else None
    if not isinstance(timeline_payload, dict):
        return TimelineResult(
            ok=False,
            command=result.command,
            returncode=result.returncode,
            error=result.error or "timeline produced no JSON",
            seconds=result.seconds,
        )
    return TimelineResult(
        ok=result.returncode == 0,
        command=result.command,
        returncode=result.returncode,
        timeline=timeline_payload,
        raw=payload if isinstance(payload, dict) else {},
        error="" if result.returncode == 0 else (result.error or "timeline failed"),
        seconds=result.seconds,
    )


def _payload(result: CommandResult) -> Any:
    for text in (result.stdout, result.stderr):
        payload = _extract_json(text)
        if payload is not None:
            return payload
    return None


def _extract_json(text: str) -> Any:
    """Return the JSON value with the largest span in *text*.

    The CLI prints human progress before its JSON envelope, so we try every
    ``{``/``[`` and keep the decode that reaches furthest; nested objects decode
    to a smaller span and therefore lose to the root envelope.
    """
    if not text:
        return None
    stripped = text.strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    best: Any = None
    best_end = -1
    for index, char in enumerate(text):
        if char not in "{[":
            continue
        try:
            value, end = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, (dict, list)) and end > best_end:
            best, best_end = value, end
    return best


def _finding_text(finding: Mapping[str, Any]) -> str:
    rule = finding.get("rule") or finding.get("code") or finding.get("id") or ""
    message = (
        finding.get("message")
        or finding.get("detail")
        or finding.get("text")
        or finding.get("title")
        or json.dumps(dict(finding), sort_keys=True)
    )
    where = finding.get("file") or finding.get("path") or finding.get("sourceFile") or ""
    if where and Path(str(where)).name not in str(message):
        message = f"{Path(str(where)).name}: {message}"
    return f"{rule}: {message}" if rule else str(message)


def _probe_duration(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe or not path.is_file():
        return 0.0
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        return float((proc.stdout or "").strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0.0


def _number(value: float) -> str:
    return f"{float(value):g}"


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _tail(text: str, lines: int = 12) -> str:
    return "\n".join((text or "").strip().splitlines()[-lines:])
