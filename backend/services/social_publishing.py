"""
Social Publishing & Analytics Service
Integrates with YouTube Data API v3, YouTube Analytics API v2, and Instagram Graph API
for account verification, real analytics retrieval, and video publishing/scheduling.
"""
from __future__ import annotations

import asyncio
import json
import ipaddress
import socket
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlsplit

import httpx

from ..utils.config import OUTPUTS_DIR
from .social_platforms import facebook as facebook_connector
from .social_platforms import linkedin as linkedin_connector
from .social_platforms import tiktok as tiktok_connector

logger = logging.getLogger(__name__)

YOUTUBE_DATA_BASE = "https://www.googleapis.com/youtube/v3"
YOUTUBE_UPLOAD_BASE = "https://www.googleapis.com/upload/youtube/v3"
YOUTUBE_ANALYTICS_BASE = "https://youtubeanalytics.googleapis.com/v2"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
META_GRAPH_BASE = "https://graph.facebook.com/v20.0"


def utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PublishDeferred(ValueError):
    """A safe-to-retry failure: nothing was uploaded, so the post can wait and try again."""

    def __init__(self, message: str, retry_at: datetime, reason: str = "retry"):
        super().__init__(message)
        self.retry_at = retry_at
        self.reason = reason


# Quota waits recover once a day, so allow a week. Transient errors get a few tries.
MAX_DEFERRALS = {"quota": 7, "channel_limit": 7, "rate": 6, "retry": 3}
YOUTUBE_RECONNECT = "YouTube access expired. Reconnect YouTube in Social accounts, then retry."


def next_youtube_quota_reset(now: Optional[datetime] = None) -> datetime:
    """YouTube Data API quota resets at midnight Pacific time. Return naive UTC."""
    pacific = ZoneInfo("America/Los_Angeles")
    current = (now or utc_now_naive()).replace(tzinfo=timezone.utc).astimezone(pacific)
    midnight = datetime.combine(current.date() + timedelta(days=1), datetime.min.time(), tzinfo=pacific)
    return (midnight + timedelta(minutes=10)).astimezone(timezone.utc).replace(tzinfo=None)


def _google_reason(resp: httpx.Response) -> str:
    try:
        errors = resp.json().get("error", {}).get("errors") or []
        return str(errors[0].get("reason") or "") if errors else ""
    except Exception:
        return ""


def _youtube_upload_error(resp: httpx.Response, stage: str) -> ValueError:
    """Turn a rejected YouTube request into a clear message, deferring safe retries."""
    reason = _google_reason(resp)
    detail = _extract_google_error(resp)
    now = utc_now_naive()
    if reason in {"quotaExceeded", "dailyLimitExceeded"}:
        retry_at = next_youtube_quota_reset(now)
        return PublishDeferred(
            "YouTube's daily API upload quota for RelatiV is used up. "
            "This post will retry automatically after it resets.", retry_at, "quota")
    if reason == "uploadLimitExceeded":
        return PublishDeferred(
            "This YouTube channel reached its daily upload limit. "
            "Enable Advanced features in YouTube Studio (Settings → Channel → Feature eligibility → 3. Advanced features) "
            "to increase daily uploads. This post will retry automatically in a few hours.",
            now + timedelta(hours=6),
            "channel_limit",
        )
    if resp.status_code == 429 or reason in {"rateLimitExceeded", "userRateLimitExceeded"}:
        return PublishDeferred(
            "YouTube asked RelatiV to slow down. This post will retry automatically shortly.",
            now + timedelta(minutes=15), "rate")
    if resp.status_code >= 500:
        return PublishDeferred(
            "YouTube was temporarily unavailable. This post will retry automatically shortly.",
            now + timedelta(minutes=10), "retry")
    if resp.status_code == 401 or reason in {"authError", "invalidCredentials"}:
        return ValueError(YOUTUBE_RECONNECT)
    if reason == "youtubeSignupRequired":
        return ValueError("This Google account has no YouTube channel. Create one, then reconnect YouTube.")
    if reason in {"insufficientPermissions", "forbidden"} and "scope" in detail.lower():
        return ValueError("YouTube upload permission is missing. Reconnect YouTube and allow uploads.")
    return ValueError(f"YouTube {stage} failed: {detail}")


def youtube_upload_metadata(title: str, description: str) -> tuple[str, str]:
    """YouTube rejects angle brackets, titles over 100 characters and descriptions over 5000 bytes."""
    def clean(text: str) -> str:
        return "".join(ch for ch in (text or "") if ch not in "<>" and (ch in "\n\t" or ord(ch) >= 32))

    short_title = " ".join(clean(title).split())[:100].strip() or "RelatiV Short"
    body = clean(description).strip()
    encoded = body.encode("utf-8")
    if len(encoded) > 5000:
        body = encoded[:5000].decode("utf-8", errors="ignore").rstrip()
    return short_title, body


def format_compact_count(value: Any, suffix: str = "") -> str:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return f"0{suffix}"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M{suffix}"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K{suffix}"
    return f"{n}{suffix}"


YOUTUBE_SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
)


def _google_oauth_creds() -> tuple[str, str]:
    """Use one complete server-side web client, never a mix of two clients."""
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    if client_id and secret:
        return client_id, secret

    path = os.getenv("GOOGLE_OAUTH_CLIENT_FILE", "").strip()
    if path:
        try:
            web = json.loads(Path(path).read_text(encoding="utf-8"))["web"]
            client_id, secret = web["client_id"], web["client_secret"]
            if isinstance(client_id, str) and isinstance(secret, str):
                return client_id.strip(), secret.strip()
        except (OSError, ValueError, KeyError, TypeError):
            logger.warning("Cannot load the Google OAuth web client configuration")
    return "", ""


def _meta_oauth_creds() -> tuple[str, str]:
    return (
        os.getenv("META_APP_ID", os.getenv("INSTAGRAM_APP_ID", "")).strip(),
        os.getenv("META_APP_SECRET", os.getenv("INSTAGRAM_APP_SECRET", "")).strip(),
    )


async def refresh_youtube_token(account: Any, *, strict: bool = False) -> Optional[str]:
    """Refresh YouTube OAuth access token if expired and refresh_token is available.

    Read-only callers keep the lenient behaviour. Uploads pass ``strict=True`` so
    an expired token is reported clearly instead of failing inside YouTube.
    """
    if not getattr(account, "access_token", None):
        return None
    expires_at = getattr(account, "expires_at", None)
    now = utc_now_naive()
    if expires_at and expires_at > now + timedelta(minutes=2):
        return account.access_token
    expired = bool(expires_at and expires_at <= now)

    refresh_tok = getattr(account, "refresh_token", None)
    client_id, client_secret = _google_oauth_creds()
    if not refresh_tok or not client_id or not client_secret:
        if strict and expired:
            if not refresh_tok:
                raise ValueError(YOUTUBE_RECONNECT)
            logger.error("[Socials] Cannot refresh YouTube token: GOOGLE_CLIENT_ID/SECRET missing on this server")
            raise ValueError("YouTube publishing is not configured on the server. Contact RelatiV support.")
        return account.access_token

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh_tok,
                    "grant_type": "refresh_token",
                },
            )
    except httpx.HTTPError as exc:
        logger.warning("[Socials] YouTube token refresh unreachable: %s", type(exc).__name__)
        if strict and expired:
            raise PublishDeferred("Google sign-in was unreachable. This post will retry automatically shortly.",
                                  now + timedelta(minutes=10)) from exc
        return account.access_token

    if resp.status_code == 200:
        try:
            data = resp.json()
            account.access_token = data["access_token"]
            expires_in = int(data.get("expires_in", 3600))
        except (ValueError, KeyError, TypeError):
            data, expires_in = None, 0
        if data is not None:
            account.expires_at = utc_now_naive() + timedelta(seconds=expires_in)
            return account.access_token

    try:
        error = str(resp.json().get("error") or "")
    except Exception:
        error = ""
    logger.warning("[Socials] YouTube token refresh rejected (HTTP %s, %s)", resp.status_code, error or "unknown")
    if strict:
        if error in {"invalid_grant", "unauthorized_client", "invalid_client"} or resp.status_code in (400, 401):
            # The refresh token was revoked, expired, or minted by another OAuth client.
            raise ValueError(YOUTUBE_RECONNECT)
        if expired:
            raise PublishDeferred("Google sign-in was temporarily unavailable. This post will retry automatically shortly.",
                                  now + timedelta(minutes=10))
    return account.access_token


async def fetch_youtube_channel_info(
    *,
    api_key: Optional[str] = None,
    access_token: Optional[str] = None,
    channel_identifier: Optional[str] = None,
) -> Dict[str, Any]:
    """Verify and fetch real YouTube channel metadata via YouTube Data API v3."""
    async def _query_channels(use_oauth: bool) -> httpx.Response:
        params: Dict[str, str] = {"part": "snippet,statistics,contentDetails"}
        headers: Dict[str, str] = {}
        if use_oauth and access_token:
            headers["Authorization"] = f"Bearer {access_token}"
            if channel_identifier and channel_identifier.startswith("UC"):
                params["id"] = channel_identifier
            elif channel_identifier and channel_identifier.startswith("@"):
                params["forHandle"] = channel_identifier
            else:
                params["mine"] = "true"
        elif api_key:
            params["key"] = api_key
            ident = (channel_identifier or "").strip()
            if not ident:
                raise ValueError("Channel ID (UC...) or @handle is required when connecting with an API key.")
            if ident.startswith("UC") and len(ident) >= 20:
                params["id"] = ident
            else:
                params["forHandle"] = ident if ident.startswith("@") else f"@{ident}"
        else:
            raise ValueError("Provide either a YouTube API key + Channel ID or an OAuth access token.")

        async with httpx.AsyncClient(timeout=15.0) as client:
            return await client.get(f"{YOUTUBE_DATA_BASE}/channels", params=params, headers=headers)

    # If both access_token and api_key are provided, try access_token first.
    # If access_token fails with 403 (e.g. insufficient scopes because token has youtube.upload
    # but not youtube.readonly), gracefully fall back to api_key for channel metadata.
    if access_token and api_key and channel_identifier:
        resp = await _query_channels(use_oauth=True)
        if resp.status_code == 403 and "insufficient" in resp.text.lower():
            fallback_resp = await _query_channels(use_oauth=False)
            if fallback_resp.status_code == 200:
                resp = fallback_resp
    elif access_token:
        resp = await _query_channels(use_oauth=True)
    elif api_key:
        resp = await _query_channels(use_oauth=False)
    else:
        raise ValueError("Provide either a YouTube API key + Channel ID or an OAuth access token.")

    if resp.status_code != 200:
        # If /channels returned 403 (insufficient scopes), check if access_token has youtube.upload scope
        # via Google's tokeninfo. If valid, accept the connection for direct Shorts publishing!
        if resp.status_code == 403 and access_token and channel_identifier:
            try:
                async with httpx.AsyncClient(timeout=10.0) as check_client:
                    t_resp = await check_client.get(
                        "https://oauth2.googleapis.com/tokeninfo",
                        params={"access_token": access_token},
                    )
                    if t_resp.status_code == 200:
                        t_data = t_resp.json()
                        scope_str = t_data.get("scope", "")
                        if "youtube" in scope_str:
                            cid = (channel_identifier or "").strip() or "me"
                            handle = cid if cid.startswith("@") else (f"@{cid}" if cid else "@youtube")
                            return {
                                "platform_account_id": cid,
                                "account_name": f"YouTube Channel ({handle})",
                                "account_handle": handle,
                                "avatar_url": None,
                                "followers_text": "Direct Upload Ready",
                                "subscriber_count": 0,
                                "view_count": None,
                                "video_count": 0,
                                "uploads_playlist_id": None,
                            }
            except Exception:
                pass

        err_msg = _extract_google_error(resp)
        raise ValueError(f"YouTube API error ({resp.status_code}): {err_msg}")
    items = resp.json().get("items") or []
    if not items:
        raise ValueError("No YouTube channel found for the provided credentials / Channel ID.")

    ch = items[0]
    snippet = ch.get("snippet") or {}
    stats = ch.get("statistics") or {}
    content = ch.get("contentDetails") or {}
    thumbs = snippet.get("thumbnails") or {}
    avatar = (thumbs.get("medium") or thumbs.get("default") or {}).get("url")
    custom_url = snippet.get("customUrl") or ""
    handle = custom_url if custom_url.startswith("@") else (f"@{custom_url}" if custom_url else ch["id"])
    subs = int(stats.get("subscriberCount") or 0)
    return {
        "platform_account_id": ch["id"],
        "account_name": snippet.get("title") or "YouTube Channel",
        "account_handle": handle,
        "avatar_url": avatar,
        "followers_text": format_compact_count(subs, " subscribers"),
        "subscriber_count": subs,
        "view_count": int(stats["viewCount"]) if stats.get("viewCount") is not None else None,
        "video_count": int(stats.get("videoCount") or 0),
        "uploads_playlist_id": (content.get("relatedPlaylists") or {}).get("uploads"),
    }


def _parse_iso8601_duration(raw: Optional[str]) -> Optional[int]:
    """Parse YouTube ISO 8601 duration (e.g. PT1M3S, PT44S) into whole seconds."""
    if not raw or not isinstance(raw, str):
        return None
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", raw.strip())
    if not m:
        return None
    hours, minutes, seconds = (int(x or 0) for x in m.groups())
    total = hours * 3600 + minutes * 60 + seconds
    return total if total > 0 else None


async def fetch_youtube_upload_page(
    client: httpx.AsyncClient, playlist_id: str, token: Optional[str],
    api_key: Optional[str], page_token: Optional[str] = None,
) -> tuple[List[Dict[str, Any]], Optional[str]]:
    """One uploads page per request, including videos older than the daily report."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    auth_params = {"key": api_key} if api_key and not token else {}
    pl_resp = await client.get(
        f"{YOUTUBE_DATA_BASE}/playlistItems",
        params={
            **auth_params,
            "part": "contentDetails",
            "playlistId": playlist_id,
            "maxResults": "50",
            **({"pageToken": page_token} if page_token else {}),
        },
        headers=headers,
    )
    if pl_resp.status_code != 200:
        raise ValueError("YouTube uploads unavailable")
    video_ids = [
        vid
        for it in (pl_resp.json().get("items") or [])
        if (vid := (it.get("contentDetails") or {}).get("videoId"))
    ]
    next_page = pl_resp.json().get("nextPageToken")
    if not video_ids:
        return [], next_page
    v_resp = await client.get(
        f"{YOUTUBE_DATA_BASE}/videos",
        params={
            **auth_params,
            "part": "snippet,statistics,contentDetails,status",
            "id": ",".join(video_ids[:50]),
        },
        headers=headers,
    )
    if v_resp.status_code != 200:
        raise ValueError("YouTube uploads unavailable")
    items_out: List[Dict[str, Any]] = []
    for v in v_resp.json().get("items") or []:
        sn = v.get("snippet") or {}
        st = v.get("statistics") or {}
        cd = v.get("contentDetails") or {}
        vs = v.get("status") or {}
        thumbs = sn.get("thumbnails") or {}
        thumb = (thumbs.get("medium") or thumbs.get("default") or {}).get("url")
        raw_desc = (sn.get("description") or "").strip()
        items_out.append({
            "id": v["id"],
            "platform": "youtube",
            "title": sn.get("title") or "Untitled",
            "description": raw_desc[:240] if raw_desc else None,
            "duration_seconds": _parse_iso8601_duration(cd.get("duration")),
            "visibility": vs.get("privacyStatus") or None,
            "published_at": sn.get("publishedAt"),
            "thumbnail_url": thumb,
            "views": int(st["viewCount"]) if st.get("viewCount") is not None else None,
            "likes": int(st.get("likeCount") or 0),
            "comments": int(st.get("commentCount") or 0),
            "url": f"https://www.youtube.com/watch?v={v['id']}",
        })
    return items_out, next_page


async def fetch_youtube_analytics(account: Any, days: int = 7) -> Dict[str, Any]:
    """Fetch real YouTube Analytics API v2 + YouTube Data API v3 metrics concurrently."""
    token = await refresh_youtube_token(account) if account.access_token else None
    api_key = account.api_key
    channel_id = account.platform_account_id
    meta = dict(account.extra_metadata or {})
    uploads_playlist_id = meta.get("uploads_playlist_id")

    headers: Dict[str, str] = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"


    # YouTube reports use inclusive Pacific calendar dates.
    pacific = ZoneInfo("America/Los_Angeles")
    end_date = datetime.now(pacific).date()
    start_date = end_date - timedelta(days=max(1, days) - 1)

    async def _fetch_channel() -> Dict[str, Any]:
        try:
            return await fetch_youtube_channel_info(
                api_key=api_key,
                access_token=token,
                channel_identifier=channel_id or account.account_handle,
            )
        except Exception as exc:
            logger.warning(f"[Analytics] Channel refresh failed: {exc}")
            return {}

    next_page = None
    upload_error = False

    async def _fetch_videos(client: httpx.AsyncClient, playlist_id: Optional[str]) -> List[Dict[str, Any]]:
        nonlocal next_page, upload_error
        if not playlist_id or not (token or api_key):
            upload_error = True
            return []
        try:
            items, next_page = await fetch_youtube_upload_page(client, playlist_id, token, api_key)
            return items
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            logger.warning("[Analytics] YouTube uploads unavailable (%s)", type(exc).__name__)
            upload_error = True
            return []

    async def _fetch_report(client: httpx.AsyncClient) -> tuple[List[Dict[str, Any]], Dict[str, Any], str, Optional[str]]:
        if not token:
            return [], {}, "data_v3", "Reconnect YouTube through Google to see watch time and audience retention."
        daily_out: List[Dict[str, Any]] = []
        summary_out: Dict[str, Any] = {}
        mode = "data_v3"
        note: Optional[str] = None
        try:
            rep_resp = await client.get(
                f"{YOUTUBE_ANALYTICS_BASE}/reports",
                params={
                    "ids": "channel==MINE",
                    "startDate": start_date.isoformat(),
                    "endDate": end_date.isoformat(),
                    "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments",
                    "dimensions": "day",
                    "sort": "day",
                },
                headers=headers,
            )
            if rep_resp.status_code == 200:
                data = rep_resp.json()
                rows = data.get("rows") or []
                total_views = 0
                total_watch_mins = 0.0
                retention_sum = 0.0
                retention_views = 0
                total_likes = 0
                total_comments = 0
                for r in rows:
                    v_cnt = int(r[1] or 0)
                    w_mins = float(r[2] or 0.0)
                    ret_pct = float(r[4] or 0.0)
                    lk = int(r[5] or 0)
                    cm = int(r[6] or 0)
                    daily_out.append({
                        "date": r[0],
                        "views": v_cnt,
                        "watch_time_minutes": round(w_mins, 1),
                        "retention_pct": round(ret_pct, 1),
                    })
                    total_views += v_cnt
                    total_watch_mins += w_mins
                    if r[4] is not None and v_cnt:
                        retention_sum += ret_pct * v_cnt
                        retention_views += v_cnt
                    total_likes += lk
                    total_comments += cm
                if daily_out:
                    mode = "analytics_v2"
                    if daily_out[-1]["date"] < end_date.isoformat():
                        note = f"YouTube reports through {daily_out[-1]['date']} (Pacific time). Video totals can update sooner."
                else:
                    note = "YouTube has not returned a daily report for this period yet."
                summary_out = {
                    "views": total_views,
                    "watch_time_minutes": round(total_watch_mins, 1),
                    "avg_retention_pct": round(retention_sum / retention_views, 1) if retention_views else None,
                    "likes": total_likes,
                    "comments": total_comments,
                }
            else:
                note = "Watch time and retention are unavailable. Check your YouTube connection."
        except Exception as exc:
            note = "YouTube daily reports are temporarily unavailable."
            logger.warning(f"[Analytics] YouTube Analytics v2 error: {exc}")
        return daily_out, summary_out, mode, note

    async with httpx.AsyncClient(timeout=12.0) as client:
        if uploads_playlist_id:
            channel_info, videos, (daily, analytics_summary, api_mode, analytics_note) = await asyncio.gather(
                _fetch_channel(),
                _fetch_videos(client, uploads_playlist_id),
                _fetch_report(client),
            )
        else:
            channel_info, (daily, analytics_summary, api_mode, analytics_note) = await asyncio.gather(
                _fetch_channel(),
                _fetch_report(client),
            )
            uploads_playlist_id = channel_info.get("uploads_playlist_id")
            videos = await _fetch_videos(client, uploads_playlist_id)

    if upload_error:
        analytics_note = " ".join(filter(None, [analytics_note, "YouTube uploads could not be loaded. Try refreshing."]))

    return {
        "platform": "youtube",
        "account_name": channel_info.get("account_name") or account.account_name,
        "account_handle": channel_info.get("account_handle") or account.account_handle,
        "api_mode": api_mode,
        "note": analytics_note,
        "summary": {
            "views": analytics_summary.get("views") if daily else None,
            "channel_total_views": channel_info.get("view_count"),
            "subscribers": channel_info.get("subscriber_count", 0),
            "published_count": channel_info.get("video_count", len(videos)),
            "watch_time_minutes": analytics_summary.get("watch_time_minutes") if daily else None,
            "avg_retention_pct": analytics_summary.get("avg_retention_pct"),
            "likes": analytics_summary.get("likes") if daily else None,
            "comments": analytics_summary.get("comments") if daily else None,
        },
        "daily": daily,
        "videos": videos,
        "next_page": next_page,
    }


INSTAGRAM_GRAPH_BASE = "https://graph.instagram.com/v23.0"


def _instagram_graph_base(account: Any = None) -> str:
    """Instagram Login tokens use graph.instagram.com; Facebook tokens use graph.facebook.com."""
    meta = getattr(account, "extra_metadata", None) or {}
    return INSTAGRAM_GRAPH_BASE if meta.get("auth") == "instagram_login" else META_GRAPH_BASE


def _instagram_profile_payload(data: Dict[str, Any], auth: str) -> Dict[str, Any]:
    username = data.get("username") or data.get("name") or data.get("user_id") or data["id"]
    followers = int(data.get("followers_count") or 0)
    return {
        "platform_account_id": str(data.get("user_id") or data["id"]),
        "account_name": data.get("name") or username,
        "account_handle": f"@{str(username).lstrip('@')}",
        "avatar_url": data.get("profile_picture_url"),
        "followers_text": format_compact_count(followers, " followers") if followers else "Connected",
        "followers_count": followers,
        "media_count": int(data.get("media_count") or 0),
        "extra_metadata": {"auth": auth},
    }


async def fetch_instagram_account_info(
    *,
    access_token: str,
    ig_user_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Verify an Instagram professional account for a Facebook or Instagram Login token."""
    if not access_token:
        raise ValueError("Instagram Graph API access token is required.")

    async with httpx.AsyncClient(timeout=15.0) as client:
        resolved_id = (ig_user_id or "").strip()
        pages_status = None
        if not resolved_id:
            # Facebook Login tokens: discover the IG account linked to a Page.
            pages_resp = await client.get(
                f"{META_GRAPH_BASE}/me/accounts",
                params={"fields": "instagram_business_account,name", "access_token": access_token},
            )
            pages_status = pages_resp.status_code
            if pages_resp.status_code == 200:
                for page in pages_resp.json().get("data") or []:
                    ig = page.get("instagram_business_account")
                    if ig and ig.get("id"):
                        resolved_id = ig["id"]
                        break

        if not resolved_id:
            # Instagram Login tokens have no Facebook Page. /me is only valid on
            # graph.instagram.com; a Facebook /me would return a personal profile.
            ig_resp = await client.get(
                f"{INSTAGRAM_GRAPH_BASE}/me",
                params={
                    "fields": "user_id,username,name,profile_picture_url,followers_count,media_count",
                    "access_token": access_token,
                },
            )
            if ig_resp.status_code == 200:
                return _instagram_profile_payload(ig_resp.json(), "instagram_login")
            if pages_status in (400, 401, 403):
                raise ValueError("Instagram token is invalid or expired. Generate a new token.")
            raise ValueError(
                "No Instagram professional account found for this token. "
                "Link a Creator or Business account to a Facebook Page you manage, "
                "then generate a new token."
            )

        prof_resp = await client.get(
            f"{META_GRAPH_BASE}/{resolved_id}",
            params={"fields": "id,username,name,profile_picture_url,followers_count,media_count", "access_token": access_token},
        )
        if prof_resp.status_code != 200:
            ig_prof = await client.get(
                f"{INSTAGRAM_GRAPH_BASE}/{resolved_id}",
                params={"fields": "id,username,name,profile_picture_url,followers_count,media_count", "access_token": access_token},
            )
            if ig_prof.status_code == 200:
                return _instagram_profile_payload(ig_prof.json(), "instagram_login")
            err_msg = _extract_meta_error(prof_resp)
            raise ValueError(f"Instagram API error ({prof_resp.status_code}): {err_msg}")
        return _instagram_profile_payload(prof_resp.json(), "facebook")


async def fetch_instagram_analytics(account: Any, days: int = 7) -> Dict[str, Any]:
    """Fetch real Instagram media & insights via Meta Graph API."""
    if not account.access_token or not account.platform_account_id:
        return {"platform": "instagram", "summary": {}, "videos": [], "daily": []}

    ig_id = account.platform_account_id
    token = account.access_token
    base = _instagram_graph_base(account)
    videos: List[Dict[str, Any]] = []
    total_likes = 0
    total_comments = 0
    total_views = 0

    async with httpx.AsyncClient(timeout=15.0) as client:
        m_resp = await client.get(
            f"{base}/{ig_id}/media",
            params={
                "fields": "id,caption,media_type,thumbnail_url,media_url,permalink,timestamp,like_count,comments_count",
                "limit": "15",
                "access_token": token,
            },
        )
        if m_resp.status_code == 200:
            for item in m_resp.json().get("data") or []:
                lk = int(item.get("like_count") or 0)
                cm = int(item.get("comments_count") or 0)
                total_likes += lk
                total_comments += cm
                videos.append({
                    "id": item["id"],
                    "platform": "instagram",
                    "title": (item.get("caption") or "Instagram Reel")[:72],
                    "published_at": item.get("timestamp"),
                    "thumbnail_url": item.get("thumbnail_url"),
                    "views": None,
                    "likes": lk,
                    "comments": cm,
                    "url": item.get("permalink"),
                })

        # Account-level reach/impressions insights
        daily: List[Dict[str, Any]] = []
        since = int((datetime.now(timezone.utc) - timedelta(days=min(days, 30))).timestamp())
        until = int(datetime.now(timezone.utc).timestamp())
        ins_resp = await client.get(
            f"{base}/{ig_id}/insights",
            params={
                "metric": "reach",
                "period": "day",
                "since": str(since),
                "until": str(until),
                "access_token": token,
            },
        )
        if ins_resp.status_code == 200:
            for m in ins_resp.json().get("data") or []:
                for val in m.get("values") or []:
                    v = int(val.get("value") or 0)
                    total_views += v
                    daily.append({
                        "date": (val.get("end_time") or "")[:10],
                        "views": v,
                    })

    return {
        "platform": "instagram",
        "account_name": account.account_name,
        "account_handle": account.account_handle,
        "api_mode": "graph_api",
        "summary": {
            "views": total_views,
            "likes": total_likes,
            "comments": total_comments,
            "published_count": len(videos),
        },
        "daily": daily,
        "videos": videos[:12],
    }


async def publish_to_youtube(
    account: Any,
    video_source: str,
    title: str,
    description: str,
    privacy_status: str = "public",
    *,
    approval: Any,
) -> Dict[str, Any]:
    """Upload a vertical Short, but only for a claimed per-upload approval.

    ``approval`` must be a :class:`YouTubeUploadApprovalModel` the worker just
    consumed for this exact user, clip, and channel. There is deliberately no
    default and no bypass: every ``videos.insert`` call in RelatiV goes through
    this function, so an upload without an approval cannot happen.
    """
    from .youtube_approval import YouTubeApprovalError, utc_now_naive

    if approval is None:
        raise YouTubeApprovalError(
            "YouTube uploads require a per-clip approval created when the creator confirms the upload."
        )
    # The worker sets used_at when it claims the approval, immediately before
    # calling here. A missing claim means there is no consent for this upload.
    if getattr(approval, "used_at", None) is None:
        raise YouTubeApprovalError("The YouTube approval was not claimed by this upload.")
    if getattr(approval, "expires_at", None) is None or approval.expires_at <= utc_now_naive():
        raise YouTubeApprovalError("This YouTube approval expired. Preview the clip and confirm again.")
    if getattr(approval, "user_id", None) != getattr(account, "user_id", None):
        raise YouTubeApprovalError("This approval belongs to a different account.")
    if getattr(approval, "channel_id", None) != getattr(account, "platform_account_id", None):
        raise YouTubeApprovalError("This approval was confirmed for a different channel.")

    token = await refresh_youtube_token(account, strict=True)
    if not token:
        raise ValueError("YouTube OAuth access token is required to publish videos (API keys are read-only).")

    privacy_status = (privacy_status or "public").strip().lower()
    if privacy_status not in {"public", "unlisted", "private"}:
        raise ValueError("YouTube privacy_status must be public, unlisted, or private.")

    video_bytes = await _load_video_bytes(video_source)
    if not video_bytes:
        raise ValueError("The video file is empty. Choose a different clip.")
    short_title, clean_description = youtube_upload_metadata(title, description)

    metadata = {
        "snippet": {
            "title": short_title,
            "description": clean_description,
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }

    release = getattr(approval, "youtube_publish_at", None)
    if release:
        if privacy_status != "private" or approval.privacy_status != "private":
            raise YouTubeApprovalError("Scheduled uploads must start private.")
        if release <= utc_now_naive() + timedelta(minutes=6):
            raise YouTubeApprovalError("Too little time remains. Preview again and choose a later time.")
        metadata["status"]["publishAt"] = release.isoformat() + "Z"

    async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=20.0)) as client:
        try:
            init_resp = await client.post(
                f"{YOUTUBE_UPLOAD_BASE}/videos",
                params={"uploadType": "resumable", "part": "snippet,status"},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json; charset=UTF-8",
                    "X-Upload-Content-Length": str(len(video_bytes)),
                    "X-Upload-Content-Type": "video/mp4",
                },
                json=metadata,
            )
        except httpx.HTTPError as exc:
            # No video exists before the session starts, so retrying cannot duplicate it.
            raise PublishDeferred("Could not reach YouTube. This post will retry automatically shortly.",
                                  utc_now_naive() + timedelta(minutes=10)) from exc
        if init_resp.status_code not in (200, 201):
            raise _youtube_upload_error(init_resp, "upload init")
        upload_url = init_resp.headers.get("Location")
        if not upload_url:
            raise ValueError("YouTube did not return a resumable upload Location header.")

        if release and release <= utc_now_naive() + timedelta(minutes=5):
            raise YouTubeApprovalError("The release time is too close. Choose a later time.")
        up_resp = await client.put(
            upload_url,
            headers={"Content-Type": "video/mp4", "Content-Length": str(len(video_bytes))},
            content=video_bytes,
        )
        if up_resp.status_code not in (200, 201):
            raise _youtube_upload_error(up_resp, "video upload")
        video = up_resp.json()
        video_id = video.get("id")
        if release:
            status = video.get("status") or {}
            try:
                accepted = datetime.fromisoformat(status["publishAt"].replace("Z", "+00:00"))
            except (KeyError, AttributeError, ValueError):
                accepted = None
            if (not video_id or status.get("privacyStatus") != "private"
                    or accepted != release.replace(tzinfo=timezone.utc)):
                raise ValueError("YouTube did not confirm this release time. Check YouTube Studio before retrying.")
        return {
            "status": "scheduled" if release else "published",
            "post_id": video_id,
            "post_url": f"https://youtube.com/shorts/{video_id}",
        }


async def publish_to_instagram(
    account: Any,
    video_url: str,
    caption: str,
) -> Dict[str, Any]:
    """Publish an Instagram Reel via Meta Graph API (requires a public HTTPS video_url)."""
    if not account.access_token or not account.platform_account_id:
        raise ValueError("Instagram access token and Business/Creator Account ID are required to publish.")
    if not video_url or not video_url.startswith(("http://", "https://")):
        raise ValueError("Instagram Graph API requires a publicly reachable HTTPS video URL to publish Reels.")

    ig_id = account.platform_account_id
    token = account.access_token
    base = _instagram_graph_base(account)

    async with httpx.AsyncClient(timeout=60.0) as client:
        container_resp = await client.post(
            f"{base}/{ig_id}/media",
            params={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": (caption or "")[:2200],
                "share_to_feed": "true",
                "access_token": token,
            },
        )
        if container_resp.status_code != 200:
            raise ValueError(f"Instagram media container failed: {_extract_meta_error(container_resp)}")
        creation_id = container_resp.json().get("id")

        # Poll container processing status
        for _ in range(20):
            await asyncio.sleep(3)
            st_resp = await client.get(
                f"{base}/{creation_id}",
                params={"fields": "status_code", "access_token": token},
            )
            if st_resp.status_code == 200:
                code = st_resp.json().get("status_code")
                if code == "FINISHED":
                    break
                if code == "ERROR":
                    raise ValueError("Instagram rejected or failed to process the video container.")

        else:
            raise ValueError("Instagram is still processing this video. Check the platform before retrying.")

        pub_resp = await client.post(
            f"{base}/{ig_id}/media_publish",
            params={"creation_id": creation_id, "access_token": token},
        )
        if pub_resp.status_code != 200:
            raise ValueError(f"Instagram publish failed: {_extract_meta_error(pub_resp)}")
        media_id = pub_resp.json().get("id")
        permalink = None
        try:
            details = await client.get(f"{base}/{media_id}",
                                       params={"fields": "permalink", "access_token": token})
            if details.is_success:
                permalink = details.json().get("permalink")
        except (httpx.HTTPError, ValueError):
            pass  # The Reel is already live. A missing link must not cause a duplicate retry.
        return {
            "status": "published",
            "post_id": media_id,
            "post_url": permalink,
        }


def is_allowed_publish_url(url: str) -> bool:
    """Recognize configured storage origins whose signed links may exceed the DB URL limit."""
    try:
        parsed = urlsplit(url)
        hosts = {urlsplit(os.getenv(key, "")).hostname for key in
                 ("R2_PUBLIC_URL", "R2_ENDPOINT", "SUPABASE_URL")}
        account = os.getenv("R2_ACCOUNT_ID", "").strip()
        if account:
            hosts.add(f"{account}.r2.cloudflarestorage.com")
        return bool(parsed.scheme == "https" and parsed.hostname and parsed.hostname in hosts
                    and parsed.username is None and parsed.port in (None, 443))
    except ValueError:
        return False


def _rendered_clip(source: str) -> Optional[Path]:
    path = Path(source).resolve()
    if (path.is_relative_to(OUTPUTS_DIR.resolve()) and path.suffix.lower() == ".mp4"
            and path.is_file() and path.stat().st_size):
        return path
    return None


async def public_media_host(url: str) -> str:
    """Check a custom media URL and return a public address for the HTTPS request."""
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.port not in (None, 443) or (len(url) > 1000 and not is_allowed_publish_url(url))):
            raise ValueError
        addresses = await asyncio.wait_for(
            asyncio.get_running_loop().getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM), 5
        )
        if not addresses or not all(ipaddress.ip_address(row[4][0]).is_global for row in addresses):
            raise ValueError
        return next((row[4][0] for row in addresses if row[0] == socket.AF_INET), addresses[0][4][0])
    except (ValueError, OSError, asyncio.TimeoutError) as exc:
        raise ValueError("Choose a vault clip or enter a public HTTPS video URL.") from exc


async def resolve_post_media(session: Any, user_id: str, clip_id: Optional[str],
                             video_url: Optional[str], platforms: list[str], *,
                             auto_channel_id: Optional[str] = None) -> str:
    """Re-resolve owned media at dispatch so temporary vault links never go stale."""
    from sqlalchemy import select
    from ..database.models import ClipModel, TaskModel
    from .clip_storage import resolve_clip_urls

    if not clip_id:
        url = (video_url or "").strip()
        if len(url) > 1000:
            raise ValueError("The video link is too long. Select the clip from your vault.")
        await public_media_host(url)
        return url
    clip = (await session.execute(
        select(ClipModel).join(TaskModel).where(
            ClipModel.clip_id == clip_id, TaskModel.user_id == user_id
        ).execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if not clip:
        raise ValueError("This clip is unavailable in your vault. Select another clip.")
    if auto_channel_id:
        from .rights_review import automatic_upload_allowed
        if not await automatic_upload_allowed(session, clip, user_id, auto_channel_id):
            raise ValueError("Automatic upload held. Review this clip in Clip Vault.")
    # Use the rendered MP4 directly when available. Instagram fetches its own HTTPS copy.
    if "instagram" not in platforms and clip.file_path:
        rendered = _rendered_clip(clip.file_path)
        if rendered:
            return str(rendered)
    url, _ = resolve_clip_urls(clip.storage_key, clip.storage_url, None)
    if url and url.startswith("https://"):
        return url
    if "instagram" in platforms:
        raise ValueError("Instagram needs a publicly reachable HTTPS video. Choose a cloud clip.")
    raise ValueError("The video file is unavailable. Choose a different clip or a public HTTPS URL.")


async def publish_next_due(session: Any) -> bool:
    """Claim one post at a time. Concurrent workers skip rows already being claimed."""
    from sqlalchemy import select
    from ..database.models import ScheduledPostModel, SocialAccountModel, YouTubeUploadApprovalModel
    from .youtube_approval import approval_problem

    post = (await session.execute(
        select(ScheduledPostModel).where(
            ScheduledPostModel.status.in_(["queued", "scheduled"]),
            ScheduledPostModel.scheduled_at <= utc_now_naive(),
        ).order_by(ScheduledPostModel.scheduled_at).limit(1).with_for_update(skip_locked=True)
    )).scalar_one_or_none()
    if not post:
        return False
    automatic = post.status == "scheduled"
    if "youtube" in (post.platforms or []):
        # YouTube is never published automatically or on a timer. A queued
        # upload must carry the approval the creator confirmed for this clip.
        if automatic:
            post.status = "cancelled"
            post.error_message = (
                "Scheduled YouTube uploads were removed. Preview the clip and confirm each upload."
            )
            await session.commit()
            return True
        approval = None
        if post.youtube_approval_id:
            approval = await session.get(YouTubeUploadApprovalModel, post.youtube_approval_id)
        if (approval_problem(approval) or approval.user_id != post.user_id
                or approval.youtube_publish_at != post.youtube_publish_at
                or approval.clip_id != post.clip_id
                or approval.channel_id != (post.target_accounts or {}).get("youtube")):
            post.status = "cancelled"
            post.error_message = (
                approval_problem(approval)
                or "This upload approval no longer matches the clip or channel. Confirm the upload again."
            )
            await session.commit()
            return True
    accounts = (await session.execute(
        select(SocialAccountModel).where(
            SocialAccountModel.user_id == post.user_id,
            SocialAccountModel.platform.in_(post.platforms),
        )
    )).scalars().all()
    post.status = "publishing"
    post.updated_at = utc_now_naive()
    post_id = post.id
    await session.commit()
    try:
        await execute_scheduled_post(session, post, {a.platform: a for a in accounts}, automatic=automatic)
    except Exception as exc:
        await session.rollback()
        logger.error("Publishing job %s interrupted (%s)", post_id, type(exc).__name__)
        current = await session.get(ScheduledPostModel, post_id)
        if current and current.status == "publishing":
            current.status = "failed"
            current.error_message = "Publishing was interrupted. Check your channels before retrying."
            await session.commit()
    return True


async def execute_scheduled_post(session: Any, post: Any, accounts_by_platform: Dict[str, Any], *, automatic: bool = False) -> Dict[str, Any]:
    """Dispatch a scheduled post to its target connected platforms."""
    from ..utils.social_copy import merge_caption_and_hashtags

    full_caption = merge_caption_and_hashtags(post.caption or "", post.hashtags or "")

    results: Dict[str, Any] = {}
    any_success = False
    errors: List[str] = []
    deferred: Dict[str, PublishDeferred] = {}
    previous = post.publish_results if isinstance(post.publish_results, dict) else {}
    video_cache: Optional[bytes] = None

    try:
        source = await resolve_post_media(
            session, post.user_id, post.clip_id, post.video_url, post.platforms,
            auto_channel_id=(post.target_accounts or {}).get("youtube")
            if getattr(post, "auto_upload_grant", None) else None,
        )
    except ValueError as exc:
        post.status = "failed"
        post.error_message = str(exc)
        post.publish_results = {}
        await session.commit()
        return {}

    for platform in dict.fromkeys(post.platforms or []):
        acc = accounts_by_platform.get(platform)
        if not acc:
            results[platform] = {"status": "failed", "error": f"No connected {platform} account"}
            errors.append(f"{platform}: account not connected")
            continue
        try:
            expected = (post.target_accounts or {}).get(platform)
            if expected and expected != (acc.platform_account_id or acc.id):
                raise ValueError("The linked account changed. Create a new post for the new account.")
            if not acc.access_token:
                raise ValueError("Reconnect the account to enable publishing.")
            if automatic and not acc.auto_publish:
                raise ValueError("Auto-post is off. Enable it before scheduling.")
            if platform == "youtube":
                from ..database.models import YouTubeUploadApprovalModel
                from .youtube_approval import claim_approval

                approval = None
                if getattr(post, "youtube_approval_id", None):
                    approval = await session.get(YouTubeUploadApprovalModel, post.youtube_approval_id)
                if (approval is None or approval.user_id != post.user_id
                        or approval.clip_id != (post.clip_id or "")):
                    raise ValueError(
                        "Preview the clip and confirm the YouTube upload before publishing."
                    )
                # Single use: the approval is spent before the network call.
                if not await claim_approval(session, approval):
                    raise ValueError(
                        "This YouTube approval was already used. Preview the clip and confirm again."
                    )
                res = await publish_to_youtube(
                    acc,
                    source,
                    post.title,
                    full_caption,
                    privacy_status=getattr(post, "privacy_status", "public") or "public",
                    approval=approval,
                )
                results["youtube"] = res
                any_success = True
                await _log_youtube_upload(session, post, status=res["status"], result=res)
            elif platform == "instagram":
                res = await publish_to_instagram(acc, source, full_caption)
                results["instagram"] = res
                any_success = True
            elif platform in {"tiktok", "linkedin", "facebook"}:
                if video_cache is None:
                    video_cache = await _load_video_bytes(source)
                if platform == "tiktok":
                    res = await tiktok_connector.publish_video(
                        acc, video_cache, post.title, full_caption
                    )
                elif platform == "linkedin":
                    res = await linkedin_connector.publish_video(
                        acc, video_cache, post.title, full_caption
                    )
                else:
                    res = await facebook_connector.publish_video(
                        acc, video_cache, post.title, full_caption
                    )
                results[platform] = res
                any_success = True
            else:
                results[platform] = {"status": "failed", "error": f"Direct API publishing for {platform} not configured"}
                errors.append(f"{platform}: unsupported")
        except PublishDeferred as exc:
            if platform == "youtube":
                # The per-upload approval is spent before the network call, so a
                # retry needs a fresh preview + confirmation instead of running
                # unattended.
                message = f"{exc} Confirm this upload again from Clip Vault."
                results[platform] = {"status": "failed", "error": message}
                errors.append(f"{platform}: {message}")
                await _log_youtube_upload(session, post, status="failed", error=message)
                continue
            deferred[platform] = exc
            results[platform] = {"status": "failed", "error": str(exc)}
            errors.append(f"{platform}: {exc}")
        except Exception as exc:
            from .social_platforms.base import SocialPlatformError
            message = str(exc) if isinstance(exc, (ValueError, SocialPlatformError)) else "Upload interrupted. Check the platform before retrying."
            results[platform] = {"status": "failed", "error": message}
            errors.append(f"{platform}: {message}")
            if platform == "youtube":
                await _log_youtube_upload(session, post, status="failed", error=message)

    if deferred and not any_success and len(deferred) == len(errors):
        # Nothing went live and every failure is safe to retry: wait instead of failing.
        attempts = {p: int((previous.get(p) or {}).get("attempts") or 0) + 1 for p in deferred}
        if all(attempts[p] <= MAX_DEFERRALS.get(exc.reason, 3) for p, exc in deferred.items()):
            retry_at = max(exc.retry_at for exc in deferred.values())
            post.status = "queued"
            post.scheduled_at = retry_at
            post.publish_results = {
                p: {"status": "waiting", "error": str(exc), "reason": exc.reason,
                    "attempts": attempts[p], "retry_at": retry_at.replace(tzinfo=timezone.utc).isoformat()}
                for p, exc in deferred.items()
            }
            post.error_message = "; ".join(str(exc) for exc in deferred.values())
            post.updated_at = utc_now_naive()
            logger.warning("Publishing post %s deferred until %s (%s)", post.id, retry_at.isoformat(),
                           ",".join(exc.reason for exc in deferred.values()))
            await session.commit()
            return results
        for platform, exc in deferred.items():
            message = f"{exc} Automatic retries ran out. Use Publish now to try again."
            results[platform] = {"status": "failed", "error": message, "attempts": attempts[platform]}
        errors = [f"{p}: {results[p]['error']}" for p in deferred]

    if errors and not any_success:
        logger.warning("Publishing post %s failed: %s", getattr(post, "id", "?"), "; ".join(errors)[:500])
    post.publish_results = results
    post.error_message = "; ".join(errors) if errors else None
    if any_success and results.get("youtube", {}).get("status") == "scheduled":
        # Terminal for our worker. YouTube owns release, never upload twice.
        post.status = "youtube_scheduled"
        post.published_at = None
    elif any_success:
        post.status = "partial" if errors else "published"
        post.published_at = utc_now_naive()
    else:
        post.status = "failed"
    post.updated_at = utc_now_naive()
    await session.commit()
    return results


async def _log_youtube_upload(
    session: Any, post: Any, *, status: str, result: Optional[Dict[str, Any]] = None, error: Optional[str] = None
) -> None:
    """Store the upload decision in Postgres: user, clip, timestamp, outcome."""
    from ..database.models import AuditLogModel

    details = {
        "post_id": getattr(post, "id", None),
        "approval_id": getattr(post, "youtube_approval_id", None),
        "privacy_status": getattr(post, "privacy_status", None),
        "video_url": (result or {}).get("post_url"),
        "release_utc": post.youtube_publish_at.isoformat() if post.youtube_publish_at else None,
        "error": error,
    }
    session.add(AuditLogModel(
        actor_user_id=post.user_id,
        action=f"youtube.upload.{status}",
        resource_type="youtube_clip",
        resource_id=post.clip_id,
        status="success" if status in {"published", "scheduled"} else "failed",
        details=json.dumps({key: value for key, value in details.items() if value}),
    ))


async def _load_video_bytes(video_source: str) -> bytes:
    if not video_source:
        raise ValueError("A video URL or clip file is required to publish.")
    if video_source.startswith("https://"):
        # Pin the checked IP while retaining the original TLS and HTTP hostname.
        address = await public_media_host(video_source)
        url = httpx.URL(video_source)
        async with httpx.AsyncClient(timeout=60.0, trust_env=False) as client:
            resp = await client.get(url.copy_with(host=address), headers={"Host": url.host},
                                    extensions={"sni_hostname": url.host})
            if resp.status_code != 200 or resp.headers.get("content-type", "").startswith("text/"):
                raise ValueError(f"Could not download the video (HTTP {resp.status_code}). Use a direct MP4 link.")
            return resp.content
    local_path = _rendered_clip(video_source)
    if local_path:
        return await asyncio.to_thread(local_path.read_bytes)
    raise ValueError("Video source is neither an existing local file nor a valid HTTP(S) URL.")


def _extract_google_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        return data.get("error", {}).get("message") or resp.text[:200]
    except Exception:
        return resp.text[:200]


def _extract_meta_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        return data.get("error", {}).get("message") or resp.text[:200]
    except Exception:
        return resp.text[:200]


def build_google_oauth_url(state: str, redirect_uri: str) -> str:
    client_id, _ = _google_oauth_creds()
    if not client_id:
        raise ValueError("GOOGLE_CLIENT_ID is not configured on the server.")
    scopes = " ".join(YOUTUBE_SCOPES)
    return (
        "https://accounts.google.com/o/oauth2/v2/auth"
        f"?client_id={quote(client_id)}"
        f"&redirect_uri={quote(redirect_uri)}"
        "&response_type=code"
        f"&scope={quote(scopes)}"
        "&access_type=offline"
        "&prompt=consent"
        f"&state={quote(state)}"
    )


def build_meta_oauth_url(state: str, redirect_uri: str) -> str:
    app_id, _ = _meta_oauth_creds()
    if not app_id:
        raise ValueError("META_APP_ID is not configured on the server.")
    scopes = "instagram_basic,instagram_content_publish,instagram_manage_insights,pages_show_list"
    return (
        "https://www.facebook.com/v20.0/dialog/oauth"
        f"?client_id={quote(app_id)}"
        f"&redirect_uri={quote(redirect_uri)}"
        f"&scope={quote(scopes)}"
        "&response_type=code"
        f"&state={quote(state)}"
    )
