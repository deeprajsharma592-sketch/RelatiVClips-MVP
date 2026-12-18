"""Opt-in scope for YouTube source fetches.

A job may carry ``creative_options.source_window``. Today that window only
restricts selection; the audio and video are fetched for the whole source. When
this module says a job is in scope, the fetchers may request only the padded
window, which cuts download, ASR and YouTube load for long sources.

Rollout is controlled at admission so a retry keeps the mode recorded in
``job_payload``:

- WINDOW_FETCH_ENABLED=0        -> off everywhere (default)
- WINDOW_FETCH_TEST_EMAILS=a,b  -> always on for those accounts
- WINDOW_FETCH_PERCENT=0..100   -> deterministic share of task ids (canary)
"""
from __future__ import annotations

import hashlib
import os
from typing import Iterable, Optional, Tuple

Window = Tuple[int, int]


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name, default) or "").strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def fetch_pad_seconds() -> int:
    """Extra context around the user's window. Selection never uses the pad."""
    return max(0, min(120, _env_int("WINDOW_FETCH_PAD_SECONDS", 20)))


def padded_window(
    source_window: Optional[Iterable], duration_s: float, *, pad: Optional[int] = None
) -> Optional[Window]:
    """Return the range to fetch, or ``None`` when the job is not windowed.

    The returned range is absolute source time and includes a small context pad
    on both sides so a story that starts just before the slider is not clipped.
    """
    if not source_window:
        return None
    try:
        start, end = (int(round(float(v))) for v in source_window)
    except (TypeError, ValueError):
        return None
    if not 0 <= start < end:
        return None
    pad = fetch_pad_seconds() if pad is None else max(0, int(pad))
    duration = max(0, int(round(float(duration_s or 0))))
    left = max(0, start - pad)
    right = end + pad
    if duration:
        right = min(duration, right)
    if right <= left:
        return None
    return left, right


def _email_allowed(email: Optional[str]) -> bool:
    if not email:
        return False
    allowed = {
        value.strip().lower()
        for value in _env("WINDOW_FETCH_TEST_EMAILS").split(",")
        if value.strip()
    }
    return email.strip().lower() in allowed


def _canary_bucket(task_id: str) -> int:
    digest = hashlib.sha256((task_id or "").encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 100


def enabled_for(task_id: str, email: Optional[str] = None) -> bool:
    """True when this job may fetch only its window."""
    if _env("WINDOW_FETCH_ENABLED", "0").lower() not in {"1", "true", "yes", "on"}:
        return False
    if _email_allowed(email):
        return True
    percent = max(0, min(100, _env_int("WINDOW_FETCH_PERCENT", 0)))
    return percent > 0 and _canary_bucket(task_id) < percent


def mode_for(task_id: str, email: Optional[str], source_window: Optional[Iterable]) -> str:
    """Recorded in ``job_payload`` so a retry repeats the same transport."""
    if not source_window:
        return "off"
    return "window" if enabled_for(task_id, email) else "off"
