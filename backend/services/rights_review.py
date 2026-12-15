"""Server-owned evidence and delivery checks for opt-in YouTube jobs."""
import asyncio
import math
from types import SimpleNamespace

import httpx
from sqlalchemy import select, update

from ..database.models import ClipModel, ScheduledPostModel, SocialAccountModel, TaskModel
from ..pipeline.source_window import youtube_id
from .social_publishing import fetch_youtube_channel_info, refresh_youtube_token


def _claims(owner, source_id):
    return select(ClipModel.start, ClipModel.end).join(TaskModel).where(
        TaskModel.user_id == owner,
        ClipModel.copyright_check["reported"].as_boolean().is_(True),
        ClipModel.copyright_check["source_id"].as_string() == source_id,
    )


async def source_context(session, owner, url):
    source_id = youtube_id(url)
    account = await session.scalar(select(SocialAccountModel).where(
        SocialAccountModel.user_id == owner, SocialAccountModel.platform == "youtube",
        SocialAccountModel.access_token.is_not(None), SocialAccountModel.access_token != "",
        SocialAccountModel.platform_account_id.is_not(None),
    ))
    channels = []
    if account:
        # A public channel lookup is insufficient. Check mine=true with a
        # temporary token copy so a concurrent reconnect cannot be overwritten.
        try:
            async with asyncio.timeout(6):
                token = await refresh_youtube_token(SimpleNamespace(
                    access_token=account.access_token, refresh_token=account.refresh_token,
                    expires_at=account.expires_at,
                ))
                result = await fetch_youtube_channel_info(access_token=token)
                if result.get("platform_account_id") == account.platform_account_id:
                    channels.append(account.platform_account_id)
        except (TimeoutError, ValueError, KeyError, TypeError, httpx.HTTPError):
            pass  # An unavailable channel stays on hold.
    claims = (await session.execute(
        _claims(owner, source_id).order_by(ClipModel.created_at.desc()).limit(101)
    )).all()
    return {"source_id": source_id, "channels": channels,
            "claims": [[start, end] for start, end in claims[:100]],
            "incomplete_history": len(claims) > 100}


def can_auto_upload(report, channel_id):
    if report is None:  # Unchecked job
        return True
    return bool(isinstance(report, dict) and report.get("risk") == "lower"
                and report.get("hold") is False and not report.get("reported")
                and channel_id and report.get("channel_id") == channel_id)


def valid_delivery(clip, context):
    """Reject missing, inconsistent or stale worker results before billing."""
    report = clip.get("copyright_check")
    if not isinstance(report, dict) or not context.get("source_id"):
        return False
    if (report.get("source_id") != context["source_id"]
            or not isinstance(report.get("reasons"), list) or not report["reasons"]
            or not all(isinstance(reason, str) and reason.strip() for reason in report["reasons"])
            or type(report.get("reference_count")) is not int or not 0 <= report["reference_count"] <= 100
            or type(report.get("shortened")) is not bool or report.get("reported")):
        return False
    start, end, duration = (clip.get(k) for k in ("start", "end", "duration_s"))
    if not all(type(t) in (float, int) and math.isfinite(t) for t in (start, end, duration)):
        return False
    if (not 0 <= start < end or duration <= 0
            or type(report.get("measured_seconds")) not in (int, float)
            or duration != report["measured_seconds"]):
        return False
    if report.get("risk") in ("uncertain", "high"):
        return report.get("hold") is True and duration <= 59
    return (not context.get("incomplete_history")
            and not any(start < right and end > left for left, right in context.get("claims", []))
            and any(can_auto_upload(report, channel) for channel in context.get("channels", [])))


async def automatic_upload_allowed(session, clip, owner, channel_id):
    """Recheck late reports and channel switches at queue and dispatch time."""
    report = clip.copyright_check
    if not can_auto_upload(report, channel_id):
        return False
    if report is None:
        return True
    if not report.get("source_id") or report.get("measured_seconds") != clip.duration_s:
        return False
    overlap = _claims(owner, report["source_id"]).where(
        ClipModel.start < clip.end, ClipModel.end > clip.start,
    ).limit(1)
    return (await session.execute(overlap)).first() is None


async def cancel_pending_uploads(session, clip_id, reason):
    await session.execute(update(ScheduledPostModel).where(
        ScheduledPostModel.clip_id == clip_id, ScheduledPostModel.auto_upload_grant.is_not(None),
        ScheduledPostModel.status == "queued",
    ).values(status="cancelled", error_message=reason))
