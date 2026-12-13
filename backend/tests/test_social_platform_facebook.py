"""Focused tests for the Facebook Page connector (no live network)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest

from backend.services.social_platforms import facebook
from backend.services.social_platforms.base import SocialPlatformError


def run(coro):
    return asyncio.run(coro)


def make_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        follow_redirects=True,
    )


def page_account(**overrides) -> SimpleNamespace:
    values = {"access_token": "page-token", "platform_account_id": "page-1"}
    values.update(overrides)
    return SimpleNamespace(**values)


def form_body(request: httpx.Request) -> dict:
    return parse_qs(request.content.decode())


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def test_page_fields_requests_profile_and_avatar():
    fields = facebook.page_fields()
    assert fields == "id,name,username,fan_count,picture{url}"


def test_parse_page_info_maps_account_shape():
    info = facebook.parse_page_info(
        {
            "id": "page-1",
            "name": "Relati Studio",
            "username": "relatistudio",
            "fan_count": 48200,
            "picture": {"data": {"url": "https://cdn.example/avatar.jpg"}},
        }
    )

    assert info == {
        "platform_account_id": "page-1",
        "account_name": "Relati Studio",
        "account_handle": "@relatistudio",
        "avatar_url": "https://cdn.example/avatar.jpg",
        "followers_text": "48.2K followers",
        "extra_metadata": {
            "page_id": "page-1",
            "username": "relatistudio",
            "fan_count": 48200,
        },
    }


def test_parse_page_info_without_username_uses_name_and_connected():
    info = facebook.parse_page_info({"id": "42", "name": "Relati Page", "fan_count": 0})

    assert info["account_handle"] == "Relati Page"
    assert info["followers_text"] == "Connected"
    assert info["avatar_url"] is None
    assert info["extra_metadata"]["username"] is None


def test_parse_page_info_requires_id():
    with pytest.raises(SocialPlatformError, match="Page id"):
        facebook.parse_page_info({"name": "Missing id"})


def test_capped_reel_description_combines_title_and_caption():
    assert facebook.MAX_DESCRIPTION_LENGTH == 2200
    assert facebook.capped_reel_description("", "") == ""
    assert facebook.capped_reel_description("My title", "") == "My title"
    assert facebook.capped_reel_description("My title", "My caption") == (
        "My title\n\nMy caption"
    )


def test_capped_reel_description_truncates_at_limit():
    full = "T" * 2100 + "\n\n" + "C" * 300
    description = facebook.capped_reel_description("T" * 2100, "C" * 300)

    assert len(description) == 2200
    assert description == full[:2200]


def test_reel_start_and_finish_params():
    assert facebook.reel_start_params("token") == {
        "upload_phase": "start",
        "access_token": "token",
    }
    assert facebook.reel_finish_params("token", "vid-1", "desc") == {
        "upload_phase": "finish",
        "video_id": "vid-1",
        "video_state": "PUBLISHED",
        "description": "desc",
        "access_token": "token",
    }


# ---------------------------------------------------------------------------
# Account lookup
# ---------------------------------------------------------------------------


def test_fetch_account_info_reads_page_fields():
    seen: dict[str, httpx.Request] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["request"] = request
        return httpx.Response(
            200,
            json={
                "id": "page-1",
                "name": "Relati Studio",
                "username": "relatistudio",
                "fan_count": 1500000,
                "picture": {"data": {"url": "https://cdn.example/avatar.jpg"}},
            },
        )

    async def scenario():
        async with make_client(handler) as client:
            return await facebook.fetch_account_info(
                access_token="page-token",
                account_id="page-1",
                client=client,
            )

    info = run(scenario())

    request = seen["request"]
    assert request.method == "GET"
    assert request.url.path == "/v20.0/page-1"
    assert request.url.params["fields"] == facebook.page_fields()
    assert request.url.params["access_token"] == "page-token"
    assert info["platform_account_id"] == "page-1"
    assert info["account_handle"] == "@relatistudio"
    assert info["followers_text"] == "1.5M followers"


def test_fetch_account_info_requires_page_id_and_token():
    with pytest.raises(SocialPlatformError, match="Page ID"):
        run(facebook.fetch_account_info(access_token="page-token"))

    with pytest.raises(SocialPlatformError, match="access token"):
        run(facebook.fetch_account_info(access_token="", account_id="page-1"))


def test_fetch_account_info_maps_api_error_without_token():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "Invalid OAuth access token.",
                    "type": "OAuthException",
                    "code": 190,
                }
            },
        )

    async def scenario():
        async with make_client(handler) as client:
            await facebook.fetch_account_info(
                access_token="page-token",
                account_id="page-1",
                client=client,
            )

    with pytest.raises(SocialPlatformError) as excinfo:
        run(scenario())

    message = str(excinfo.value)
    assert "Facebook API error (400)" in message
    assert "Invalid OAuth access token." in message
    assert "page-token" not in message


def test_api_error_echoing_token_is_redacted():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={"error": {"message": "Bad credentials: page-token"}},
        )

    async def scenario():
        async with make_client(handler) as client:
            await facebook.fetch_account_info(
                access_token="page-token",
                account_id="page-1",
                client=client,
            )

    with pytest.raises(SocialPlatformError) as excinfo:
        run(scenario())

    message = str(excinfo.value)
    assert "page-token" not in message
    assert "[redacted]" in message


def test_network_failure_is_safe():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom page-token", request=request)

    async def scenario():
        async with make_client(handler) as client:
            await facebook.fetch_account_info(
                access_token="page-token",
                account_id="page-1",
                client=client,
            )

    with pytest.raises(SocialPlatformError, match="Could not reach Facebook") as excinfo:
        run(scenario())
    assert "page-token" not in str(excinfo.value)


# ---------------------------------------------------------------------------
# Reel publishing
# ---------------------------------------------------------------------------


def test_publish_video_runs_start_upload_finish():
    requests: list[httpx.Request] = []
    upload_url = "https://rupload.facebook.com/video-upload/v20.0/video-1"

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "rupload.facebook.com":
            return httpx.Response(200, json={"success": True})
        body = form_body(request)
        if body.get("upload_phase") == ["start"]:
            return httpx.Response(
                200,
                json={"video_id": "video-1", "upload_url": upload_url},
            )
        return httpx.Response(200, json={"success": True})

    payload = b"reel-bytes"

    async def scenario():
        async with make_client(handler) as client:
            return await facebook.publish_video(
                page_account(),
                payload,
                "My title",
                "My caption",
                client=client,
            )

    result = run(scenario())

    assert result == {
        "status": "published",
        "post_id": "video-1",
        "post_url": "https://www.facebook.com/reel/video-1",
        "platform": "facebook",
    }
    assert len(requests) == 3

    start, upload, finish = requests

    assert start.method == "POST"
    assert str(start.url) == "https://graph.facebook.com/v20.0/page-1/video_reels"
    start_body = form_body(start)
    assert start_body["upload_phase"] == ["start"]
    assert start_body["access_token"] == ["page-token"]

    assert str(upload.url) == upload_url
    assert upload.method == "POST"
    assert upload.headers["authorization"] == "OAuth page-token"
    assert upload.headers["offset"] == "0"
    assert upload.headers["file_size"] == str(len(payload))
    assert upload.headers["content-type"] == "application/octet-stream"
    assert upload.content == payload

    assert str(finish.url) == "https://graph.facebook.com/v20.0/page-1/video_reels"
    finish_body = form_body(finish)
    assert finish_body["upload_phase"] == ["finish"]
    assert finish_body["video_id"] == ["video-1"]
    assert finish_body["video_state"] == ["PUBLISHED"]
    assert finish_body["description"] == ["My title\n\nMy caption"]
    assert finish_body["access_token"] == ["page-token"]


def test_publish_video_requires_page_token_and_bytes():
    with pytest.raises(SocialPlatformError, match="Page ID"):
        run(facebook.publish_video(page_account(platform_account_id=""), b"x", "", ""))

    with pytest.raises(SocialPlatformError, match="access token"):
        run(facebook.publish_video(page_account(access_token=""), b"x", "", ""))

    with pytest.raises(SocialPlatformError, match="Video data"):
        run(facebook.publish_video(page_account(), b"", "", ""))


def test_publish_video_start_error_is_safe():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            json={"error": {"message": "Please reduce the amount of data.", "code": 1}},
        )

    async def scenario():
        async with make_client(handler) as client:
            await facebook.publish_video(
                page_account(), b"reel-bytes", "Title", "Caption", client=client
            )

    with pytest.raises(SocialPlatformError) as excinfo:
        run(scenario())

    message = str(excinfo.value)
    assert "Facebook API error (500)" in message
    assert "Please reduce the amount of data." in message
    assert "page-token" not in message


def test_publish_video_requires_upload_id_and_url():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"video_id": "video-1"})

    async def scenario():
        async with make_client(handler) as client:
            await facebook.publish_video(
                page_account(), b"reel-bytes", "Title", "Caption", client=client
            )

    with pytest.raises(SocialPlatformError, match="upload id and URL"):
        run(scenario())


def test_publish_video_upload_error_maps_and_skips_finish():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "rupload.facebook.com":
            return httpx.Response(
                413, json={"error": {"message": "Video is too large."}}
            )
        return httpx.Response(
            200,
            json={
                "video_id": "video-1",
                "upload_url": "https://rupload.facebook.com/video-upload/v20.0/video-1",
            },
        )

    async def scenario():
        async with make_client(handler) as client:
            await facebook.publish_video(
                page_account(), b"reel-bytes", "Title", "Caption", client=client
            )

    with pytest.raises(SocialPlatformError, match="Video is too large.") as excinfo:
        run(scenario())

    assert "page-token" not in str(excinfo.value)
    assert len(requests) == 2  # start + upload, never finish


def test_publish_video_finish_failure_maps_error():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "rupload.facebook.com":
            return httpx.Response(200, json={"success": True})
        body = form_body(request)
        if body.get("upload_phase") == ["start"]:
            return httpx.Response(
                200,
                json={
                    "video_id": "video-1",
                    "upload_url": "https://rupload.facebook.com/video-upload/v20.0/video-1",
                },
            )
        return httpx.Response(
            500, json={"error": {"message": "Publishing failed.", "code": 2}}
        )

    async def scenario():
        async with make_client(handler) as client:
            await facebook.publish_video(
                page_account(), b"reel-bytes", "Title", "Caption", client=client
            )

    with pytest.raises(SocialPlatformError) as excinfo:
        run(scenario())
    assert "Publishing failed." in str(excinfo.value)


def test_publish_video_finish_success_false_is_rejected():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "rupload.facebook.com":
            return httpx.Response(200, json={"success": True})
        body = form_body(request)
        if body.get("upload_phase") == ["start"]:
            return httpx.Response(
                200,
                json={
                    "video_id": "video-1",
                    "upload_url": "https://rupload.facebook.com/video-upload/v20.0/video-1",
                },
            )
        return httpx.Response(
            200,
            json={"success": False, "error": {"message": "Reel was not published."}},
        )

    async def scenario():
        async with make_client(handler) as client:
            await facebook.publish_video(
                page_account(), b"reel-bytes", "Title", "Caption", client=client
            )

    with pytest.raises(SocialPlatformError, match="Reel was not published."):
        run(scenario())
