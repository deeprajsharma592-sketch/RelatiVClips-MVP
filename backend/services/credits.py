"""Atomic creator-credit accounting.

Pricing:
  * generation: 200 credits per requested/output clip
  * editing polish (optional): +100 credits per requested/output clip
  * remake: 400-credit fee + 200 credits per requested/output clip (+100 if editing enabled)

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
    REMAKE_BASE_CREDITS,
)


STARTER_CREDITS = ONBOARDING_CREDITS
CREDITS_PER_CLIP = CLIP_CREDIT_COST
EDITING_CREDITS_PER_CLIP = EDIT_POLISH_CREDITS
REMAKE_FEE = REMAKE_BASE_CREDITS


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
            clip_count,
            is_remake,
            prior.balance_after,
            enable_editing=prior_editing,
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
        },
    ))
    await session.commit()
    return CreditReservation(
        user.id,
        task_id,
        cost,
        clip_count,
        is_remake,
        user.credit_balance,
        enable_editing=enable_editing,
    )


async def settle_job(
    session: AsyncSession,
    reservation: CreditReservation,
    *,
    output_clips: int,
    failed: bool = False,
) -> int:
    """Settle once and return the user's resulting balance."""
    reference = f"task:{reservation.task_id}:settle"
    prior = await _existing(session, reference)
    if prior:
        return prior.balance_after

    user = (await session.execute(
        select(UserModel).where(UserModel.id == reservation.user_id).with_for_update()
    )).scalar_one_or_none()
    if user is None:
        return 0

    actual = 0 if failed or output_clips <= 0 else calculate_credit_cost(
        output_clips,
        is_remake=reservation.is_remake,
        enable_editing=reservation.enable_editing,
    )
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
            "charged": actual,
            "refunded": refund,
            "is_remake": reservation.is_remake,
            "enable_editing": reservation.enable_editing,
        },
    ))
    await session.commit()
    return user.credit_balance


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
