import asyncio
import hmac
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.dialects import postgresql

from backend.routers import razorpay_router as payments


@pytest.mark.parametrize("plan_key", ["india_pack", "creator_pro"])
def test_concurrent_verifications_grant_once(monkeypatch, plan_key):
    plan = payments.PLANS[plan_key]
    user = SimpleNamespace(id="user1", credit_balance=400, plan_tier="free")
    order = {
        "id": "order_1", "amount": plan["amount"], "currency": "INR",
        "notes": {"relativ_user_id": user.id, "relativ_plan": plan_key},
    }
    payment = {
        "order_id": order["id"], "amount": order["amount"],
        "currency": "INR", "status": "captured",
    }
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "test")
    monkeypatch.setattr(payments, "provider_call", AsyncMock(
        side_effect=lambda method, path: order if path == "/orders/order_1" else payment
    ))
    request = SimpleNamespace(json=AsyncMock(return_value={
        "razorpay_order_id": order["id"],
        "razorpay_payment_id": "pay_1",
        "razorpay_signature": hmac.digest(b"test", b"order_1|pay_1", "sha256").hex(),
    }))

    ledger = {}
    account = SimpleNamespace(id=user.id, credit_balance=700, plan_tier="free")

    async def race():
        lock = asyncio.Lock()

        class Session:
            owns_lock = False

            async def execute(self, statement):
                compiled = statement.compile(dialect=postgresql.dialect())
                if "FOR UPDATE" in str(compiled):
                    assert statement.get_execution_options()["populate_existing"]
                    await lock.acquire()
                    self.owns_lock = True
                    return SimpleNamespace(scalar_one=lambda: account)
                assert self.owns_lock
                reference, = compiled.params.values()
                prior = ledger.get(reference)
                await asyncio.sleep(0)  # Let the second request attempt the lock.
                return SimpleNamespace(scalar_one_or_none=lambda: prior)

            def add(self, entry):
                self.entry = entry

            async def commit(self):
                assert self.entry.reference_id not in ledger
                ledger[self.entry.reference_id] = self.entry

        async def verify():
            session = Session()
            try:
                return await payments.verify_payment(request, user, session)
            finally:
                if session.owns_lock:
                    lock.release()

        return await asyncio.gather(verify(), verify())

    results = asyncio.run(race())
    assert all(result["success"] for result in results)
    entry, = ledger.values()
    assert entry.amount == plan["credits"]
    assert account.credit_balance == entry.balance_after == 700 + plan["credits"]
    assert account.plan_tier == ("free" if plan_key == "india_pack" else "pro")
