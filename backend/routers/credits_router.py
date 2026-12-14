from datetime import timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import CreditTransactionModel, UserModel
from ..database.session import get_session
from .auth_router import get_current_user
from ..services.credits import (
    CREDITS_PER_CLIP,
    EDIT_POLISH_CREDITS,
    REMAKE_FEE,
    STARTER_CREDITS,
)


router = APIRouter(prefix="/api/v1/credits", tags=["credits"])

# Ledger kinds that consume credits, and the ones that give committed credits
# back. Grants and expired subscription credits never count as usage.
USAGE_KINDS = ("generation_reservation", "remake_reservation")
REFUND_KINDS = ("failed_job_refund", "job_settlement")
HISTORY_LIMIT = 30


def _iso_utc(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


async def _sum_kinds(session: AsyncSession, user_id: str, kinds: tuple[str, ...]) -> int:
    total = (await session.execute(
        select(func.coalesce(func.sum(CreditTransactionModel.amount), 0))
        .where(
            CreditTransactionModel.user_id == user_id,
            CreditTransactionModel.kind.in_(kinds),
        )
    )).scalar()
    return int(total or 0)


@router.get("")
async def get_credits(
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    rows = (await session.execute(
        select(CreditTransactionModel)
        .where(CreditTransactionModel.user_id == user.id)
        .order_by(CreditTransactionModel.created_at.desc())
        .limit(HISTORY_LIMIT)
    )).scalars().all()
    charged = -(await _sum_kinds(session, user.id, USAGE_KINDS))
    refunded = await _sum_kinds(session, user.id, REFUND_KINDS)
    used = max(0, charged - refunded)
    return {
        "balance": user.credit_balance,
        "used": used,
        "starter_credits": STARTER_CREDITS,
        "credits_per_clip": CREDITS_PER_CLIP,
        "edit_polish_credits": EDIT_POLISH_CREDITS,
        "remake_fee": REMAKE_FEE,
        "transactions": [
            {
                "id": row.id,
                "amount": row.amount,
                "balance_after": row.balance_after,
                "kind": row.kind,
                "reference_id": row.reference_id,
                "details": row.details or {},
                "created_at": _iso_utc(row.created_at),
            }
            for row in rows
        ],
    }
