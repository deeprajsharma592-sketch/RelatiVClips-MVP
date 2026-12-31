"""
Social Accounts, Calendar Scheduling & Analytics Router
Handles YouTube & Instagram API connections, OAuth callbacks, calendar post
scheduling/publishing, and real YouTube/Instagram analytics retrieval.
"""
from __future__ import annotations

import asyncio
import copy
import time
import uuid
import hmac
import hashlib
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Literal, Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import ClipModel, ScheduledPostModel, SocialAccountModel, TaskModel, UserModel
from ..database.session import get_session
from ..services.social_platforms.base import SocialPlatformError
from ..services.social_platforms.facebook import (
    fetch_account_info as fetch_facebook_account_info,
)
from ..services.social_platforms.linkedin import (
    fetch_account_info as fetch_linkedin_account_info,
)
from ..services.social_platforms.tiktok import (
    fetch_account_info as fetch_tiktok_account_info,
)
from ..services.social_publishing import (
    GOOGLE_TOKEN_URL,
    YOUTUBE_SCOPES,
    refresh_youtube_token,
    META_GRAPH_BASE,
    _google_oauth_creds,
    _meta_oauth_creds,
    build_google_oauth_url,
    build_meta_oauth_url,
    resolve_post_media,
    fetch_instagram_account_info,
    fetch_instagram_analytics,
    fetch_youtube_analytics,
    fetch_youtube_upload_page,
    fetch_youtube_channel_info,
    utc_now_naive,
)
from ..services.youtube_approval import (
    APPROVAL_TTL_MINUTES,
    YouTubeApprovalError,
    approval_problem,
    create_approval,
    find_approval_by_token,
)
from .auth_router import get_current_user
from ..utils.admin_access import is_admin_email

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/socials", tags=["socials"])

OAUTH_PLATFORMS = {"youtube", "instagram"}
TOKEN_PLATFORMS = {"tiktok", "linkedin", "facebook"}
LIVE_PLATFORMS = OAUTH_PLATFORMS | TOKEN_PLATFORMS

# Short server-side cache so switching tabs or polling avoids repeated YouTube API round-trips.
_ANALYTICS_CACHE_TTL_S = 60.0
_ANALYTICS_CACHE_MAX = 256
_analytics_cache: Dict[tuple, tuple[float, Dict[str, Any]]] = {}


def _invalidate_user_analytics(user_id: str) -> None:
    for key in [k for k in _analytics_cache if k[0] == user_id]:
        _analytics_cache.pop(key, None)


def _youtube_oauth_allowed(user: UserModel) -> bool:
    """Keep YouTube behind test users and admins until Google verification is approved."""
    if os.getenv("YOUTUBE_OAUTH_PUBLIC", "false").strip().lower() in {"1", "true", "yes"}:
        return True
    email = str(getattr(user, "email", "") or "").strip().lower()
    # Founders/admins need to test the real OAuth flow while public access
    # stays closed behind Google's verification.
    if bool(getattr(user, "is_admin", False)) or is_admin_email(email):
        return True
    allowlist = {
        value.strip().lower()
        for value in os.getenv("YOUTUBE_OAUTH_TEST_EMAILS", "").split(",")
        if value.strip()
    }
    return bool(email and email in allowlist)


def _oauth_redirect_uri(request: Request, platform: str) -> str:
    origin = (
        os.getenv("PUBLIC_API_URL", "").strip()
        or os.getenv("PUBLIC_BACKEND_URL", "").strip()
        or str(request.base_url)
    )
    return f"{origin.rstrip('/')}/api/v1/socials/oauth/{platform}/callback"


def _oauth_state_secret(platform: str) -> str:
    if platform == "youtube":
        return _google_oauth_creds()[1]
    if platform == "instagram":
        return _meta_oauth_creds()[1]
    return ""


def _sign_state(user_id: str, platform: str) -> str:
    secret = _oauth_state_secret(platform)
    if not secret:
        raise HTTPException(status_code=501, detail="OAuth is not configured for this platform.")
    expires = int(datetime.now(timezone.utc).timestamp()) + 600
    payload = f"{user_id}:{platform}:{expires}"
    sig = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}:{sig}"


def _verify_state(state: str) -> tuple[str, str]:
    parts = state.split(":")
    if len(parts) != 4:
        raise HTTPException(status_code=400, detail="Invalid OAuth state")
    user_id, platform, expires, sig = parts
    secret = _oauth_state_secret(platform)
    if not secret or not expires.isascii() or not expires.isdecimal() or len(expires) > 12:
        raise HTTPException(status_code=400, detail="Invalid OAuth state")
    expected = hmac.new(secret.encode(), ":".join(parts[:3]).encode(), hashlib.sha256).hexdigest()
    if not sig.isascii() or not hmac.compare_digest(sig, expected):
        raise HTTPException(status_code=400, detail="Invalid OAuth state signature")
    if int(expires) <= datetime.now(timezone.utc).timestamp():
        raise HTTPException(status_code=400, detail="Expired OAuth state")
    return user_id, platform


def _serialize_account(acc: SocialAccountModel) -> Dict[str, Any]:
    return {
        "id": acc.id,
        "platform": acc.platform,
        "platform_account_id": acc.platform_account_id,
        "name": acc.account_name or acc.account_handle,
        "handle": acc.account_handle,
        "followers": acc.followers_text or "Connected",
        "avatar_url": acc.avatar_url,
        "status": "connected",
        "auto_publish": acc.auto_publish,
        "has_oauth": bool(acc.access_token),
        "has_api_key": bool(acc.api_key),
        "can_publish": bool(acc.access_token),
        "connected_at": acc.created_at.isoformat() if acc.created_at else None,
    }


def _waiting_retry(post: ScheduledPostModel) -> bool:
    """A queued post pushed to a later time by an automatic retry is not mid-upload."""
    return bool(post.status == "queued" and post.scheduled_at
                and post.scheduled_at > utc_now_naive() + timedelta(seconds=30))


def _serialize_post(post: ScheduledPostModel) -> Dict[str, Any]:
    # scheduled_at drives the immediate upload queue. The calendar shows public release.
    release = getattr(post, "youtube_publish_at", None)
    slot = release or post.scheduled_at
    return {
        "id": post.id,
        "clip_id": post.clip_id,
        "video_url": post.video_url,
        "title": post.title,
        "caption": post.caption,
        "hashtags": post.hashtags,
        "platforms": post.platforms or [],
        "privacy_status": getattr(post, "privacy_status", "public") or "public",
        "scheduled_at": slot.replace(tzinfo=timezone.utc).isoformat() if slot else None,
        "youtube_publish_at": release.isoformat() + "Z" if release else None,
        "timezone_name": post.timezone_name,
        "status": post.status,
        "publish_results": post.publish_results or {},
        "error_message": post.error_message,
        "published_at": post.published_at.replace(tzinfo=timezone.utc).isoformat() if post.published_at else None,
        "created_at": post.created_at.replace(tzinfo=timezone.utc).isoformat() if post.created_at else None,
    }


class ConnectAccountRequest(BaseModel):
    platform: str
    channel_id: Optional[str] = None  # YouTube Channel ID (UC...) or @handle, or IG Business ID
    api_key: Optional[str] = None
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    auto_publish: bool = True


class UpdateAccountRequest(BaseModel):
    youtube_auto_upload: Optional[Literal["off", "private", "unlisted", "public"]] = None
    expected_channel_id: Optional[str] = None
    auto_publish: Optional[bool] = None
    api_key: Optional[str] = None
    access_token: Optional[str] = None


class YouTubeAnalyticsConfigRequest(BaseModel):
    api_key: Optional[str] = None
    channel_id: Optional[str] = None
    access_token: Optional[str] = None


class SchedulePostRequest(BaseModel):
    clip_id: Optional[str] = None
    video_url: Optional[str] = None
    title: str = Field(..., min_length=1, max_length=200)
    caption: str = ""
    hashtags: Optional[str] = None
    platforms: List[str] = Field(default_factory=list)
    scheduled_at: Optional[str] = None  # ISO 8601 timestamp
    timezone_name: Optional[str] = None
    privacy_status: Optional[str] = None  # youtube: public, unlisted, private
    publish_now: bool = False


class UpdateScheduledPostRequest(BaseModel):
    title: Optional[str] = None
    caption: Optional[str] = None
    hashtags: Optional[str] = None
    platforms: Optional[List[str]] = None
    scheduled_at: Optional[str] = None
    privacy_status: Optional[str] = None
    status: Optional[str] = None


class GenerateClipCopyRequest(BaseModel):
    force: bool = False
    title: Optional[str] = None
    caption: Optional[str] = None


class YouTubeApprovalRequest(BaseModel):
    publish_at: Optional[datetime] = None
    clip_id: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    privacy_status: Literal["private", "unlisted", "public"] = "private"


class YouTubePublishRequest(BaseModel):
    # Raw token from POST /youtube/approvals. Only its hash is stored.
    approval_token: str = Field(..., min_length=16, max_length=200)


# ─────────────────────────────────────────────────────────────────────────────
# Social Accounts & OAuth
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/accounts")
async def get_connected_accounts(
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    rows = (
        await session.execute(
            select(SocialAccountModel)
            .where(SocialAccountModel.user_id == user.id)
            .order_by(SocialAccountModel.created_at.desc())
        )
    ).scalars().all()

    google_id, google_sec = _google_oauth_creds()
    meta_id, meta_sec = _meta_oauth_creds()

    return {
        "success": True,
        "accounts": [_serialize_account(r) for r in rows],
        "total_connected": len(rows),
        "oauth_available": {
            "youtube": bool(google_id and google_sec and _youtube_oauth_allowed(user)),
            "instagram": bool(meta_id and meta_sec),
            "tiktok": False,
            "linkedin": False,
            "facebook": False,
        },
    }


@router.get("/oauth/{platform}/start")
async def start_oauth(
    platform: str,
    request: Request,
    user: UserModel = Depends(get_current_user),
) -> Dict[str, Any]:
    plat = platform.lower().strip()
    redirect_uri = _oauth_redirect_uri(request, plat)
    if plat not in OAUTH_PLATFORMS:
        raise HTTPException(status_code=400, detail=f"Unsupported OAuth platform: {plat}")
    if plat == "youtube" and not all(_google_oauth_creds()):
        raise HTTPException(status_code=503, detail="YouTube connections are currently unavailable.")
    if plat == "youtube" and not _youtube_oauth_allowed(user):
        raise HTTPException(
            status_code=503,
            detail="YouTube verification is in progress. Test access is limited.",
        )
    state = _sign_state(user.id, plat)

    try:
        if plat == "youtube":
            url = build_google_oauth_url(state, redirect_uri)
        else:
            url = build_meta_oauth_url(state, redirect_uri)
    except ValueError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc

    return {"auth_url": url}


@router.get("/oauth/{platform}/callback")
async def oauth_callback(
    platform: str,
    request: Request,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    session: AsyncSession = Depends(get_session),
):
    frontend_url = os.getenv("FRONTEND_URL", "https://relativclips.com").rstrip("/")
    if error:
        return RedirectResponse(f"{frontend_url}/dashboard?tab=socials&oauth_error={error}")
    if not code or not state:
        return RedirectResponse(f"{frontend_url}/dashboard?tab=socials&oauth_error=missing_code")

    try:
        user_id, state_platform = _verify_state(state)
    except HTTPException:
        return RedirectResponse(f"{frontend_url}/dashboard?tab=socials&oauth_error=invalid_state")
    plat = platform.lower().strip()
    if plat != state_platform:
        return RedirectResponse(f"{frontend_url}/dashboard?tab=socials&oauth_error=state_mismatch")

    redirect_uri = _oauth_redirect_uri(request, plat)
    failure = "token_exchange_failed"

    try:
        if plat == "youtube":
            client_id, client_secret = _google_oauth_creds()
            async with httpx.AsyncClient(timeout=20.0) as client:
                tok_resp = await client.post(
                    GOOGLE_TOKEN_URL,
                    data={
                        "code": code,
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "redirect_uri": redirect_uri,
                        "grant_type": "authorization_code",
                    },
                )
                if tok_resp.status_code != 200:
                    return RedirectResponse(f"{frontend_url}/dashboard?tab=socials&oauth_error=token_exchange_failed")
                tok = tok_resp.json()
            if "scope" in tok and not set(YOUTUBE_SCOPES).issubset(tok["scope"].split()):
                return RedirectResponse(f"{frontend_url}/dashboard?tab=socials&oauth_error=missing_permissions")
            access_token = tok["access_token"]
            refresh_token = tok.get("refresh_token")
            if not refresh_token:
                return RedirectResponse(f"{frontend_url}/dashboard?tab=socials&oauth_error=missing_refresh_token")
            expires_in = int(tok.get("expires_in", 3600))
            failure = "channel_lookup_failed"
            info = await fetch_youtube_channel_info(access_token=access_token)
            failure = "account_save_failed"
            await _upsert_social_account(
                session=session,
                user_id=user_id,
                platform="youtube",
                info=info,
                access_token=access_token,
                refresh_token=refresh_token,
                expires_at=utc_now_naive() + timedelta(seconds=expires_in),
            )
        elif plat == "instagram":
            app_id, app_secret = _meta_oauth_creds()
            async with httpx.AsyncClient(timeout=20.0) as client:
                tok_resp = await client.get(
                    f"{META_GRAPH_BASE}/oauth/access_token",
                    params={
                        "client_id": app_id,
                        "client_secret": app_secret,
                        "redirect_uri": redirect_uri,
                        "code": code,
                    },
                )
                if tok_resp.status_code != 200:
                    return RedirectResponse(f"{frontend_url}/dashboard?tab=socials&oauth_error=token_exchange_failed")
                tok = tok_resp.json()
            access_token = tok["access_token"]
            failure = "channel_lookup_failed"
            info = await fetch_instagram_account_info(access_token=access_token)
            failure = "account_save_failed"
            await _upsert_social_account(
                session=session,
                user_id=user_id,
                platform="instagram",
                info=info,
                access_token=access_token,
            )
    except Exception as exc:
        logger.error("[OAuth] %s %s (%s)", plat, failure, type(exc).__name__)
        return RedirectResponse(f"{frontend_url}/dashboard?tab=socials&oauth_error={failure}")

    return RedirectResponse(f"{frontend_url}/dashboard?tab=socials&connected={plat}")


@router.post("/accounts/connect")
async def connect_account(
    req: ConnectAccountRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    plat = req.platform.lower().strip()
    if plat not in LIVE_PLATFORMS:
        raise HTTPException(
            status_code=400,
            detail="Connect YouTube, Instagram, TikTok, LinkedIn, or Facebook.",
        )

    access_token = (req.access_token or "").strip()
    channel_id = (req.channel_id or "").strip() or None
    if plat in TOKEN_PLATFORMS and not access_token:
        raise HTTPException(status_code=400, detail=f"A {plat.title()} access token is required.")
    if plat == "facebook" and not channel_id:
        raise HTTPException(status_code=400, detail="A Facebook Page ID is required.")

    try:
        if plat == "youtube":
            info = await fetch_youtube_channel_info(
                api_key=(req.api_key or "").strip() or None,
                access_token=access_token or None,
                channel_identifier=channel_id,
            )
        elif plat == "instagram":
            info = await fetch_instagram_account_info(
                access_token=access_token,
                ig_user_id=channel_id,
            )
        elif plat == "tiktok":
            info = await fetch_tiktok_account_info(
                access_token=access_token,
                account_id=channel_id,
            )
        elif plat == "linkedin":
            info = await fetch_linkedin_account_info(
                access_token=access_token,
                account_id=channel_id,
            )
        else:
            info = await fetch_facebook_account_info(
                access_token=access_token,
                account_id=channel_id,
            )
    except (ValueError, SocialPlatformError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    acc = await _upsert_social_account(
        session=session,
        user_id=user.id,
        platform=plat,
        info=info,
        api_key=(req.api_key or "").strip() or None,
        access_token=(req.access_token or "").strip() or None,
        refresh_token=(req.refresh_token or "").strip() or None,
        auto_publish=req.auto_publish,
    )
    return {
        "success": True,
        "message": f"Connected {plat.title()} ({acc.account_handle})",
        "account": _serialize_account(acc),
    }


@router.patch("/accounts/{account_id}")
async def update_account(
    account_id: str,
    req: UpdateAccountRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    acc = (
        await session.execute(
            select(SocialAccountModel).where(
                SocialAccountModel.id == account_id,
                SocialAccountModel.user_id == user.id,
            ).with_for_update()
        )
    ).scalar_one_or_none()
    if not acc:
        raise HTTPException(status_code=404, detail="Account not found")

    if req.youtube_auto_upload is not None:
        # Automatic YouTube uploads were removed for Google policy compliance.
        if req.youtube_auto_upload != "off":
            raise HTTPException(
                status_code=400,
                detail=(
                    "Automatic YouTube uploads were removed. Open a clip, preview it, "
                    "and confirm each upload to YouTube."
                ),
            )
        acc.youtube_auto_upload = None
    if req.auto_publish is not None:
        acc.auto_publish = req.auto_publish
    if req.api_key is not None:
        acc.api_key = req.api_key.strip() or None
    if req.access_token is not None:
        acc.access_token = req.access_token.strip() or None
        acc.youtube_auto_upload = None
    acc.updated_at = utc_now_naive()
    await session.commit()
    await session.refresh(acc)
    return {"success": True, "account": _serialize_account(acc)}


@router.post("/accounts/{account_id}/refresh")
async def refresh_account(
    account_id: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    acc = (
        await session.execute(
            select(SocialAccountModel).where(
                SocialAccountModel.id == account_id,
                SocialAccountModel.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not acc:
        raise HTTPException(status_code=404, detail="Account not found")

    try:
        if acc.platform == "youtube":
            info = await fetch_youtube_channel_info(
                api_key=acc.api_key,
                access_token=await refresh_youtube_token(acc),
                channel_identifier=acc.platform_account_id or acc.account_handle,
            )
        elif acc.platform == "instagram":
            info = await fetch_instagram_account_info(
                access_token=acc.access_token or "",
                ig_user_id=acc.platform_account_id,
            )
        elif acc.platform == "tiktok":
            info = await fetch_tiktok_account_info(
                access_token=acc.access_token or "",
                account_id=acc.platform_account_id,
            )
        elif acc.platform == "linkedin":
            info = await fetch_linkedin_account_info(
                access_token=acc.access_token or "",
                account_id=acc.platform_account_id,
            )
        elif acc.platform == "facebook":
            info = await fetch_facebook_account_info(
                access_token=acc.access_token or "",
                account_id=acc.platform_account_id,
            )
        else:
            return {"success": True, "account": _serialize_account(acc)}
    except (ValueError, SocialPlatformError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    extra = info.get("extra_metadata") if isinstance(info.get("extra_metadata"), dict) else {}
    acc.account_name = info.get("account_name") or acc.account_name
    acc.account_handle = info.get("account_handle") or acc.account_handle
    acc.avatar_url = info.get("avatar_url") or acc.avatar_url
    acc.followers_text = info.get("followers_text") or acc.followers_text
    if info.get("platform_account_id") and info["platform_account_id"] != acc.platform_account_id:
        acc.youtube_auto_upload = None
    acc.platform_account_id = info.get("platform_account_id") or acc.platform_account_id
    acc.extra_metadata = {
        **(acc.extra_metadata or {}),
        **{k: v for k, v in info.items() if k not in {"avatar_url", "extra_metadata"}},
        **extra,
    }
    acc.updated_at = utc_now_naive()
    await session.commit()
    await session.refresh(acc)
    return {"success": True, "account": _serialize_account(acc)}


@router.delete("/accounts/{account_id}")
async def disconnect_account(
    account_id: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    acc = (
        await session.execute(
            select(SocialAccountModel).where(
                SocialAccountModel.id == account_id,
                SocialAccountModel.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not acc:
        raise HTTPException(status_code=404, detail="Account not found")

    # Revoke Google's grant before deleting the local token. A failed revoke
    # must not trap the user in a connection they asked us to remove.
    if acc.platform == "youtube":
        token = acc.refresh_token or acc.access_token
        if token:
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    await client.post(
                        "https://oauth2.googleapis.com/revoke",
                        params={"token": token},
                    )
            except Exception as exc:
                logger.warning("YouTube token revocation failed for account %s: %s", acc.id, type(exc).__name__)

    await session.delete(acc)
    await session.commit()
    return {"success": True, "message": "Account disconnected"}


# ─────────────────────────────────────────────────────────────────────────────
# Calendar Scheduling & Publishing
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/schedule")
async def list_scheduled_posts(
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    rows = (
        await session.execute(
            select(ScheduledPostModel)
            .where(ScheduledPostModel.user_id == user.id)
            .order_by(ScheduledPostModel.scheduled_at.asc())
        )
    ).scalars().all()
    return {
        "success": True,
        "resolves_clip_ids": True,
        "posts": [_serialize_post(r) for r in rows],
    }


def _future_time(value: Optional[str]) -> datetime:
    try:
        dt = datetime.fromisoformat((value or "").replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError
        result = dt.astimezone(timezone.utc).replace(tzinfo=None)
    except ValueError as exc:
        raise HTTPException(400, "Select a date and time with a timezone.") from exc
    if result <= utc_now_naive():
        raise HTTPException(400, "Select a future time or choose Publish now.")
    return result


async def _check_targets(session: AsyncSession, user_id: str, platforms: List[str], *,
                         automatic: bool) -> Dict[str, str]:
    targets = list(dict.fromkeys(p.lower().strip() for p in platforms))
    if not targets or not set(targets).issubset(LIVE_PLATFORMS):
        raise HTTPException(400, "Select at least one supported platform.")
    rows = (await session.execute(select(SocialAccountModel).where(
        SocialAccountModel.user_id == user_id, SocialAccountModel.platform.in_(targets)
    ))).scalars().all()
    accounts = {row.platform: row for row in rows}
    for target in targets:
        account = accounts.get(target)
        if not account or not account.access_token:
            raise HTTPException(400, f"Connect {target.title()} with publishing access first.")
        if automatic and not account.auto_publish:
            raise HTTPException(400, f"Turn on Auto-post for {target.title()} before scheduling.")
    return {p: accounts[p].platform_account_id or accounts[p].id for p in targets}


@router.post("/schedule")
async def create_scheduled_post(
    req: SchedulePostRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    if not req.title.strip():
        raise HTTPException(400, "Enter a post title.")
    scheduled_naive = utc_now_naive() if req.publish_now else _future_time(req.scheduled_at)
    targets = await _check_targets(session, user.id, req.platforms, automatic=not req.publish_now)
    platforms = list(targets)
    if "youtube" in platforms:
        raise HTTPException(
            status_code=400,
            detail=(
                "YouTube uploads can't be scheduled or automated. Open the clip, preview it, "
                "and confirm the upload to YouTube."
            ),
        )
    try:
        await resolve_post_media(session, user.id, req.clip_id, req.video_url, platforms)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    privacy_status = (req.privacy_status or "private").strip().lower()
    if privacy_status not in {"public", "unlisted", "private"}:
        raise HTTPException(status_code=400, detail="privacy_status must be public, unlisted, or private.")

    post = ScheduledPostModel(
        user_id=user.id,
        clip_id=req.clip_id,
        video_url=None if req.clip_id else (req.video_url or "").strip(),
        title=req.title.strip(),
        caption=req.caption.strip(),
        hashtags=(req.hashtags or "").strip() or None,
        platforms=platforms,
        target_accounts=targets,
        privacy_status=privacy_status,
        scheduled_at=scheduled_naive,
        timezone_name=req.timezone_name,
        status="queued" if req.publish_now else "scheduled",
    )
    session.add(post)
    await session.commit()
    await session.refresh(post)

    return {
        "success": True,
        "post": _serialize_post(post),
    }


@router.post("/youtube/approvals")
async def create_youtube_approval(
    req: YouTubeApprovalRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    """Record what the creator previewed and approved for one YouTube upload.

    The returned token is single use, bound to this user + clip + channel, and
    expires in minutes. Nothing is uploaded until the creator sends it back to
    ``POST /youtube/publish``.
    """
    from ..database.models import AuditLogModel

    account = (await session.execute(
        select(SocialAccountModel).where(
            SocialAccountModel.user_id == user.id,
            SocialAccountModel.platform == "youtube",
        )
    )).scalar_one_or_none()
    if not account or not account.access_token or not account.platform_account_id:
        raise HTTPException(400, "Connect a YouTube channel with upload access first.")

    clip = (await session.execute(
        select(ClipModel).join(TaskModel, ClipModel.task_id == TaskModel.task_id)
        .where(ClipModel.clip_id == req.clip_id, TaskModel.user_id == user.id)
    )).scalar_one_or_none()
    if not clip:
        raise HTTPException(404, "Clip not found")

    try:
        await resolve_post_media(session, user.id, clip.clip_id, None, ["youtube"])
    except ValueError as exc:
        raise HTTPException(400, "This clip has no downloadable video yet.") from exc

    try:
        token, approval = await create_approval(
            session,
            user_id=user.id,
            clip_id=clip.clip_id,
            channel_id=account.platform_account_id,
            title=req.title,
            description=req.description,
            privacy_status=req.privacy_status,
            publish_at=req.publish_at,
        )
    except YouTubeApprovalError as exc:
        raise HTTPException(400, str(exc)) from exc

    # Durable record of the consent itself; the approval row is the upload log.
    session.add(AuditLogModel(
        actor_user_id=user.id,
        action="youtube.upload.approved",
        resource_type="youtube_clip",
        resource_id=clip.clip_id,
        details=(
            f'{{"approval_id": "{approval.id}", "channel_id": "{account.platform_account_id}", '
            f'"privacy_status": "{approval.privacy_status}"}}'
        ),
    ))
    await session.commit()

    return {
        "success": True,
        "approval_token": token,
        "publish_at": approval.youtube_publish_at.isoformat() + "Z" if approval.youtube_publish_at else None,
        "approval_id": approval.id,
        "expires_in_seconds": APPROVAL_TTL_MINUTES * 60,
        "expires_at": approval.expires_at.replace(tzinfo=timezone.utc).isoformat(),
        "clip_id": clip.clip_id,
        "title": approval.title,
        "description": approval.description,
        "privacy_status": approval.privacy_status,
        "channel": {
            "id": account.platform_account_id,
            "name": account.account_name or account.account_handle,
            "handle": account.account_handle,
        },
    }


@router.post("/youtube/publish")
async def publish_youtube_clip(
    req: YouTubePublishRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    """Queue the single upload the creator just confirmed.

    The approval must be unused and unexpired. The worker consumes it atomically
    before ``videos.insert``; a second call with the same token is rejected.
    """
    approval = await find_approval_by_token(session, user.id, req.approval_token)
    problem = approval_problem(approval)
    if approval is None or problem:
        raise HTTPException(status_code=409, detail=problem or "This approval can't be used.")

    account = (await session.execute(
        select(SocialAccountModel).where(
            SocialAccountModel.user_id == user.id,
            SocialAccountModel.platform == "youtube",
        )
    )).scalar_one_or_none()
    if not account or account.platform_account_id != approval.channel_id:
        raise HTTPException(409, "The connected YouTube channel changed. Preview the clip again.")
    if not account.access_token:
        raise HTTPException(400, "Reconnect YouTube to enable publishing.")

    clip = (await session.execute(
        select(ClipModel).join(TaskModel, ClipModel.task_id == TaskModel.task_id)
        .where(ClipModel.clip_id == approval.clip_id, TaskModel.user_id == user.id)
    )).scalar_one_or_none()
    if not clip:
        raise HTTPException(404, "Clip not found")

    existing = (await session.execute(
        select(ScheduledPostModel).where(ScheduledPostModel.youtube_approval_id == approval.id)
    )).scalar_one_or_none()
    if existing:
        raise HTTPException(409, "This approval was already submitted. Preview the clip and confirm again.")

    post = ScheduledPostModel(
        id=str(uuid.uuid4()),
        user_id=user.id,
        clip_id=approval.clip_id,
        title=approval.title,
        caption=approval.description,
        platforms=["youtube"],
        target_accounts={"youtube": approval.channel_id},
        youtube_approval_id=approval.id,
        youtube_publish_at=approval.youtube_publish_at,
        privacy_status=approval.privacy_status,
        scheduled_at=utc_now_naive(),
        status="queued",
    )
    session.add(post)
    approval.post_id = post.id
    await session.commit()
    await session.refresh(post)
    return {"success": True, "post": _serialize_post(post)}


@router.patch("/schedule/{post_id}")
async def update_scheduled_post(
    post_id: str,
    req: UpdateScheduledPostRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    post = (
        await session.execute(
            select(ScheduledPostModel).where(
                ScheduledPostModel.id == post_id,
                ScheduledPostModel.user_id == user.id,
            ).with_for_update()
        )
    ).scalar_one_or_none()
    if not post:
        raise HTTPException(status_code=404, detail="Scheduled post not found")

    if post.status not in {"scheduled", "failed", "cancelled"}:
        raise HTTPException(409, "This post has already been submitted.")
    if req.title is not None:
        if not req.title.strip() or len(req.title) > 200:
            raise HTTPException(400, "Enter a title of up to 200 characters.")
        post.title = req.title.strip()
    if req.caption is not None:
        post.caption = req.caption.strip()
    if req.hashtags is not None:
        post.hashtags = req.hashtags.strip() or None
    if req.platforms is not None or req.scheduled_at is not None or req.status == "scheduled":
        if req.platforms is not None and "youtube" in {p.strip().lower() for p in req.platforms}:
            raise HTTPException(
                400, "YouTube uploads can't be scheduled. Open the clip and confirm each upload."
            )
        targets = await _check_targets(
            session, user.id, req.platforms if req.platforms is not None else post.platforms, automatic=True
        )
        if req.platforms is None and post.target_accounts and targets != post.target_accounts:
            raise HTTPException(409, "The connected account has changed. Create a new post.")
        post.platforms = list(targets)
        post.target_accounts = targets
    if req.privacy_status is not None:
        privacy_status = req.privacy_status.strip().lower()
        if privacy_status not in {"public", "unlisted", "private"}:
            raise HTTPException(status_code=400, detail="privacy_status must be public, unlisted, or private.")
        post.privacy_status = privacy_status
    if req.scheduled_at is not None:
        post.auto_upload_grant = None
        post.scheduled_at = _future_time(req.scheduled_at)
        post.status = "scheduled"
        post.error_message = None
        post.publish_results = {}
    if req.status == "scheduled" and post.status != "scheduled":
        raise HTTPException(400, "Choose a new date and time to reschedule.")
    if req.status == "cancelled":
        post.status = "cancelled"
    post.updated_at = utc_now_naive()
    await session.commit()
    await session.refresh(post)
    return {"success": True, "post": _serialize_post(post)}


@router.post("/schedule/{post_id}/publish")
async def publish_scheduled_post_now(
    post_id: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    post = (
        await session.execute(
            select(ScheduledPostModel).where(
                ScheduledPostModel.id == post_id,
                ScheduledPostModel.user_id == user.id,
            ).with_for_update()
        )
    ).scalar_one_or_none()
    if not post:
        raise HTTPException(status_code=404, detail="Scheduled post not found")

    if post.status not in {"scheduled", "failed"} and not _waiting_retry(post):
        raise HTTPException(409, "This post has already been submitted or cancelled.")
    if "youtube" in (post.platforms or []):
        raise HTTPException(
            status_code=409,
            detail="Open the clip and confirm a new YouTube upload. A used approval can't be replayed.",
        )
    targets = await _check_targets(session, user.id, post.platforms, automatic=False)
    if post.target_accounts and targets != post.target_accounts:
        raise HTTPException(409, "The connected account has changed. Create a new post.")
    post.target_accounts = targets
    post.auto_upload_grant = None
    post.status = "queued"
    post.scheduled_at = utc_now_naive()
    post.error_message = None
    post.publish_results = {}
    await session.commit()
    await session.refresh(post)
    return {"success": True, "post": _serialize_post(post)}


@router.delete("/schedule/{post_id}")
async def delete_scheduled_post(
    post_id: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    post = (
        await session.execute(
            select(ScheduledPostModel).where(
                ScheduledPostModel.id == post_id,
                ScheduledPostModel.user_id == user.id,
            ).with_for_update()
        )
    ).scalar_one_or_none()
    if not post:
        raise HTTPException(status_code=404, detail="Scheduled post not found")
    if post.status == "youtube_scheduled":
        raise HTTPException(409, "Manage this scheduled release in YouTube Studio.")
    if post.status in {"queued", "publishing"} and not _waiting_retry(post):
        raise HTTPException(409, "Publishing is already in progress.")
    await session.delete(post)
    await session.commit()
    return {"success": True, "message": "Scheduled post removed"}


@router.post("/clips/{clip_id}/social-copy")
async def generate_clip_social_copy(
    clip_id: str,
    req: Optional[GenerateClipCopyRequest] = None,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    """Generate and persist a crisp description and hashtags for any owned clip."""
    from ..utils.social_copy import (
        ensure_clips_social_copy,
        looks_like_internal_review,
        looks_like_raw_snippet,
        missing_source_context,
        social_copy,
    )
    from ..utils.task_store import task_store

    clip_row = (
        await session.execute(
            select(ClipModel)
            .join(TaskModel, ClipModel.task_id == TaskModel.task_id)
            .where(ClipModel.clip_id == clip_id, TaskModel.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not clip_row:
        raise HTTPException(status_code=404, detail="Clip not found")

    force = bool(req and req.force)
    existing_tags = social_copy({"hashtags": clip_row.hashtags}).get("hashtags", "")
    existing_desc = (clip_row.description or "").strip()
    existing_title = (clip_row.viral_title or "").strip()

    task_row = (
        await session.execute(select(TaskModel).where(TaskModel.task_id == clip_row.task_id))
    ).scalar_one_or_none()
    clip_payload: Dict[str, Any] = {
        "clip_id": clip_row.clip_id,
        "viral_title": (req.title if req and req.title else None) or clip_row.viral_title or "",
        "caption": (req.caption if req and req.caption else None) or clip_row.caption or "",
        "description": "" if (force or looks_like_internal_review(existing_desc)) else existing_desc,
        "hashtags": "" if force else existing_tags,
        "caption_words": clip_row.caption_words,
    }
    source_url = str(getattr(task_row, "url", "") or "").strip()
    video_meta: Dict[str, Any] = {}
    if source_url and not source_url.startswith(("http://", "https://")):
        video_meta["title"] = source_url

    def _run_llm() -> bool:
        if source_url.startswith(("http://", "https://")):
            try:
                from ..services.monid_client import resolve_youtube_video_meta
                resolved = resolve_youtube_video_meta(source_url)
                if resolved:
                    video_meta.update(resolved)
            except Exception:
                pass
        if (
            not force
            and existing_desc
            and existing_tags
            and not looks_like_raw_snippet(existing_title)
            and not looks_like_internal_review(existing_desc)
            and not missing_source_context(clip_payload, video_meta)
        ):
            return False
        from ..taste.staged_selection import director_generate
        try:
            ensure_clips_social_copy(
                [clip_payload],
                video_meta=video_meta,
                llm_callable=lambda p: director_generate(p)[0],
                force=force,
            )
        except Exception:
            ensure_clips_social_copy([clip_payload], video_meta=video_meta, force=force)
        return True

    updated = await asyncio.to_thread(_run_llm)
    if not updated:
        return {
            "success": True,
            "clip_id": clip_id,
            "description": existing_desc,
            "hashtags": existing_tags,
            "viral_title": existing_title,
        }

    clip_row.description = clip_payload.get("description") or existing_desc
    clip_row.hashtags = clip_payload.get("hashtags") or existing_tags
    if clip_payload.get("viral_title"):
        clip_row.viral_title = str(clip_payload["viral_title"])[:100]
    await session.commit()

    mem_task = task_store.get_task(clip_row.task_id)
    if mem_task and isinstance(mem_task.get("clips"), list):
        for mem_clip in mem_task["clips"]:
            if mem_clip.get("clip_id") == clip_id:
                mem_clip["description"] = clip_row.description or ""
                mem_clip["hashtags"] = clip_row.hashtags or ""
                if clip_row.viral_title:
                    mem_clip["viral_title"] = clip_row.viral_title

    return {
        "success": True,
        "clip_id": clip_id,
        "description": clip_row.description or "",
        "hashtags": clip_row.hashtags or "",
        "viral_title": clip_row.viral_title or "",
    }


# ─────────────────────────────────────────────────────────────────────────────
# Real YouTube & Instagram Analytics
# ─────────────────────────────────────────────────────────────────────────────


@router.post("/youtube-analytics/config")
async def configure_youtube_analytics(
    req: YouTubeAnalyticsConfigRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    """Allow users to directly enter their YouTube Data/Analytics API key + Channel ID or OAuth token."""
    api_key = (req.api_key or "").strip() or None
    channel_id = (req.channel_id or "").strip() or None
    access_token = (req.access_token or "").strip() or None

    if not api_key and not access_token:
        raise HTTPException(status_code=400, detail="Enter your YouTube API key (with Channel ID/@handle) or OAuth token.")

    try:
        info = await fetch_youtube_channel_info(
            api_key=api_key,
            access_token=access_token,
            channel_identifier=channel_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    acc = await _upsert_social_account(
        session=session,
        user_id=user.id,
        platform="youtube",
        info=info,
        api_key=api_key,
        access_token=access_token,
    )
    return {
        "success": True,
        "account": _serialize_account(acc),
    }


@router.get("/analytics/youtube/uploads")
async def get_more_youtube_uploads(
    account_id: str,
    page_token: str = Query(min_length=1, max_length=2048),
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    account = (await session.execute(select(SocialAccountModel).where(
        SocialAccountModel.user_id == user.id,
        SocialAccountModel.id == account_id,
        SocialAccountModel.platform == "youtube",
    ))).scalar_one_or_none()
    if not account:
        raise HTTPException(404, "YouTube account not found.")
    try:
        previous = (account.access_token, account.expires_at)
        token = await refresh_youtube_token(account) if account.access_token else None
        if previous != (account.access_token, account.expires_at):
            await session.commit()
        playlist = (account.extra_metadata or {}).get("uploads_playlist_id")
        if not playlist:
            info = await fetch_youtube_channel_info(
                api_key=account.api_key, access_token=token,
                channel_identifier=account.platform_account_id or account.account_handle,
            )
            playlist = info.get("uploads_playlist_id")
        if not playlist:
            raise ValueError("Missing playlist")
        async with httpx.AsyncClient(timeout=12.0) as client:
            videos, next_page = await fetch_youtube_upload_page(
                client, playlist, token, account.api_key, page_token,
            )
        return {"videos": videos, "next_page": next_page}
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(502, "Could not load older YouTube uploads. Try refreshing.") from exc


@router.get("/analytics")
async def get_analytics(
    days: int = Query(default=7, ge=1, le=90),
    platform: str = Query(default="all"),
    force: bool = Query(default=False),
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Dict[str, Any]:
    accounts = (
        await session.execute(
            select(SocialAccountModel).where(SocialAccountModel.user_id == user.id)
        )
    ).scalars().all()

    if not accounts:
        return {
            "connected": False,
            "accounts": [],
            "summary": None,
            "daily": [],
            "videos": [],
            "notes": [],
        }

    target_plat = platform.lower().strip()
    account_sig = tuple(
        (a.id, a.platform, a.platform_account_id, bool(a.access_token), a.updated_at.isoformat() if a.updated_at else "")
        for a in accounts
    )
    cache_key = (user.id, int(days), target_plat, account_sig)
    if force is not True:
        cached = _analytics_cache.get(cache_key)
        if cached and time.monotonic() - cached[0] < _ANALYTICS_CACHE_TTL_S:
            return copy.deepcopy(cached[1])
    filtered = [
        a for a in accounts
        if target_plat == "all" or a.platform == target_plat
    ]

    total_views = 0
    total_likes = 0
    total_comments = 0
    total_published = 0
    total_subscribers = 0
    watch_time_minutes: Optional[float] = None
    retention_sum = 0.0
    retention_views = 0
    has_youtube = any(a.platform == "youtube" for a in filtered)
    channel_views: Optional[int] = 0 if has_youtube else None
    upload_pages: Dict[str, str] = {}
    all_videos: List[Dict[str, Any]] = []
    daily_map: Dict[str, Dict[str, Any]] = {}
    notes: List[str] = []

    for acc in filtered:
        if acc.platform == "youtube":
            previous_grant = (acc.access_token, acc.expires_at)
            yt_data = await fetch_youtube_analytics(acc, days=days)
            if previous_grant != (acc.access_token, acc.expires_at):
                await session.commit()
            s = yt_data.get("summary") or {}
            total_views += int(s.get("views") or 0)
            total_likes += int(s.get("likes") or 0)
            total_comments += int(s.get("comments") or 0)
            total_published += int(s.get("published_count") or 0)
            total_subscribers += int(s.get("subscribers") or 0)
            if s.get("watch_time_minutes") is not None:
                watch_time_minutes = round((watch_time_minutes or 0.0) + float(s["watch_time_minutes"]), 1)
            if s.get("avg_retention_pct") is not None:
                retention_sum += float(s["avg_retention_pct"]) * int(s.get("views") or 0)
                retention_views += int(s.get("views") or 0)
            if yt_data.get("note"):
                notes.append(yt_data["note"])
            if yt_data.get("next_page"):
                upload_pages[str(acc.id)] = yt_data["next_page"]
            if channel_views is not None:
                channel_views = channel_views + int(s["channel_total_views"]) if s.get("channel_total_views") is not None else None
            all_videos.extend(yt_data.get("videos") or [])
            for d in yt_data.get("daily") or []:
                dt = d["date"]
                cur = daily_map.setdefault(dt, {"date": dt, "views": 0, "watch_time_minutes": 0.0})
                cur["views"] += int(d.get("views") or 0)
                cur["watch_time_minutes"] += float(d.get("watch_time_minutes") or 0.0)
        elif acc.platform == "instagram":
            ig_data = await fetch_instagram_analytics(acc, days=days)
            s = ig_data.get("summary") or {}
            total_likes += int(s.get("likes") or 0)
            total_comments += int(s.get("comments") or 0)
            total_published += int(s.get("published_count") or 0)
            all_videos.extend(ig_data.get("videos") or [])
            if has_youtube:
                notes.append("Views, watch time and retention cover YouTube. Select Instagram for reach.")
                continue
            total_views += int(s.get("views") or 0)
            if days > 30:
                notes.append("Instagram reach covers the latest 30 days.")
            for d in ig_data.get("daily") or []:
                dt = d["date"]
                cur = daily_map.setdefault(dt, {"date": dt, "views": 0, "watch_time_minutes": 0.0})
                cur["views"] += int(d.get("views") or 0)
        elif acc.platform in TOKEN_PLATFORMS:
            notes.append(
                f"{acc.platform.title()} publishing is connected; analytics for this platform is not available yet."
            )

    if not filtered:
        notes.append("No connected account for this platform.")
    all_videos.sort(key=lambda v: v.get("published_at") or "", reverse=True)
    daily_series = sorted(daily_map.values(), key=lambda x: x["date"])

    payload = {
        "connected": True,
        "accounts": [_serialize_account(a) for a in accounts],
        "summary": {
            "views": total_views if daily_series else None,
            "watch_time_minutes": watch_time_minutes,
            "avg_retention_pct": round(retention_sum / retention_views, 1) if retention_views else None,
            "published_count": total_published,
            "youtube_channel_views": channel_views,
            "subscribers": total_subscribers,
            "likes": total_likes,
            "comments": total_comments,
        },
        "daily": daily_series,
        "videos": all_videos,
        "youtube_pages": upload_pages,
        "notes": notes,
    }
    if len(_analytics_cache) >= _ANALYTICS_CACHE_MAX:
        _analytics_cache.clear()
    _analytics_cache[cache_key] = (time.monotonic(), copy.deepcopy(payload))
    return payload


async def _upsert_social_account(
    *,
    session: AsyncSession,
    user_id: str,
    platform: str,
    info: Dict[str, Any],
    api_key: Optional[str] = None,
    access_token: Optional[str] = None,
    refresh_token: Optional[str] = None,
    expires_at: Optional[datetime] = None,
    auto_publish: bool = True,
) -> SocialAccountModel:
    existing = (
        await session.execute(
            select(SocialAccountModel).where(
                SocialAccountModel.user_id == user_id,
                SocialAccountModel.platform == platform,
            )
        )
    ).scalar_one_or_none()

    extra = info.get("extra_metadata") if isinstance(info.get("extra_metadata"), dict) else {}
    meta = {
        **{k: v for k, v in info.items() if k not in {"avatar_url", "extra_metadata"}},
        **extra,
    }
    if existing:
        if info.get("platform_account_id") and info["platform_account_id"] != existing.platform_account_id:
            # A different channel must never inherit the previous channel's grant.
            existing.youtube_auto_upload = None
            existing.access_token = existing.refresh_token = existing.api_key = None
            existing.expires_at = None
            existing.extra_metadata = {}
            existing.avatar_url = existing.followers_text = None
        existing.platform_account_id = info.get("platform_account_id") or existing.platform_account_id
        existing.account_name = info.get("account_name") or existing.account_name
        existing.account_handle = info.get("account_handle") or existing.account_handle
        existing.avatar_url = info.get("avatar_url") or existing.avatar_url
        existing.followers_text = info.get("followers_text") or existing.followers_text
        if api_key is not None:
            existing.api_key = api_key
        if access_token is not None:
            existing.access_token = access_token
        if refresh_token is not None:
            existing.refresh_token = refresh_token
        if expires_at is not None:
            existing.expires_at = expires_at
        existing.extra_metadata = {**(existing.extra_metadata or {}), **meta}
        existing.updated_at = utc_now_naive()
        await session.commit()
        await session.refresh(existing)
        return existing

    acc = SocialAccountModel(
        user_id=user_id,
        platform=platform,
        platform_account_id=info.get("platform_account_id"),
        account_name=info.get("account_name"),
        account_handle=info.get("account_handle") or platform,
        avatar_url=info.get("avatar_url"),
        followers_text=info.get("followers_text"),
        api_key=api_key,
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=expires_at,
        auto_publish=auto_publish,
        extra_metadata=meta,
    )
    session.add(acc)
    await session.commit()
    await session.refresh(acc)
    return acc
