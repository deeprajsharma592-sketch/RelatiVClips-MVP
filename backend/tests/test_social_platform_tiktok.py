"""Tests for the TikTok Content Posting API connector.

All HTTP is served by ``httpx.MockTransport``; nothing here touches the
network or needs TikTok credentials.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from backend.services.social_platforms.base import SocialPlatformError
from backend.services.social_platforms.tiktok import (
    PUBLISH_STATUS_URL,
    USER_INFO_URL,
    VIDEO_INIT_URL,
    build_init_payload,
    fetch_account_info,
    normalize_title,
    publish_video,
)

TOKEN = "test-access-token"
PUBLISH_ID = "v_pub_file~123"
UPLOAD_URL = "https://upload.tiktokapis.com/video/?upload_id=abc"


def _run(coro):
    return asyncio.run(coro)


async def _with_client(handler, coro_factory):
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        return await coro_factory(client)


def test_fetch_account_info_parses_user_profile():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["path"] = request.url.path
        seen["auth"] = request.headers.get("authorization")
        seen["fields"] = request.url.params.get("fields")
        return httpx.Response(
            200,
            json={
                "data": {
                    "user": {
                        "open_id": "open-123",
                        "union_id": "union-123",
                        "avatar_url": "https://cdn.example/avatar.jpg",
                        "display_name": "Maya",
                        "username": "maya",
                        "profile_deep_link": "https://www.tiktok.com/@maya",
                    }
                },
                "error": {"code": "ok", "message": ""},
            },
        )

    result = _run(
        _with_client(
            handler,
            lambda client: fetch_account_info(access_token=TOKEN, client=client),
        )
    )

    assert seen == {
        "method": "GET",
        "path": "/v2/user/info/",
        "auth": f"Bearer {TOKEN}",
        "fields": (
            "open_id,union_id,avatar_url,display_name,username,profile_deep_link"
        ),
    }
    assert result["platform_account_id"] == "open-123"
    assert result["account_name"] == "Maya"
    assert result["account_handle"] == "@maya"
    assert result["avatar_url"] == "https://cdn.example/avatar.jpg"
    assert result["followers_text"] == "Connected"
    assert result["extra_metadata"] == {
        "union_id": "union-123",
        "username": "maya",
        "profile_deep_link": "https://www.tiktok.com/@maya",
    }
    assert TOKEN not in json.dumps(result)


def test_fetch_account_info_maps_http_and_body_errors_without_leaking_token():
    def unauthorized(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={
                "error": {
                    "code": "access_token_invalid",
                    "message": "Access token is invalid",
                }
            },
        )

    with pytest.raises(SocialPlatformError) as excinfo:
        _run(
            _with_client(
                unauthorized,
                lambda client: fetch_account_info(
                    access_token=TOKEN, client=client
                ),
            )
        )
    assert "Access token is invalid" in str(excinfo.value)
    assert TOKEN not in str(excinfo.value)

    def body_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {},
                "error": {
                    "code": "scope_not_authorized",
                    "message": "Scope not authorized",
                },
            },
        )

    with pytest.raises(SocialPlatformError) as excinfo:
        _run(
            _with_client(
                body_error,
                lambda client: fetch_account_info(
                    access_token=TOKEN, client=client
                ),
            )
        )
    assert "Scope not authorized" in str(excinfo.value)


def test_normalize_title_combines_and_caps_at_2200_chars():
    assert normalize_title("My hook", "My caption") == "My hook\n\nMy caption"
    assert normalize_title("", "Only caption") == "Only caption"
    assert normalize_title("Same text", "Same text") == "Same text"
    assert normalize_title("  Hook  ", "  Caption  ") == "Hook\n\nCaption"

    capped = normalize_title("x" * 3000, "tail")
    assert len(capped) == 2200
    assert capped == "x" * 2200

    assert normalize_title("x" * 3000, limit=0) == ""


def test_build_init_payload_uploads_one_chunk():
    payload = build_init_payload(title="A TikTok title", video_size=4096)

    assert payload["post_info"]["title"] == "A TikTok title"
    assert payload["post_info"]["privacy_level"]
    assert payload["source_info"] == {
        "source": "FILE_UPLOAD",
        "video_size": 4096,
        "chunk_size": 4096,
        "total_chunk_count": 1,
    }


def test_publish_video_uploads_and_polls_until_complete():
    video = b"0123456789"
    calls = {"init": 0, "upload": 0, "status": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url == httpx.URL(VIDEO_INIT_URL):
            calls["init"] += 1
            assert request.method == "POST"
            assert request.headers["authorization"] == f"Bearer {TOKEN}"
            body = json.loads(request.content)
            assert body["post_info"]["title"] == "My title\n\nMy caption"
            assert body["source_info"] == {
                "source": "FILE_UPLOAD",
                "video_size": len(video),
                "chunk_size": len(video),
                "total_chunk_count": 1,
            }
            return httpx.Response(
                200,
                json={
                    "data": {
                        "publish_id": PUBLISH_ID,
                        "upload_url": UPLOAD_URL,
                    },
                    "error": {"code": "ok", "message": ""},
                },
            )

        if request.method == "PUT":
            calls["upload"] += 1
            assert str(request.url) == UPLOAD_URL
            assert request.headers["content-type"] == "video/mp4"
            assert request.headers["content-length"] == str(len(video))
            assert request.headers["content-range"] == "bytes 0-9/10"
            assert request.content == video
            return httpx.Response(201)

        if request.url == httpx.URL(PUBLISH_STATUS_URL):
            calls["status"] += 1
            assert request.headers["authorization"] == f"Bearer {TOKEN}"
            assert json.loads(request.content) == {"publish_id": PUBLISH_ID}
            if calls["status"] == 1:
                return httpx.Response(
                    200,
                    json={
                        "data": {"status": "PROCESSING_UPLOAD"},
                        "error": {"code": "ok", "message": ""},
                    },
                )
            return httpx.Response(
                200,
                json={
                    "data": {
                        "status": "PUBLISH_COMPLETE",
                        "publicaly_available_post_id": ["987654321"],
                    },
                    "error": {"code": "ok", "message": ""},
                },
            )

        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    account = SimpleNamespace(access_token=TOKEN, account_handle="@maya")
    result = _run(
        _with_client(
            handler,
            lambda client: publish_video(
                account,
                video,
                "My title",
                "My caption",
                client=client,
                poll_interval=0,
                max_polls=5,
            ),
        )
    )

    assert calls == {"init": 1, "upload": 1, "status": 2}
    assert result == {
        "status": "published",
        "post_id": PUBLISH_ID,
        "post_url": "https://www.tiktok.com/@maya/video/987654321",
        "platform": "tiktok",
    }


def test_publish_video_falls_back_to_profile_url_without_public_post_id():
    video = b"video"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url == httpx.URL(VIDEO_INIT_URL):
            return httpx.Response(
                200,
                json={
                    "data": {"publish_id": PUBLISH_ID, "upload_url": UPLOAD_URL},
                    "error": {"code": "ok"},
                },
            )
        if request.method == "PUT":
            return httpx.Response(201)
        if request.url == httpx.URL(PUBLISH_STATUS_URL):
            return httpx.Response(
                200,
                json={
                    "data": {"status": "PUBLISH_COMPLETE"},
                    "error": {"code": "ok"},
                },
            )
        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    account = SimpleNamespace(access_token=TOKEN, account_handle="maya")
    result = _run(
        _with_client(
            handler,
            lambda client: publish_video(
                account,
                video,
                "",
                "",
                client=client,
                poll_interval=0,
            ),
        )
    )

    assert result["post_url"] == "https://www.tiktok.com/@maya"


@pytest.mark.parametrize(
    "account, video, message",
    [
        (SimpleNamespace(access_token=""), b"video", "access token is required"),
        (SimpleNamespace(access_token=TOKEN), b"", "video file is empty"),
    ],
)
def test_publish_video_rejects_missing_token_or_empty_video(account, video, message):
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no HTTP call should happen for invalid input")

    with pytest.raises(SocialPlatformError) as excinfo:
        _run(
            _with_client(
                handler,
                lambda client: publish_video(
                    account, video, "title", "caption", client=client
                ),
            )
        )
    assert message in str(excinfo.value).lower()


def test_publish_video_maps_init_api_error_safely():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {},
                "error": {
                    "code": "invalid_params",
                    "message": "The video size is invalid",
                },
            },
        )

    account = SimpleNamespace(access_token=TOKEN)
    with pytest.raises(SocialPlatformError) as excinfo:
        _run(
            _with_client(
                handler,
                lambda client: publish_video(
                    account, b"video", "title", "", client=client
                ),
            )
        )

    assert "The video size is invalid" in str(excinfo.value)
    assert TOKEN not in str(excinfo.value)


def test_publish_video_maps_publish_failure_reason():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url == httpx.URL(VIDEO_INIT_URL):
            return httpx.Response(
                200,
                json={
                    "data": {"publish_id": PUBLISH_ID, "upload_url": UPLOAD_URL},
                    "error": {"code": "ok"},
                },
            )
        if request.method == "PUT":
            return httpx.Response(201)
        return httpx.Response(
            200,
            json={
                "data": {
                    "status": "PUBLISH_FAILED",
                    "fail_reason": "Video could not be processed",
                },
                "error": {"code": "ok"},
            },
        )

    account = SimpleNamespace(access_token=TOKEN)
    with pytest.raises(SocialPlatformError) as excinfo:
        _run(
            _with_client(
                handler,
                lambda client: publish_video(
                    account,
                    b"video",
                    "title",
                    "",
                    client=client,
                    poll_interval=0,
                ),
            )
        )

    assert "Video could not be processed" in str(excinfo.value)
    assert TOKEN not in str(excinfo.value)


def test_publish_video_maps_upload_http_error():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url == httpx.URL(VIDEO_INIT_URL):
            return httpx.Response(
                200,
                json={
                    "data": {"publish_id": PUBLISH_ID, "upload_url": UPLOAD_URL},
                    "error": {"code": "ok"},
                },
            )
        return httpx.Response(
            403,
            json={"error": {"message": "Upload URL expired"}},
        )

    account = SimpleNamespace(access_token=TOKEN)
    with pytest.raises(SocialPlatformError) as excinfo:
        _run(
            _with_client(
                handler,
                lambda client: publish_video(
                    account, b"video", "title", "", client=client
                ),
            )
        )

    assert "Upload URL expired" in str(excinfo.value)


def test_publish_video_raises_when_polling_exhausted():
    statuses = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url == httpx.URL(VIDEO_INIT_URL):
            return httpx.Response(
                200,
                json={
                    "data": {"publish_id": PUBLISH_ID, "upload_url": UPLOAD_URL},
                    "error": {"code": "ok"},
                },
            )
        if request.method == "PUT":
            return httpx.Response(201)
        statuses.append(1)
        return httpx.Response(
            200,
            json={
                "data": {"status": "PROCESSING_UPLOAD"},
                "error": {"code": "ok"},
            },
        )

    account = SimpleNamespace(access_token=TOKEN)
    with pytest.raises(SocialPlatformError) as excinfo:
        _run(
            _with_client(
                handler,
                lambda client: publish_video(
                    account,
                    b"video",
                    "title",
                    "",
                    client=client,
                    poll_interval=0,
                    max_polls=3,
                ),
            )
        )

    assert len(statuses) == 3
    assert "did not complete in time" in str(excinfo.value)
    assert "PROCESSING_UPLOAD" in str(excinfo.value)
