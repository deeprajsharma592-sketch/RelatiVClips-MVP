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


def delivery_rejection_reason(clip, context):
    """Return a short reason string when a worker result is invalid, or None when valid."""
    report = clip.get("copyright_check")
    if not isinstance(report, dict):
        return "missing_report"
    if not context.get("source_id"):
        return "missing_context_source_id"
    if report.get("source_id") != context["source_id"]:
        return "source_id_mismatch"
    if (not isinstance(report.get("reasons"), list) or not report["reasons"]
            or not all(isinstance(reason, str) and reason.strip() for reason in report["reasons"])):
        return "invalid_reasons"
    if type(report.get("reference_count")) is not int or not 0 <= report["reference_count"] <= 100:
        return "invalid_reference_count"
    if type(report.get("shortened")) is not bool or report.get("reported"):
        return "invalid_flags"
    start, end, duration = (clip.get(k) for k in ("start", "end", "duration_s"))
    if not all(type(t) in (float, int) and math.isfinite(t) for t in (start, end, duration)):
        return "invalid_timing_types"
    measured = report.get("measured_seconds")
    if (not 0 <= start < end or duration <= 0
            or type(measured) not in (int, float)
            or not math.isclose(float(duration), float(measured), abs_tol=0.05)):
        return "duration_mismatch"
    if report.get("risk") in ("uncertain", "high"):
        if report.get("hold") is not True:
            return "missing_hold"
        if float(duration) > 59.05 or float(measured) > 59.0:
            return "over_59s"
        return None
    if context.get("incomplete_history"):
        return "incomplete_history"
    if any(start < right and end > left for left, right in context.get("claims", [])):
        return "overlapping_claim"
    if not any(can_auto_upload(report, channel) for channel in context.get("channels", [])):
        return "channel_not_verified"
    return None


def valid_delivery(clip, context):
    """Reject missing, inconsistent or stale worker results before billing."""
    return delivery_rejection_reason(clip, context) is None


async def automatic_upload_allowed(session, clip, owner, channel_id):
    """Recheck late reports and channel switches at queue and dispatch time."""
    report = clip.copyright_check
    if not can_auto_upload(report, channel_id):
        return False
    if report is None:
        return True
    measured = report.get("measured_seconds")
    if (not report.get("source_id") or type(measured) not in (int, float)
            or type(clip.duration_s) not in (int, float)
            or not math.isclose(float(measured), float(clip.duration_s), abs_tol=0.05)):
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
