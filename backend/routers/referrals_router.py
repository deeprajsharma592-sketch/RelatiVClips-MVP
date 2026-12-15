import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import ReferralModel, TaskModel, UserModel
from ..database.session import get_session
from ..services.credits import award_referral
from ..services.entitlements import REFERRAL_REWARD_CREDITS
from .auth_router import get_current_user

router = APIRouter(prefix="/api/v1/referrals", tags=["referrals"])


class ClaimRequest(BaseModel):
    code: str = Field(min_length=1, max_length=64)


def generate_code() -> str:
    return "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(10))


async def ensure_code(session: AsyncSession, user_id: str) -> str:
    user = await session.scalar(
        select(UserModel).where(UserModel.id == user_id)
        .with_for_update().execution_options(populate_existing=True)
    )
    if user.referral_code:
        return user.referral_code
    for _ in range(4):
        try:
            async with session.begin_nested():
                user.referral_code = generate_code()
                await session.flush()
            return user.referral_code
        except IntegrityError:
            continue
    raise HTTPException(503, "Could not generate an invite. Try again.")


@router.get("/me")
async def referral_summary(
    response: Response,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    response.headers["Cache-Control"] = "private, no-store"
    code = await ensure_code(session, user.id)
    await session.commit()
    count, earned = (await session.execute(
        select(func.count(), func.coalesce(func.sum(ReferralModel.credits_awarded), 0))
        .where(ReferralModel.referrer_user_id == user.id, ReferralModel.status == "awarded")
    )).one()
    return {
        "referral_code": code,
        "share_url": f"https://relativclips.com/signup?ref={code}",
        "reward_credits": REFERRAL_REWARD_CREDITS,
        "total_referrals": count,
        "credits_earned": earned,
    }


@router.post("/claim")
async def claim_referral(
    payload: ClaimRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    code = payload.code.strip().upper()
    if not code.isascii() or not code.isalnum() or len(code) > 12:
        raise HTTPException(400, "Invalid referral code")
    accounts = (await session.scalars(
        select(UserModel)
        .where(or_(UserModel.id == user.id, UserModel.referral_code == code))
        .order_by(UserModel.id).with_for_update().execution_options(populate_existing=True)
    )).all()
    referrer = next((account for account in accounts if account.referral_code == code), None)
    if not referrer or not referrer.is_active:
        raise HTTPException(400, "Invalid referral code")
    if referrer.id == user.id:
        raise HTTPException(400, "You cannot refer yourself")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if not user.auth_user_id or not user.is_verified or not user.is_active:
        raise HTTPException(403, "Verify your account before claiming")
    if not user.referral_eligible_until or now >= user.referral_eligible_until:
        raise HTTPException(409, "Only new accounts can claim a referral")
    if await session.scalar(select(ReferralModel.id).where(or_(
        ReferralModel.referred_user_id == user.id, ReferralModel.referrer_user_id == user.id,
    )).limit(1)):
        raise HTTPException(409, "Account has already participated in referrals")
    if await session.scalar(select(TaskModel.task_id).where(TaskModel.user_id == user.id).limit(1)):
        raise HTTPException(409, "Referrals must be claimed before your first task")
    session.add(ReferralModel(
        referrer_user_id=referrer.id, referred_user_id=user.id, code_used=code,
        credits_awarded=REFERRAL_REWARD_CREDITS, status="awarded", awarded_at=now,
    ))
    award_referral(session, referrer, user.id)
    await session.commit()
    return {"status": "awarded", "credits_awarded": REFERRAL_REWARD_CREDITS}
