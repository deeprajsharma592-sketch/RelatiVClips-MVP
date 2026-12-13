"""Focused tests for the LinkedIn video publishing connector."""

import json
from types import SimpleNamespace

import httpx
import pytest

from backend.services.social_platforms import linkedin
from backend.services.social_platforms.base import SocialPlatformError
from backend.services.social_platforms.linkedin import (
    build_commentary,
    build_initialize_payload,
    build_post_payload,
    fetch_account_info,
    owner_urn,
    publish_video,
)

UPLOAD_URL = "https://upload.linkedin.example/upload/abc?sig=pre-signed-secret"


def _account(**overrides):
    values = {
        "access_token": "linkedin-access-token",
        "platform_account_id": "member-123",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.asyncio
async def test_fetch_account_info_parses_userinfo_and_allows_account_override():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "sub": "abc123",
                "name": "Ada Lovelace",
                "picture": "https://media.example/ada.png",
                "email": "ada@example.com",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        info = await fetch_account_info(access_token="token-123", client=client)
        overridden = await fetch_account_info(
            access_token="token-123",
            account_id="custom-account",
            client=client,
        )

    assert str(requests[0].url) == "https://api.linkedin.com/v2/userinfo"
    assert requests[0].headers["Authorization"] == "Bearer token-123"
    assert info == {
        "platform_account_id": "urn:li:person:abc123",
        "account_name": "Ada Lovelace",
        "account_handle": "ada@example.com",
        "avatar_url": "https://media.example/ada.png",
        "followers_text": "Connected",
        "extra_metadata": {},
    }
    assert overridden["platform_account_id"] == "custom-account"


def test_owner_urn_normalizes_raw_ids_and_preserves_urns():
    assert owner_urn("urn:li:person:abc123") == "urn:li:person:abc123"
    assert owner_urn("urn:li:organization:42") == "urn:li:organization:42"
    assert owner_urn("abc123") == "urn:li:person:abc123"
    assert owner_urn("  abc123  ") == "urn:li:person:abc123"

    with pytest.raises(SocialPlatformError, match="account id"):
        owner_urn(None)
    with pytest.raises(SocialPlatformError, match="account id"):
        owner_urn("   ")


def test_commentary_is_joined_and_capped_at_3000_characters():
    assert build_commentary("My title", "My caption") == "My title\n\nMy caption"
    assert build_commentary("", "Caption only") == "Caption only"
    assert build_commentary("Title only", "") == "Title only"

    capped = build_commentary("T" * 10, "x" * 4000)
    assert len(capped) == 3000
    assert capped.startswith("T" * 10 + "\n\n")


def test_payload_helpers_match_linkedin_schema():
    assert build_initialize_payload(
        owner="urn:li:person:abc123",
        file_size_bytes=12345,
    ) == {
        "initializeUploadRequest": {
            "owner": "urn:li:person:abc123",
            "fileSizeBytes": 12345,
            "uploadCaptions": False,
        }
    }

    assert build_post_payload(
        owner="urn:li:person:abc123",
        commentary="Title\n\nCaption",
        video_urn="urn:li:video:777",
    ) == {
        "author": "urn:li:person:abc123",
        "commentary": "Title\n\nCaption",
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED"},
        "content": {"media": {"id": "urn:li:video:777"}},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }


@pytest.mark.asyncio
async def test_publish_video_initializes_uploads_and_creates_post(monkeypatch):
    monkeypatch.delenv("LINKEDIN_API_VERSION", raising=False)
    video = b"\x00\x01fake-video-bytes"
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.method == "POST" and request.url.path == "/rest/videos":
            return httpx.Response(
                200,
                json={
                    "value": {
                        "uploadUrl": UPLOAD_URL,
                        "video": "urn:li:video:777",
                    }
                },
            )
        if request.method == "PUT" and str(request.url) == UPLOAD_URL:
            return httpx.Response(200)
        if request.method == "POST" and request.url.path == "/rest/posts":
            return httpx.Response(
                201,
                headers={"x-restli-id": "urn:li:share:999"},
                json={},
            )
        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await publish_video(
            _account(),
            video,
            "My title",
            "My caption",
            client=client,
        )

    assert result == {
        "status": "published",
        "post_id": "urn:li:share:999",
        "post_url": "https://www.linkedin.com/feed/update/urn:li:share:999",
        "platform": "linkedin",
    }
    assert len(calls) == 3
    init_request, upload_request, post_request = calls

    assert str(init_request.url) == (
        "https://api.linkedin.com/rest/videos?action=initializeUpload"
    )
    assert init_request.headers["Authorization"] == "Bearer linkedin-access-token"
    assert init_request.headers["LinkedIn-Version"] == "202601"
    assert init_request.headers["X-Restli-Protocol-Version"] == "2.0.0"
    assert init_request.headers["Content-Type"] == "application/json"
    assert json.loads(init_request.content) == build_initialize_payload(
        owner="urn:li:person:member-123",
        file_size_bytes=len(video),
    )

    assert upload_request.headers.get("Authorization") is None
    assert upload_request.headers["Content-Type"] == "application/octet-stream"
    assert upload_request.headers["Content-Length"] == str(len(video))
    assert upload_request.content == video

    assert str(post_request.url) == "https://api.linkedin.com/rest/posts"
    assert post_request.headers["Authorization"] == "Bearer linkedin-access-token"
    assert post_request.headers["LinkedIn-Version"] == "202601"
    assert post_request.headers["X-Restli-Protocol-Version"] == "2.0.0"
    assert json.loads(post_request.content) == build_post_payload(
        owner="urn:li:person:member-123",
        commentary="My title\n\nMy caption",
        video_urn="urn:li:video:777",
    )


@pytest.mark.asyncio
async def test_publish_video_uses_existing_urn_and_configured_api_version(monkeypatch):
    monkeypatch.setenv("LINKEDIN_API_VERSION", "202612")
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.method == "POST" and request.url.path == "/rest/videos":
            return httpx.Response(
                200,
                json={"value": {"uploadUrl": UPLOAD_URL, "video": "urn:li:video:1"}},
            )
        if request.method == "PUT":
            return httpx.Response(201)
        if request.method == "POST" and request.url.path == "/rest/posts":
            return httpx.Response(201, json={"id": "urn:li:share:from-json"})
        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await publish_video(
            _account(platform_account_id="urn:li:organization:42"),
            b"video",
            "Title",
            "",
            client=client,
        )

    init_payload = json.loads(calls[0].content)
    post_payload = json.loads(calls[2].content)
    assert init_payload["initializeUploadRequest"]["owner"] == "urn:li:organization:42"
    assert post_payload["author"] == "urn:li:organization:42"
    assert calls[0].headers["LinkedIn-Version"] == "202612"
    assert calls[2].headers["LinkedIn-Version"] == "202612"
    assert result["post_id"] == "urn:li:share:from-json"
    assert result["post_url"] == (
        "https://www.linkedin.com/feed/update/urn:li:share:from-json"
    )


def test_api_version_falls_back_to_default_when_unset_or_blank(monkeypatch):
    monkeypatch.delenv("LINKEDIN_API_VERSION", raising=False)
    assert linkedin._api_version() == "202601"

    monkeypatch.setenv("LINKEDIN_API_VERSION", "   ")
    assert linkedin._api_version() == "202601"


def test_post_id_prefers_header_and_falls_back_to_json():
    header_response = httpx.Response(
        201,
        headers={"x-restli-id": "urn:li:share:header"},
        json={"id": "urn:li:share:json"},
    )
    assert linkedin._post_id(header_response) == "urn:li:share:header"

    json_response = httpx.Response(201, json={"id": "urn:li:share:json"})
    assert linkedin._post_id(json_response) == "urn:li:share:json"

    with pytest.raises(SocialPlatformError, match="post id"):
        linkedin._post_id(httpx.Response(201, json={}))


@pytest.mark.asyncio
async def test_fetch_account_info_rejects_missing_token_without_network():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SocialPlatformError, match="access token"):
            await fetch_account_info(access_token="", client=client)
        with pytest.raises(SocialPlatformError, match="access token"):
            await fetch_account_info(access_token="   ", client=client)

    assert calls == []


@pytest.mark.asyncio
async def test_publish_video_rejects_missing_token_bytes_or_account_without_network():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SocialPlatformError, match="access token"):
            await publish_video(
                _account(access_token=None),
                b"video",
                "Title",
                "Caption",
                client=client,
            )
        with pytest.raises(SocialPlatformError, match="video bytes"):
            await publish_video(
                _account(),
                b"",
                "Title",
                "Caption",
                client=client,
            )
        with pytest.raises(SocialPlatformError, match="account id"):
            await publish_video(
                _account(platform_account_id=None),
                b"video",
                "Title",
                "Caption",
                client=client,
            )

    assert calls == []


@pytest.mark.asyncio
async def test_fetch_account_info_maps_api_error_without_leaking_token():
    token = "super-secret-linkedin-token"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={
                "error": "invalid_token",
                "error_description": f"{token} has expired",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SocialPlatformError) as exc_info:
            await fetch_account_info(access_token=token, client=client)

    message = str(exc_info.value)
    assert "401" in message
    assert "invalid_token" in message
    assert token not in message


@pytest.mark.asyncio
async def test_publish_video_maps_initialize_api_error():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(
            403,
            json={"message": "Not enough permissions to access: video"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SocialPlatformError) as exc_info:
            await publish_video(
                _account(),
                b"video",
                "Title",
                "Caption",
                client=client,
            )

    message = str(exc_info.value)
    assert "403" in message
    assert "Not enough permissions" in message
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_publish_video_maps_upload_and_post_api_errors():
    def make_handler(fail_on: str):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "POST" and request.url.path == "/rest/videos":
                return httpx.Response(
                    200,
                    json={
                        "value": {
                            "uploadUrl": UPLOAD_URL,
                            "video": "urn:li:video:777",
                        }
                    },
                )
            if request.method == "PUT":
                if fail_on == "upload":
                    return httpx.Response(500, text="storage unavailable")
                return httpx.Response(200)
            if request.method == "POST" and request.url.path == "/rest/posts":
                return httpx.Response(422, json={"detail": "Invalid media URN"})
            raise AssertionError(f"unexpected request: {request.method} {request.url}")

        return handler

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(make_handler("upload"))
    ) as client:
        with pytest.raises(SocialPlatformError) as upload_error:
            await publish_video(
                _account(), b"video", "Title", "Caption", client=client
            )
    assert "upload failed" in str(upload_error.value)
    assert "storage unavailable" in str(upload_error.value)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(make_handler("post"))
    ) as client:
        with pytest.raises(SocialPlatformError) as post_error:
            await publish_video(
                _account(), b"video", "Title", "Caption", client=client
            )
    assert "post creation failed" in str(post_error.value)
    assert "Invalid media URN" in str(post_error.value)


@pytest.mark.asyncio
async def test_fetch_account_info_maps_network_errors_safely():
    token = "super-secret-linkedin-token"

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SocialPlatformError) as exc_info:
            await fetch_account_info(access_token=token, client=client)

    message = str(exc_info.value)
    assert "Could not load the account profile on LinkedIn" in message
    assert token not in message
