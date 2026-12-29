"""Product entitlements and compute guardrails.

Keep billing, the API, and the UI backed by the same server-side values.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

REFERRAL_REWARD_CREDITS = int(os.getenv("REFERRAL_REWARD_CREDITS", "200"))
if REFERRAL_REWARD_CREDITS <= 0:
    raise ValueError("REFERRAL_REWARD_CREDITS must be positive")

CLIP_CREDIT_COST = 200
EDIT_POLISH_CREDITS = 50
ONBOARDING_CLIPS = 2
ONBOARDING_CREDITS = ONBOARDING_CLIPS * CLIP_CREDIT_COST
REMAKE_BASE_CREDITS = 2 * CLIP_CREDIT_COST

GO_MONTHLY_CREDITS = 20_000
GO_MONTHLY_CLIPS = GO_MONTHLY_CREDITS // CLIP_CREDIT_COST
GO_MAX_SOURCE_SECONDS = 60 * 60
PRO_MONTHLY_CREDITS = 60_000
PRO_MONTHLY_CLIPS = PRO_MONTHLY_CREDITS // CLIP_CREDIT_COST
PRO_MAX_SOURCE_SECONDS = 60 * 60
MAX_MONTHLY_CREDITS = 200_000
MAX_MONTHLY_CLIPS = MAX_MONTHLY_CREDITS // CLIP_CREDIT_COST
MAX_MAX_SOURCE_SECONDS = 90 * 60
CLIP_RETENTION_DAYS = 7

PLAN_CATALOG = {
    "creator_go": {
        "credits": GO_MONTHLY_CREDITS,
        "clips": GO_MONTHLY_CLIPS,
        "price_cents": 1199,
        "source_limit_seconds": GO_MAX_SOURCE_SECONDS,
        "concurrency": 1,
    },
    "creator_pro": {
        "credits": PRO_MONTHLY_CREDITS,
        "clips": PRO_MONTHLY_CLIPS,
        "price_cents": 2499,
        "source_limit_seconds": PRO_MAX_SOURCE_SECONDS,
        "concurrency": 1,
    },
    "creator_max": {
        "credits": MAX_MONTHLY_CREDITS,
        "clips": MAX_MONTHLY_CLIPS,
        "price_cents": 4999,
        "source_limit_seconds": MAX_MAX_SOURCE_SECONDS,
        "concurrency": 2,
    },
}

# Go calibration starts with Claude Haiku 5.5 and uses only the strict
# fallbacks defined in backend.llm.chain.
GO_LLM_MODEL = "claude-haiku-5-5"

FACELESS_SCRIPT_ONLY_CREDITS = 100
FACELESS_BUDGET_STORY_CREDITS = 200
FACELESS_STANDARD_STORY_CREDITS = 500
FACELESS_FRAME_REDRAW_SCHNELL_CREDITS = 30
FACELESS_FRAME_REDRAW_KLEIN_CREDITS = 100
FACELESS_CREDITS_CATALOG = {
    "byo": {
        "credits": FACELESS_SCRIPT_ONLY_CREDITS,
        "label": "BYO Images (Script + Storyboard)",
        "image_model": "none",
        "redraw_credits": 0,
    },
    "budget": {
        "credits": FACELESS_BUDGET_STORY_CREDITS,
        "label": "Budget (FLUX.1 Schnell)",
        "image_model": "black-forest-labs/flux.1-schnell",
        "redraw_credits": FACELESS_FRAME_REDRAW_SCHNELL_CREDITS,
    },
    "standard": {
        "credits": FACELESS_STANDARD_STORY_CREDITS,
        "label": "Standard (FLUX.2 Klein 4B)",
        "image_model": "black-forest-labs/flux.2-klein-4b",
        "redraw_credits": FACELESS_FRAME_REDRAW_KLEIN_CREDITS,
    },
}

STARTER_PACK_CREDITS = 10_000
CREATOR_PACK_CREDITS = 24_000
INDIA_PACK_CREDITS = 12_000

CREDIT_PACK_CATALOG = {
    "starter_pack": {
        "label": "Starter Pack",
        "credits": STARTER_PACK_CREDITS,
        "price_usd_cents": 900,
        "currency": "USD",
        "display_price": "$9",
    },
    "creator_pack": {
        "label": "Creator Pack",
        "credits": CREATOR_PACK_CREDITS,
        "price_usd_cents": 1900,
        "currency": "USD",
        "display_price": "$19",
    },
    "india_pack": {
        "label": "India Pack",
        "credits": INDIA_PACK_CREDITS,
        "price_inr_paise": 49_900,
        "currency": "INR",
        "display_price": "₹499",
    },
}

# Monthly FLUX.2 Klein 4B Faceless story cap per plan to preserve >55% margin on Max.
FACELESS_MONTHLY_KLEIN_CAP = {
    "go": 35,
    "pro": 80,
    "max": 160,
}


def source_limit_seconds(plan_tier: str, *, is_admin: bool = False) -> int | None:
    if is_admin:
        return None
    return {
        "free": GO_MAX_SOURCE_SECONDS,
        "go": GO_MAX_SOURCE_SECONDS,
        "creator_go": GO_MAX_SOURCE_SECONDS,
        "pro": PRO_MAX_SOURCE_SECONDS,
        "creator_pro": PRO_MAX_SOURCE_SECONDS,
        "max": MAX_MAX_SOURCE_SECONDS,
        "creator_max": MAX_MAX_SOURCE_SECONDS,
    }.get((plan_tier or "free").lower(), GO_MAX_SOURCE_SECONDS)


def concurrency_limit(plan_tier: str) -> int:
    return 2 if (plan_tier or "free").lower() in {"max", "creator_max"} else 1


def normalize_plan_key(value: str | None) -> str | None:
    aliases = {
        "go": "creator_go",
        "creator_go": "creator_go",
        "pro": "creator_pro",
        "creator_pro": "creator_pro",
        "max": "creator_max",
        "creator_max": "creator_max",
    }
    return aliases.get((value or "").strip().lower())


def subscription_ended(user) -> bool:
    """True when the paid subscription no longer grants benefits.

    ``cancel_at_period_end`` alone is not an ending: the customer paid for the
    current period and keeps access until ``polar_current_period_end``.
    """
    status = str(getattr(user, "polar_subscription_status", "") or "").strip().lower()
    if status in {"revoked", "ended", "incomplete_expired", "unpaid"}:
        return True
    period_end = getattr(user, "polar_current_period_end", None)
    if status == "canceled" and (
        period_end is None or not getattr(user, "polar_cancel_at_period_end", False)
    ):
        return True
    if period_end is not None:
        if period_end.tzinfo is None:
            period_end = period_end.replace(tzinfo=timezone.utc)
        return period_end <= datetime.now(timezone.utc)
    return False


def effective_plan_tier(user) -> str:
    """Return the plan the user should actually receive right now.

    Polar keeps a cancel-at-period-end subscription *active with benefits*
    until ``current_period_end``. Only a subscription that has actually ended
    (or a period that has elapsed) drops the account to Free.
    """
    if subscription_ended(user):
        return "free"
    return user.plan_tier
