"""Deterministic post-render integrity probe.

The vision critic samples a handful of stills, so a damaged packet at 32 s, a
two-second freeze or a black gap can reach the Clip Vault untouched. This
module decodes the rendered file once and reports those defects with a
timestamp, so the render loop can re-render instead of publishing a broken clip.

It is intentionally cheap (one decode of a 30-60 s vertical clip), fail-open
when ffmpeg is unavailable, and it never judges story quality -- the LLM
critic still owns that.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence, Tuple

DEFAULT_TIMEOUT_S = 120.0
DEFAULT_BLACK_MIN_S = 2.0
DEFAULT_FREEZE_MIN_S = 3.0

_DECODE_ERROR_RE = re.compile(
    r"error while decoding|invalid nal|corrupt|concealing|missing packet|"
    r"packet corrupt|decode_slice_header|truncated|no frame",
    re.IGNORECASE,
)
_BLACK_RE = re.compile(r"black_start:\s*([0-9.]+)\s+black_end:\s*([0-9.]+)")
_FREEZE_RE = re.compile(r"freeze_start:\s*([0-9.]+)")
_OUT_TIME_RE = re.compile(r"out_time_us=(\d+)")

Runner = Callable[[Sequence[str], float], Tuple[int, str, str]]


@dataclass
class RenderIntegrity:
    ok: bool
    issues: list[str] = field(default_factory=list)
    broken_at_s: Optional[float] = None
    decode_errors: int = 0
    checked: bool = True

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "issues": list(self.issues),
            "broken_at_s": self.broken_at_s,
            "decode_errors": self.decode_errors,
            "checked": self.checked,
        }

    def summary(self) -> str:
        """One user-facing sentence naming the first defect and where it is."""
        if not self.issues:
            return "the rendered clip looks intact"
        where = f" near {self.broken_at_s:.1f}s" if self.broken_at_s is not None else ""
        return f"{self.issues[0]}{where}"


def _run(cmd: Sequence[str], timeout_s: float) -> Tuple[int, str, str]:
    proc = subprocess.run(
        list(cmd), capture_output=True, text=True, timeout=timeout_s, check=False,
    )
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "") or default)
    except ValueError:
        return default


def check_render(
    path: Optional[str],
    *,
    runner: Optional[Runner] = None,
    ffmpeg: Optional[str] = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    black_min_s: Optional[float] = None,
    freeze_min_s: Optional[float] = None,
) -> RenderIntegrity:
    """Decode ``path`` and report broken packets, black gaps and freezes."""
    black_min_s = _float_env("RENDER_BLACK_MIN_S", DEFAULT_BLACK_MIN_S) if black_min_s is None else black_min_s
    freeze_min_s = _float_env("RENDER_FREEZE_MIN_S", DEFAULT_FREEZE_MIN_S) if freeze_min_s is None else freeze_min_s

    if not path:
        # The renderer only returns a dict after writing its file; a missing
        # path means the probe was handed a stub, not a broken encode.
        return RenderIntegrity(True, ["integrity probe skipped (no rendered file)"], checked=False)
    target = Path(path)
    try:
        if not target.is_file():
            return RenderIntegrity(True, ["integrity probe skipped (no rendered file)"], checked=False)
        if target.stat().st_size == 0:
            return RenderIntegrity(False, ["the render produced an empty file"])
    except OSError:
        return RenderIntegrity(False, ["the rendered file is unreadable"])

    exe = ffmpeg or shutil.which("ffmpeg")
    if not exe:
        # Fail open: never block publishing because a probe is unavailable.
        return RenderIntegrity(True, ["integrity probe skipped (ffmpeg unavailable)"], checked=False)

    cmd = [
        exe, "-hide_banner", "-nostdin", "-nostats",
        "-loglevel", "info",
        "-progress", "pipe:1",
        "-i", str(target),
        "-map", "0:v:0", "-an",
        "-vf", f"blackdetect=d={black_min_s:.2f}:pix_th=0.10,freezedetect=n=0.003:d={freeze_min_s:.2f}",
        "-f", "null", "-",
    ]
    try:
        returncode, stdout, stderr = (runner or _run)(cmd, timeout_s)
    except subprocess.TimeoutExpired:
        return RenderIntegrity(False, ["the render could not be decoded within the probe timeout"])
    except Exception as exc:  # pragma: no cover - defensive
        return RenderIntegrity(True, [f"integrity probe failed open ({type(exc).__name__})"], checked=False)

    last_s: Optional[float] = None
    for line in (stdout or "").splitlines():
        match = _OUT_TIME_RE.search(line)
        if match:
            try:
                last_s = int(match.group(1)) / 1_000_000.0
            except ValueError:
                pass

    issues: list[str] = []
    decode_errors = 0
    broken_at: Optional[float] = None

    for raw in (stderr or "").splitlines():
        line = raw.strip()
        black = _BLACK_RE.search(line)
        if black:
            start, end = float(black.group(1)), float(black.group(2))
            if end - start >= black_min_s:
                issues.append(f"{end - start:.1f}s black gap at {start:.1f}s")
                broken_at = start if broken_at is None else min(broken_at, start)
            continue
        freeze = _FREEZE_RE.search(line)
        if freeze:
            start = float(freeze.group(1))
            issues.append(f"frozen frame at {start:.1f}s")
            broken_at = start if broken_at is None else min(broken_at, start)
            continue
        if _DECODE_ERROR_RE.search(line):
            decode_errors += 1
            if broken_at is None:
                broken_at = last_s
            continue

    if decode_errors:
        issues.insert(0, "a damaged frame (missing packet in the render)")
    if returncode != 0 and not issues:
        issues.append("the renderer exited with an error")

    # Prefer the earliest concrete timestamp for the user-facing message.
    if broken_at is not None and decode_errors and last_s is not None:
        broken_at = min(broken_at, last_s)

    return RenderIntegrity(not issues, issues, broken_at, decode_errors)


def describe_failure(integrity: RenderIntegrity) -> str:
    """Reason attached to a clip that could not be published."""
    return f"render integrity: {integrity.summary()}" if integrity.issues else "render integrity: failed"


if __name__ == "__main__":  # pragma: no cover - manual probe
    import sys

    report = check_render(sys.argv[1] if len(sys.argv) > 1 else "")
    print(json.dumps(report.to_dict(), indent=2))
