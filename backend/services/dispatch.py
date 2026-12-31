"""PostgreSQL is the authority for admission, ownership and delivery across hosts."""

from dataclasses import asdict, dataclass
from datetime import timedelta
import hashlib
import json
import logging
import os
import uuid

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select, text, update

from ..database import session as db
from ..database.models import ClipModel, TaskModel, UserModel
from ..models import ProcessResponse
from ..utils.task_store import task_store
from . import clip_diagnostics
from .credits import CreditReservation, reserve_for_job, settle_cancelled_job, settle_job
from .entitlements import concurrency_limit, effective_plan_tier, normalize_plan_key, source_limit_seconds
from ..utils.admin_access import is_admin_email


POOLS = ("free", "premium")
log = logging.getLogger("relativ.dispatch")
ACTIVE = ("queued", "processing")
LEASE = timedelta(seconds=90)
MAX_ATTEMPTS = 2


def role():
    value = os.getenv("PIPELINE_ROLE", "legacy").strip().lower()
    if value not in ("legacy", "api", *POOLS):
        raise ValueError("Invalid PIPELINE_ROLE")
    return value


def _is_admin(user) -> bool:
    return bool(getattr(user, "is_admin", False) or is_admin_email(getattr(user, "email", "") or ""))


def pool_for(user):
    if _is_admin(user):
        return "premium"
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


async def assign_request_label(session, prefix: str) -> str:
    """Allocate globally in the admission transaction so rollback consumes no number."""
    number = await session.scalar(text("""
        INSERT INTO request_counters (prefix, last_number) VALUES (:prefix, :first)
        ON CONFLICT (prefix) DO UPDATE SET last_number = request_counters.last_number + 1
        RETURNING last_number
    """), {"prefix": prefix, "first": 0 if prefix == "Clip" else 1})
    return f"{prefix}#{number}"


def _response(row):
    reservation = row.job_payload["reservation"]
    return ProcessResponse(task_id=row.task_id, request_label=row.request_label, status=row.status, position=row.position,
                           credits_reserved=reservation["reserved"], credits_remaining=reservation["balance_after"])


async def admit(session, user_id, *, kind, source, options, clip_count, submission_key=None,
                task_id=None, source_key=None, duration_s=None):
    """A single transaction serializes each user's balance and each pool's capacity."""
    if role() != "api" or kind not in ("youtube", "local", "edit") or (kind == "local" and not source_key):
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
    # Only Azure has the Edit renderer and provider configuration. Keep the
    # account's real plan for duration, credits and concurrency checks.
    if kind == "edit":
        if not (settings.get("creative_options") or {}).get("brief") or clip_count != 1:
            raise HTTPException(422, "Edit requires one recording and a brief.")
        from .edit_access import is_edit_beta_user
        if not is_edit_beta_user(user.email, is_admin=bool(user.is_admin)):
            raise HTTPException(403, "Edit is invite-only.")
        pool = "premium"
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
    if kind == "youtube":
        from .source_guard import CHALLENGE, OLD_CHALLENGE, recently_blocked, youtube_id
        video = youtube_id(source)
        if video:
            blocked = await session.scalars(select(TaskModel.url).where(
                TaskModel.user_id == user_id, TaskModel.status == "failed",
                TaskModel.error.in_((CHALLENGE, OLD_CHALLENGE)),
                TaskModel.updated_at >= _now() - timedelta(minutes=15),
            ))
            if recently_blocked(video, blocked):
                raise HTTPException(409, "YouTube requested verification. Use Upload or retry 15 minutes after the last failed attempt.")
    if os.getenv("PIPELINE_PAUSED", "0") == "1" or os.getenv(f"PIPELINE_{pool.upper()}_PAUSED", "0") == "1":
        raise HTTPException(503, "Processing is temporarily paused. Please retry later.", headers={"Retry-After": "60"})
    maximum = source_limit_seconds(plan, is_admin=user.is_admin or is_admin_email(user.email))
    if kind == "edit":
        settings["max_source_duration_s"] = maximum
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
                    request_label=await assign_request_label(session, "THEdit" if kind == "edit" else "Clip"),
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


async def claim_next(pool, *, minimum_age=0, portable_only=False):
    if pool not in POOLS:
        raise ValueError("Worker must select exactly one pool")
    async with db.async_session() as session, session.begin():
        eligible = or_(and_(TaskModel.status == "queued", or_(TaskModel.available_at.is_(None), TaskModel.available_at <= _now())),
                       and_(TaskModel.status == "processing", TaskModel.lease_until <= _now()))
        if portable_only:
            assets = TaskModel.job_payload["options"]["creative_options"]["library_media"]
            eligible = and_(eligible, assets.as_string().is_(None))
        row = await session.scalar(select(TaskModel).where(TaskModel.worker_pool == pool, eligible,
                                                          TaskModel.created_at <= _now() - timedelta(seconds=minimum_age),
                                                          TaskModel.created_at > _queue_cutoff(),
                                                          TaskModel.attempts < MAX_ATTEMPTS)
                                   .order_by(TaskModel.created_at, TaskModel.task_id)
                                   .limit(1).with_for_update(skip_locked=True))
        if not row:
            return None
        if row.job_payload.get("delivered"):
            await _settle(session, row, (), None)
            return None
        now = await session.scalar(select(_now()))
        queued_since = row.created_at if not row.attempts else row.updated_at
        wait_ms = max(0, round((now - queued_since).total_seconds() * 1000))
        row.step_times = [*(row.step_times or []), {
            "stage": "queue" if not row.attempts else "recovery_wait", "duration_ms": wait_ms,
        }]
        row.attempts += 1
        row.status = "processing"
        if row.job_kind == "youtube":
            row.job_payload = {**row.job_payload, "settings_phase": "source"}
        row.claim_token = str(uuid.uuid4())
        row.lease_until = _now() + LEASE
        row.updated_at = _now()
        row.position = None
        row.step_name = row.current_step = "Starting processing"
        row.progress = 0
        return Claim(row.task_id, row.claim_token, row.job_kind, row.url, row.job_payload, row.attempts)


async def heartbeat(claim, *, step, progress, label, clips_selected=None):
    async with db.async_session() as session, session.begin():
        values = dict(
            updated_at=_now(), lease_until=_now() + LEASE, step_number=step,
            step_name=label, current_step=label, progress=progress,
        )
        if clips_selected is not None:
            values["clips_selected"] = int(clips_selected)
        result = await session.execute(
            update(TaskModel).where(_owned(claim)).values(**values).returning(TaskModel.task_id)
        )
        return result.scalar_one_or_none() is not None


async def record_diagnostics(claim, events) -> int:
    """Merge bounded per-slot diagnostics while this worker still owns the lease.

    Diagnostics are advisory: they never settle, refund, publish or otherwise
    change a job, and a lost lease simply drops them.
    """
    rows = clip_diagnostics.summarize(events)
    if not rows:
        return 0
    async with db.async_session() as session, session.begin():
        row = await session.scalar(select(TaskModel).where(_owned(claim)).with_for_update())
        if not row:
            return 0
        merged = clip_diagnostics.merge((row.job_payload or {}).get("diagnostics"), rows)
        if merged:
            row.job_payload = {**(row.job_payload or {}), "diagnostics": merged}
            row.updated_at = _now()
        return len(merged)


async def runpod_checkpoint(claim, fingerprint, job_id=None):
    """Reserve one submission per audio/settings digest, then bind its remote ID."""
    async with db.async_session() as session, session.begin():
        row = await session.scalar(select(TaskModel).where(_owned(claim)).with_for_update())
        if not row or not row.user_id or row.worker_pool != "premium":
            raise RuntimeError("RunPod submission requires a current premium lease")
        jobs = dict(row.job_payload.get("runpod_jobs", {}))
        if job_id is None:
            if fingerprint in jobs:
                if not jobs[fingerprint]:
                    raise RuntimeError("RunPod submission outcome unknown; refusing duplicate")
                return jobs[fingerprint]
        elif fingerprint not in jobs or jobs[fingerprint] not in (None, job_id):
            raise RuntimeError("Unexpected RunPod job ID")
        jobs[fingerprint] = job_id
        row.job_payload = {**row.job_payload, "runpod_jobs": jobs}
        row.updated_at = _now()
        return job_id


async def publish_clip(claim, rank, clip):
    """Publish verified media under the lease. Billing waits for final settlement."""
    async with db.async_session() as session, session.begin():
        row = await session.scalar(select(TaskModel).where(_owned(claim)).with_for_update())
        if not row or row.user_id is None:
            return False
        delivered = dict(row.job_payload.get("delivered", {}))
        slot = str(rank)
        if slot in delivered:
            return delivered[slot]["id"] == clip.get("clip_id")
        if not 0 <= rank < row.clips_requested or not clip.get("storage_key") or not clip.get("clip_id"):
            raise ValueError("Invalid clip checkpoint")
        options = row.job_payload.get("options") or {}
        if (options.get("creative_options") or {}).get("copyright_check"):
            from .rights_review import delivery_rejection_reason
            reason = delivery_rejection_reason(clip, options.get("rights_context") or {})
            if reason:
                log.warning("task=%s publish_clip copyright check rejected: %s", row.task_id, reason)
                raise ValueError("Copyright check unavailable")
        item, = task_store._build_clip_rows(row.task_id, [clip])
        session.add(ClipModel(**{**item, "file_path": ""}))
        if not delivered:
            now = await session.scalar(select(_now()))
            elapsed = max(0, round((now - row.created_at).total_seconds() * 1000))
            row.step_times = [*(row.step_times or []), {"stage": "first_clip", "duration_ms": elapsed}]
        delivered[slot] = {"id": item["clip_id"], "edited": clip.get("hyperframes_rendered") is True}
        row.job_payload = {**row.job_payload, "delivered": delivered}
        row.updated_at = _now()
        return True


async def _settle(session, row, clips, error):
    reservation = CreditReservation(**row.job_payload["reservation"])
    if reservation.task_id != row.task_id or (row.user_id is not None and reservation.user_id != row.user_id):
        raise ValueError("Reservation owner mismatch")
    if row.user_id is None:
        clips, error = (), "Account removed"
    options = row.job_payload.get("options") or {}
    delivered = row.job_payload.get("delivered") if row.user_id else None
    if delivered:
        published = await session.scalars(select(ClipModel).where(ClipModel.task_id == row.task_id))
        by_id = {item.clip_id: item for item in published if item.storage_key}
        entries = [delivered[slot] for slot in sorted(delivered, key=int) if delivered[slot]["id"] in by_id]
        clip_models = [by_id[entry["id"]] for entry in entries]
        edited = sum(entry["edited"] for entry in entries)
        if (options.get("creative_options") or {}).get("copyright_check"):
            from .rights_review import delivery_rejection_reason
            reasons = [
                reason for model in clip_models
                if (reason := delivery_rejection_reason({
                    "start": model.start, "end": model.end,
                    "duration_s": model.duration_s, "copyright_check": model.copyright_check,
                }, options.get("rights_context") or {}))
            ]
            if reasons:
                log.warning("task=%s progressive settle copyright check rejected: %s", row.task_id, reasons)
                for model in clip_models:
                    await session.delete(model)
                clip_models, edited, error = [], 0, "Copyright check unavailable. Please retry later."
    else:
        if (options.get("creative_options") or {}).get("copyright_check"):
            from .rights_review import delivery_rejection_reason
            reasons = [
                reason for clip in clips
                if (reason := delivery_rejection_reason(clip, options.get("rights_context") or {}))
            ]
            if reasons:
                log.warning("task=%s settle copyright check rejected: %s", row.task_id, reasons)
                clips, error = (), "Copyright check unavailable. Please retry later."
        clip_rows = task_store._build_clip_rows(row.task_id, clips)
        if len(clip_rows) != len(clips) or not all(item["storage_key"] for item in clip_rows):
            raise ValueError("Missing durable clip")
        clip_models = [ClipModel(**{**item, "file_path": ""}) for item in clip_rows]
        session.add_all(clip_models)
        edited = sum(clip.get("hyperframes_rendered") is True or clip.get("remotion_rendered") is True for clip in clips)
    row.status = "complete" if clip_models else "failed"
    row.current_step = row.step_name = "Complete" if clip_models else "Failed"
    row.progress = 100 if clip_models else 0
    row.error = None if clip_models else error or "No playable clips available."
    # Selection count is recorded before rendering. Keep it so a render failure
    # is reported as a failed clip, not as a story that never passed selection.
    if row.clips_selected is None:
        row.clips_selected = len(clip_models)
    if clip_models and not delivered:
        now = await session.scalar(select(_now()))
        elapsed = max(0, round((now - row.created_at).total_seconds() * 1000))
        row.step_times = [*(row.step_times or []), {"stage": "first_clip", "duration_ms": elapsed}]
    row.job_payload = {key: value for key, value in row.job_payload.items() if key != "runpod_jobs"}
    row.updated_at = _now()
    row.claim_token = row.lease_until = row.position = None
    if row.user_id is None:
        return
    await settle_job(session, reservation, output_clips=len(clip_models), failed=not clip_models,
                     edited_clips=edited, commit=False)


async def finish(claim, *, clips=(), error=None, retry=False, timings=()):
    """Only the unexpired owner may publish clips and settle the reservation."""
    async with db.async_session() as session, session.begin():
        row = await session.scalar(select(TaskModel).where(_owned(claim)).with_for_update())
        if not row:
            return "lost"
        row.step_times = [*(row.step_times or []), *timings]
        if retry and not clips and not row.job_payload.get("delivered") and row.attempts < MAX_ATTEMPTS:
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
                           or_(TaskModel.attempts >= MAX_ATTEMPTS, TaskModel.created_at <= cutoff,
                               TaskModel.clips_selected > 0,
                               TaskModel.job_payload["delivered"].as_string().is_not(None))),
                      and_(TaskModel.status == "queued", TaskModel.created_at <= cutoff))
        row = await session.scalar(select(TaskModel).where(TaskModel.worker_pool.in_(POOLS), expired)
                                   .limit(1).with_for_update(skip_locked=True))
        if not row:
            return False
        await _settle(session, row, [], "Worker unavailable. Reserved credits were released. Please retry.")
        return True


def _cancellation_message(charged: int, refunded: int, clips_kept: int) -> str:
    if clips_kept > 0:
        clip_word = "clip" if clips_kept == 1 else "clips"
        if refunded > 0:
            return f"Generation cancelled. Kept {clips_kept} finished {clip_word}; {refunded} unused credits refunded ({charged} charged)."
        return f"Generation cancelled. Kept {clips_kept} finished {clip_word}."
    if charged <= 0:
        return f"Generation cancelled. All {refunded} reserved credits were refunded."
    if refunded <= 0:
        return f"Generation cancelled. {charged} credits were used for processing completed so far."
    return f"Generation cancelled. {refunded} credits refunded ({charged} credits charged for processing completed so far)."


async def cancel_task(session, user_id: str, task_id: str) -> dict:
    """Cancel an active durable job, release its worker lease, and settle credits by progress."""
    row = await session.scalar(
        select(TaskModel)
        .where(TaskModel.task_id == task_id, TaskModel.user_id == user_id)
        .with_for_update()
    )
    if not row:
        raise HTTPException(404, "Task not found")
    if row.status == "complete":
        raise HTTPException(409, "This video has already finished processing.")
    if row.status in ("cancelled", "failed"):
        prior = (row.job_payload or {}).get("cancellation") or {}
        return {
            "task_id": row.task_id,
            "status": row.status,
            "stage_label": row.step_name or row.current_step or "Cancelled",
            "progress": int(row.progress or 0),
            "credits_reserved": int(prior.get("credits_reserved", 0)),
            "credits_charged": int(prior.get("credits_charged", 0)),
            "credits_refunded": int(prior.get("credits_refunded", 0)),
            "credit_balance": prior.get("credit_balance"),
            "clips_kept": int(prior.get("clips_kept", row.clips_selected or 0)),
            "message": prior.get("message") or "This generation is already stopped.",
        }

    payload = dict(row.job_payload or {})
    prior_status = row.status
    step_number = int(row.step_number or 0)
    progress = int(row.progress or 0)
    stage_label = row.step_name or row.current_step or ("Queued" if prior_status == "queued" else "Processing")
    delivered = payload.get("delivered") or {}
    delivered_count = 0
    edited_count = 0
    if delivered:
        published = await session.scalars(select(ClipModel).where(ClipModel.task_id == row.task_id))
        by_id = {item.clip_id: item for item in published if item.storage_key}
        entries = [delivered[slot] for slot in sorted(delivered, key=int) if delivered[slot]["id"] in by_id]
        delivered_count = len(entries)
        edited_count = sum(1 for entry in entries if entry.get("edited"))

    has_gpu_work = bool(payload.get("runpod_jobs"))
    reservation_data = payload.get("reservation")
    charged = 0
    refunded = 0
    reserved = 0
    balance_after = None

    if reservation_data:
        reservation = CreditReservation(**reservation_data)
        reserved = reservation.reserved
        charged, refunded, balance_after = await settle_cancelled_job(
            session,
            reservation,
            status=prior_status,
            step_number=step_number,
            progress=progress,
            delivered_clips=delivered_count,
            edited_clips=edited_count,
            has_gpu_work=has_gpu_work,
            commit=False,
        )

    message = _cancellation_message(charged, refunded, delivered_count)
    receipt = {
        "task_id": row.task_id,
        "status": "cancelled",
        "stage_label": stage_label,
        "progress": progress,
        "credits_reserved": reserved,
        "credits_charged": charged,
        "credits_refunded": refunded,
        "credit_balance": balance_after,
        "clips_kept": delivered_count,
        "message": message,
    }
    row.status = "cancelled"
    row.current_step = row.step_name = "Cancelled"
    row.error = message
    row.clips_selected = delivered_count
    row.claim_token = row.lease_until = row.position = None
    row.updated_at = _now()
    row.job_payload = {
        **{k: v for k, v in payload.items() if k != "runpod_jobs"},
        "cancellation": receipt,
    }
    await session.commit()
    return receipt


async def consume_settings(claim, phase):
    """Read the last accepted edits and lock that stage in one transaction."""
    async with db.async_session() as session, session.begin():
        row = await session.scalar(select(TaskModel).where(_owned(claim)).with_for_update())
        if not row:
            raise RuntimeError("Lost worker lease before applying clip settings")
        row.job_payload = {**row.job_payload, "settings_phase": phase}
        return row.job_payload["options"]


def settings_phase(row):
    if row.status not in ACTIVE or row.job_kind in ("local", "edit", "faceless_story") or (row.job_payload or {}).get("delivered"):
        return "locked"
    if row.status == "queued":
        return "queued"
    # Workers started before this release do not reload settings.
    return (row.job_payload or {}).get("settings_phase", "locked")


async def read_task_options(session, user_id, task_id):
    row = await session.scalar(select(TaskModel).where(
        TaskModel.task_id == task_id, TaskModel.user_id == user_id))
    if not row:
        raise HTTPException(404, "Task not found")
    options = (row.job_payload or {}).get("options") or {}
    creative = options.get("creative_options") or {}
    return {
        "task_id": task_id, "phase": settings_phase(row),
        "url": row.url if row.job_kind == "youtube" else None,
        "folder_task_id": row.folder_task_id, "clip_count": row.clips_requested,
        "reserved": (row.job_payload or {}).get("reservation", {}).get("reserved"),
        "asset_count": len(creative.get("library_media") or []),
        "caption_style": options.get("caption_style") or {"preset": options.get("caption_font", "impact")},
        "tail_buffer_seconds": options.get("tail_buffer_seconds", 0),
        "thumbnail_outro_seconds": options.get("thumbnail_outro_seconds", 4),
        **{key: creative.get(key) for key in (
            "niche", "aspect_ratio", "source_window", "source_percent", "copyright_check")},
    }


async def update_task_options(session, user_id: str, task_id: str, patch: dict) -> dict:
    from ..pipeline.output_size import OUTPUT_SIZES
    from ..pipeline.source_window import parse_percent, parse_window
    from ..captioning.output_language import TARGETS

    row = await session.scalar(select(TaskModel).where(
        TaskModel.task_id == task_id, TaskModel.user_id == user_id).with_for_update())
    if not row:
        raise HTTPException(404, "Task not found")
    if row.status not in ACTIVE:
        raise HTTPException(409, "This job is no longer running.")
    phase = settings_phase(row)
    allowed = set()
    if phase == "queued":
        allowed.add("range")
    if phase in ("queued", "source"):
        allowed.add("niche")
    if phase in ("queued", "source", "selection"):
        allowed.update(("tail_buffer_seconds", "thumbnail_outro_seconds"))
    if phase in ("queued", "source", "selection", "segments"):
        allowed.update(("caption_style", "caption_font", "aspect_ratio", "enable_motion_graphics", "enable_auto_sfx"))
    if phase in ("queued", "source", "selection", "segments", "render"):
        allowed.add("folder_task_id")
    if not patch or patch.keys() - allowed:
        return dict(task_id=task_id, updated=False, applied_to_current_job=False, status=row.status,
                    message="These settings are locked. Reopen Clip Settings to see the current values.")

    payload = dict(row.job_payload or {})
    options = dict(payload.get("options") or {})
    creative = dict(options.get("creative_options") or {})
    if "range" in patch:
        value = patch["range"]
        if value is not None and (not isinstance(value, dict) or set(value) not in (
                {"start_sec", "end_sec"}, {"start_percent", "end_percent"})):
            raise HTTPException(422, "Invalid trim range.")
        try:
            window, percent = parse_window(value or {}), parse_percent(value or {})
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        limit = options.get("max_source_duration_s")
        if window and limit and window[1] - window[0] > limit:
            raise HTTPException(413, "Selected range exceeds your plan limit.")
        creative.pop("source_window", None)
        creative.pop("source_percent", None)
        if window:
            creative["source_window"] = window
        if percent:
            creative["source_percent"] = percent
        payload["duration_s"] = window[1] - window[0] if window else None
    if "caption_style" in patch:
        style = patch["caption_style"]
        if not isinstance(style, dict) or not isinstance(style.get("overrides", {}), dict):
            raise HTTPException(422, "Invalid caption style.")
        lang = style.get("overrides", {}).get("language", "en")
        if not isinstance(lang, str) or lang not in TARGETS:
            raise HTTPException(422, "Invalid caption language.")
        options["caption_style"] = style
        if style.get("preset"):
            options["caption_font"] = str(style["preset"])
    if isinstance(patch.get("caption_font"), str):
        options["caption_font"] = patch["caption_font"]
    if "aspect_ratio" in patch:
        if not isinstance(patch["aspect_ratio"], str) or patch["aspect_ratio"] not in OUTPUT_SIZES:
            raise HTTPException(422, "Invalid clip size.")
        creative["aspect_ratio"] = patch["aspect_ratio"]
    if "niche" in patch:
        if not isinstance(patch["niche"], str) or not patch["niche"].strip():
            raise HTTPException(422, "Invalid content niche.")
        creative["niche"] = patch["niche"][:80]
    for key, maximum in (("tail_buffer_seconds", 5), ("thumbnail_outro_seconds", 4)):
        if key in patch:
            if type(patch[key]) not in (int, float) or not 0 <= patch[key] <= maximum:
                raise HTTPException(422, "Invalid finishing duration.")
            options[key] = patch[key]
    for key in ("enable_motion_graphics", "enable_auto_sfx"):
        if key in patch and isinstance(patch[key], bool):
            creative[key] = patch[key]
    if "folder_task_id" in patch:
        folder = patch["folder_task_id"]
        if folder is not None:
            if not isinstance(folder, str) or not 1 <= len(folder) <= 36 or not await session.scalar(
                select(TaskModel.task_id).where(TaskModel.task_id == folder, TaskModel.user_id == user_id,
                    TaskModel.status == "complete", TaskModel.folder_task_id.is_(None))
            ):
                raise HTTPException(422, "Choose an available folder in your Clip Vault.")
            creative["folder_task_id"] = folder
        else:
            creative.pop("folder_task_id", None)
        row.folder_task_id = folder
    options["creative_options"] = creative
    row.job_payload = {**payload, "options": options}
    row.updated_at = _now()
    status = row.status
    await session.commit()
    return dict(task_id=task_id, updated=True, applied_to_current_job=True, status=status,
                message="Clip settings saved for this run.")
