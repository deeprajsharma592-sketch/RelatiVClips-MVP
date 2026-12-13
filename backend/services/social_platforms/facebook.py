"""Facebook Page connector: account lookup and Reels publishing.

Only token-based Page access is supported here. Credentials never appear in
logs or error messages; every failure is raised as ``SocialPlatformError`` with
a ``safe_error``-derived message.
"""

from __future__ import annotations

from typing import Any, Dict, Optional
from urllib.parse import quote

import httpx

from ..social_publishing import format_compact_count
from .base import SocialPlatformError, account_info, published_result, safe_error

GRAPH_API_BASE = "https://graph.facebook.com/v20.0"
REEL_PUBLIC_URL = "https://www.facebook.com/reel"
MAX_DESCRIPTION_LENGTH = 2200
REQUEST_TIMEOUT = 30.0


def page_fields() -> str:
    """Fields requested when reading a Facebook Page profile."""
    return "id,name,username,fan_count,picture{url}"


def capped_reel_description(
    title: str = "",
    caption: str = "",
    limit: int = MAX_DESCRIPTION_LENGTH,
) -> str:
    """Combine title and caption into one Reel description within the limit."""
    parts = []
    for value in (title, caption):
        text = str(value or "").strip()
        if text:
            parts.append(text)
    description = "\n\n".join(parts)
    if limit > 0:
        return description[:limit]
    return ""


def reel_start_params(access_token: str) -> Dict[str, str]:
    """Form body that starts a resumable Reel upload."""
    return {
        "upload_phase": "start",
        "access_token": access_token,
    }


def reel_finish_params(access_token: str, video_id: str, description: str) -> Dict[str, str]:
    """Form body that publishes a fully uploaded Reel."""
    return {
        "upload_phase": "finish",
        "video_id": video_id,
        "video_state": "PUBLISHED",
        "description": description,
        "access_token": access_token,
    }


def parse_page_info(data: Dict[str, Any]) -> Dict[str, Any]:
    """Turn a Graph API Page payload into the shared account-info shape."""
    page_id = str(data.get("id") or "").strip()
    if not page_id:
        raise SocialPlatformError("Facebook did not return a Page id")

    name = str(data.get("name") or "").strip() or page_id
    username = str(data.get("username") or "").strip().lstrip("@")
    handle = f"@{username}" if username else name

    avatar_url: Optional[str] = None
    picture = data.get("picture")
    if isinstance(picture, dict):
        picture_data = picture.get("data")
        if isinstance(picture_data, dict) and picture_data.get("url"):
            avatar_url = str(picture_data["url"])

    try:
        fan_count = int(data.get("fan_count") or 0)
    except (TypeError, ValueError):
        fan_count = 0

    followers_text = (
        format_compact_count(fan_count, " followers") if fan_count > 0 else "Connected"
    )

    return account_info(
        platform_account_id=page_id,
        account_name=name,
        account_handle=handle,
        avatar_url=avatar_url,
        followers_text=followers_text,
        extra_metadata={
            "page_id": page_id,
            "username": username or None,
            "fan_count": fan_count,
        },
    )


def _json_object(response: httpx.Response, fallback: str) -> Dict[str, Any]:
    try:
        data = response.json()
    except ValueError as exc:
        raise SocialPlatformError(fallback) from exc
    if not isinstance(data, dict):
        raise SocialPlatformError(fallback)
    return data


async def _request(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    fallback: str,
    redact: Optional[str] = None,
    **kwargs: Any,
) -> httpx.Response:
    """Run one Graph API request and map failures to a safe platform error."""
    try:
        response = await client.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        # The exception text may embed the request URL, so only expose the class.
        raise SocialPlatformError(f"Could not reach Facebook: {type(exc).__name__}") from exc
    if response.status_code >= 400:
        message = safe_error(response, fallback)
        if redact:
            message = message.replace(redact, "[redacted]")
        raise SocialPlatformError(f"Facebook API error ({response.status_code}): {message}")
    return response


async def _fetch_page(
    client: httpx.AsyncClient,
    page_id: str,
    access_token: str,
) -> Dict[str, Any]:
    response = await _request(
        client,
        "GET",
        f"{GRAPH_API_BASE}/{quote(page_id, safe='')}",
        fallback="Could not load the Facebook Page profile",
        redact=access_token,
        params={"fields": page_fields(), "access_token": access_token},
    )
    data = _json_object(response, "Facebook returned an unreadable Page profile")
    return parse_page_info(data)


async def fetch_account_info(
    *,
    access_token: str,
    account_id: Optional[str] = None,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Fetch Facebook Page metadata for the connected account."""
    token = str(access_token or "").strip()
    page_id = str(account_id or "").strip()
    if not page_id:
        raise SocialPlatformError("A Facebook Page ID is required")
    if not token:
        raise SocialPlatformError("A Facebook Page access token is required")

    if client is not None:
        return await _fetch_page(client, page_id, token)

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(REQUEST_TIMEOUT),
        follow_redirects=True,
    ) as owned_client:
        return await _fetch_page(owned_client, page_id, token)


async def _publish_reel(
    client: httpx.AsyncClient,
    page_id: str,
    access_token: str,
    video_bytes: bytes,
    title: str,
    caption: str,
) -> Dict[str, Any]:
    page_url = f"{GRAPH_API_BASE}/{quote(page_id, safe='')}/video_reels"

    start_response = await _request(
        client,
        "POST",
        page_url,
        fallback="Could not start the Facebook reel upload",
        redact=access_token,
        data=reel_start_params(access_token),
    )
    start_data = _json_object(
        start_response, "Facebook returned an unreadable reel upload response"
    )

    video_id = str(start_data.get("video_id") or "").strip()
    upload_url = str(start_data.get("upload_url") or "").strip()
    if not video_id or not upload_url:
        raise SocialPlatformError("Facebook did not return a reel upload id and URL")
    if not upload_url.lower().startswith(("https://", "http://")):
        raise SocialPlatformError("Facebook returned an invalid reel upload URL")

    await _request(
        client,
        "POST",
        upload_url,
        fallback="Could not upload the reel video to Facebook",
        redact=access_token,
        headers={
            "Authorization": f"OAuth {access_token}",
            "offset": "0",
            "file_size": str(len(video_bytes)),
            "Content-Type": "application/octet-stream",
        },
        content=video_bytes,
    )

    description = capped_reel_description(title, caption)
    finish_response = await _request(
        client,
        "POST",
        page_url,
        fallback="Could not finish publishing the Facebook reel",
        redact=access_token,
        data=reel_finish_params(access_token, video_id, description),
    )
    try:
        finish_data = finish_response.json()
    except ValueError:
        finish_data = {}
    if isinstance(finish_data, dict) and finish_data.get("success") is False:
        message = safe_error(finish_response, "unknown error")
        raise SocialPlatformError(f"Facebook did not publish the reel: {message}")

    return published_result(
        post_id=video_id,
        post_url=f"{REEL_PUBLIC_URL}/{video_id}",
        platform="facebook",
    )


async def publish_video(
    account: Any,
    video_bytes: bytes,
    title: str,
    caption: str,
    *,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Publish a Reel to the connected Facebook Page."""
    page_id = str(getattr(account, "platform_account_id", "") or "").strip()
    access_token = str(getattr(account, "access_token", "") or "").strip()
    if not page_id:
        raise SocialPlatformError("A Facebook Page ID is required to publish a reel")
    if not access_token:
        raise SocialPlatformError("A Facebook Page access token is required to publish a reel")
    if not video_bytes:
        raise SocialPlatformError("Video data is required to publish a Facebook reel")

    payload = bytes(video_bytes)
    if client is not None:
        return await _publish_reel(
            client, page_id, access_token, payload, title, caption
        )

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(REQUEST_TIMEOUT),
        follow_redirects=True,
    ) as owned_client:
        return await _publish_reel(
            owned_client, page_id, access_token, payload, title, caption
        )
