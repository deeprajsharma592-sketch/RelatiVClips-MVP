"""Founder-only platform overview endpoints."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..auth_utils import (
    create_access_token,
    create_admin_2fa_token,
    get_admin_2fa_cookie,
    hash_ip,
    set_admin_2fa_cookie,
    set_session_cookie,
    verify_admin_2fa_token,
    verify_password,
)
from ..database.models import (
    AdminPasskeyModel,
    AdminTwoFactorChallengeModel,
    AuditLogModel,
    CampaignClipModel,
    CampaignModel,
    ClipFeedbackEventModel,
    ClipModel,
    SessionModel,
    SupportMessageModel,
    TaskModel,
    UserModel,
)
from ..database import session as _db_session_module
from ..database.session import async_session, get_session
from ..routers.auth_router import get_current_user
from ..services import clip_diagnostics, edit_access, entitlements, faceless_voice
from ..services.email_service import OutgoingEmail, send_via_smtp, send_with_status
from ..utils.admin_access import is_admin_email, is_allowed_admin_identity
from ..utils.audit import record_audit_event
from ..store import intake

try:
    from ..pipeline.faceless.images import DEFAULT_IMAGE_MODEL as _DEFAULT_FACELESS_IMAGE_MODEL
except Exception:
    _DEFAULT_FACELESS_IMAGE_MODEL = "black-forest-labs/flux.2-klein-4b"

_DEFAULT_ASYNC_SESSION = async_session
JARVIS_ECONOMY_CUTOFF_ISO = "2027-01-01T00:00:00+05:30"

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


def _require_admin_identity(user: UserModel) -> None:
    if not is_allowed_admin_identity(user.email):
        raise HTTPException(status_code=403, detail="Admin access is restricted to authorized RelatiV founder accounts")
    if not user.is_admin and not is_admin_email(user.email):
        raise HTTPException(status_code=403, detail="Admin access is not enabled for this account")
    if not user.is_verified or not user.email_verified_at:
        raise HTTPException(status_code=403, detail="Verify this email before using the admin workspace")


async def require_admin(
    request: Request,
    user: UserModel = Depends(get_current_user),
) -> UserModel:
    """Require a live session, @relativclips.com identity, verified email, and 2FA."""
    _require_admin_identity(user)
    token = get_admin_2fa_cookie(request)
    if not verify_admin_2fa_token(token, user_id=user.id, email=user.email):
        raise HTTPException(status_code=403, detail="Admin 2FA verification required")
    return user


async def _count(session: AsyncSession, model, *conditions) -> int:
    query = select(func.count()).select_from(model)
    if conditions:
        query = query.where(*conditions)
    return int((await session.execute(query)).scalar_one() or 0)


@router.get("/overview")
async def admin_overview(
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Return durable platform aggregates and a small recent activity feed."""
    now = datetime.utcnow()
    day_ago = now - timedelta(hours=24)
    week_ago = now - timedelta(days=7)

    user_total = await _count(session, UserModel)
    user_active = await _count(session, UserModel, UserModel.is_active.is_(True))
    user_new_week = await _count(session, UserModel, UserModel.created_at >= week_ago)
    generated_total = await _count(session, ClipModel)
    generated_day = await _count(session, ClipModel, ClipModel.created_at >= day_ago)
    generated_week = await _count(session, ClipModel, ClipModel.created_at >= week_ago)
    tasks_total = await _count(session, TaskModel)
    task_failed = await _count(session, TaskModel, TaskModel.status == "failed")
    task_complete = await _count(session, TaskModel, TaskModel.status == "complete")
    campaigns_live = await _count(session, CampaignModel, CampaignModel.status == "live")
    marketplace_clips = await _count(session, CampaignClipModel)

    daily_result = await session.execute(
        select(func.date(ClipModel.created_at), func.count(ClipModel.id))
        .where(ClipModel.created_at >= week_ago)
        .group_by(func.date(ClipModel.created_at))
        .order_by(func.date(ClipModel.created_at))
    )
    daily_generated = [
        {"date": str(day), "count": int(count)} for day, count in daily_result.all()
    ]

    total_views = int((await session.execute(
        select(func.coalesce(func.sum(CampaignClipModel.views), 0))
    )).scalar_one() or 0)
    campaign_spend = int((await session.execute(
        select(func.coalesce(func.sum(CampaignModel.spent_cents), 0))
    )).scalar_one() or 0)

    active_now, queued_now = await _queue_counts(session, now)
    clip_count = (
        select(func.count(ClipModel.id))
        .where(ClipModel.task_id == TaskModel.task_id)
        .correlate(TaskModel)
        .scalar_subquery()
    )
    recent_result = await session.execute(
        select(TaskModel, clip_count).order_by(TaskModel.created_at.desc()).limit(8)
    )
    recent_tasks = []
    for task, saved_count in recent_result.all():
        kind = (task.job_kind or "").strip().lower()
        source_url = (task.url or "").lower()
        is_youtube = kind == "youtube" or (
            not kind and ("youtube.com" in source_url or "youtu.be" in source_url)
        )
        recent_tasks.append({
            "id": task.task_id,
            "source": "YouTube" if is_youtube else "Faceless" if kind == "faceless_story" else "Video job",
            "clips_saved": int(saved_count),
            "clips_requested": task.clips_requested,
            "status": task.status,
            "progress": task.progress,
            "attempts": int(task.attempts or 0),
            # Advisory per-slot codes only: the summary is re-sanitized here so a
            # legacy or hand-edited payload can never leak free text.
            "diagnostics": clip_diagnostics.summarize((task.job_payload or {}).get("diagnostics")),
            "created_at": _iso(task.created_at),
            "updated_at": _iso(task.updated_at),
            "error": (task.error or "")[:180] or None,
        })

    return {
        "generated_clips": {
            "all_time": generated_total,
            "last_24h": generated_day,
            "last_7d": generated_week,
        },
        "jobs": {
            "all_time": tasks_total,
            "completed": task_complete,
            "failed": task_failed,
            "success_rate": round(task_complete / max(task_complete + task_failed, 1) * 100, 1),
            "active_now": active_now,
            "queued_now": queued_now,
        },
        "accounts": {
            "all_time": user_total,
            "active": user_active,
            "new_last_7d": user_new_week,
        },
        "marketplace": {
            "live_campaigns": campaigns_live,
            "submitted_clips": marketplace_clips,
            "tracked_views": total_views,
            "campaign_spend_cents": campaign_spend,
        },
        "recent_jobs": recent_tasks,
        "daily_generated": daily_generated,
        "generated_at": now.isoformat() + "Z",
        "refresh_interval_seconds": 15,
    }


def _env_truthy(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def build_edit_ops_snapshot(
    now: datetime | None = None,
    job_counts: dict[str, int | bool] | None = None,
) -> dict:
    """Build a secret-free live snapshot of Edit & Faceless config, cutoff, pricing, and job telemetry."""
    if now is None:
        now_utc = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now_utc = now.replace(tzinfo=timezone.utc)
    else:
        now_utc = now.astimezone(timezone.utc)

    edit_beta_gate = bool(edit_access.beta_gate_enabled())
    beta_email_count = len(edit_access.beta_emails())
    edit_pro_enabled = bool(edit_access.pro_enabled())
    edit_public_launch = edit_access.public_launch_enabled()
    if edit_public_launch:
        remotion_skills_mode = "public_open"
    elif edit_beta_gate:
        remotion_skills_mode = "beta_allowlist_only"
    else:
        remotion_skills_mode = "gate_disabled_allowlist_skills"

    jarvislabs_configured = bool(
        os.getenv("JARVISLABS_API_KEY", "").strip()
        or os.getenv("EDIT_GO_API_KEY", "").strip()
        or os.getenv("EDIT_LLM_API_KEY", "").strip()
    )
    openrouter_configured = bool(os.getenv("OPENROUTER_API_KEY", "").strip())
    loq_image_bridge_configured = bool(os.getenv("LOQ_IMAGE_BASE_URL", "").strip())
    paid_tts_fallback_enabled = bool(faceless_voice._paid_tts_enabled())
    active_image_model = _DEFAULT_FACELESS_IMAGE_MODEL
    if loq_image_bridge_configured:
        image_routing = "loq_bridge"
    elif openrouter_configured:
        image_routing = "openrouter"
    else:
        image_routing = "unconfigured"
    offline_mode = _env_truthy("RELATIV_EDIT_OFFLINE")

    cutoff_dt = datetime.fromisoformat(JARVIS_ECONOMY_CUTOFF_ISO)
    delta_hours = (cutoff_dt - now_utc).total_seconds() / 3600.0
    hours_remaining = round(max(0.0, delta_hours), 2)
    expired = delta_hours <= 0
    warning = delta_hours < 48.0
    jobs: dict[str, int | bool] = {
        "edit_total": 0,
        "edit_last_7d": 0,
        "faceless_total": 0,
        "faceless_last_7d": 0,
        "db_available": False,
    }
    if job_counts:
        jobs.update(job_counts)

    return {
        "launch_gate": {
            "edit_beta_gate": edit_beta_gate,
            "faceless_jobs_private": edit_beta_gate or edit_access.faceless_gate_enabled(),
            "beta_email_count": beta_email_count,
            "edit_pro_enabled": edit_pro_enabled,
            "edit_public_launch": edit_public_launch,
            "remotion_skills_mode": remotion_skills_mode,
            "default_tier": edit_access.default_tier(),
        },
        "faceless_readiness": {
            "jarvislabs_configured": jarvislabs_configured,
            "openrouter_configured": openrouter_configured,
            "loq_image_bridge_configured": loq_image_bridge_configured,
            "paid_tts_fallback_enabled": paid_tts_fallback_enabled,
            "active_image_model": active_image_model,
            "image_routing": image_routing,
            "offline_mode": offline_mode,
        },
        "jarvis_cutoff": {
            "cutoff_iso": JARVIS_ECONOMY_CUTOFF_ISO,
            "hours_remaining": hours_remaining,
            "expired": expired,
            "warning": warning,
            "override_set": False,  # The Economy controller uses a fixed expiry.
        },
        "pricing": {
            "plans": dict(entitlements.PLAN_CATALOG),
            "packs": dict(getattr(entitlements, "CREDIT_PACK_CATALOG", {})),
            "faceless_credits": dict(getattr(entitlements, "FACELESS_CREDITS_CATALOG", {})),
            "faceless_monthly_klein_cap": dict(
                getattr(
                    entitlements,
                    "FACELESS_MONTHLY_KLEIN_CAP",
                    {"go": 35, "pro": 80, "max": 160},
                )
            ),
        },
        "jobs": jobs,
        "generated_at": now_utc.replace(tzinfo=None).isoformat() + "Z",
    }


@router.get("/edit-ops")
async def admin_edit_ops(
    _admin: UserModel = Depends(require_admin),
) -> dict:
    """Return live RelatiV Edit & Faceless operational readiness, gates, and job counts."""
    now_utc = datetime.now(timezone.utc)
    now_naive = now_utc.replace(tzinfo=None)
    week_ago = now_naive - timedelta(days=7)

    job_counts: dict[str, int | bool] = {
        "edit_total": 0,
        "edit_last_7d": 0,
        "faceless_total": 0,
        "faceless_last_7d": 0,
        "db_available": False,
    }
    session_factory = (
        async_session
        if async_session is not _DEFAULT_ASYNC_SESSION
        else _db_session_module.async_session
    )
    try:
        async with session_factory() as session:
            edit_total = await _count(session, TaskModel, TaskModel.job_kind == "edit")
            edit_last_7d = await _count(
                session,
                TaskModel,
                TaskModel.job_kind == "edit",
                TaskModel.created_at >= week_ago,
            )
            faceless_total = await _count(session, TaskModel, TaskModel.job_kind.in_(("faceless_story", "faceless")))
            faceless_last_7d = await _count(
                session,
                TaskModel,
                TaskModel.job_kind.in_(("faceless_story", "faceless")),
                TaskModel.created_at >= week_ago,
            )
        job_counts = {
            "edit_total": edit_total,
            "edit_last_7d": edit_last_7d,
            "faceless_total": faceless_total,
            "faceless_last_7d": faceless_last_7d,
            "db_available": True,
        }
    except Exception:
        pass

    return build_edit_ops_snapshot(now=now_utc, job_counts=job_counts)


def _iso(value):
    """DB timestamps are UTC but naive; tag them so the browser stops reading them as local."""
    if not value or not hasattr(value, "isoformat"):
        return value
    text = value.isoformat()
    return text + "Z" if value.tzinfo is None else text


async def _queue_counts(session: AsyncSession, now: datetime | None = None) -> tuple[int, int]:
    """Count the durable Postgres queue, not the retired process-local one."""
    now = now or datetime.utcnow()
    active = await session.scalar(
        select(func.count()).select_from(TaskModel).where(
            TaskModel.status == "processing", TaskModel.lease_until > now
        )
    )
    waiting = await session.scalar(
        select(func.count()).select_from(TaskModel).where(
            or_(
                TaskModel.status == "queued",
                and_(TaskModel.status == "processing",
                     or_(TaskModel.lease_until.is_(None), TaskModel.lease_until <= now)),
            )
        )
    )
    return int(active or 0), int(waiting or 0)


@router.get("/records")
async def admin_records(
    collection: str = Query(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    q: str = Query("", max_length=120),
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Browse paginated platform records. Sensitive auth material is never selected."""
    allowed = {
        "users", "jobs", "clips", "campaigns", "submissions",
        "applications", "brand_contacts", "quotes", "support_messages", "system", "audit_logs",
        "clip_failures", "clip_ratings",
    }
    if collection not in allowed:
        raise HTTPException(status_code=400, detail="Unknown admin collection")

    offset = (page - 1) * page_size
    needle = q.strip()
    rows: list[dict]
    total: int

    if collection == "users":
        query = select(UserModel).options(
            selectinload(UserModel.creator_profile),
            selectinload(UserModel.brand_profile),
            selectinload(UserModel.clipper_profile),
        )
        count_query = select(func.count()).select_from(UserModel)
        if needle:
            filt = or_(UserModel.email.ilike(f"%{needle}%"), UserModel.name.ilike(f"%{needle}%"), UserModel.role.ilike(f"%{needle}%"))
            query, count_query = query.where(filt), count_query.where(filt)
        total = int((await session.execute(count_query)).scalar_one() or 0)
        items = (await session.execute(query.order_by(UserModel.created_at.desc()).offset(offset).limit(page_size))).scalars().all()
        rows = []
        for u in items:
            profile_row = u.creator_profile or u.brand_profile or u.clipper_profile
            profile = {}
            if profile_row is not None:
                for column in profile_row.__table__.columns:
                    if column.name in {"user_id", "stripe_customer_id", "stripe_subscription_id", "payout_handle"}:
                        continue
                    profile[f"profile_{column.name}"] = _iso(getattr(profile_row, column.name))
            rows.append({"id": u.id, "email": u.email, "name": u.name, "role": u.role, "active": u.is_active, "verified": u.is_verified, "created_at": _iso(u.created_at), "last_login_at": _iso(u.last_login_at), **profile})
    elif collection == "jobs":
        # Join UserModel to get who submitted each job
        query = select(TaskModel, UserModel.email, UserModel.name).outerjoin(
            UserModel, TaskModel.user_id == UserModel.id
        )
        count_query = select(func.count()).select_from(TaskModel)
        if needle:
            filt = or_(
                TaskModel.task_id.ilike(f"%{needle}%"),
                TaskModel.url.ilike(f"%{needle}%"),
                TaskModel.status.ilike(f"%{needle}%"),
                TaskModel.error.ilike(f"%{needle}%"),
                UserModel.email.ilike(f"%{needle}%"),
            )
            query, count_query = query.where(filt), count_query.where(filt)
        total = int((await session.execute(count_query)).scalar_one() or 0)
        # Fetch anon-sequence offset: how many anon tasks exist before this page
        anon_offset_result = await session.execute(
            select(func.count()).select_from(TaskModel).where(
                TaskModel.user_id.is_(None)
            ).where(TaskModel.created_at > (
                # created_at of earliest task on this page — subquery to get the cutoff
                select(TaskModel.created_at)
                .order_by(TaskModel.created_at.desc())
                .offset(offset)
                .limit(1)
                .scalar_subquery()
            ))
        )
        anon_global_offset = int(anon_offset_result.scalar_one() or 0)

        items = (await session.execute(
            query.order_by(TaskModel.created_at.desc()).offset(offset).limit(page_size)
        )).all()

        # Build rows with user label and time-gap-to-previous-clip-by-same-user
        # Track last seen created_at per user key to compute gap
        last_seen: dict[str, datetime] = {}
        anon_local_counter = 0
        rows = []
        for t, email, uname in items:
            if email:
                user_label = email
                user_key = email
            else:
                anon_local_counter += 1
                seq = anon_global_offset + anon_local_counter
                # Derive a hint from the URL slug for the first clip label
                url_hint = (t.url or "").rstrip("/").split("/")[-1][:12] or "clip"
                user_label = f"NoLogin-{seq:02d}/{url_hint}"
                user_key = f"__anon_{seq}"

            # Time gap since previous clip by this user key (in minutes)
            if t.created_at and user_key in last_seen:
                gap_s = abs((last_seen[user_key] - t.created_at).total_seconds())
                gap_label = f"{int(gap_s // 60)}m {int(gap_s % 60)}s"
            else:
                gap_label = "—"
            if t.created_at:
                last_seen[user_key] = t.created_at

            rows.append({
                "task_id": t.task_id[:8],
                "user": user_label,
                "source_url": (t.url or "")[:70],
                "status": t.status,
                "progress": f"{t.progress}%",
                "step": t.step_name or t.current_step or "—",
                "gap_since_prev_clip": gap_label,
                "error": t.error or "—",
                "started_at": _iso(t.created_at),
                "updated_at": _iso(t.updated_at),
            })
    elif collection == "clips":
        query = select(ClipModel)
        count_query = select(func.count()).select_from(ClipModel)
        if needle:
            filt = or_(ClipModel.clip_id.ilike(f"%{needle}%"), ClipModel.task_id.ilike(f"%{needle}%"), ClipModel.viral_title.ilike(f"%{needle}%"), ClipModel.caption.ilike(f"%{needle}%"))
            query, count_query = query.where(filt), count_query.where(filt)
        total = int((await session.execute(count_query)).scalar_one() or 0)
        items = (await session.execute(query.order_by(ClipModel.created_at.desc()).offset(offset).limit(page_size))).scalars().all()
        rows = [{"clip_id": c.clip_id, "task_id": c.task_id, "title": c.viral_title, "caption": c.caption, "duration_s": c.duration_s, "file_size_mb": c.file_size_mb, "story_score": c.story_score, "created_at": _iso(c.created_at)} for c in items]
    elif collection == "campaigns":
        query = select(CampaignModel, UserModel.email, UserModel.name).join(UserModel, CampaignModel.brand_user_id == UserModel.id)
        count_query = select(func.count()).select_from(CampaignModel).join(UserModel, CampaignModel.brand_user_id == UserModel.id)
        if needle:
            filt = or_(CampaignModel.name.ilike(f"%{needle}%"), CampaignModel.status.ilike(f"%{needle}%"), CampaignModel.vertical.ilike(f"%{needle}%"), UserModel.email.ilike(f"%{needle}%"), UserModel.name.ilike(f"%{needle}%"))
            query, count_query = query.where(filt), count_query.where(filt)
        total = int((await session.execute(count_query)).scalar_one() or 0)
        items = (await session.execute(query.order_by(CampaignModel.created_at.desc()).offset(offset).limit(page_size))).all()
        rows = [{"id": c.id, "brand_user_id": c.brand_user_id, "brand_email": email, "brand_name": name, "name": c.name, "status": c.status, "budget_cents": c.budget_cents, "spent_cents": c.spent_cents, "slots_total": c.slots_total, "slots_filled": c.slots_filled, "created_at": _iso(c.created_at)} for c, email, name in items]
    elif collection == "submissions":
        query = select(CampaignClipModel, CampaignModel.name, UserModel.email).join(CampaignModel, CampaignClipModel.campaign_id == CampaignModel.id).join(UserModel, CampaignClipModel.clipper_user_id == UserModel.id)
        count_query = select(func.count()).select_from(CampaignClipModel).join(CampaignModel, CampaignClipModel.campaign_id == CampaignModel.id).join(UserModel, CampaignClipModel.clipper_user_id == UserModel.id)
        if needle:
            filt = or_(CampaignClipModel.title.ilike(f"%{needle}%"), CampaignClipModel.status.ilike(f"%{needle}%"), CampaignClipModel.platform.ilike(f"%{needle}%"), CampaignClipModel.clipper_user_id.ilike(f"%{needle}%"), CampaignModel.name.ilike(f"%{needle}%"), UserModel.email.ilike(f"%{needle}%"))
            query, count_query = query.where(filt), count_query.where(filt)
        total = int((await session.execute(count_query)).scalar_one() or 0)
        items = (await session.execute(query.order_by(CampaignClipModel.submitted_at.desc()).offset(offset).limit(page_size))).all()
        rows = [{"id": c.id, "campaign_id": c.campaign_id, "campaign_name": campaign_name, "clipper_user_id": c.clipper_user_id, "clipper_email": email, "title": c.title, "platform": c.platform, "status": c.status, "views": c.views, "earnings_cents": c.earnings_cents, "submitted_at": _iso(c.submitted_at), "verified_at": _iso(c.verified_at), "paid_at": _iso(c.paid_at)} for c, campaign_name, email in items]
    elif collection == "audit_logs":
        query = select(AuditLogModel)
        count_query = select(func.count()).select_from(AuditLogModel)
        if needle:
            filt = or_(
                AuditLogModel.action.ilike(f"%{needle}%"),
                AuditLogModel.actor_email.ilike(f"%{needle}%"),
                AuditLogModel.resource_type.ilike(f"%{needle}%"),
                AuditLogModel.resource_id.ilike(f"%{needle}%"),
                AuditLogModel.status.ilike(f"%{needle}%"),
                AuditLogModel.details.ilike(f"%{needle}%"),
            )
            query, count_query = query.where(filt), count_query.where(filt)
        total = int((await session.execute(count_query)).scalar_one() or 0)
        items = (
            await session.execute(
                query.order_by(AuditLogModel.created_at.desc()).offset(offset).limit(page_size)
            )
        ).scalars().all()
        rows = [
            {
                "id": row.id,
                "created_at": _iso(row.created_at),
                "actor_email": row.actor_email,
                "action": row.action,
                "resource_type": row.resource_type,
                "resource_id": row.resource_id,
                "status": row.status,
                "ip_address": row.ip_address,
                "details": row.details,
            }
            for row in items
        ]
    elif collection == "system":
        from ..llm import cost_control
        from ..llm.chain import chain_status
        try:
            cost = cost_control.cost_status()
        except Exception as exc:
            cost = {"error": str(exc)}
        try:
            llm = chain_status()
        except Exception as exc:
            llm = {"error": str(exc)}
        try:
            from ..utils.vram_manager import get_vram_usage
            vram = get_vram_usage()
        except Exception as exc:
            vram = {"available": False, "error": str(exc)}
        active_now, queued_now = await _queue_counts(session)
        rows = [
            {"subsystem": "LLM routing", "status": llm.get("mode", "unknown"), "details": ", ".join(llm.get("providers_configured", [])) or "No providers configured"},
            {"subsystem": "LLM spend today", "status": f"${cost.get('spent_today_usd', 0):.4f}", "details": f"${cost.get('remaining_today_usd', 0):.4f} of ${cost.get('daily_budget_usd', 0):.2f} remaining · resets with backend process"},
            {"subsystem": "LLM calls", "status": str(cost.get("calls_today", 0)), "details": f"{cost.get('input_tokens_today', 0)} input / {cost.get('output_tokens_today', 0)} output tokens; {cost.get('calls_skipped_smart', 0)} smart skips"},
            {"subsystem": "Circuit breakers", "status": "; ".join(f"{name}: {'open' if item.get('open') else 'closed'}" for name, item in llm.get("circuit_breakers", {}).items()) or "No breakers" , "details": "Provider failure protection"},
            {"subsystem": "GPU / VRAM", "status": str(vram.get("status", "available" if vram.get("available", True) else "unavailable")), "details": str(vram)},
            {"subsystem": "Task worker", "status": "online", "details": f"{active_now} active · {queued_now} queued · durable Postgres pool"},
        ]
        if needle:
            rows = [row for row in rows if needle.casefold() in str(row).casefold()]
        total = len(rows)
        rows = rows[offset:offset + page_size]
    elif collection == "clip_failures":
        # Failed pipeline jobs with full error detail and step info
        query = select(TaskModel, UserModel.email).outerjoin(
            UserModel, TaskModel.user_id == UserModel.id
        ).where(TaskModel.status == "failed")
        count_query = select(func.count()).select_from(TaskModel).where(TaskModel.status == "failed")
        if needle:
            filt = or_(
                TaskModel.task_id.ilike(f"%{needle}%"),
                TaskModel.url.ilike(f"%{needle}%"),
                TaskModel.error.ilike(f"%{needle}%"),
                TaskModel.step_name.ilike(f"%{needle}%"),
                TaskModel.current_step.ilike(f"%{needle}%"),
                UserModel.email.ilike(f"%{needle}%"),
            )
            query, count_query = query.where(filt), count_query.where(filt)
        total = int((await session.execute(count_query)).scalar_one() or 0)
        items = (await session.execute(
            query.order_by(TaskModel.updated_at.desc()).offset(offset).limit(page_size)
        )).all()

        anon_fail_counter = offset  # give anon users a global offset position
        rows = []
        for t, email in items:
            if email:
                user_label = email
            else:
                anon_fail_counter += 1
                url_hint = (t.url or "").rstrip("/").split("/")[-1][:12] or "clip"
                user_label = f"NoLogin-{anon_fail_counter:02d}/{url_hint}"
            rows.append({
                "task_id": t.task_id[:8],
                "user": user_label,
                "source_url": (t.url or "")[:80],
                "failed_at_step": t.step_name or t.current_step or "—",
                "progress_pct": f"{t.progress}%",
                "failure_reason": t.error or "—",
                "started_at": _iso(t.created_at),
                "failed_at": _iso(t.updated_at),
            })
    elif collection == "clip_ratings":
        # User quality feedback on generated clips
        query = select(ClipFeedbackEventModel, UserModel.email).outerjoin(
            UserModel, ClipFeedbackEventModel.user_id == UserModel.id
        )
        count_query = select(func.count()).select_from(ClipFeedbackEventModel)
        if needle:
            filt = or_(
                ClipFeedbackEventModel.clip_id.ilike(f"%{needle}%"),
                ClipFeedbackEventModel.event_type.ilike(f"%{needle}%"),
                ClipFeedbackEventModel.reason_other_text.ilike(f"%{needle}%"),
            )
            query, count_query = query.where(filt), count_query.where(filt)
        total = int((await session.execute(count_query)).scalar_one() or 0)
        items = (await session.execute(
            query.order_by(ClipFeedbackEventModel.created_at.desc()).offset(offset).limit(page_size)
        )).all()
        rows = [
            {
                "clip_id": f.clip_id[:8],
                "user_email": email or "—",
                "rating": "👍 Good" if f.event_type == "like" else "👎 Bad" if f.event_type == "dislike" else f.event_type,
                "points": f.points,
                "reason_codes": ", ".join(f.reason_codes) if f.reason_codes else "—",
                "user_comment": f.reason_other_text or "—",
                "model_version": f.model_version,
                "rated_at": _iso(f.created_at),
            }
            for f, email in items
        ]
    elif collection == "support_messages":
        merged: dict[str, dict] = {}
        try:
            db_items = (
                await session.execute(
                    select(SupportMessageModel)
                    .order_by(SupportMessageModel.created_at.desc())
                    .limit(10000)
                )
            ).scalars().all()
        except Exception:
            db_items = []
        for item in db_items:
            merged[item.id] = {
                "id": item.id,
                "email": item.email,
                "subject": item.subject,
                "message": item.message,
                "ip": item.ip,
                "email_sent": item.email_sent,
                "email_provider": item.email_provider,
                "submitted_at": item.submitted_at or _iso(item.created_at),
            }
        for row in intake.list_support_messages(10000):
            row_id = str(row.get("id") or "")
            if row_id:
                merged[row_id] = dict(row)
        source = sorted(
            merged.values(),
            key=lambda row: str(row.get("submitted_at") or ""),
            reverse=True,
        )
        if needle:
            source = [row for row in source if needle.casefold() in str(row).casefold()]
        total = len(source)
        rows = source[offset:offset + page_size]
    else:
        source = {
            "applications": intake.list_clipper_applications(10000),
            "brand_contacts": intake.list_brand_contacts(10000),
            "quotes": intake.list_campaign_quotes(10000),
        }[collection]
        if needle:
            source = [row for row in source if needle.casefold() in str(row).casefold()]
        total = len(source)
        rows = source[offset:offset + page_size]

    return {"collection": collection, "records": rows, "total": total, "page": page, "page_size": page_size}


class SmtpTestRequest(BaseModel):
    to: str = Field(default="deepraj@relativclips.com", min_length=3, max_length=320)


@router.post("/smtp-test")
async def admin_smtp_test(
    request: Request,
    body: SmtpTestRequest = SmtpTestRequest(),
    admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Send an explicit SMTP test email and record the attempt in audit_logs."""
    to_email = body.to.strip() or "deepraj@relativclips.com"
    now_iso = datetime.utcnow().isoformat() + "Z"
    ok, detail = await send_via_smtp(
        OutgoingEmail(
            to=to_email,
            subject="RelatiV SMTP Test",
            html=(
                "<div style='font-family:sans-serif;padding:20px;background:#111318;color:#fff;border-radius:12px;'>"
                "<h2 style='color:#FFCC00;margin-top:0;'>RelatiV SMTP Test</h2>"
                f"<p>This is a live SMTP delivery test triggered by <strong>{admin.email}</strong>.</p>"
                f"<p style='color:#9AA2B1;font-size:12px;'>Timestamp: {now_iso}</p>"
                "</div>"
            ),
            text=f"RelatiV SMTP Test triggered by {admin.email} at {now_iso}.",
        )
    )
    ip = request.client.host if request.client else None
    await record_audit_event(
        session,
        action="admin.smtp_test",
        actor_user_id=admin.id,
        actor_email=admin.email,
        resource_type="email",
        resource_id=to_email,
        status="success" if ok else "failure",
        ip_address=ip,
        details={"detail": detail},
    )
    if not ok:
        raise HTTPException(status_code=502, detail=f"SMTP test failed: {detail}")
    return {"ok": True, "to": to_email, "detail": detail}


def _hash_2fa_code(challenge_id: str, code: str) -> str:
    return hashlib.sha256(f"{challenge_id}:{code.strip()}".encode("utf-8")).hexdigest()


@router.post("/2fa/challenge")
async def request_admin_2fa_challenge(
    request: Request,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Send a 6-digit 2FA token to the admin's @relativclips.com email."""
    ip = request.client.host if request.client else None
    try:
        _require_admin_identity(user)
    except HTTPException as exc:
        await record_audit_event(
            session,
            action="admin.2fa_denied",
            actor_user_id=user.id,
            actor_email=user.email,
            resource_type="admin_2fa",
            status="failure",
            ip_address=ip,
            details={"reason": exc.detail},
        )
        raise

    challenge_id = secrets.token_urlsafe(24)
    code = f"{secrets.randbelow(1_000_000):06d}"
    now = datetime.utcnow()
    expires_at = now + timedelta(minutes=10)

    session.add(
        AdminTwoFactorChallengeModel(
            id=challenge_id,
            user_id=user.id,
            email=user.email.lower(),
            code_hash=_hash_2fa_code(challenge_id, code),
            attempts=0,
            expires_at=expires_at,
            created_at=now,
        )
    )
    await session.commit()

    email_msg = OutgoingEmail(
        to=user.email,
        subject="RelatiV Control Room — Your 2FA Code",
        html=(
            "<div style='font-family:sans-serif;padding:24px;background:#111318;color:#fff;border-radius:12px;'>"
            "<h2 style='color:#FFCC00;margin-top:0;'>Admin Verification Code</h2>"
            "<p>Enter this 6-digit code to finish signing in to the RelatiV Control Room:</p>"
            f"<div style='font-size:32px;font-weight:800;letter-spacing:6px;color:#FFCC00;margin:16px 0;'>{code}</div>"
            "<p style='color:#9AA2B1;font-size:12px;'>Expires in 10 minutes. If you did not request this, secure your account.</p>"
            "</div>"
        ),
        text=f"Your RelatiV Control Room 2FA code is: {code} (expires in 10 minutes).",
    )
    sent, backend_name, detail = await send_with_status(email_msg)

    await record_audit_event(
        session,
        action="admin.2fa_requested",
        actor_user_id=user.id,
        actor_email=user.email,
        resource_type="admin_2fa",
        resource_id=challenge_id,
        status="success" if sent else "failure",
        ip_address=ip,
        details={"backend": backend_name, "detail": detail},
    )
    if not sent:
        raise HTTPException(
            status_code=502,
            detail=f"Could not deliver 2FA verification email ({backend_name}): {detail}",
        )

    return {"ok": True, "challenge_id": challenge_id, "expires_in_seconds": 600}


class AdminTwoFactorVerifyRequest(BaseModel):
    challenge_id: str = Field(..., min_length=8, max_length=128)
    code: str = Field(..., min_length=6, max_length=12)


@router.post("/2fa/verify")
async def verify_admin_2fa_challenge(
    body: AdminTwoFactorVerifyRequest,
    request: Request,
    response: Response,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Verify the emailed 6-digit 2FA token and issue the HttpOnly admin 2FA cookie."""
    _require_admin_identity(user)

    challenge = (
        await session.execute(
            select(AdminTwoFactorChallengeModel).where(
                AdminTwoFactorChallengeModel.id == body.challenge_id,
                AdminTwoFactorChallengeModel.user_id == user.id,
            )
        )
    ).scalar_one_or_none()

    ip = request.client.host if request.client else None
    now = datetime.utcnow()
    if not challenge or challenge.consumed_at is not None or challenge.expires_at < now:
        await record_audit_event(
            session,
            action="admin.2fa_failed",
            actor_user_id=user.id,
            actor_email=user.email,
            resource_type="admin_2fa",
            resource_id=body.challenge_id,
            status="failure",
            ip_address=ip,
            details={"reason": "expired_or_missing"},
        )
        raise HTTPException(status_code=401, detail="Verification code expired or invalid")

    if challenge.attempts >= 5:
        raise HTTPException(status_code=429, detail="Too many failed verification attempts. Request a new code.")

    expected = challenge.code_hash
    actual = _hash_2fa_code(challenge.id, body.code)
    if not hmac.compare_digest(expected, actual):
        challenge.attempts += 1
        await session.commit()
        await record_audit_event(
            session,
            action="admin.2fa_failed",
            actor_user_id=user.id,
            actor_email=user.email,
            resource_type="admin_2fa",
            resource_id=challenge.id,
            status="failure",
            ip_address=ip,
            details={"attempts": challenge.attempts},
        )
        raise HTTPException(status_code=401, detail="Invalid verification code")

    challenge.consumed_at = now
    await session.commit()

    token = create_admin_2fa_token(user_id=user.id, email=user.email)
    set_admin_2fa_cookie(response, token)
    await record_audit_event(
        session,
        action="admin.2fa_verified",
        actor_user_id=user.id,
        actor_email=user.email,
        resource_type="admin_2fa",
        resource_id=challenge.id,
        status="success",
        ip_address=ip,
    )
    return {"ok": True}


class AdminRecoveryRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    password: str = Field(..., min_length=8, max_length=128)


_recovery_attempts: dict[str, list[float]] = {}


def _check_recovery_rate_limit(key: str) -> None:
    now = datetime.utcnow().timestamp()
    cutoff = now - 15 * 60
    history = [stamp for stamp in _recovery_attempts.get(key, []) if stamp > cutoff]
    if len(history) >= 5:
        raise HTTPException(status_code=429, detail="Too many recovery attempts. Wait 15 minutes and try again.")
    history.append(now)
    _recovery_attempts[key] = history


@router.post("/recovery/start")
async def admin_recovery_start(
    body: AdminRecoveryRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Password fallback for Touch ID lockouts.

    Verifies the founder password and issues a short-lived, server-marked
    session cookie. The caller must still complete the emailed 6-digit code
    before ``require_admin`` grants access.
    """
    ip = request.client.host if request.client else "unknown"
    _check_recovery_rate_limit(f"{body.email.strip().lower()}:{ip}")

    try:
        user = await _resolve_admin_from_credentials(session, body.email, body.password)
    except HTTPException as exc:
        await record_audit_event(
            session,
            action="admin.recovery_denied",
            actor_email=body.email.strip().lower(),
            resource_type="admin_recovery",
            status="failure",
            ip_address=request.client.host if request.client else None,
            details={"reason": str(exc.detail)[:200]},
        )
        raise

    now = datetime.utcnow()
    token, jti, expires = create_access_token(
        user_id=user.id,
        role=user.role,
        email=user.email,
        ttl_days=1,
        auth_method="admin_recovery",
    )
    session.add(
        SessionModel(
            id=secrets.token_urlsafe(32),
            user_id=user.id,
            jwt_jti=jti,
            user_agent=request.headers.get("user-agent", "")[:500],
            ip_hash=hash_ip(ip),
            created_at=now,
            expires_at=expires,
        )
    )
    await session.commit()
    set_session_cookie(response, token, ttl_days=1)
    await record_audit_event(
        session,
        action="admin.recovery_started",
        actor_user_id=user.id,
        actor_email=user.email,
        resource_type="admin_recovery",
        status="success",
        ip_address=request.client.host if request.client else None,
    )
    return {"ok": True, "email": user.email, "next": "email_code"}


# ─────────────────────────────────────────────────────────────────────────────
# Admin Passkeys (WebAuthn / Touch ID) — Passwordless & Email-free Login
# ─────────────────────────────────────────────────────────────────────────────

def _request_host(request: Request) -> str:
    forwarded = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "")
    host = forwarded.split(",", 1)[0].strip().lower()
    return host.split(":", 1)[0]


def _current_rp_id(request: Request) -> str:
    """Pick a WebAuthn RP ID that matches the host serving this request.

    Passkeys are origin-bound. Returning ``relativclips.com`` while the admin
    console is open on localhost or a preview URL makes the browser reject the
    ceremony before Touch ID can complete.
    """
    host = _request_host(request)
    if not host:
        return "relativclips.com"
    if host == "relativclips.com" or host.endswith(".relativclips.com"):
        return "relativclips.com"
    return host


def _allowed_rp_ids(request: Request) -> list[str]:
    rp_id = _current_rp_id(request)
    host = _request_host(request)
    return list(dict.fromkeys([rp_id, host])) if host else [rp_id]


class PasskeyRegisterOptionsRequest(BaseModel):
    email: Optional[str] = None
    password: Optional[str] = None
    label: Optional[str] = None


class PasskeyRegisterVerifyRequest(BaseModel):
    challenge_id: str
    credential_id: str
    public_key_spki: str
    client_data_json: str
    authenticator_data: str
    label: Optional[str] = None


class PasskeyLoginVerifyRequest(BaseModel):
    challenge_id: str
    credential_id: str
    client_data_json: str
    authenticator_data: str
    signature: str


@router.get("/passkey/status")
async def admin_passkey_status(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Return whether a passkey is registered for the current admin host."""
    rp_id = _current_rp_id(request)
    count = await _count(session, AdminPasskeyModel, AdminPasskeyModel.rp_id == rp_id)
    total = await _count(session, AdminPasskeyModel)
    return {"configured": count > 0, "count": count, "total": total, "rp_id": rp_id}


async def _resolve_admin_from_credentials(
    session: AsyncSession,
    email: str,
    password: str,
) -> UserModel:
    """Verify a founder password and return the linked admin user.

    Supabase Auth is authoritative when configured; otherwise the local
    bcrypt hash is used. The account must still pass the server-side admin
    allowlist and email-verification checks.
    """
    clean_email = email.strip().lower()
    if not is_allowed_admin_identity(clean_email):
        raise HTTPException(status_code=403, detail="Admin access is restricted to authorized RelatiV founder accounts")

    from ..services.supabase_auth import is_supabase_auth_configured, verify_supabase_password

    if is_supabase_auth_configured():
        identity = await verify_supabase_password(clean_email, password)
        auth_user_id = str(identity["id"])
        confirmed_at = identity.get("email_confirmed_at") or identity.get("confirmed_at")
        candidate = (
            await session.execute(select(UserModel).where(UserModel.auth_user_id == auth_user_id))
        ).scalar_one_or_none()
        if candidate is None:
            candidate = (
                await session.execute(select(UserModel).where(func.lower(UserModel.email) == clean_email))
            ).scalar_one_or_none()
        if candidate is None:
            candidate = UserModel(
                id=auth_user_id,
                auth_user_id=auth_user_id,
                email=clean_email,
                hashed_password=None,
                role="creator",
                name=str((identity.get("user_metadata") or {}).get("name") or clean_email.split("@")[0]),
                is_active=True,
                is_verified=bool(confirmed_at),
                is_admin=is_admin_email(clean_email),
                created_at=datetime.utcnow(),
                email_verified_at=datetime.utcnow() if confirmed_at else None,
            )
            session.add(candidate)
            await session.flush()
        elif not candidate.auth_user_id:
            candidate.auth_user_id = auth_user_id
        if not candidate.is_admin and is_admin_email(clean_email):
            candidate.is_admin = True
    else:
        candidate = (
            await session.execute(select(UserModel).where(func.lower(UserModel.email) == clean_email))
        ).scalar_one_or_none()
        if not candidate or not candidate.hashed_password or not verify_password(password, candidate.hashed_password):
            raise HTTPException(status_code=401, detail="Invalid email or password.")

    _require_admin_identity(candidate)
    return candidate


@router.post("/passkey/register/options")
async def admin_passkey_register_options(
    request: Request,
    body: Optional[PasskeyRegisterOptionsRequest] = None,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Issue a WebAuthn creation challenge to bind a Mac Touch ID / hardware passkey."""
    from ..utils.webauthn import b64url_encode

    rp_id = _current_rp_id(request)
    existing_count = await _count(
        session, AdminPasskeyModel, AdminPasskeyModel.rp_id == rp_id
    )
    user: Optional[UserModel] = None

    # Allow already-authenticated admin (with valid 2FA/passkey cookie) OR first-time setup via credentials.
    # Only treat missing-session 401 as unauthenticated; propagate 403/503 errors directly.
    current: Optional[UserModel] = None
    try:
        current = await get_current_user(request, session=session)
    except HTTPException as exc:
        if exc.status_code != 401:
            raise
        current = None

    if current is not None:
        _require_admin_identity(current)
        if existing_count == 0 or verify_admin_2fa_token(get_admin_2fa_cookie(request), user_id=current.id, email=current.email):
            user = current

    if user is None:
        if existing_count > 0:
            raise HTTPException(status_code=403, detail="Sign in with your existing passkey to register another one.")
        if not body or not body.email or not body.password:
            raise HTTPException(status_code=401, detail="Enter your founder credentials once to bind your passkey.")
        user = await _resolve_admin_from_credentials(session, body.email, body.password)

    challenge_bytes = secrets.token_bytes(32)
    challenge_b64 = b64url_encode(challenge_bytes)
    challenge_id = secrets.token_urlsafe(24)
    now = datetime.utcnow()

    session.add(
        AdminTwoFactorChallengeModel(
            id=challenge_id,
            user_id=user.id,
            email=user.email.lower(),
            code_hash=hashlib.sha256(challenge_b64.encode("utf-8")).hexdigest(),
            attempts=0,
            expires_at=now + timedelta(minutes=10),
            created_at=now,
        )
    )
    await session.commit()

    return {
        "challenge_id": challenge_id,
        "challenge": challenge_b64,
        "rp": {"id": rp_id, "name": "RelatiV Control Room"},
        "user": {
            "id": b64url_encode(user.id.encode("utf-8")),
            "name": user.email,
            "displayName": user.name or user.email,
        },
        "pubKeyCredParams": [{"type": "public-key", "alg": -7}],
        "authenticatorSelection": {
            "authenticatorAttachment": "platform",
            "userVerification": "required",
            "residentKey": "preferred",
        },
        "timeout": 60000,
    }


@router.post("/passkey/register/verify")
async def admin_passkey_register_verify(
    body: PasskeyRegisterVerifyRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Verify and store a newly created WebAuthn passkey, then sign the admin in."""
    from ..utils.webauthn import b64url_decode, b64url_encode, parse_authenticator_data, parse_spki_p256_point, verify_client_data

    now = datetime.utcnow()
    challenge = (
        await session.execute(
            select(AdminTwoFactorChallengeModel).where(AdminTwoFactorChallengeModel.id == body.challenge_id)
        )
    ).scalar_one_or_none()
    if not challenge or challenge.consumed_at is not None or challenge.expires_at < now:
        raise HTTPException(status_code=400, detail="Passkey setup challenge expired. Try again.")

    user = (await session.execute(select(UserModel).where(UserModel.id == challenge.user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Admin user not found.")
    _require_admin_identity(user)

    # Reconstruct expected challenge check via clientDataJSON
    rp_id = _current_rp_id(request)
    try:
        client_raw = b64url_decode(body.client_data_json)
        import json as _json
        client_obj = _json.loads(client_raw.decode("utf-8"))
        challenge_str = str(client_obj.get("challenge") or "")
        if not hmac.compare_digest(
            hashlib.sha256(challenge_str.encode("utf-8")).hexdigest(),
            challenge.code_hash,
        ):
            raise ValueError("Challenge mismatch")
        _, rp_id = verify_client_data(
            body.client_data_json,
            expected_type="webauthn.create",
            expected_challenge=challenge_str,
            allowed_rp_ids=[rp_id],
        )
        _, sign_count = parse_authenticator_data(body.authenticator_data, rp_id)
        spki_bytes = b64url_decode(body.public_key_spki)
        parse_spki_p256_point(spki_bytes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid passkey registration: {exc}") from exc

    challenge.consumed_at = now
    session.add(
        AdminPasskeyModel(
            id=secrets.token_urlsafe(16),
            user_id=user.id,
            email=user.email.lower(),
            credential_id=body.credential_id,
            public_key_spki=b64url_encode(spki_bytes),
            sign_count=sign_count,
            rp_id=rp_id,
            label=(body.label or "Mac Touch ID")[:120],
            created_at=now,
            last_used_at=now,
        )
    )

    # Issue both session cookie and admin 2FA cookie so the user enters immediately
    session_ttl_days = 1
    token, jti, expires = create_access_token(
        user_id=user.id, role=user.role, email=user.email, ttl_days=session_ttl_days, auth_method="passkey"
    )
    session.add(
        SessionModel(
            id=secrets.token_urlsafe(32),
            user_id=user.id,
            jwt_jti=jti,
            user_agent=request.headers.get("user-agent", "")[:500],
            ip_hash=hash_ip(request.client.host if request.client else "unknown"),
            created_at=now,
            expires_at=expires,
        )
    )
    user.last_login_at = now
    await session.commit()

    set_session_cookie(response, token, ttl_days=session_ttl_days)
    set_admin_2fa_cookie(response, create_admin_2fa_token(user_id=user.id, email=user.email))
    await record_audit_event(
        session,
        action="admin.passkey_registered",
        actor_user_id=user.id,
        actor_email=user.email,
        resource_type="admin_passkey",
        status="success",
        ip_address=request.client.host if request.client else None,
    )
    return {"ok": True}


@router.post("/passkey/login/options")
async def admin_passkey_login_options(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Issue a passwordless WebAuthn assertion challenge for registered admin passkeys."""
    from ..utils.webauthn import b64url_encode

    rp_id = _current_rp_id(request)
    creds = (
        await session.execute(
            select(AdminPasskeyModel).where(AdminPasskeyModel.rp_id == rp_id)
        )
    ).scalars().all()
    if not creds:
        raise HTTPException(
            status_code=404,
            detail=f"No admin passkey is registered for {rp_id}. Use email recovery or register a passkey on this browser.",
        )

    challenge_b64 = b64url_encode(secrets.token_bytes(32))
    challenge_id = secrets.token_urlsafe(24)
    now = datetime.utcnow()
    session.add(
        AdminTwoFactorChallengeModel(
            id=challenge_id,
            user_id="passkey_login",
            email="passkey@relativclips.com",
            code_hash=hashlib.sha256(challenge_b64.encode("utf-8")).hexdigest(),
            attempts=0,
            expires_at=now + timedelta(minutes=5),
            created_at=now,
        )
    )
    await session.commit()

    return {
        "challenge_id": challenge_id,
        "challenge": challenge_b64,
        "rpId": rp_id,
        "allowCredentials": [{"type": "public-key", "id": c.credential_id} for c in creds],
        "userVerification": "required",
        "timeout": 60000,
    }


@router.post("/passkey/login/verify")
async def admin_passkey_login_verify(
    body: PasskeyLoginVerifyRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Verify WebAuthn passkey signature and sign the admin straight into the Control Room."""
    from ..utils.webauthn import b64url_decode, parse_authenticator_data, verify_client_data, verify_p256_der_signature

    now = datetime.utcnow()
    challenge = (
        await session.execute(
            select(AdminTwoFactorChallengeModel).where(AdminTwoFactorChallengeModel.id == body.challenge_id)
        )
    ).scalar_one_or_none()
    if not challenge or challenge.consumed_at is not None or challenge.expires_at < now:
        raise HTTPException(status_code=400, detail="Passkey challenge expired. Try again.")

    passkey = (
        await session.execute(
            select(AdminPasskeyModel).where(AdminPasskeyModel.credential_id == body.credential_id)
        )
    ).scalar_one_or_none()
    if not passkey:
        raise HTTPException(status_code=401, detail="Unrecognized passkey.")

    try:
        import json as _json
        client_raw = b64url_decode(body.client_data_json)
        client_obj = _json.loads(client_raw.decode("utf-8"))
        challenge_str = str(client_obj.get("challenge") or "")
        if not hmac.compare_digest(
            hashlib.sha256(challenge_str.encode("utf-8")).hexdigest(),
            challenge.code_hash,
        ):
            raise ValueError("Challenge mismatch")
        client_bytes, rp_id = verify_client_data(
            body.client_data_json,
            expected_type="webauthn.get",
            expected_challenge=challenge_str,
            allowed_rp_ids=[passkey.rp_id or "relativclips.com"],
        )
        auth_bytes, sign_count = parse_authenticator_data(body.authenticator_data, rp_id)
        signed_payload = auth_bytes + hashlib.sha256(client_bytes).digest()
        sig_ok = verify_p256_der_signature(
            b64url_decode(passkey.public_key_spki),
            signed_payload,
            b64url_decode(body.signature),
        )
        if not sig_ok:
            raise ValueError("Invalid ECDSA signature")
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Passkey verification failed: {exc}") from exc

    user = (await session.execute(select(UserModel).where(UserModel.id == passkey.user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="Admin account not found.")
    _require_admin_identity(user)

    challenge.consumed_at = now
    passkey.sign_count = max(passkey.sign_count, sign_count)
    passkey.last_used_at = now

    session_ttl_days = 1
    token, jti, expires = create_access_token(
        user_id=user.id, role=user.role, email=user.email, ttl_days=session_ttl_days, auth_method="passkey"
    )
    session.add(
        SessionModel(
            id=secrets.token_urlsafe(32),
            user_id=user.id,
            jwt_jti=jti,
            user_agent=request.headers.get("user-agent", "")[:500],
            ip_hash=hash_ip(request.client.host if request.client else "unknown"),
            created_at=now,
            expires_at=expires,
        )
    )
    user.last_login_at = now
    await session.commit()

    set_session_cookie(response, token, ttl_days=session_ttl_days)
    set_admin_2fa_cookie(response, create_admin_2fa_token(user_id=user.id, email=user.email))
    await record_audit_event(
        session,
        action="admin.passkey_login",
        actor_user_id=user.id,
        actor_email=user.email,
        resource_type="admin_passkey",
        resource_id=passkey.id,
        status="success",
        ip_address=request.client.host if request.client else None,
    )
    return {"ok": True, "email": user.email}
