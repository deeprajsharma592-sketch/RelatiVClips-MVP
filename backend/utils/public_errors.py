"""Turn internal exceptions into user-safe messages.

Log the full exception server-side; never return traceback lines, absolute
paths, or provider SDK internals to a browser.
"""

from __future__ import annotations

from typing import Any

DEFAULT_MESSAGE = "Something went wrong while processing this request. Please retry."

_UNSAFE_MARKERS = (
    "/app/",
    "/Users/",
    "/home/",
    "/tmp/",
    "Traceback",
    'File "',
    " line ",
    "asyncpg",
    "sqlalchemy",
    "httpx.",
    "stripe.",
)


def public_error(exc: Any, fallback: str = DEFAULT_MESSAGE) -> str:
    """Return a short message unless the text leaks internals."""
    try:
        text = str(exc).strip().splitlines()[0].strip()
    except Exception:
        return fallback
    if not text:
        return fallback
    if len(text) > 300:
        text = text[:300].rstrip()
    lowered = text.lower()
    if any(marker.lower() in lowered for marker in _UNSAFE_MARKERS):
        return fallback
    return text
