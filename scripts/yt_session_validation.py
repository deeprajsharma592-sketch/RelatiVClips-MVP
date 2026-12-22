"""Offline validation for exported YouTube session cookies.

The helpers in this module are deliberately dependency-free so they can be used
by the residential downloader, worker preflight checks, and tests without
touching a browser, the network, or live cookie files.

Input is a sequence of Playwright cookie dictionaries with the shape::

    {
        "name": str,
        "value": str,
        "domain": str,
        "expires": int | float,  # -1 for a session cookie, else a Unix timestamp
        "path": str,
    }

Only cookies scoped to YouTube (``youtube.com``, ``.youtube.com`` or
``www.youtube.com``) count. A usable authenticated session needs at least four
distinct recognized auth cookie names, a primary identity cookie and a signing
cookie. Malformed entries never count, and ``valid_auth`` fails closed when any
entry is malformed.
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping
from typing import Any

# Cookie domains that are scoped to youtube.com (and therefore www.youtube.com).
YOUTUBE_DOMAINS = frozenset({"youtube.com", ".youtube.com", "www.youtube.com"})

PRIMARY_AUTH_COOKIES = frozenset({"SID", "__Secure-1PSID", "__Secure-3PSID"})
SIGNING_AUTH_COOKIES = frozenset(
    {"SAPISID", "__Secure-1PAPISID", "__Secure-3PAPISID"}
)
OTHER_RECOGNIZED_AUTH_COOKIES = frozenset({"HSID", "SSID", "APISID", "LOGIN_INFO"})

RECOGNIZED_AUTH_COOKIES = (
    PRIMARY_AUTH_COOKIES
    | SIGNING_AUTH_COOKIES
    | OTHER_RECOGNIZED_AUTH_COOKIES
)

MIN_RECOGNIZED_AUTH_NAMES = 4
SESSION_EXPIRES = -1
ROOT_PATH = "/"


def valid_domain(domain: Any) -> bool:
    """Return True only for the exact YouTube cookie domains we trust.

    The allow-list is intentionally exact (``youtube.com``, ``.youtube.com``,
    ``www.youtube.com``). Look-alikes such as ``m.youtube.com`` or
    ``youtube.com.evil``, whitespace-padded values, and non-string values are
    rejected so validation fails closed.
    """

    if not isinstance(domain, str):
        return False
    return domain in YOUTUBE_DOMAINS


def _well_formed_expiry(expires: Any) -> bool:
    """Return True when ``expires`` has a usable numeric representation."""

    # bool is an int subclass, but True/False are not timestamps.
    if isinstance(expires, bool) or not isinstance(expires, (int, float)):
        return False
    if isinstance(expires, float) and not math.isfinite(expires):
        return False
    return True


def _unexpired(expires: int | float) -> bool:
    """Return True for a live session cookie or a future Unix timestamp."""

    if expires == SESSION_EXPIRES:
        return True
    if expires <= 0:
        return False
    return expires > time.time()


def _malformed(entry: Any) -> bool:
    """Return True when a cookie entry cannot be interpreted safely."""

    if not isinstance(entry, Mapping):
        return True
    try:
        name = entry["name"]
        value = entry["value"]
        domain = entry["domain"]
        expires = entry["expires"]
        path = entry["path"]
    except (KeyError, TypeError):
        return True

    if not isinstance(name, str) or not name:
        return True
    if not isinstance(value, str):
        return True
    if not isinstance(domain, str):
        return True
    if not _well_formed_expiry(expires):
        return True
    if not isinstance(path, str):
        return True
    return False


def _usable_auth_cookie(entry: Mapping[str, Any]) -> bool:
    """Return True for a non-empty, unexpired, root-path YouTube cookie."""

    return (
        bool(entry["value"].strip())
        and valid_domain(entry["domain"])
        and _unexpired(entry["expires"])
        and entry["path"] == ROOT_PATH
    )


def _entries(cookies: Any) -> list[Any] | None:
    """Materialize the cookie iterable, or return None when it is not one."""

    try:
        return list(cookies)
    except Exception:
        # A broken iterable is just another malformed input; callers gate on
        # valid_auth(), so never leak an exception from validation.
        return None


def auth_names(cookies: Any) -> set[str]:
    """Return recognized auth cookie names from usable YouTube cookies.

    Malformed entries, non-YouTube cookies, expired cookies, empty values and
    non-root paths are ignored. Unknown cookie names such as ``PREF`` are not
    auth cookies and are not reported. This helper never raises and is intended
    for diagnostics; use :func:`valid_auth` as the authorization gate.
    """

    entries = _entries(cookies)
    if entries is None:
        return set()

    names: set[str] = set()
    for entry in entries:
        if _malformed(entry) or not _usable_auth_cookie(entry):
            continue
        name = entry["name"]
        if name in RECOGNIZED_AUTH_COOKIES:
            names.add(name)
    return names


def valid_auth(cookies: Any) -> bool:
    """Check structural completeness only. The browser must confirm sign-in.

    Requirements: every entry is well formed, and the usable YouTube cookies
    include at least four distinct recognized auth names, one primary cookie
    (``SID``/``__Secure-1PSID``/``__Secure-3PSID``) and one signing cookie
    (``SAPISID``/``__Secure-1PAPISID``/``__Secure-3PAPISID``). Any malformed
    entry fails the whole bundle closed.
    """

    entries = _entries(cookies)
    if entries is None:
        return False

    names: set[str] = set()
    for entry in entries:
        if _malformed(entry):
            return False
        if _usable_auth_cookie(entry):
            name = entry["name"]
            if name in RECOGNIZED_AUTH_COOKIES:
                names.add(name)

    return (
        len(names) >= MIN_RECOGNIZED_AUTH_NAMES
        and bool(names & PRIMARY_AUTH_COOKIES)
        and bool(names & SIGNING_AUTH_COOKIES)
    )
