"""Per-upload YouTube approval, calendar, and worker behaviour without network calls."""
import asyncio
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.database.models import (
    AuditLogModel,
    ClipModel,
    ScheduledPostModel,
    SocialAccountModel,
    TaskModel,
    YouTubeUploadApprovalModel,
)
from backend.routers import socials_router as api
from backend.services import clip_storage, social_publishing as worker
from backend.services import youtube_approval

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def calendar(monkeypatch):
    engine = create_engine("sqlite://")
    for model in (TaskModel, ClipModel, SocialAccountModel, ScheduledPostModel,
                  YouTubeUploadApprovalModel, AuditLogModel):
        model.__table__.create(engine)
    with Session(engine, expire_on_commit=False) as db:
        youtube = SocialAccountModel(
            user_id="creator", platform="youtube", account_handle="@channel",
            platform_account_id="UC-test", access_token="test", auto_publish=True,
        )
        instagram = SocialAccountModel(
            user_id="creator", platform="instagram", account_handle="@insta",
            platform_account_id="ig-1", access_token="instagram", auto_publish=True,
        )
        db.add_all([
            youtube, instagram,
            TaskModel(task_id="project", user_id="creator", url="source"),
            ClipModel(task_id="project", clip_id="cut", start=0, end=30, duration_s=30,
                      storage_key="video.mp4"),
            ClipModel(task_id="project", clip_id="cut2", start=30, end=60, duration_s=30,
                      storage_key="video2.mp4"),
        ])
        db.commit()
        session = SimpleNamespace(add=db.add, **{
            name: AsyncMock(side_effect=getattr(db, name))
            for name in ["execute", "refresh", "commit", "delete", "rollback", "get"]
        })
        upload = AsyncMock(return_value={"status": "published", "post_url": "https://example.com/post"})
        real_upload = worker.publish_to_youtube
        monkeypatch.setattr(worker, "publish_to_youtube", upload)
        monkeypatch.setattr(clip_storage, "resolve_clip_urls", lambda *_: ("https://example.com/fresh", None))
        yield SimpleNamespace(db=db, session=session, user=SimpleNamespace(id="creator"),
                              account=youtube, instagram=instagram, upload=upload,
                              real_upload=real_upload)
    engine.dispose()


def create(ctx, **overrides):
    values = dict(clip_id="cut", title="Highlight", platforms=["instagram"], publish_now=True)
    req = api.SchedulePostRequest(**{**values, **overrides})
    return asyncio.run(api.create_scheduled_post(req, ctx.user, ctx.session))["post"]


def approve(ctx, clip_id="cut", title="Highlight", description="", privacy="private"):
    req = api.YouTubeApprovalRequest(
        clip_id=clip_id, title=title, description=description, privacy_status=privacy,
    )
    return asyncio.run(api.create_youtube_approval(req, ctx.user, ctx.session))


def publish(ctx, token):
    return asyncio.run(api.publish_youtube_clip(
        api.YouTubePublishRequest(approval_token=token), ctx.user, ctx.session,
    ))["post"]


def approved_post(ctx, **kwargs):
    approval = approve(ctx, **kwargs)
    return approval, publish(ctx, approval["approval_token"])


# ─────────────────────────────────────────────────────────────────────────────
# Every YouTube upload needs a live, single-use approval
# ─────────────────────────────────────────────────────────────────────────────


def test_youtube_cannot_be_scheduled_or_published_generically(calendar):
    req = api.SchedulePostRequest(clip_id="cut", title="Highlight", platforms=["youtube"], publish_now=True)
    with pytest.raises(HTTPException) as error:
        asyncio.run(api.create_scheduled_post(req, calendar.user, calendar.session))
    assert error.value.status_code == 400
    assert "scheduled" in error.value.detail.lower() or "confirm" in error.value.detail.lower()
    assert calendar.db.query(ScheduledPostModel).count() == 0

    future = api.SchedulePostRequest(clip_id="cut", title="Highlight", platforms=["youtube"],
                                     scheduled_at="2099-05-01T12:00:00+05:30")
    with pytest.raises(HTTPException):
        asyncio.run(api.create_scheduled_post(future, calendar.user, calendar.session))
    assert calendar.db.query(ScheduledPostModel).count() == 0


def test_approval_records_what_the_creator_previewed(calendar):
    approval = approve(calendar, title="  My approved title  ", description="Body", privacy="unlisted")
    assert approval["title"] == "My approved title"
    assert approval["privacy_status"] == "unlisted"
    assert approval["channel"]["id"] == "UC-test"
    assert approval["expires_in_seconds"] == youtube_approval.APPROVAL_TTL_MINUTES * 60
    assert len(approval["approval_token"]) >= 32

    row = calendar.db.query(YouTubeUploadApprovalModel).one()
    assert row.token_hash != approval["approval_token"]  # raw tokens are never stored
    assert row.used_at is None
    assert row.user_id == "creator" and row.clip_id == "cut"


def test_queued_upload_consumes_the_approval_once(calendar):
    approval, post = approved_post(calendar)
    assert post["status"] == "queued" and post["privacy_status"] == "private"

    assert asyncio.run(worker.publish_next_due(calendar.session))
    calendar.upload.assert_awaited_once()
    _, kwargs = calendar.upload.await_args
    claimed = kwargs["approval"]
    assert claimed.id == approval["approval_id"]
    assert claimed.used_at is not None
    assert claimed.user_id == "creator"

    saved = calendar.db.get(ScheduledPostModel, post["id"])
    assert saved.status == "published"
    assert saved.title == "Highlight"


def test_upload_without_approval_never_reaches_youtube(calendar):
    post = ScheduledPostModel(
        user_id="creator", clip_id="cut", title="Unapproved", caption="",
        platforms=["youtube"], target_accounts={"youtube": "UC-test"},
        privacy_status="public", scheduled_at=worker.utc_now_naive(), status="queued",
    )
    calendar.db.add(post)
    calendar.db.commit()

    assert asyncio.run(worker.publish_next_due(calendar.session))
    calendar.upload.assert_not_called()
    saved = calendar.db.get(ScheduledPostModel, post.id)
    assert saved.status == "cancelled"
    assert "confirm" in saved.error_message.lower() or "approval" in saved.error_message.lower()


def test_used_approval_is_rejected(calendar):
    approval, _ = approved_post(calendar)
    calendar.db.query(YouTubeUploadApprovalModel).one().used_at = worker.utc_now_naive()
    calendar.db.commit()

    with pytest.raises(HTTPException) as error:
        publish(calendar, approval["approval_token"])
    assert error.value.status_code == 409
    assert "already used" in error.value.detail.lower()
    assert calendar.db.query(ScheduledPostModel).count() == 1


def test_expired_approval_is_rejected(calendar):
    approval = approve(calendar)
    row = calendar.db.query(YouTubeUploadApprovalModel).one()
    row.expires_at = worker.utc_now_naive() - timedelta(seconds=1)
    calendar.db.commit()

    with pytest.raises(HTTPException) as error:
        publish(calendar, approval["approval_token"])
    assert error.value.status_code == 409
    assert "expired" in error.value.detail.lower()

    # The worker refuses it too, even if a row somehow survived.
    with pytest.raises(youtube_approval.YouTubeApprovalError, match="expired"):
        asyncio.run(youtube_approval.claim_approval(calendar.session, row))


def test_unknown_token_is_rejected(calendar):
    with pytest.raises(HTTPException) as error:
        publish(calendar, "not-a-real-token-value")
    assert error.value.status_code == 409
    assert calendar.db.query(ScheduledPostModel).count() == 0


def test_approval_is_bound_to_one_clip_and_channel(calendar):
    approval = approve(calendar, clip_id="cut")
    calendar.account.platform_account_id = "UC-other"
    calendar.db.commit()
    with pytest.raises(HTTPException) as error:
        publish(calendar, approval["approval_token"])
    assert error.value.status_code == 409
    assert "channel" in error.value.detail.lower()


def test_publish_to_youtube_requires_a_claimed_approval(calendar):
    account = calendar.account
    with pytest.raises(ValueError):
        asyncio.run(calendar.real_upload(
            account, "https://example.com/fresh", "Title", "", approval=None,
        ))
    fresh = YouTubeUploadApprovalModel(
        user_id="creator", clip_id="cut", channel_id="UC-test", title="T",
        description="", privacy_status="private", token_hash="x" * 64,
        expires_at=worker.utc_now_naive() + timedelta(minutes=5),
    )
    with pytest.raises(ValueError, match="not claimed"):
        asyncio.run(calendar.real_upload(
            account, "https://example.com/fresh", "Title", "", approval=fresh,
        ))


def test_tokens_are_encrypted_at_rest(calendar):
    from sqlalchemy import text

    from backend.services.token_cipher import PREFIX

    calendar.account.access_token = "plain-access"
    calendar.account.refresh_token = "plain-refresh"
    calendar.db.commit()
    stored = calendar.db.execute(
        text("SELECT access_token, refresh_token FROM social_accounts WHERE id = :id"),
        {"id": calendar.account.id},
    ).one()
    assert stored.access_token.startswith(PREFIX)
    assert stored.refresh_token.startswith(PREFIX)
    assert "plain-access" not in stored.access_token
    reloaded = calendar.db.get(SocialAccountModel, calendar.account.id)
    assert reloaded.access_token == "plain-access"
    assert reloaded.refresh_token == "plain-refresh"


def test_videos_insert_has_exactly_one_guarded_call_site():
    """Static guard: no backend code can upload without passing an approval."""
    sources = [path for path in BACKEND.rglob("*.py") if "tests" not in path.parts]
    upload_url = [path for path in sources if "upload/youtube/v3" in path.read_text(encoding="utf-8")]
    assert [path.name for path in upload_url] == ["social_publishing.py"]

    for path in sources:
        text = path.read_text(encoding="utf-8")
        for line_no, line in enumerate(text.splitlines(), start=1):
            if "publish_to_youtube(" not in line or line.lstrip().startswith(("def ", "#")):
                continue
            assert "approval=" in line or line.rstrip().endswith("publish_to_youtube("), (
                f"{path}:{line_no} calls publish_to_youtube without an approval"
            )
    # The only call passes the claimed approval.
    call = (BACKEND / "services/social_publishing.py").read_text(encoding="utf-8")
    assert "approval=approval," in call


# ─────────────────────────────────────────────────────────────────────────────
# Automatic YouTube uploads are gone
# ─────────────────────────────────────────────────────────────────────────────


def test_auto_upload_setting_is_rejected(calendar):
    with pytest.raises(HTTPException) as error:
        asyncio.run(api.update_account(
            calendar.account.id,
            api.UpdateAccountRequest(youtube_auto_upload="unlisted", expected_channel_id="UC-test"),
            calendar.user, calendar.session,
        ))
    assert error.value.status_code == 400
    assert calendar.account.youtube_auto_upload is None

    asyncio.run(api.update_account(
        calendar.account.id,
        api.UpdateAccountRequest(youtube_auto_upload="off"),
        calendar.user, calendar.session,
    ))
    assert calendar.account.youtube_auto_upload is None
    assert "youtube_auto_upload" not in api._serialize_account(calendar.account)


def test_new_clips_never_enqueue_youtube(calendar, monkeypatch):
    from backend.database.repository import ClipRepository

    calendar.account.youtube_auto_upload = {
        "visibility": "public", "channel_id": "UC-test", "grant": "legacy-grant",
    }
    calendar.db.commit()
    rows = [dict(task_id="project", clip_id="new", start=0, end=30, duration_s=30,
                 viral_title="New", caption="ON SCREEN", description="Summary",
                 hashtags="#Tag", storage_key="new.mp4")]
    asyncio.run(ClipRepository.bulk_create(calendar.session, rows))
    assert calendar.db.query(ScheduledPostModel).count() == 0


def test_scheduled_youtube_rows_are_cancelled_not_uploaded(calendar):
    post = ScheduledPostModel(
        user_id="creator", clip_id="cut", title="Legacy scheduled", caption="",
        platforms=["youtube"], target_accounts={"youtube": "UC-test"},
        privacy_status="public", scheduled_at=worker.utc_now_naive(), status="scheduled",
    )
    calendar.db.add(post)
    calendar.db.commit()

    assert asyncio.run(worker.publish_next_due(calendar.session))
    calendar.upload.assert_not_called()
    saved = calendar.db.get(ScheduledPostModel, post.id)
    assert saved.status == "cancelled"
    assert "scheduled" in saved.error_message.lower()


def test_retry_of_a_used_youtube_post_is_blocked(calendar):
    _, post = approved_post(calendar)
    saved = calendar.db.get(ScheduledPostModel, post["id"])
    saved.status = "failed"
    calendar.db.commit()
    with pytest.raises(HTTPException) as error:
        asyncio.run(api.publish_scheduled_post_now(post["id"], calendar.user, calendar.session))
    assert error.value.status_code == 409
    assert "confirm" in error.value.detail.lower()


# ─────────────────────────────────────────────────────────────────────────────
# The rest of the calendar still works
# ─────────────────────────────────────────────────────────────────────────────


def test_instagram_still_schedules_and_publishes(calendar, monkeypatch):
    publish_ig = AsyncMock(return_value={"status": "published", "post_url": "https://example.com/ig"})
    monkeypatch.setattr(worker, "publish_to_instagram", publish_ig)
    post = create(calendar)
    assert post["status"] == "queued"
    assert asyncio.run(worker.publish_next_due(calendar.session))
    publish_ig.assert_awaited_once()
    assert calendar.db.get(ScheduledPostModel, post["id"]).status == "published"


def test_scheduled_instagram_respects_auto_publish(calendar, monkeypatch):
    monkeypatch.setattr(worker, "publish_to_instagram", AsyncMock(return_value={"status": "published"}))
    post = create(calendar, publish_now=False, scheduled_at="2099-05-01T12:00:00+05:30")
    assert not asyncio.run(worker.publish_next_due(calendar.session))
    record = calendar.db.get(ScheduledPostModel, post["id"])
    record.scheduled_at = worker.utc_now_naive() - timedelta(seconds=5)
    calendar.instagram.auto_publish = False
    calendar.db.commit()
    assert asyncio.run(worker.publish_next_due(calendar.session))
    assert record.status == "failed" and "Auto-post" in record.error_message


@pytest.mark.parametrize("payload", [
    {"clip_id": "missing"}, {"clip_id": None, "video_url": "/download/cut"},
    {"publish_now": False, "scheduled_at": "2001-01-01T00:00:00Z"}, {"title": "  "},
])
def test_bad_posts_never_enter_queue(calendar, payload):
    with pytest.raises(HTTPException) as error:
        create(calendar, **payload)
    assert error.value.status_code == 400
    assert calendar.db.query(ScheduledPostModel).count() == 0


# ─────────────────────────────────────────────────────────────────────────────
# YouTube protocol behaviour still applies, but retries need a new confirmation
# ─────────────────────────────────────────────────────────────────────────────


def _youtube_through_network(ctx, monkeypatch, respond):
    """Run the real uploader with only network I/O replaced."""
    monkeypatch.setattr(worker, "publish_to_youtube", ctx.real_upload)
    monkeypatch.setattr(worker, "public_media_host", AsyncMock(return_value="203.0.113.1"))
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(
        transport=httpx.MockTransport(respond), **kwargs))


def _google_error(status, reason, message="Rejected"):
    return httpx.Response(status, json={"error": {"code": status, "message": message,
                                                  "errors": [{"reason": reason}]}})


def test_deferred_youtube_upload_requires_a_new_confirmation(calendar):
    calendar.upload.side_effect = worker.PublishDeferred(
        "YouTube is temporarily unavailable.", worker.utc_now_naive() + timedelta(hours=3), "quota")
    _, post = approved_post(calendar)
    asyncio.run(worker.publish_next_due(calendar.session))
    saved = calendar.db.get(ScheduledPostModel, post["id"])
    assert saved.status == "failed"
    assert "Confirm this upload again" in saved.error_message
    assert calendar.db.query(YouTubeUploadApprovalModel).one().used_at is not None
    # Nothing is left queued for an unattended retry.
    assert not asyncio.run(worker.publish_next_due(calendar.session))


@pytest.mark.parametrize("status,reason,expected", [
    (401, "authError", "Reconnect YouTube"),
    (403, "youtubeSignupRequired", "no YouTube channel"),
    (400, "invalidTitle", "Rejected"),
])
def test_permanent_youtube_errors_fail_with_clear_message(calendar, monkeypatch, status, reason, expected):
    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, content=b"mp4", headers={"content-type": "video/mp4"})
        return _google_error(status, reason)

    _youtube_through_network(calendar, monkeypatch, respond)
    _, post = approved_post(calendar)
    asyncio.run(worker.publish_next_due(calendar.session))
    saved = calendar.db.get(ScheduledPostModel, post["id"])
    assert saved.status == "failed" and expected in saved.error_message


def test_revoked_refresh_token_asks_to_reconnect_without_uploading(calendar, monkeypatch):
    calendar.account.refresh_token = "revoked"
    calendar.account.expires_at = worker.utc_now_naive() - timedelta(minutes=5)
    calendar.db.commit()
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    hosts = []

    def respond(request):
        hosts.append(request.url.host)
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(500)

    _youtube_through_network(calendar, monkeypatch, respond)
    _, post = approved_post(calendar)
    asyncio.run(worker.publish_next_due(calendar.session))
    saved = calendar.db.get(ScheduledPostModel, post["id"])
    assert saved.status == "failed" and saved.error_message == f"youtube: {worker.YOUTUBE_RECONNECT}"
    assert hosts == ["oauth2.googleapis.com"]


def test_expired_token_without_server_oauth_client_is_explained(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_FILE", raising=False)
    account = SimpleNamespace(access_token="old", refresh_token="r",
                              expires_at=worker.utc_now_naive() - timedelta(minutes=1))
    with pytest.raises(ValueError, match="not configured on the server"):
        asyncio.run(worker.refresh_youtube_token(account, strict=True))
    # Read-only callers such as analytics keep working with the lenient default.
    assert asyncio.run(worker.refresh_youtube_token(account)) == "old"


def test_youtube_metadata_is_made_acceptable():
    title, body = worker.youtube_upload_metadata("  <Pereira>   vs\nAnkalaev " + "x" * 200, "a<b>c\u0007 " + "é" * 4000)
    assert title.startswith("Pereira vs Ankalaev") and len(title) <= 100 and "<" not in title
    assert "<" not in body and ">" not in body and "\u0007" not in body
    assert len(body.encode("utf-8")) <= 5000
    assert worker.youtube_upload_metadata("<>", "")[0] == "RelatiV Short"


@pytest.mark.parametrize("now,expected", [
    ("2026-12-15T11:40:00", "2026-12-16T08:10:00"),
    ("2026-07-01T06:59:00", "2026-07-01T07:10:00"),
    ("2026-07-01T07:05:00", "2026-07-02T07:10:00"),
])
def test_quota_reset_follows_pacific_midnight(now, expected):
    from datetime import datetime
    assert worker.next_youtube_quota_reset(datetime.fromisoformat(now)) == datetime.fromisoformat(expected)


@pytest.mark.parametrize("confirmed", [True, False])
def test_youtube_native_release(calendar, monkeypatch, confirmed):
    import json
    from datetime import timezone
    release = (youtube_approval.utc_now_naive() + timedelta(hours=2)).replace(microsecond=0)
    local = release.replace(tzinfo=timezone.utc).astimezone(timezone(timedelta(hours=5, minutes=30)))
    req = api.YouTubeApprovalRequest(clip_id="cut", title="Highlight", publish_at=local)
    consent = asyncio.run(api.create_youtube_approval(req, calendar.user, calendar.session))
    assert consent["publish_at"] == release.isoformat() + "Z"
    post = publish(calendar, consent["approval_token"])
    assert post["scheduled_at"] == release.isoformat() + "+00:00"
    uploads = []

    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, content=b"mp4", headers={"content-type": "video/mp4"})
        if request.method == "POST":
            uploads.append(json.loads(request.content)["status"])
            return httpx.Response(200, headers={"Location": "https://example.com/upload"})
        return httpx.Response(200, json={"id": "sample", "status": uploads[0] if confirmed else {}})

    _youtube_through_network(calendar, monkeypatch, respond)
    assert asyncio.run(worker.publish_next_due(calendar.session))
    assert len(uploads) == 1
    assert uploads[0]["privacyStatus"] == "private"
    assert uploads[0]["publishAt"] == consent["publish_at"]
    saved = calendar.db.get(ScheduledPostModel, post["id"])
    assert saved.status == ("youtube_scheduled" if confirmed else "failed")
    assert saved.published_at is None
    assert not asyncio.run(worker.publish_next_due(calendar.session))


def test_youtube_release_requires_private_future_and_zone():
    from datetime import timezone
    now = youtube_approval.utc_now_naive().replace(tzinfo=timezone.utc)
    later = now + timedelta(hours=2)
    for when, privacy in [(later, "public"), (later, "unlisted"), (now, "private"),
                          (later.replace(tzinfo=None), "private")]:
        with pytest.raises(youtube_approval.YouTubeApprovalError):
            youtube_approval.publication_time(when, privacy)
