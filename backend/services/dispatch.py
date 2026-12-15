"""PostgreSQL is the authority for admission, ownership and delivery across hosts."""

from dataclasses import asdict, dataclass
from datetime import timedelta
import hashlib
import json
import os
import uuid

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select, text, update

from ..database import session as db
from ..database.models import ClipModel, TaskModel, UserModel
from ..models import ProcessResponse
from ..utils.task_store import task_store
from .credits import CreditReservation, reserve_for_job, settle_job
from .entitlements import concurrency_limit, effective_plan_tier, normalize_plan_key, source_limit_seconds
from ..utils.admin_access import is_admin_email


POOLS = ("free", "premium")
ACTIVE = ("queued", "processing")
LEASE = timedelta(seconds=90)
MAX_ATTEMPTS = 2


def role():
    value = os.getenv("PIPELINE_ROLE", "legacy").strip().lower()
    if value not in ("legacy", "api", *POOLS):
        raise ValueError("Invalid PIPELINE_ROLE")
    return value


def pool_for(user):
    if (user.polar_subscription_status or "").lower() in {"ended", "revoked", "canceled", "expired"}:
        return "free"
    return "premium" if normalize_plan_key(effective_plan_tier(user)) else "free"


def max_queue_depth(pool=None):
    fallback = os.getenv("PIPELINE_MAX_QUEUE_DEPTH", "40")
    value = os.getenv(f"PIPELINE_{pool.upper()}_MAX_DEPTH", fallback) if pool else fallback
    try:
        return max(1, int(value))
    except ValueError:
        return 40


def _now():
    return func.timezone("UTC", func.clock_timestamp())


def _queue_cutoff():
    return _now() - timedelta(seconds=max(300, int(os.getenv("PIPELINE_QUEUE_TTL_SECONDS", "7200"))))


def _response(row):
    reservation = row.job_payload["reservation"]
    return ProcessResponse(task_id=row.task_id, status=row.status, position=row.position,
                           credits_reserved=reservation["reserved"], credits_remaining=reservation["balance_after"])


async def admit(session, user_id, *, kind, source, options, clip_count, submission_key=None,
                task_id=None, source_key=None, duration_s=None):
    """A single transaction serializes each user's balance and each pool's capacity."""
    if role() != "api" or kind not in ("youtube", "local") or (kind == "local" and not source_key):
        raise ValueError("Invalid dispatch configuration")
    if submission_key is not None and (not isinstance(submission_key, str) or not 1 <= len(submission_key) <= 128):
        raise HTTPException(422, "Invalid idempotency key")
    # Evidence changes as OAuth tokens expire or creators report claims. Retry
    # identity depends on the requested settings, never on that lookup result.
    settings = dict(options)
    checked = kind == "youtube" and (options.get("creative_options") or {}).get("copyright_check")
    if checked:
        creative = dict(options["creative_options"])
        context = creative.pop("rights_context", {})
        settings["creative_options"] = creative
    fingerprint = hashlib.sha256(json.dumps([kind, source, settings, clip_count], sort_keys=True).encode()).hexdigest()
    if checked:
        # A separate keyword also makes pre-feature workers fail before rendering
        # instead of treating a checked job as an ordinary upload.
        settings["rights_context"] = context
    user = (await session.execute(select(UserModel).where(UserModel.id == user_id)
                                  .execution_options(populate_existing=True).with_for_update())).scalar_one()
    pool = pool_for(user)
    plan = effective_plan_tier(user) if pool == "premium" else "free"
    existing = select(TaskModel).where(TaskModel.user_id == user_id, TaskModel.worker_pool.is_not(None))
    if submission_key:
        existing = existing.where(TaskModel.submission_key == submission_key)
    else:
        existing = existing.where(TaskModel.request_hash == fingerprint, TaskModel.status.in_(ACTIVE))
    prior = (await session.execute(existing.limit(1))).scalar_one_or_none()
    if prior:
        if prior.request_hash != fingerprint:
            raise HTTPException(409, "Idempotency key already used for different settings")
        response = _response(prior)
        await session.commit()
        return response
    if os.getenv("PIPELINE_PAUSED", "0") == "1" or os.getenv(f"PIPELINE_{pool.upper()}_PAUSED", "0") == "1":
        raise HTTPException(503, "Processing is temporarily paused. Please retry later.", headers={"Retry-After": "60"})
    maximum = source_limit_seconds(plan, is_admin=user.is_admin or is_admin_email(user.email))
    if maximum and duration_s and duration_s > maximum:
        raise HTTPException(413, f"This plan accepts videos up to {maximum // 60} minutes.")
    active = select(func.count()).select_from(TaskModel).where(TaskModel.status.in_(ACTIVE))
    if await session.scalar(active.where(TaskModel.user_id == user_id)) >= concurrency_limit(plan):
        raise HTTPException(409, detail={"code": "ACTIVE_JOB_LIMIT", "message": "Your plan's processing slots are in use."})
    if kind == "youtube":
        offset = await session.scalar(select(func.count()).select_from(ClipModel)
                                      .join(TaskModel).where(TaskModel.user_id == user_id))
        settings.update(max_source_duration_s=maximum, hyperframes_offset=offset,
                        llm_provider_preference="claude" if plan in ("go", "creator_go") else None)
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:scope))"), {"scope": f"relativ:pool:{pool}"})
    depth = await session.scalar(active.where(TaskModel.worker_pool == pool))
    if depth >= max_queue_depth(pool):
        raise HTTPException(429, "Processing queue full. Please retry later.", headers={"Retry-After": "60"})
    task_id = task_id or str(uuid.uuid4())
    reservation = await reserve_for_job(session, user_id=user_id, task_id=task_id, clip_count=clip_count,
                                        is_remake=settings.pop("is_remake", False),
                                        enable_editing=settings.get("enable_editing", False), commit=False)
    row = TaskModel(task_id=task_id, user_id=user_id, url=source, status="queued", position=depth + 1,
                    current_step="Waiting for a worker", step_name="Queued", clips_requested=clip_count,
                    folder_task_id=(settings.get("creative_options") or {}).get("folder_task_id"),
                    worker_pool=pool, job_kind=kind, submission_key=submission_key, request_hash=fingerprint,
                    created_at=_now(), updated_at=_now(),
                    job_payload={"options": settings, "source_key": source_key,
                                 "duration_s": duration_s, "reservation": asdict(reservation)})
    session.add(row)
    response = _response(row)
    await session.commit()
    return response


@dataclass(frozen=True)
class Claim:
    task_id: str
    token: str
    kind: str
    source: str
    payload: dict
    attempt: int


def _owned(claim):
    return and_(TaskModel.task_id == claim.task_id, TaskModel.status == "processing",
                TaskModel.claim_token == claim.token, TaskModel.lease_until > _now())


async def claim_next(pool):
    if pool not in POOLS:
        raise ValueError("Worker must select exactly one pool")
    async with db.async_session() as session, session.begin():
        eligible = or_(and_(TaskModel.status == "queued", or_(TaskModel.available_at.is_(None), TaskModel.available_at <= _now())),
                       and_(TaskModel.status == "processing", TaskModel.lease_until <= _now()))
        row = await session.scalar(select(TaskModel).where(TaskModel.worker_pool == pool, eligible,
                                                          TaskModel.created_at > _queue_cutoff(),
                                                          TaskModel.attempts < MAX_ATTEMPTS)
                                   .order_by(TaskModel.created_at, TaskModel.task_id)
                                   .limit(1).with_for_update(skip_locked=True))
        if not row:
            return None
        row.attempts += 1
        row.status = "processing"
        row.claim_token = str(uuid.uuid4())
        row.lease_until = _now() + LEASE
        row.updated_at = _now()
        row.position = None
        row.step_name = row.current_step = "Starting processing"
        row.progress = 0
        return Claim(row.task_id, row.claim_token, row.job_kind, row.url, row.job_payload, row.attempts)


async def heartbeat(claim, *, step, progress, label):
    async with db.async_session() as session, session.begin():
        result = await session.execute(update(TaskModel).where(_owned(claim)).values(
            updated_at=_now(), lease_until=_now() + LEASE, step_number=step,
            step_name=label, current_step=label, progress=progress).returning(TaskModel.task_id))
        return result.scalar_one_or_none() is not None


async def _settle(session, row, clips, error):
    reservation = CreditReservation(**row.job_payload["reservation"])
    if reservation.task_id != row.task_id or (row.user_id is not None and reservation.user_id != row.user_id):
        raise ValueError("Reservation owner mismatch")
    if row.user_id is None:
        clips, error = (), "Account removed"
    options = row.job_payload.get("options") or {}
    if (options.get("creative_options") or {}).get("copyright_check"):
        from .rights_review import valid_delivery
        if any(not valid_delivery(clip, options.get("rights_context") or {}) for clip in clips):
            clips, error = (), "Copyright check unavailable. Please retry later."
    clip_rows = task_store._build_clip_rows(row.task_id, clips)
    if len(clip_rows) != len(clips) or not all(item["storage_key"] for item in clip_rows):
        raise ValueError("Missing durable clip")
    clip_models = [ClipModel(**{**item, "file_path": ""}) for item in clip_rows]
    session.add_all(clip_models)
    row.status = "complete" if clips else "failed"
    row.current_step = row.step_name = "Complete" if clips else "Failed"
    row.progress = 100 if clips else 0
    row.error = error
    row.clips_selected = len(clips)
    row.updated_at = _now()
    row.claim_token = row.lease_until = row.position = None
    if row.user_id is None:
        return
    if clip_models:
        from ..database.repository import enqueue_youtube_auto_uploads

        await enqueue_youtube_auto_uploads(session, {row.task_id: clip_models})
    await settle_job(session, reservation, output_clips=len(clips), failed=not clips,
                     edited_clips=sum(clip.get("hyperframes_rendered") is True for clip in clips), commit=False)


async def finish(claim, *, clips=(), error=None, retry=False):
    """Only the unexpired owner may publish clips and settle the reservation."""
    async with db.async_session() as session, session.begin():
        row = await session.scalar(select(TaskModel).where(_owned(claim)).with_for_update())
        if not row:
            return "lost"
        if retry and not clips and row.attempts < MAX_ATTEMPTS:
            row.status = "queued"
            row.current_step = row.step_name = "Waiting to retry"
            row.available_at = _now() + timedelta(seconds=30)
            row.updated_at = _now()
            row.claim_token = row.lease_until = None
        else:
            await _settle(session, row, clips, None if clips else (error or "Processing failed. Please retry."))
        return row.status


async def expire_one():
    """Release reservations even if an entire pool remains offline."""
    cutoff = _queue_cutoff()
    async with db.async_session() as session, session.begin():
        expired = or_(and_(TaskModel.status == "processing", TaskModel.lease_until <= _now(),
                           or_(TaskModel.attempts >= MAX_ATTEMPTS, TaskModel.created_at <= cutoff)),
                      and_(TaskModel.status == "queued", TaskModel.created_at <= cutoff))
        row = await session.scalar(select(TaskModel).where(TaskModel.worker_pool.in_(POOLS), expired)
                                   .limit(1).with_for_update(skip_locked=True))
        if not row:
            return False
        await _settle(session, row, [], "Worker unavailable. Reserved credits were released. Please retry.")
        return True
