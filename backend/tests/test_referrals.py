from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from backend.database.models import CreditTransactionModel, ReferralModel, TaskModel, UserModel
from backend.routers.auth_router import referral_deadline, grant_referral_eligibility
from backend.routers.referrals_router import ClaimRequest, claim_referral, referral_summary
from backend.services.entitlements import REFERRAL_REWARD_CREDITS


@pytest_asyncio.fixture
async def accounts():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in (UserModel, TaskModel, ReferralModel, CreditTransactionModel):
            await conn.run_sync(model.__table__.create)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        owner, friend = [
            UserModel(id=name, auth_user_id=name, email=f"{name}@example.org", role="creator",
                      is_verified=True, credit_balance=400,
                      referral_eligible_until=referral_deadline({"created_at": datetime.now(timezone.utc).isoformat()}))
            for name in ("owner", "friend")
        ]
        session.add_all([owner, friend])
        await session.commit()
        summary = await referral_summary(Response(), owner, session)
        yield session, owner, friend, summary
    await engine.dispose()


@pytest.mark.asyncio
async def test_ledger_failure_rolls_back_reward(accounts):
    session, owner, friend, summary = accounts
    session.add(CreditTransactionModel(
        user_id=owner.id, amount=1, balance_after=400, kind="referral_reward",
        reference_id=f"referral:{friend.id}",
    ))
    await session.commit()
    with pytest.raises(IntegrityError):
        await claim_referral(ClaimRequest(code=summary["referral_code"]), friend, session)
    await session.rollback()
    await session.refresh(owner)
    assert owner.credit_balance == 400
    assert not await session.scalar(select(ReferralModel.id))


@pytest.mark.asyncio
async def test_code_and_reward(accounts):
    session, owner, friend, summary = accounts
    code = summary["referral_code"]
    assert len(code) == 10 and code.isalnum() and code == code.upper()
    assert summary["share_url"] == f"https://relativclips.com/signup?ref={code}"
    assert summary == await referral_summary(Response(), owner, session)
    await claim_referral(ClaimRequest(code=f" {code.lower()} "), friend, session)
    ledger = (await session.scalars(select(CreditTransactionModel))).one()
    assert ledger.kind == "referral_reward" and ledger.user_id == owner.id
    assert ledger.amount == REFERRAL_REWARD_CREDITS
    assert ledger.balance_after == owner.credit_balance == 400 + REFERRAL_REWARD_CREDITS
    assert friend.credit_balance == 400
    stats = await referral_summary(Response(), owner, session)
    assert stats["total_referrals"] == 1
    assert stats["credits_earned"] == REFERRAL_REWARD_CREDITS
    with pytest.raises(HTTPException) as duplicate:
        await claim_referral(ClaimRequest(code=code), friend, session)
    assert duplicate.value.status_code == 409
    assert (await session.scalars(select(ReferralModel))).one().code_used == code
    assert (await session.scalars(select(CreditTransactionModel))).one().id == ledger.id


@pytest.mark.asyncio
@pytest.mark.parametrize("case,status", [
    ("self", 400), ("invalid", 400), ("legacy", 409), ("expired", 409),
    ("task", 409), ("unverified", 403),
])
async def test_ineligible(accounts, case, status):
    session, owner, friend, summary = accounts
    if case == "legacy":
        friend.referral_eligible_until = None
    if case == "expired":
        friend.referral_eligible_until = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
    if case == "task":
        session.add(TaskModel(user_id=friend.id, url="https://example.org"))
    if case == "unverified":
        friend.is_verified = False
    await session.commit()
    request = ClaimRequest(code="unknown" if case == "invalid" else summary["referral_code"])
    with pytest.raises(HTTPException) as error:
        await claim_referral(request, owner if case == "self" else friend, session)
    assert error.value.status_code == status
    assert owner.credit_balance == 400
    assert not await session.scalar(select(ReferralModel.id))
    assert not await session.scalar(select(CreditTransactionModel.id))


def test_referral_deadline_uses_supabase_creation():
    created = datetime.now(timezone.utc) - timedelta(hours=2)
    assert referral_deadline({"created_at": created.isoformat()}) == (
        created.replace(tzinfo=None) + timedelta(hours=24)
    )
    assert referral_deadline({"created_at": created.replace(tzinfo=None).isoformat()}) is None
    assert referral_deadline({}) is None
    assert referral_deadline({"created_at": "not-a-date"}) is None


@pytest.mark.asyncio
async def test_missing_trigger_deadline_is_rebuilt_for_a_new_identity(accounts):
    session, _, friend, _ = accounts
    now = datetime.now(timezone.utc)
    friend.referral_eligible_until = None
    friend.created_at = now.replace(tzinfo=None) - timedelta(hours=1)
    await session.commit()
    identity = {"id": friend.auth_user_id, "created_at": (now - timedelta(hours=1)).isoformat()}
    assert await grant_referral_eligibility(session, friend, identity) is True
    assert friend.referral_eligible_until == now.replace(tzinfo=None) + timedelta(hours=23)
    assert await grant_referral_eligibility(session, friend, identity) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["old_identity", "legacy_row", "task", "referral"])
async def test_eligibility_repair_refuses_used_or_old_accounts(accounts, case):
    session, owner, friend, _ = accounts
    now = datetime.now(timezone.utc)
    friend.referral_eligible_until = None
    identity = {"id": friend.auth_user_id, "created_at": (now - timedelta(hours=1)).isoformat()}
    if case == "old_identity":
        identity["created_at"] = (now - timedelta(hours=25)).isoformat()
    elif case == "legacy_row":
        friend.created_at = now.replace(tzinfo=None) - timedelta(days=30)
    elif case == "task":
        session.add(TaskModel(user_id=friend.id, url="https://example.org"))
    else:
        session.add(ReferralModel(
            referrer_user_id=owner.id, referred_user_id=friend.id,
            code_used="ABC", credits_awarded=REFERRAL_REWARD_CREDITS, status="awarded",
        ))
    await session.commit()
    assert await grant_referral_eligibility(session, friend, identity) is False
    assert friend.referral_eligible_until is None
