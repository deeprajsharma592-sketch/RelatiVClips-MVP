"""Exercise the calendar API and worker together, without provider credentials."""
import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.database.models import ClipModel, ScheduledPostModel, SocialAccountModel, TaskModel
from backend.routers import socials_router as api
from backend.services import clip_storage, social_publishing as worker


@pytest.fixture
def calendar(monkeypatch):
    engine = create_engine("sqlite://")
    for model in (TaskModel, ClipModel, SocialAccountModel, ScheduledPostModel):
        model.__table__.create(engine)
    with Session(engine, expire_on_commit=False) as db:
        account = SocialAccountModel(user_id="creator", platform="youtube", account_handle="@channel",
                                     access_token="test", auto_publish=True)
        db.add_all([account, TaskModel(task_id="project", user_id="creator", url="source"),
                    ClipModel(task_id="project", clip_id="cut", start=0, end=30, duration_s=30,
                              storage_key="video.mp4")])
        db.commit()
        session = SimpleNamespace(add=db.add, **{
            name: AsyncMock(side_effect=getattr(db, name))
            for name in ["execute", "refresh", "commit", "delete", "rollback", "get"]
        })
        upload = AsyncMock(return_value={"status": "published", "post_url": "https://example.com/post"})
        youtube = worker.publish_to_youtube
        monkeypatch.setattr(worker, "publish_to_youtube", upload)
        monkeypatch.setattr(clip_storage, "resolve_clip_urls", lambda *_: ("https://example.com/fresh", None))
        yield SimpleNamespace(db=db, session=session, user=SimpleNamespace(id="creator"),
                              account=account, upload=upload, youtube=youtube)
    engine.dispose()


def create(ctx, **overrides):
    values = dict(clip_id="cut", title="Highlight", platforms=["youtube"], publish_now=True)
    req = api.SchedulePostRequest(**{**values, **overrides})
    return asyncio.run(api.create_scheduled_post(req, ctx.user, ctx.session))["post"]


def test_vault_to_queue_to_youtube(calendar, monkeypatch):
    post = create(calendar, platforms=["youtube", "YouTube"], video_url="/download/cut")
    assert post["status"] == "queued" and post["video_url"] is None
    calendar.upload.assert_not_called()
    with pytest.raises(HTTPException) as conflict:
        asyncio.run(api.publish_scheduled_post_now(post["id"], calendar.user, calendar.session))
    assert conflict.value.status_code == 409
    monkeypatch.setattr(clip_storage, "resolve_clip_urls", lambda *_: ("https://example.com/renewed", None))
    assert asyncio.run(worker.publish_next_due(calendar.session))
    assert not asyncio.run(worker.publish_next_due(calendar.session))
    calendar.upload.assert_awaited_once_with(calendar.account, "https://example.com/renewed",
                                             "Highlight", "", privacy_status="private")
    result = asyncio.run(api.list_scheduled_posts(calendar.user, calendar.session))
    assert result["posts"][0]["status"] == "published"


def test_scheduled_post_respects_auto_post_and_reschedules(calendar):
    post = create(calendar, publish_now=False, scheduled_at="2099-05-01T12:00:00+05:30")
    assert post["scheduled_at"] == "2099-05-01T06:30:00+00:00"
    assert not asyncio.run(worker.publish_next_due(calendar.session))
    record = calendar.db.get(ScheduledPostModel, post["id"])
    record.scheduled_at = worker.utc_now_naive() - timedelta(seconds=5)
    calendar.account.auto_publish = False
    calendar.db.commit()
    assert asyncio.run(worker.publish_next_due(calendar.session))
    assert record.status == "failed" and "Auto-post" in record.error_message
    calendar.upload.assert_not_called()
    calendar.account.auto_publish = True
    req = api.UpdateScheduledPostRequest(scheduled_at="2099-05-02T12:00:00Z")
    asyncio.run(api.update_scheduled_post(post["id"], req, calendar.user, calendar.session))
    assert record.status == "scheduled" and not record.error_message
    asyncio.run(api.delete_scheduled_post(post["id"], calendar.user, calendar.session))
    assert not asyncio.run(api.list_scheduled_posts(calendar.user, calendar.session))["posts"]


@pytest.mark.parametrize("payload", [
    {"clip_id": "missing"}, {"clip_id": None, "video_url": "/download/cut"},
    {"publish_now": False, "scheduled_at": "2001-01-01T00:00:00Z"},
    {"platforms": ["youtube", "instagram"]}, {"title": "  "},
])
def test_bad_posts_never_enter_queue(calendar, payload):
    with pytest.raises(HTTPException) as error:
        create(calendar, **payload)
    assert error.value.status_code == 400
    assert calendar.db.query(ScheduledPostModel).count() == 0


def test_only_owned_clips_and_publishable_accounts(calendar):
    calendar.user.id = "another"
    with pytest.raises(ValueError, match="vault"):
        asyncio.run(worker.resolve_post_media(calendar.session, calendar.user.id, "cut", None, ["youtube"]))
    calendar.user.id = "creator"
    calendar.account.access_token = None
    with pytest.raises(HTTPException, match="publishing access"):
        create(calendar)


def test_disconnected_account_does_not_upload(calendar):
    post = create(calendar)
    calendar.db.delete(calendar.account)
    calendar.db.commit()
    asyncio.run(worker.publish_next_due(calendar.session))
    assert calendar.db.get(ScheduledPostModel, post["id"]).status == "failed"
    calendar.upload.assert_not_called()


def test_channel_switch_blocks_queued_upload(calendar):
    calendar.account.platform_account_id = "original"
    post = create(calendar)
    calendar.account.platform_account_id = "replacement"
    calendar.db.commit()
    asyncio.run(worker.publish_next_due(calendar.session))
    assert calendar.db.get(ScheduledPostModel, post["id"]).status == "failed"
    calendar.upload.assert_not_called()


def test_manual_publish_with_auto_post_disabled(calendar):
    calendar.account.auto_publish = False
    create(calendar)
    asyncio.run(worker.publish_next_due(calendar.session))
    calendar.upload.assert_awaited_once()


def test_partial_success_cannot_repost_to_successful_channel(calendar, monkeypatch):
    calendar.db.add(SocialAccountModel(user_id="creator", platform="instagram",
                                       account_handle="@creator", platform_account_id="ig",
                                       access_token="test", auto_publish=True))
    calendar.db.commit()
    monkeypatch.setattr(worker, "publish_to_instagram", AsyncMock(side_effect=ValueError("Processing failed")))
    post = create(calendar, platforms=["youtube", "instagram"])
    asyncio.run(worker.publish_next_due(calendar.session))
    saved = calendar.db.get(ScheduledPostModel, post["id"])
    assert saved.status == "partial"
    assert saved.publish_results["youtube"]["post_url"] == "https://example.com/post"
    assert saved.publish_results["instagram"]["error"] == "Processing failed"
    with pytest.raises(HTTPException) as conflict:
        asyncio.run(api.publish_scheduled_post_now(post["id"], calendar.user, calendar.session))
    assert conflict.value.status_code == 409
    calendar.upload.assert_awaited_once()


@pytest.mark.parametrize("local", [True, False])
def test_retry_missing_url_sends_clip_bytes_to_youtube(calendar, monkeypatch, tmp_path, local):
    """Retry a legacy row through the actual uploader, replacing only network I/O."""
    monkeypatch.setattr(worker, "publish_to_youtube", calendar.youtube)
    monkeypatch.setattr(worker, "OUTPUTS_DIR", tmp_path)
    video = b"fixture mp4 bytes"
    if local:
        path = tmp_path / "clip.mp4"
        path.write_bytes(video)
        calendar.db.query(ClipModel).one().file_path = str(path)
    post = create(calendar)
    saved = calendar.db.get(ScheduledPostModel, post["id"])
    saved.status = "failed"
    saved.error_message = "youtube: A video URL or clip file is required to publish."
    saved.target_accounts = None
    calendar.db.commit()
    assert saved.video_url is None
    calls = []

    def respond(request):
        calls.append(request.method)
        if request.method == "GET":
            assert request.headers["host"] == "example.com"
            assert request.url.path == "/fresh"
            return httpx.Response(200, content=video, headers={"content-type": "video/mp4"})
        if request.method == "POST":
            assert request.url.host == "www.googleapis.com"
            assert request.headers["X-Upload-Content-Length"] == str(len(video))
            return httpx.Response(200, headers={"location": "https://upload.example/session"})
        assert request.url.host == "upload.example"
        assert request.content == video
        return httpx.Response(201, json={"id": "video-id"})

    client = httpx.AsyncClient
    monkeypatch.setattr(worker, "public_media_host", AsyncMock(return_value="203.0.113.1"))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(
        transport=httpx.MockTransport(respond), **kwargs))
    asyncio.run(api.publish_scheduled_post_now(post["id"], calendar.user, calendar.session))
    asyncio.run(worker.publish_next_due(calendar.session))
    assert saved.status == "published", saved.error_message
    assert saved.publish_results["youtube"]["post_id"] == "video-id"
    assert calls == (["POST", "PUT"] if local else ["GET", "POST", "PUT"])
    assert calendar.db.query(ScheduledPostModel).count() == 1


def set_auto_upload(ctx, mode, channel_id="UC-test"):
    req = api.UpdateAccountRequest(youtube_auto_upload=mode, expected_channel_id=channel_id)
    return asyncio.run(api.update_account(ctx.account.id, req, ctx.user, ctx.session))["account"]


def finish_batch(ctx, *ids):
    from backend.database.repository import ClipRepository
    ctx.db.get(TaskModel, "project").status = "complete"
    rows = [dict(task_id="project", clip_id=cid, start=0, end=30, duration_s=30,
                 viral_title=f"Title {cid}", caption="ON SCREEN", description=f"Summary of {cid}.",
                 hashtags="#Editing #Audio", storage_key=f"{cid}.mp4") for cid in ids]
    asyncio.run(ClipRepository.bulk_create(ctx.session, rows))


def test_generated_uploads_are_opt_in_persistent_and_independent_of_calendar(calendar):
    calendar.account.platform_account_id = "UC-test"
    assert api._serialize_account(calendar.account)["youtube_auto_upload"] == "off"
    finish_batch(calendar, "old")
    assert calendar.db.query(ScheduledPostModel).count() == 0
    calendar.account.auto_publish = False
    assert set_auto_upload(calendar, "unlisted")["youtube_auto_upload"] == "unlisted"
    calendar.db.expire_all()
    finish_batch(calendar, "old", "a", "b")
    finish_batch(calendar, "a", "b")
    finish_batch(calendar, "c")
    posts = calendar.db.query(ScheduledPostModel).all()
    assert {p.clip_id for p in posts} == {"a", "b", "c"}
    assert len(posts) == 3
    for post in posts:
        assert post.platforms == ["youtube"] and post.target_accounts == {"youtube": "UC-test"}
        assert post.title == f"Title {post.clip_id}" and post.privacy_status == "unlisted"
        assert asyncio.run(worker.publish_next_due(calendar.session))
    assert calendar.upload.await_count == 3
    assert {call.args[3] for call in calendar.upload.await_args_list} == {
        f"Summary of {cid}.\n\n#Editing #Audio" for cid in "abc"
    }
    assert all(p.status == "published" for p in posts)
    assert set_auto_upload(calendar, "off")["youtube_auto_upload"] == "off"
    finish_batch(calendar, "d")
    assert not asyncio.run(worker.publish_next_due(calendar.session))


@pytest.mark.parametrize("change", ["off", "channel", "visibility", "disconnect", "reenable"])
def test_auto_upload_rechecks_consent_before_dispatch(calendar, change):
    calendar.account.platform_account_id = "UC-test"
    set_auto_upload(calendar, "public")
    finish_batch(calendar, "new")
    if change == "channel":
        calendar.account.platform_account_id = "other"
    elif change == "disconnect":
        calendar.db.delete(calendar.account)
    elif change == "visibility":
        set_auto_upload(calendar, "private")
    else:
        set_auto_upload(calendar, "off")
        if change == "reenable":
            set_auto_upload(calendar, "public")
    calendar.db.commit()
    assert asyncio.run(worker.publish_next_due(calendar.session))
    assert calendar.db.query(ScheduledPostModel).one().status == "cancelled"
    calendar.upload.assert_not_called()


def test_auto_upload_requires_matching_authenticated_channel(calendar):
    calendar.account.platform_account_id = "UC-test"
    with pytest.raises(HTTPException) as mismatch:
        set_auto_upload(calendar, "public", "stale")
    assert mismatch.value.status_code == 409
    calendar.account.access_token = None
    with pytest.raises(HTTPException) as missing:
        set_auto_upload(calendar, "private")
    assert missing.value.status_code == 400
    assert calendar.account.youtube_auto_upload is None


@pytest.mark.parametrize("change", ["reported", "different_channel", "duration", "overlap", "held"])
def test_auto_upload_rechecks_rights_when_media_or_history_changes(calendar, change):
    calendar.account.platform_account_id = "UC-test"
    set_auto_upload(calendar, "private")
    finish_batch(calendar, "checked")
    clip = calendar.db.query(ClipModel).filter_by(clip_id="checked").one()
    report = dict(source_id="abcdefghijk", risk="lower", channel_id="UC-test", hold=False,
                  measured_seconds=clip.duration_s)
    if change == "reported":
        report["reported"] = True
    elif change == "different_channel":
        report["channel_id"] = "UC-other"
    elif change == "duration":
        report["measured_seconds"] += 5
    elif change == "held":
        report["hold"] = True
    else:
        other = calendar.db.query(ClipModel).filter_by(clip_id="cut").one()
        other.copyright_check = {**report, "reported": True}
    clip.copyright_check = report
    calendar.db.commit()
    assert asyncio.run(worker.publish_next_due(calendar.session))
    assert calendar.db.query(ScheduledPostModel).one().status == "cancelled"
    calendar.upload.assert_not_called()
