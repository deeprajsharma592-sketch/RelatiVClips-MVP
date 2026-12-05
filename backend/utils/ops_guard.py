"""Fail-closed guard for legacy operator/debug endpoints.

The routes below were built for a single-developer machine. On a public host
they can install packages, run git, spawn yt-dlp, burn LLM credits, list every
rendered clip, or reveal database details. They must never be reachable from
the public internet by default.

Policy
------
* ``ENABLE_OPS_ROUTES`` defaults to off, in every environment.
* When enabled outside production, requests are allowed (local development).
* When enabled in production, the request must carry ``X-Ops-Token`` matching
  the ``OPS_TOKEN`` environment variable. If ``OPS_TOKEN`` is missing, the
  request is denied.
* A denied request returns 404, not 403, so the route's existence is not
  advertised.
"""

from __future__ import annotations

import hmac
import os
from typing import Mapping

_TRUTHY = {"1", "true", "yes", "on"}
_PRODUCTION = {"production", "prod"}

# Exact paths.
_OPS_EXACT = {
    "/clips",
    "/llm-status",
    "/cost-status",
    "/anthropic-models",
    "/smoke-test-llm",
    "/proxy-status",
    "/cookie-status",
    "/vram",
    "/ytdlp-server.py",
    "/api/v1/debug-db",
    "/api/v1/tasks/recent",
}

# Prefix paths (``/debug/`` also covers ``/debug`` via the exact check below).
_OPS_PREFIXES = (
    "/debug",
    "/clips/",
    "/admin/git-pull",
    "/admin/upgrade-ytdlp",
    "/admin/install-deps",
    "/admin/cache",
)


def is_ops_path(path: str) -> bool:
    """Return True for legacy operator/debug routes that are not public."""
    if not path:
        return False
    if path in _OPS_EXACT:
        return True
    return any(path == prefix.rstrip("/") or path.startswith(prefix) for prefix in _OPS_PREFIXES)


def ops_routes_enabled() -> bool:
    return os.getenv("ENABLE_OPS_ROUTES", "0").strip().lower() in _TRUTHY


def is_production() -> bool:
    env = (
        os.getenv("APP_ENV")
        or os.getenv("ENVIRONMENT")
        or os.getenv("ENV")
        or "development"
    )
    return env.strip().lower() in _PRODUCTION


def ops_request_allowed(headers: Mapping[str, str]) -> bool:
    """Authorize an operator request using the current environment."""
    if not ops_routes_enabled():
        return False
    if not is_production():
        return True

    expected = os.getenv("OPS_TOKEN", "").strip()
    if not expected:
        return False

    supplied = ""
    try:
        supplied = headers.get("x-ops-token", "") or ""
    except AttributeError:  # pragma: no cover - defensive for odd mappings
        return False

    return hmac.compare_digest(str(supplied), expected)
