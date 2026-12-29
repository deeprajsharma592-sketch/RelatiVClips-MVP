from datetime import datetime, timedelta
from types import SimpleNamespace

from backend.services.entitlements import (
    CLIP_CREDIT_COST,
    GO_MONTHLY_CLIPS,
    GO_MONTHLY_CREDITS,
    PLAN_CATALOG,
    concurrency_limit,
    effective_plan_tier,
    source_limit_seconds,
    subscription_ended,
)


def test_go_allowance_is_exactly_100_clips():
    assert CLIP_CREDIT_COST == 200
    assert GO_MONTHLY_CREDITS == 20_000
    assert GO_MONTHLY_CLIPS == 100


def test_starter_source_limit_and_admin_bypass():
    assert source_limit_seconds("free") == 60 * 60
    assert source_limit_seconds("go") == 60 * 60
    assert source_limit_seconds("go", is_admin=True) is None


def test_creator_plan_catalog_and_limits():
    assert PLAN_CATALOG["creator_go"]["credits"] == 20_000
    assert PLAN_CATALOG["creator_pro"]["credits"] == 60_000
    assert PLAN_CATALOG["creator_max"]["credits"] == 200_000
    assert source_limit_seconds("creator_go") == 60 * 60
    assert source_limit_seconds("creator_pro") == 60 * 60
    assert source_limit_seconds("creator_max") == 90 * 60
    assert concurrency_limit("creator_pro") == 1
    assert concurrency_limit("creator_max") == 2


def _subscription(**overrides):
    values = {
        "plan_tier": "creator_go",
        "polar_subscription_status": "active",
        "polar_cancel_at_period_end": False,
        "polar_current_period_end": datetime.utcnow() + timedelta(days=10),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_cancel_at_period_end_keeps_plan_until_period_end():
    user = _subscription(polar_cancel_at_period_end=True)
    assert subscription_ended(user) is False
    assert effective_plan_tier(user) == "creator_go"


def test_elapsed_period_drops_to_free():
    user = _subscription(polar_current_period_end=datetime.utcnow() - timedelta(seconds=1))
    assert subscription_ended(user) is True
    assert effective_plan_tier(user) == "free"


def test_ended_statuses_drop_to_free():
    assert effective_plan_tier(_subscription(polar_subscription_status="canceled")) == "free"
    assert effective_plan_tier(_subscription(polar_subscription_status="revoked")) == "free"
    assert effective_plan_tier(_subscription(polar_subscription_status="ended")) == "free"


def test_plan_survives_without_a_polar_period():
    user = _subscription(polar_subscription_status="none", polar_current_period_end=None)
    assert subscription_ended(user) is False
    assert effective_plan_tier(user) == "creator_go"


def test_canceled_webhook_keeps_paid_period_only_until_expiry():
    user = _subscription(polar_subscription_status="canceled", polar_cancel_at_period_end=True)
    assert effective_plan_tier(user) == "creator_go"
    user.polar_current_period_end = datetime.utcnow() - timedelta(seconds=1)
    assert effective_plan_tier(user) == "free"
    user.polar_current_period_end = None
    assert effective_plan_tier(user) == "free"


def test_revocation_overrides_scheduled_cancellation():
    user = _subscription(polar_subscription_status="revoked", polar_cancel_at_period_end=True)
    assert effective_plan_tier(user) == "free"
