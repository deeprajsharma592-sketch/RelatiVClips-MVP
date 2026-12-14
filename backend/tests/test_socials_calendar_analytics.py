import asyncio
import json
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs, urlsplit

import httpx
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.routers import socials_router
from backend.services.social_publishing import format_compact_count


@pytest.fixture
def google_client(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client.example")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-only")
    monkeypatch.setenv("PUBLIC_API_URL", "https://api.example.com")
    monkeypatch.setenv("FRONTEND_URL", "https://example.com")
    monkeypatch.setenv("YOUTUBE_OAUTH_PUBLIC", "true")


def test_oauth_state_roundtrip(google_client):
    state = socials_router._sign_state("user-42", "youtube")
    uid, plat = socials_router._verify_state(state)
    assert uid == "user-42"
    assert plat == "youtube"

    with pytest.raises(HTTPException):
        socials_router._verify_state(state + "tamper")


def test_youtube_oauth_is_gated_until_public(monkeypatch):
    monkeypatch.delenv("YOUTUBE_OAUTH_PUBLIC", raising=False)
    monkeypatch.delenv("YOUTUBE_OAUTH_TEST_EMAILS", raising=False)
    real_user = SimpleNamespace(email="real@example.com")
    tester = SimpleNamespace(email="tester@example.com")
    assert socials_router._youtube_oauth_allowed(real_user) is False
    monkeypatch.setenv("YOUTUBE_OAUTH_TEST_EMAILS", "tester@example.com")
    assert socials_router._youtube_oauth_allowed(tester) is True
    assert socials_router._youtube_oauth_allowed(real_user) is False
    monkeypatch.setenv("YOUTUBE_OAUTH_PUBLIC", "true")
    assert socials_router._youtube_oauth_allowed(real_user) is True


def test_youtube_oauth_allows_admins_while_public_is_closed(monkeypatch):
    monkeypatch.delenv("YOUTUBE_OAUTH_PUBLIC", raising=False)
    monkeypatch.delenv("YOUTUBE_OAUTH_TEST_EMAILS", raising=False)
    monkeypatch.setattr(
        socials_router,
        "is_admin_email",
        lambda email: email == "admin@relativclips.com",
    )
    admin = SimpleNamespace(email="admin@relativclips.com", is_admin=False)
    flag_admin = SimpleNamespace(email="any@example.com", is_admin=True)
    public = SimpleNamespace(email="public@example.com", is_admin=False)
    assert socials_router._youtube_oauth_allowed(admin) is True
    assert socials_router._youtube_oauth_allowed(flag_admin) is True
    assert socials_router._youtube_oauth_allowed(public) is False


def test_format_compact_count():
    assert format_compact_count(48200, " subscribers") == "48.2K subscribers"
    assert format_compact_count(1500000, " followers") == "1.5M followers"
    assert format_compact_count(95) == "95"


def test_serialize_account_and_post():
    acc = SimpleNamespace(
        id="acc-1",
        platform="youtube",
        platform_account_id="UC123",
        account_name="Creator",
        account_handle="@creator",
        followers_text="10.0K subscribers",
        avatar_url=None,
        auto_publish=True,
        access_token=None,
        api_key="AIzaTest",
        created_at=datetime(2026, 11, 25, tzinfo=timezone.utc),
    )
    ser = socials_router._serialize_account(acc)
    assert ser["has_api_key"] is True
    assert ser["has_oauth"] is False
    assert ser["can_publish"] is False

    post = SimpleNamespace(
        id="post-1",
        clip_id="clip-1",
        video_url="https://example.com/clip.mp4",
        title="Test Short",
        caption="Hello",
        hashtags="#shorts",
        platforms=["youtube", "instagram"],
        scheduled_at=datetime(2026, 11, 26, 18, 30),
        timezone_name="UTC",
        status="scheduled",
        publish_results=None,
        error_message=None,
        published_at=None,
        created_at=datetime(2026, 11, 25, 10, 0),
    )
    ser_post = socials_router._serialize_post(post)
    assert ser_post["status"] == "scheduled"
    assert ser_post["platforms"] == ["youtube", "instagram"]
    assert ser_post["scheduled_at"].endswith("+00:00")


def test_youtube_web_client_file_and_unavailable(monkeypatch, tmp_path):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.setenv("YOUTUBE_OAUTH_PUBLIC", "true")
    path = tmp_path / "google.json"
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_FILE", str(path))
    user = SimpleNamespace(id="u1")
    request = SimpleNamespace(base_url="https://api.example.com/")
    with pytest.raises(HTTPException) as err:
        asyncio.run(socials_router.start_oauth("youtube", request, user))
    assert err.value.status_code == 503
    path.write_text(json.dumps({"web": {"client_id": "web-id", "client_secret": "private-test"}}))
    result = asyncio.run(socials_router.start_oauth("youtube", request, user))
    assert "private-test" not in result["auth_url"]
    assert parse_qs(urlsplit(result["auth_url"]).query)["client_id"] == ["web-id"]


def test_google_consent_discovers_and_saves_channel(google_client, monkeypatch):
    request = SimpleNamespace(base_url="http://internal/")
    user = SimpleNamespace(id="user-42")
    result = asyncio.run(socials_router.start_oauth("youtube", request, user))
    query = parse_qs(urlsplit(result["auth_url"]).query)
    callback = "https://api.example.com/api/v1/socials/oauth/youtube/callback"
    assert query["redirect_uri"] == [callback]
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    post = AsyncMock(return_value=httpx.Response(200, json={
        "access_token": "access", "refresh_token": "refresh", "scope": query["scope"][0],
    }))
    get = AsyncMock(return_value=httpx.Response(200, json={"items": [{
        "id": "UC123", "snippet": {"title": "Creator", "customUrl": "@creator"},
    }]}))
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    save = AsyncMock()
    monkeypatch.setattr(socials_router, "_upsert_social_account", save)
    response = asyncio.run(socials_router.oauth_callback(
        "youtube", request, code="code", state=query["state"][0], session=MagicMock(),
    ))
    assert response.headers["location"] == "https://example.com/dashboard?tab=socials&connected=youtube"
    assert post.await_args.kwargs["data"]["redirect_uri"] == callback
    assert get.await_args.kwargs["params"]["mine"] == "true"
    assert get.await_args.kwargs["headers"]["Authorization"] == "Bearer access"
    saved = save.await_args.kwargs
    assert saved["user_id"] == user.id
    assert saved["info"]["platform_account_id"] == "UC123"
    assert saved["refresh_token"] == "refresh"

    post.return_value = httpx.Response(200, json={"scope": "openid"})
    response = asyncio.run(socials_router.oauth_callback(
        "youtube", request, code="code", state=query["state"][0], session=MagicMock(),
    ))
    assert "missing_permissions" in response.headers["location"]
    assert save.await_count == 1


def test_expired_youtube_token_renews_once(google_client, monkeypatch):
    from backend.services.social_publishing import refresh_youtube_token

    post = AsyncMock(return_value=httpx.Response(200, json={"access_token": "new", "expires_in": 3600}))
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    account = SimpleNamespace(access_token="expired", refresh_token="refresh", expires_at=None)
    assert asyncio.run(refresh_youtube_token(account)) == "new"
    assert asyncio.run(refresh_youtube_token(account)) == "new"
    assert post.await_count == 1
    assert post.await_args.kwargs["data"]["grant_type"] == "refresh_token"



def test_oauth_callback_uses_deployment_origin(monkeypatch):
    request = SimpleNamespace(base_url="http://backend:9000/")
    monkeypatch.setenv("PUBLIC_API_URL", "")
    monkeypatch.setenv("PUBLIC_BACKEND_URL", "https://api.example.com/")
    assert socials_router._oauth_redirect_uri(request, "youtube") == (
        "https://api.example.com/api/v1/socials/oauth/youtube/callback"
    )


def test_social_account_defaults_match_postgres_timestamp_columns():
    columns = socials_router.SocialAccountModel.__table__.c
    for column in (columns.created_at, columns.updated_at):
        assert not column.type.timezone
        assert column.default.arg(None).tzinfo is None
    assert columns.updated_at.onupdate.arg(None).tzinfo is None


@pytest.mark.parametrize("failure", ["channel_lookup_failed", "account_save_failed"])
def test_youtube_callback_reports_failed_step(google_client, monkeypatch, failure, caplog):
    monkeypatch.setattr(httpx.AsyncClient, "post", AsyncMock(return_value=httpx.Response(
        200, json={"access_token": "access", "refresh_token": "refresh"}
    )))
    lookup = AsyncMock(return_value={"platform_account_id": "UC123"})
    save = AsyncMock()
    failed_step = lookup if failure == "channel_lookup_failed" else save
    failed_step.side_effect = ValueError("private-provider-detail")
    monkeypatch.setattr(socials_router, "fetch_youtube_channel_info", lookup)
    monkeypatch.setattr(socials_router, "_upsert_social_account", save)
    result = asyncio.run(socials_router.oauth_callback(
        "youtube", SimpleNamespace(base_url="https://api.example.com/"),
        code="code", state=socials_router._sign_state("user-42", "youtube"), session=MagicMock(),
    ))
    assert result.headers["location"].endswith(f"&oauth_error={failure}")
    assert "private-provider-detail" not in caplog.text
