"""TikTok Content Posting API connector.

Owns the two TikTok operations the socials router needs:

* ``fetch_account_info`` — resolve the connected creator from an access token.
* ``publish_video`` — direct-post a single video via FILE_UPLOAD and poll the
  publish status until TikTok reports completion.

Access tokens are only ever sent in the ``Authorization`` header. They are
never logged, returned, or embedded in a ``SocialPlatformError``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import asynccontextmanager
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx

from .base import SocialPlatformError, account_info, published_result, safe_error

TIKTOK_API_BASE = "https://open.tiktokapis.com"
USER_INFO_URL = f"{TIKTOK_API_BASE}/v2/user/info/"
VIDEO_INIT_URL = f"{TIKTOK_API_BASE}/v2/post/publish/video/init/"
PUBLISH_STATUS_URL = f"{TIKTOK_API_BASE}/v2/post/publish/status/fetch/"

USER_INFO_FIELDS = (
    "open_id,union_id,avatar_url,display_name,username,profile_deep_link"
)
TITLE_LIMIT = 2200
DEFAULT_PRIVACY_LEVEL = "PUBLIC_TO_EVERYONE"
# TikTok's status payload misspells "publicly" as "publicaly"; accept both.
_PUBLIC_POST_ID_KEYS = ("publicaly_available_post_id", "publicly_available_post_id")
_FAILED_STATUSES = {"PUBLISH_FAILED", "FAILED"}


def normalize_title(
    title: Optional[str],
    caption: Optional[str] = "",
    *,
    limit: int = TITLE_LIMIT,
) -> str:
    """Combine title and caption into a TikTok-safe title.

    TikTok accepts at most 2200 characters. Empty parts are skipped and a
    caption identical to the title is not duplicated.
    """
    title_text = (title or "").strip()
    caption_text = (caption or "").strip()
    if title_text and caption_text and caption_text != title_text:
        combined = f"{title_text}\n\n{caption_text}"
    else:
        combined = title_text or caption_text
    if limit <= 0:
        return ""
    return combined[:limit].rstrip()


def build_init_payload(
    *,
    title: str,
    video_size: int,
    privacy_level: str = DEFAULT_PRIVACY_LEVEL,
) -> Dict[str, Any]:
    """Build the JSON body for TikTok's direct-post init endpoint.

    The connector uploads the whole file in one chunk, so ``chunk_size`` is the
    full video size and ``total_chunk_count`` is 1.
    """
    return {
        "post_info": {
            "title": title,
            "privacy_level": privacy_level,
            "disable_duet": False,
            "disable_comment": False,
            "disable_stitch": False,
            "video_cover_timestamp_ms": 1000,
        },
        "source_info": {
            "source": "FILE_UPLOAD",
            "video_size": int(video_size),
            "chunk_size": int(video_size),
            "total_chunk_count": 1,
        },
    }


def _account_field(account: Any, name: str) -> Any:
    """Read a field from either a mapping or an ORM object."""
    if isinstance(account, Mapping):
        return account.get(name)
    return getattr(account, name, None)


def _clean_handle(value: Any) -> str:
    """Normalise ``@handle``, ``handle`` and profile URLs to a bare handle."""
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith(("http://", "https://")):
        path = urlparse(text).path.rstrip("/")
        if not path:
            return ""
        text = path.rsplit("/", 1)[-1]
    return text.lstrip("@")


def _account_handle(account: Any) -> str:
    extra = _account_field(account, "extra_metadata")
    candidates = [
        _account_field(account, "account_handle"),
        _account_field(account, "username"),
        _account_field(account, "profile_deep_link"),
    ]
    if isinstance(extra, Mapping):
        candidates.extend(
            [extra.get("username"), extra.get("profile_deep_link")]
        )
    for candidate in candidates:
        handle = _clean_handle(candidate)
        if handle:
            return handle
    return ""


def _post_url(public_post_id: str, handle: str) -> str:
    if public_post_id:
        if handle:
            return f"https://www.tiktok.com/@{handle}/video/{public_post_id}"
        return f"https://www.tiktok.com/video/{public_post_id}"
    if handle:
        return f"https://www.tiktok.com/@{handle}"
    return ""


def _public_post_id(data: Mapping[str, Any]) -> str:
    for key in _PUBLIC_POST_ID_KEYS:
        value = data.get(key)
        if isinstance(value, (list, tuple)):
            if value:
                return str(value[0])
        elif value:
            return str(value)
    return ""


@asynccontextmanager
async def _client_scope(
    client: Optional[httpx.AsyncClient],
    *,
    follow_redirects: bool = False,
):
    """Reuse a caller's client or open a short-lived one for this call."""
    if client is not None:
        yield client
        return
    async with httpx.AsyncClient(
        timeout=30.0,
        follow_redirects=follow_redirects,
    ) as owned_client:
        yield owned_client


def _auth_headers(access_token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def _ensure_success(resp: httpx.Response, fallback: str) -> Dict[str, Any]:
    """Validate a TikTok JSON response and return its body.

    TikTok reports most API failures inside a 200 response via
    ``error.code``/``error.message``, so checking the HTTP status alone is not
    enough. ``safe_error`` strips everything except the safe message.
    """
    if resp.status_code >= 400:
        raise SocialPlatformError(safe_error(resp, fallback))
    try:
        body = resp.json()
    except Exception as exc:  # pragma: no cover - defensive
        raise SocialPlatformError(fallback) from exc
    if not isinstance(body, dict):
        raise SocialPlatformError(fallback)
    error = body.get("error")
    code = ""
    if isinstance(error, Mapping):
        code = str(error.get("code") or "")
    if code and code.lower() != "ok":
        message = safe_error(resp, fallback)
        if message == fallback:
            message = f"{fallback} ({code})"
        raise SocialPlatformError(message)
    return body


def _body_data(body: Mapping[str, Any]) -> Mapping[str, Any]:
    data = body.get("data")
    return data if isinstance(data, Mapping) else {}


async def fetch_account_info(
    *,
    access_token: str,
    account_id: Optional[str] = None,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Return the TikTok creator profile for ``access_token``."""
    token = str(access_token or "").strip()
    if not token:
        raise SocialPlatformError("TikTok access token is required")

    async with _client_scope(client, follow_redirects=True) as http:
        resp = await http.get(
            USER_INFO_URL,
            headers=_auth_headers(token),
            params={"fields": USER_INFO_FIELDS},
        )

    body = _ensure_success(resp, "TikTok account lookup failed")
    user = _body_data(body).get("user")
    if not isinstance(user, Mapping) or not user:
        raise SocialPlatformError("TikTok account lookup returned no profile")

    open_id = str(user.get("open_id") or account_id or "").strip() or None
    display_name = str(user.get("display_name") or "").strip() or None
    username = _clean_handle(user.get("username"))
    profile_link = str(user.get("profile_deep_link") or "").strip() or None
    avatar_url = str(user.get("avatar_url") or "").strip() or None

    extra_metadata = {
        key: str(user[key]).strip()
        for key in ("union_id", "username", "profile_deep_link")
        if str(user.get(key) or "").strip()
    }

    return account_info(
        platform_account_id=open_id,
        account_name=display_name or username or None,
        account_handle=f"@{username}" if username else profile_link,
        avatar_url=avatar_url,
        followers_text="Connected",
        extra_metadata=extra_metadata,
    )


async def publish_video(
    account: Any,
    video_bytes: bytes,
    title: str,
    caption: str,
    *,
    client: Optional[httpx.AsyncClient] = None,
    poll_interval: float = 2.0,
    max_polls: int = 10,
) -> Dict[str, Any]:
    """Direct-post one video to TikTok and wait for the publish status."""
    token = str(_account_field(account, "access_token") or "").strip()
    if not token:
        raise SocialPlatformError("TikTok access token is required")
    if not video_bytes:
        raise SocialPlatformError("TikTok video file is empty")

    video = bytes(video_bytes)
    video_size = len(video)
    post_title = normalize_title(title, caption)
    init_payload = build_init_payload(title=post_title, video_size=video_size)

    async with _client_scope(client) as http:
        init_resp = await http.post(
            VIDEO_INIT_URL,
            headers=_auth_headers(token),
            json=init_payload,
        )
        init_data = _body_data(
            _ensure_success(init_resp, "TikTok video init failed")
        )
        publish_id = str(init_data.get("publish_id") or "").strip()
        upload_url = str(init_data.get("upload_url") or "").strip()
        if not publish_id or not upload_url:
            raise SocialPlatformError("TikTok video init returned no upload target")

        upload_resp = await http.put(
            upload_url,
            headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(video_size),
                "Content-Range": f"bytes 0-{video_size - 1}/{video_size}",
            },
            content=video,
        )
        if upload_resp.status_code not in (200, 201, 204, 206):
            raise SocialPlatformError(
                safe_error(upload_resp, "TikTok video upload failed")
            )

        attempts = max(1, int(max_polls))
        last_status = ""
        for attempt in range(attempts):
            status_resp = await http.post(
                PUBLISH_STATUS_URL,
                headers={
                    **_auth_headers(token),
                    "Content-Type": "application/json",
                },
                json={"publish_id": publish_id},
            )
            status_data = _body_data(
                _ensure_success(
                    status_resp,
                    "TikTok publish status check failed",
                )
            )
            status = str(status_data.get("status") or "").upper()
            last_status = status or last_status

            if status == "PUBLISH_COMPLETE":
                handle = _account_handle(account)
                return published_result(
                    post_id=publish_id,
                    post_url=_post_url(_public_post_id(status_data), handle),
                    platform="tiktok",
                )
            if status in _FAILED_STATUSES:
                reason = str(status_data.get("fail_reason") or "").strip()
                raise SocialPlatformError(
                    reason[:300] or "TikTok failed to publish the video"
                )

            if attempt + 1 < attempts and poll_interval > 0:
                await asyncio.sleep(poll_interval)

    raise SocialPlatformError(
        "TikTok publish did not complete in time"
        + (f" (last status: {last_status})" if last_status else "")
    )
