"""Per-upload YouTube approvals.

Google's YouTube API Services policies require specific, express consent for
every upload and give the creator final control over what is published. RelatiV
therefore never uploads on a schedule or on a "auto-post" setting: the UI
creates an approval for one clip, the worker consumes it atomically right
before ``videos.insert``, and the raw token is never stored.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select, update

from ..database.models import YouTubeUploadApprovalModel

APPROVAL_TTL_MINUTES = 10
YOUTUBE_PRIVACY_VALUES = {"public", "unlisted", "private"}


class YouTubeApprovalError(ValueError):
    """Raised when a YouTube action has no valid, unused, unexpired approval."""


def utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def hash_approval_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def publication_time(value: Optional[datetime], privacy: str) -> Optional[datetime]:
    if value is None:
        return None
    if privacy != "private" or value.tzinfo is None:
        raise YouTubeApprovalError("Scheduled videos must upload privately and include a time zone.")
    when = value.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0)
    if when <= utc_now_naive() + timedelta(minutes=10):
        raise YouTubeApprovalError("Choose a time more than 10 minutes ahead so YouTube can receive the upload.")
    return when


async def create_approval(
    session: Any,
    *,
    user_id: str,
    clip_id: str,
    channel_id: str,
    title: str,
    description: str,
    privacy_status: str,
    publish_at: Optional[datetime] = None,
) -> tuple[str, YouTubeUploadApprovalModel]:
    """Record what the creator approved and return the one-time token."""
    privacy = (privacy_status or "private").strip().lower()
    if privacy not in YOUTUBE_PRIVACY_VALUES:
        raise YouTubeApprovalError("Choose Private, Unlisted, or Public visibility.")
    approved_title = (title or "").strip()
    if not approved_title:
        raise YouTubeApprovalError("Enter a title for this YouTube upload.")
    if len(approved_title) > 100:
        raise YouTubeApprovalError("YouTube titles are limited to 100 characters.")

    token = secrets.token_urlsafe(32)
    approval = YouTubeUploadApprovalModel(
        user_id=user_id,
        clip_id=clip_id,
        channel_id=channel_id,
        title=approved_title,
        description=(description or "")[:5000],
        privacy_status=privacy,
        youtube_publish_at=publication_time(publish_at, privacy),
        token_hash=hash_approval_token(token),
        expires_at=utc_now_naive() + timedelta(minutes=APPROVAL_TTL_MINUTES),
    )
    session.add(approval)
    await session.commit()
    await session.refresh(approval)
    return token, approval


async def find_approval_by_token(session: Any, user_id: str, token: str) -> Optional[YouTubeUploadApprovalModel]:
    if not token:
        return None
    return (await session.execute(
        select(YouTubeUploadApprovalModel).where(
            YouTubeUploadApprovalModel.token_hash == hash_approval_token(token),
            YouTubeUploadApprovalModel.user_id == user_id,
        ).with_for_update()
    )).scalar_one_or_none()


def approval_problem(approval: Optional[YouTubeUploadApprovalModel]) -> Optional[str]:
    """Return why an approval cannot be used, or ``None`` when it is usable."""
    if approval is None:
        return "Preview the clip and confirm the upload before publishing to YouTube."
    if approval.used_at is not None:
        return "This YouTube approval was already used. Preview the clip and confirm again."
    if approval.expires_at <= utc_now_naive():
        return "This YouTube approval expired. Preview the clip and confirm again."
    return None


async def claim_approval(session: Any, approval: YouTubeUploadApprovalModel) -> bool:
    """Atomically consume an approval. Only the first caller wins."""
    problem = approval_problem(approval)
    if problem:
        raise YouTubeApprovalError(problem)
    result = await session.execute(
        update(YouTubeUploadApprovalModel)
        .where(
            YouTubeUploadApprovalModel.id == approval.id,
            YouTubeUploadApprovalModel.used_at.is_(None),
        )
        .values(used_at=utc_now_naive())
    )
    if (getattr(result, "rowcount", 0) or 0) != 1:
        await session.commit()
        return False
    approval.used_at = utc_now_naive()
    await session.commit()
    return True
