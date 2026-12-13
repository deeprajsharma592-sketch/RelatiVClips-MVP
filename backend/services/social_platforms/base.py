"""Shared contract for token-based social platform connectors."""

from __future__ import annotations

from typing import Any, Dict, Optional


class SocialPlatformError(RuntimeError):
    """A safe, user-facing platform API failure."""


def account_info(
    *,
    platform_account_id: Optional[str],
    account_name: Optional[str],
    account_handle: Optional[str],
    avatar_url: Optional[str] = None,
    followers_text: Optional[str] = None,
    extra_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Normalise platform metadata into the shape used by the socials router."""
    return {
        "platform_account_id": platform_account_id,
        "account_name": account_name,
        "account_handle": account_handle,
        "avatar_url": avatar_url,
        "followers_text": followers_text,
        "extra_metadata": extra_metadata or {},
    }


def format_compact_count(value: Any, suffix: str = "") -> str:
    """Format followers/page counts without importing the publishing service."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return f"0{suffix}"
    if number >= 1_000_000:
        return f"{number / 1_000_000:.1f}M{suffix}"
    if number >= 1_000:
        return f"{number / 1_000:.1f}K{suffix}"
    return f"{number}{suffix}"


def published_result(
    *,
    post_id: str,
    post_url: Optional[str] = None,
    platform: str,
) -> Dict[str, Any]:
    return {
        "status": "published",
        "post_id": post_id,
        "post_url": post_url or "",
        "platform": platform,
    }


def safe_error(resp: Any, fallback: str) -> str:
    """Extract a compact API error without ever returning credentials."""
    try:
        data = resp.json()
    except Exception:
        text = getattr(resp, "text", "") or fallback
        return str(text)[:300]
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            return str(error.get("message") or error.get("detail") or fallback)[:300]
        if isinstance(error, str):
            return error[:300]
        for key in ("message", "detail", "error_description"):
            if data.get(key):
                return str(data[key])[:300]
    return fallback
