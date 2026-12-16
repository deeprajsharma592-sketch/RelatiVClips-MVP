"""Atomic creator-credit accounting.

Pricing:
  * generation: 200 credits per requested/output clip
  * editing polish (optional): +50 credits per requested/output clip
  * remake: 400-credit fee + 200 credits per requested/output clip (+50 if editing enabled)

Jobs reserve the maximum charge before compute starts. Completion refunds any
unused per-clip reservation; failure refunds the complete reservation.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import CreditTransactionModel, UserModel
from ..utils.admin_access import is_admin_email
from .entitlements import (
    CLIP_CREDIT_COST,
    EDIT_POLISH_CREDITS,
    ONBOARDING_CREDITS,
    REFERRAL_REWARD_CREDITS,
    REMAKE_BASE_CREDITS,
)


STARTER_CREDITS = ONBOARDING_CREDITS
CREDITS_PER_CLIP = CLIP_CREDIT_COST
EDITING_CREDITS_PER_CLIP = EDIT_POLISH_CREDITS
REMAKE_FEE = REMAKE_BASE_CREDITS


def award_referral(session: AsyncSession, locked_referrer: UserModel, referred_id: str) -> None:
    locked_referrer.credit_balance += REFERRAL_REWARD_CREDITS
    session.add(CreditTransactionModel(
        user_id=locked_referrer.id,
        amount=REFERRAL_REWARD_CREDITS,
        balance_after=locked_referrer.credit_balance,
        kind="referral_reward",
        reference_id=f"referral:{referred_id}",
    ))


def calculate_credit_cost(
    clip_count: int,
    *,
    is_remake: bool = False,
    enable_editing: bool = False,
) -> int:
    if clip_count < 1 or clip_count > 4:
        raise ValueError("clip_count must be between 1 and 4")
    per_clip = CREDITS_PER_CLIP + (EDIT_POLISH_CREDITS if enable_editing else 0)
    return clip_count * per_clip + (REMAKE_FEE if is_remake else 0)


@dataclass(frozen=True)
class CreditReservation:
    user_id: str
    task_id: str
    reserved: int
    requested_clips: int
    is_remake: bool
    balance_after: int
    enable_editing: bool = False
    base_clip_cost: int | None = None
    editing_clip_cost: int = EDITING_CREDITS_PER_CLIP
    remake_fee: int = REMAKE_FEE


async def _existing(session: AsyncSession, reference_id: str) -> CreditTransactionModel | None:
    return (await session.execute(
        select(CreditTransactionModel).where(CreditTransactionModel.reference_id == reference_id)
    )).scalar_one_or_none()


async def reserve_for_job(
    session: AsyncSession,
    *,
    user_id: str,
    task_id: str,
    clip_count: int,
    is_remake: bool = False,
    enable_editing: bool = False,
    commit: bool = True,
) -> CreditReservation:
    cost = calculate_credit_cost(clip_count, is_remake=is_remake, enable_editing=enable_editing)
    reference = f"task:{task_id}:reserve"
    prior = await _existing(session, reference)
    if prior:
        prior_details = prior.details or {}
        prior_editing = bool(prior_details.get("enable_editing", enable_editing))
        return CreditReservation(
            user_id,
            task_id,
            -prior.amount,
            int(prior_details.get("requested_clips", clip_count)),
            bool(prior_details.get("is_remake", is_remake)),
            prior.balance_after,
            enable_editing=prior_editing,
            base_clip_cost=prior_details.get("base_clip_cost"),
            editing_clip_cost=int(prior_details.get("editing_clip_cost", EDITING_CREDITS_PER_CLIP)),
            remake_fee=int(prior_details.get("remake_fee", REMAKE_FEE)),
        )

    user = (await session.execute(
        select(UserModel).where(UserModel.id == user_id).with_for_update()
    )).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="User account not found")
    # Founder access must not depend on a migration having already populated
    # ``users.is_admin``. The server-owned allowlist is authoritative too.
    if user.is_admin or is_admin_email(user.email):
        return CreditReservation(
            user.id,
            task_id,
            0,
            clip_count,
            is_remake,
            user.credit_balance,
            enable_editing=enable_editing,
        )
    # Keep paid credits auditable after cancellation, but do not let an ended
    # paid subscription continue consuming them. Free/onboarding users have a
    # null Polar status and are intentionally unaffected by this guard.
    if (
        user.plan_tier == "free"
        and str(user.polar_subscription_status or "").lower() in {"canceled", "revoked", "ended"}
    ):
        raise HTTPException(
            status_code=402,
            detail={
                "code": "SUBSCRIPTION_INACTIVE",
                "message": "Your subscription has ended. Upgrade to continue processing clips.",
                "balance": user.credit_balance,
            },
        )
    if user.credit_balance < cost:
        raise HTTPException(
            status_code=402,
            detail={
                "code": "INSUFFICIENT_CREDITS",
                "message": f"This job requires {cost} credits; you have {user.credit_balance}.",
                "required": cost,
                "balance": user.credit_balance,
            },
        )

    user.credit_balance -= cost
    session.add(CreditTransactionModel(
        user_id=user.id,
        amount=-cost,
        balance_after=user.credit_balance,
        kind="remake_reservation" if is_remake else "generation_reservation",
        reference_id=reference,
        details={
            "task_id": task_id,
            "requested_clips": clip_count,
            "is_remake": is_remake,
            "enable_editing": enable_editing,
            "base_clip_cost": CREDITS_PER_CLIP,
            "editing_clip_cost": EDITING_CREDITS_PER_CLIP,
            "remake_fee": REMAKE_FEE,
        },
    ))
    if commit:
        await session.commit()
    else:
        await session.flush()
    return CreditReservation(
        user.id,
        task_id,
        cost,
        clip_count,
        is_remake,
        user.credit_balance,
        enable_editing=enable_editing,
        base_clip_cost=CREDITS_PER_CLIP,
        editing_clip_cost=EDITING_CREDITS_PER_CLIP,
        remake_fee=REMAKE_FEE,
    )


async def settle_job(
    session: AsyncSession,
    reservation: CreditReservation,
    *,
    output_clips: int,
    edited_clips: int | None = None,
    failed: bool = False,
    commit: bool = True,
) -> int:
    """Settle delivered output; omitted edited_clips retains legacy billing.

    Callers with render outcomes should pass the count actually polished.
    Counts are bounded by the reservation and delivered output.
    """
    reference = f"task:{reservation.task_id}:settle"
    prior = await _existing(session, reference)
    if prior:
        return prior.balance_after

    user = (await session.execute(
        select(UserModel).where(UserModel.id == reservation.user_id).with_for_update()
    )).scalar_one_or_none()
    if user is None:
        return 0

    # Recheck after taking the user lock: concurrent settlement workers must
    # observe the first worker's transaction before applying a second refund.
    prior = await _existing(session, reference)
    if prior:
        return prior.balance_after

    delivered = min(max(0, output_clips), reservation.requested_clips)
    edited = min(delivered, max(0, edited_clips if edited_clips is not None else delivered))
    if not reservation.enable_editing or failed:
        edited = 0
    fee = reservation.remake_fee if reservation.is_remake else 0
    edit_cost = reservation.editing_clip_cost if reservation.enable_editing else 0
    base_cost = reservation.base_clip_cost
    if base_cost is None:
        # Old reservations did not snapshot unit prices. Recover the original
        # bundled per-clip price from the debit rather than today's base price.
        bundled = max(0, reservation.reserved - fee) // max(1, reservation.requested_clips)
        base_cost = max(0, bundled - edit_cost)
    actual = 0 if failed or delivered == 0 else fee + delivered * base_cost + edited * edit_cost
    actual = min(actual, reservation.reserved)
    refund = reservation.reserved - actual
    user.credit_balance += refund
    session.add(CreditTransactionModel(
        user_id=user.id,
        amount=refund,
        balance_after=user.credit_balance,
        kind="failed_job_refund" if failed else "job_settlement",
        reference_id=reference,
        details={
            "task_id": reservation.task_id,
            "output_clips": output_clips,
            "edited_clips": edited,
            "charged": actual,
            "refunded": refund,
            "is_remake": reservation.is_remake,
            "enable_editing": reservation.enable_editing,
        },
    ))
    if commit:
        await session.commit()
    return user.credit_balance


def compute_cancellation_charge(
    reservation: CreditReservation,
    *,
    status: str,
    step_number: int = 0,
    progress: int = 0,
    delivered_clips: int = 0,
    edited_clips: int = 0,
    has_gpu_work: bool = False,
) -> tuple[int, int, str]:
    """Compute (charged, refund, tier) for a user-initiated mid-process cancellation.

    - Early / queued (before heavy media/AI stages): full refund (0 charged).
    - Media prep (steps 3-4): 15% of reserved credits charged.
    - Transcription / AI selection (steps 5-6 or GPU job dispatched): 35% charged.
    - Framing / rendering (steps 7+): 60% charged.
    - If any clips were already delivered, bill for those delivered clips (bounded by reservation).
    """
    reserved = max(0, int(reservation.reserved))
    if reserved == 0:
        return 0, 0, "no_reservation"

    if delivered_clips > 0:
        delivered = min(max(0, delivered_clips), reservation.requested_clips)
        edited = min(delivered, max(0, edited_clips)) if reservation.enable_editing else 0
        fee = reservation.remake_fee if reservation.is_remake else 0
        edit_cost = reservation.editing_clip_cost if reservation.enable_editing else 0
        base_cost = reservation.base_clip_cost
        if base_cost is None:
            bundled = max(0, reserved - fee) // max(1, reservation.requested_clips)
            base_cost = max(0, bundled - edit_cost)
        charged = min(reserved, fee + delivered * base_cost + edited * edit_cost)
        return charged, reserved - charged, "delivered_clips"

    step = max(0, int(step_number or 0))
    pct = max(0, int(progress or 0))

    if status == "queued" or (step < 3 and pct < 25 and not has_gpu_work):
        return 0, reserved, "early_full_refund"

    if step < 5 and pct < 50 and not has_gpu_work:
        charged = min(reserved, round(reserved * 0.15))
        return charged, reserved - charged, "media_prep"

    if step < 7 and pct < 70:
        charged = min(reserved, round(reserved * 0.35))
        return charged, reserved - charged, "ai_analysis"

    charged = min(reserved, round(reserved * 0.60))
    return charged, reserved - charged, "rendering_in_progress"


async def settle_cancelled_job(
    session: AsyncSession,
    reservation: CreditReservation,
    *,
    status: str,
    step_number: int = 0,
    progress: int = 0,
    delivered_clips: int = 0,
    edited_clips: int = 0,
    has_gpu_work: bool = False,
    commit: bool = True,
) -> tuple[int, int, int]:
    """Atomically settle a cancelled job using the same idempotency key as settle_job.

    Returns ``(charged, refunded, balance_after)``.
    """
    reference = f"task:{reservation.task_id}:settle"
    prior = await _existing(session, reference)
    if prior:
        details = prior.details or {}
        return (
            int(details.get("charged", 0)),
            int(details.get("refunded", prior.amount)),
            prior.balance_after,
        )

    user = (await session.execute(
        select(UserModel).where(UserModel.id == reservation.user_id).with_for_update()
    )).scalar_one_or_none()
    if user is None:
        return 0, 0, 0

    prior = await _existing(session, reference)
    if prior:
        details = prior.details or {}
        return (
            int(details.get("charged", 0)),
            int(details.get("refunded", prior.amount)),
            prior.balance_after,
        )

    charged, refund, tier = compute_cancellation_charge(
        reservation,
        status=status,
        step_number=step_number,
        progress=progress,
        delivered_clips=delivered_clips,
        edited_clips=edited_clips,
        has_gpu_work=has_gpu_work,
    )
    user.credit_balance += refund
    session.add(CreditTransactionModel(
        user_id=user.id,
        amount=refund,
        balance_after=user.credit_balance,
        kind="job_cancellation_refund",
        reference_id=reference,
        details={
            "task_id": reservation.task_id,
            "cancelled": True,
            "tier": tier,
            "step_number": step_number,
            "progress": progress,
            "output_clips": delivered_clips,
            "edited_clips": edited_clips,
            "charged": charged,
            "refunded": refund,
            "is_remake": reservation.is_remake,
            "enable_editing": reservation.enable_editing,
        },
    ))
    if commit:
        await session.commit()
    return charged, refund, user.credit_balance


async def remove_polar_plan_credits(user: UserModel, session: AsyncSession) -> None:
    subscription_id = user.polar_subscription_id
    if not subscription_id:
        return

    transactions = (await session.execute(
        select(CreditTransactionModel)
        .where(
            CreditTransactionModel.user_id == user.id,
            CreditTransactionModel.kind.in_(("polar_subscription_credit_grant", "polar_subscription_credit_removal")),
        )
        .order_by(CreditTransactionModel.created_at, CreditTransactionModel.id)
    )).scalars()
    grants = []
    for transaction in transactions:
        if (transaction.details or {}).get("polar_subscription_id") != subscription_id:
            continue
        if transaction.kind == "polar_subscription_credit_removal":
            grants.clear()
        else:
            grants.append(transaction)
    if not grants:
        return

    first_grant = grants[0]
    free_balance = max(0, first_grant.balance_after - first_grant.amount)
    removed = min(sum(grant.amount for grant in grants), max(0, user.credit_balance - free_balance))
    user.credit_balance -= removed
    session.add(CreditTransactionModel(
        user_id=user.id,
        amount=-removed,
        balance_after=user.credit_balance,
        kind="polar_subscription_credit_removal",
        reference_id=f"polar:remove:{first_grant.id}",
        details={"polar_subscription_id": subscription_id, "free_balance": free_balance},
    ))
