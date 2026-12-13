"""LinkedIn video publishing connector.

LinkedIn publishes native video in two API steps: initialize an upload,
push the bytes to the returned pre-signed URL, then create a post whose
content references the uploaded video URN.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, Optional

import httpx

from .base import SocialPlatformError, account_info, published_result, safe_error

LINKEDIN_USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
LINKEDIN_VIDEOS_URL = "https://api.linkedin.com/rest/videos"
LINKEDIN_POSTS_URL = "https://api.linkedin.com/rest/posts"
LINKEDIN_DEFAULT_API_VERSION = "202601"
LINKEDIN_COMMENTARY_LIMIT = 3000
LINKEDIN_REQUEST_TIMEOUT = 30.0


def _api_version() -> str:
    return (
        os.getenv("LINKEDIN_API_VERSION", "").strip()
        or LINKEDIN_DEFAULT_API_VERSION
    )


def _auth_headers(access_token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def _rest_headers(access_token: str) -> Dict[str, str]:
    """Headers required by LinkedIn's versioned REST APIs."""
    return {
        "Authorization": f"Bearer {access_token}",
        "LinkedIn-Version": _api_version(),
        "X-Restli-Protocol-Version": "2.0.0",
    }


@asynccontextmanager
async def _client_scope(
    client: Optional[httpx.AsyncClient],
) -> AsyncIterator[httpx.AsyncClient]:
    """Use the caller's client, or own a short-lived one for this call."""
    if client is not None:
        yield client
        return
    async with httpx.AsyncClient(
        timeout=LINKEDIN_REQUEST_TIMEOUT,
        follow_redirects=True,
    ) as owned:
        yield owned


def _network_error(action: str) -> SocialPlatformError:
    return SocialPlatformError(f"Could not {action} on LinkedIn. Please try again.")


def _token_from(access_token: Optional[str]) -> str:
    token = (access_token or "").strip()
    if not token:
        raise SocialPlatformError("A LinkedIn access token is required.")
    return token


def owner_urn(platform_account_id: Optional[str]) -> str:
    """Return a LinkedIn URN for an account id, preferring an existing URN."""
    account_id = (platform_account_id or "").strip()
    if not account_id:
        raise SocialPlatformError("A LinkedIn account id is required for publishing.")
    if account_id.startswith("urn:li:"):
        return account_id
    return f"urn:li:person:{account_id}"


def build_commentary(title: str, caption: str) -> str:
    """Join title and caption, capped at LinkedIn's 3000 character limit."""
    parts = [part.strip() for part in (title or "", caption or "") if part and part.strip()]
    return "\n\n".join(parts)[:LINKEDIN_COMMENTARY_LIMIT]


def build_initialize_payload(*, owner: str, file_size_bytes: int) -> Dict[str, Any]:
    return {
        "initializeUploadRequest": {
            "owner": owner,
            "fileSizeBytes": file_size_bytes,
            "uploadCaptions": False,
        }
    }


def build_post_payload(
    *,
    owner: str,
    commentary: str,
    video_urn: str,
) -> Dict[str, Any]:
    return {
        "author": owner,
        "commentary": commentary,
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED"},
        "content": {"media": {"id": video_urn}},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }


async def fetch_account_info(
    *,
    access_token: str,
    account_id: Optional[str] = None,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Read the authenticated LinkedIn member profile."""
    token = _token_from(access_token)

    async with _client_scope(client) as http:
        try:
            resp = await http.get(
                LINKEDIN_USERINFO_URL,
                headers=_auth_headers(token),
            )
        except httpx.HTTPError as exc:
            raise _network_error("load the account profile") from exc

    if not resp.is_success:
        raise SocialPlatformError(
            "LinkedIn profile lookup failed "
            f"({resp.status_code}): "
            f"{safe_error(resp, 'LinkedIn rejected the access token.')}"
        )

    try:
        data = resp.json()
    except ValueError as exc:
        raise SocialPlatformError("LinkedIn returned an unreadable profile.") from exc
    if not isinstance(data, dict):
        raise SocialPlatformError("LinkedIn returned an unreadable profile.")

    sub = data.get("sub")
    if not sub:
        raise SocialPlatformError("LinkedIn did not return a member id.")

    name = data.get("name") or "LinkedIn Member"
    email = data.get("email") or name
    return account_info(
        platform_account_id=account_id or f"urn:li:person:{sub}",
        account_name=name,
        account_handle=email,
        avatar_url=data.get("picture"),
        followers_text="Connected",
    )


def _upload_url_and_video(resp: httpx.Response) -> tuple[str, str]:
    try:
        data = resp.json()
    except ValueError as exc:
        raise SocialPlatformError("LinkedIn returned an unreadable upload response.") from exc
    value = data.get("value") if isinstance(data, dict) else None
    if not isinstance(value, dict):
        raise SocialPlatformError("LinkedIn did not return an upload URL.")
    upload_url = value.get("uploadUrl")
    video_urn = value.get("video")
    if not upload_url or not video_urn:
        raise SocialPlatformError("LinkedIn did not return an upload URL.")
    return str(upload_url), str(video_urn)


def _post_id(resp: httpx.Response) -> str:
    post_id = resp.headers.get("x-restli-id")
    if post_id:
        return post_id
    try:
        data = resp.json()
    except ValueError:
        data = None
    if isinstance(data, dict) and data.get("id"):
        return str(data["id"])
    raise SocialPlatformError("LinkedIn did not return a post id.")


async def publish_video(
    account: Any,
    video_bytes: bytes,
    title: str,
    caption: str,
    *,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Initialize, upload, and publish a native video post on LinkedIn."""
    token = _token_from(getattr(account, "access_token", None))
    if not video_bytes:
        raise SocialPlatformError("LinkedIn video bytes are required.")
    owner = owner_urn(getattr(account, "platform_account_id", None))
    commentary = build_commentary(title, caption)

    async with _client_scope(client) as http:
        try:
            init_resp = await http.post(
                LINKEDIN_VIDEOS_URL,
                params={"action": "initializeUpload"},
                headers=_rest_headers(token),
                json=build_initialize_payload(
                    owner=owner,
                    file_size_bytes=len(video_bytes),
                ),
            )
        except httpx.HTTPError as exc:
            raise _network_error("start the video upload") from exc
        if not init_resp.is_success:
            raise SocialPlatformError(
                "LinkedIn video upload initialization failed "
                f"({init_resp.status_code}): "
                f"{safe_error(init_resp, 'LinkedIn rejected the upload request.')}"
            )

        upload_url, video_urn = _upload_url_and_video(init_resp)

        # The upload URL is pre-signed: sending the bearer token here would
        # leak it to storage and is explicitly not required by LinkedIn.
        try:
            upload_resp = await http.put(
                upload_url,
                headers={
                    "Content-Type": "application/octet-stream",
                    "Content-Length": str(len(video_bytes)),
                },
                content=video_bytes,
            )
        except httpx.HTTPError as exc:
            raise _network_error("upload the video") from exc
        if not upload_resp.is_success:
            raise SocialPlatformError(
                "LinkedIn video upload failed "
                f"({upload_resp.status_code}): "
                f"{safe_error(upload_resp, 'LinkedIn rejected the video bytes.')}"
            )

        try:
            post_resp = await http.post(
                LINKEDIN_POSTS_URL,
                headers=_rest_headers(token),
                json=build_post_payload(
                    owner=owner,
                    commentary=commentary,
                    video_urn=video_urn,
                ),
            )
        except httpx.HTTPError as exc:
            raise _network_error("create the post") from exc
        if not post_resp.is_success:
            raise SocialPlatformError(
                "LinkedIn post creation failed "
                f"({post_resp.status_code}): "
                f"{safe_error(post_resp, 'LinkedIn rejected the post.')}"
            )

        post_id = _post_id(post_resp)

    return published_result(
        post_id=post_id,
        post_url=f"https://www.linkedin.com/feed/update/{post_id}",
        platform="linkedin",
    )
