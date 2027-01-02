"""Offline regression tests for expired Supabase sessions and role/admin isolation.

Every test drives real FastAPI routers and dependencies (``get_current_user``,
``require_admin``, ``_require_admin_identity``, and per-route role/owner checks)
over ASGI against an isolated in-memory SQLite database. Only the outbound
Supabase Auth HTTP call is mocked; no real credentials or network calls exist.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import jwt
import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import backend.auth_utils as auth_utils
from backend import main
from backend.database import session as db
from backend.database.models import (
    AdminTwoFactorChallengeModel,
    AuditLogModel,
    BrandProfileModel,
    CampaignClaimModel,
    CampaignClipModel,
    CampaignModel,
    CampaignStatus,
    ClaimStatus,
    ClipModel,
    ClipperProfileModel,
    CreatorProfileModel,
    CreditTransactionModel,
    OutreachCampaignModel,
    OutreachDraftModel,
    OutreachLeadModel,
    SessionModel,
    TaskModel,
    UserFeedbackRequestModel,
    UserModel,
    UserRole,
)
from backend.routers import admin_router, auth_router, intake_router, outreach_router
from backend.routers.admin_router import require_admin
from backend.services import supabase_auth

JWT_SECRET = "synthetic-step7-jwt-secret-at-least-32-bytes-long"
EXPIRED_BEARER = "expired-supabase-access-token"  # noqa: S105 - synthetic test fixture
FOUNDER_EMAIL = "siddharth@relativclips.com"
UNLISTED_COMPANY_EMAIL = "random@relativclips.com"

IDENTITIES: dict[str, dict[str, Any]] = {
    "creator": {
        "id": "u-creator-1",
        "auth_user_id": "auth-creator-1",
        "email": "creator1@example.test",
        "role": UserRole.CREATOR.value,
        "name": "Creator One",
        "is_admin": False,
    },
    "brand_a": {
        "id": "u-brand-a",
        "auth_user_id": "auth-brand-a",
        "email": "branda@example.test",
        "role": UserRole.BRAND.value,
        "name": "Brand A",
        "is_admin": False,
    },
    "brand_b": {
        "id": "u-brand-b",
        "auth_user_id": "auth-brand-b",
        "email": "brandb@example.test",
        "role": UserRole.BRAND.value,
        "name": "Brand B",
        "is_admin": False,
    },
    "clipper_a": {
        "id": "u-clipper-a",
        "auth_user_id": "auth-clipper-a",
        "email": "clippera@example.test",
        "role": UserRole.CLIPPER.value,
        "name": "Clipper A",
        "is_admin": False,
    },
    "clipper_b": {
        "id": "u-clipper-b",
        "auth_user_id": "auth-clipper-b",
        "email": "clipperb@example.test",
        "role": UserRole.CLIPPER.value,
        "name": "Clipper B",
        "is_admin": False,
    },
    "fake_admin": {
        "id": "u-fake-admin",
        "auth_user_id": "auth-fake-admin",
        "email": "attacker@example.test",
        "role": UserRole.CREATOR.value,
        "name": "Spoofed Flag",
        "is_admin": True,
    },
    "unlisted_staff": {
        "id": "u-unlisted-staff",
        "auth_user_id": "auth-unlisted-staff",
        "email": UNLISTED_COMPANY_EMAIL,
        "role": UserRole.CREATOR.value,
        "name": "Unlisted Domain User",
        "is_admin": False,
    },
    "founder_unverified": {
        "id": "u-founder-unverified",
        "auth_user_id": "auth-founder-unverified",
        "email": "deepraj@relativclips.com",
        "role": UserRole.CREATOR.value,
        "name": "Founder Unverified",
        "is_admin": True,
        "is_verified": False,
        "email_verified_at": None,
        "email_confirmed_at": None,
    },
    "founder_brand": {
        "id": "u-founder-brand",
        "auth_user_id": "auth-founder-brand",
        "email": FOUNDER_EMAIL,
        "role": UserRole.BRAND.value,
        "name": "Founder Account",
        "is_admin": True,
    },
    "disabled_creator": {
        "id": "u-disabled",
        "auth_user_id": "auth-disabled",
        "email": "disabled@example.test",
        "role": UserRole.CREATOR.value,
        "name": "Disabled User",
        "is_admin": False,
        "is_active": False,
    },
    "unconfirmed_supabase": {
        "id": "u-unconfirmed",
        "auth_user_id": "auth-unconfirmed",
        "email": "unconfirmed@example.test",
        "role": UserRole.CREATOR.value,
        "name": "Unconfirmed User",
        "is_admin": False,
        "email_confirmed_at": None,
    },
}


def _bearer(alias: str) -> dict[str, str]:
    return {"Authorization": f"Bearer tok-{alias}"}


def _collect_dependency_calls(dependant: Any) -> set[Any]:
    calls: set[Any] = set()
    call = getattr(dependant, "call", None)
    if call is not None:
        calls.add(call)
    for sub in getattr(dependant, "dependencies", ()) or ():
        calls.update(_collect_dependency_calls(sub))
    return calls


@pytest_asyncio.fixture
async def auth_env(monkeypatch):
    """Real FastAPI app backed by an isolated SQLite DB and stubbed Supabase verifier."""
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in (
            UserModel,
            CreatorProfileModel,
            BrandProfileModel,
            ClipperProfileModel,
            CreditTransactionModel,
            SessionModel,
            TaskModel,
            ClipModel,
            CampaignModel,
            CampaignClaimModel,
            CampaignClipModel,
            AuditLogModel,
            AdminTwoFactorChallengeModel,
            OutreachCampaignModel,
            OutreachLeadModel,
            OutreachDraftModel,
            UserFeedbackRequestModel,
        ):
            await conn.run_sync(model.__table__.create)

    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    now = datetime.utcnow()

    async with maker() as seed:
        for alias, spec in IDENTITIES.items():
            verified = spec.get("is_verified", True)
            verified_at = spec["email_verified_at"] if "email_verified_at" in spec else (now if verified else None)
            user = UserModel(
                id=spec["id"],
                auth_user_id=spec["auth_user_id"],
                email=spec["email"],
                name=spec["name"],
                role=spec["role"],
                is_active=spec.get("is_active", True),
                is_verified=verified,
                email_verified_at=verified_at,
                is_admin=spec["is_admin"],
                credit_balance=400,
                created_at=now,
            )
            seed.add(user)
            await seed.flush()
            if spec["role"] == UserRole.CREATOR.value:
                seed.add(CreatorProfileModel(user_id=user.id, niche="tech"))
            elif spec["role"] == UserRole.BRAND.value:
                seed.add(BrandProfileModel(user_id=user.id, company_name=spec["name"]))
            elif spec["role"] == UserRole.CLIPPER.value:
                seed.add(ClipperProfileModel(user_id=user.id, handle=f"@{alias}"))

        live_campaign = CampaignModel(
            id="camp-live-a",
            brand_user_id=IDENTITIES["brand_a"]["id"],
            name="Brand A Live Campaign",
            brief="Create sharp 30s vertical cuts.",
            cpm_cents=700,
            budget_cents=50_000,
            slots_total=5,
            slots_filled=1,
            status=CampaignStatus.LIVE.value,
            created_at=now,
        )
        draft_campaign = CampaignModel(
            id="camp-draft-a",
            brand_user_id=IDENTITIES["brand_a"]["id"],
            name="Brand A Draft Campaign",
            brief="Internal draft campaign brief.",
            cpm_cents=700,
            budget_cents=25_000,
            slots_total=3,
            slots_filled=0,
            status=CampaignStatus.DRAFT.value,
            created_at=now,
        )
        cancelled_campaign = CampaignModel(
            id="camp-cancelled-a",
            brand_user_id=IDENTITIES["brand_a"]["id"],
            name="Brand A Cancelled Campaign",
            brief="Archived campaign brief text.",
            cpm_cents=700,
            budget_cents=25_000,
            slots_total=3,
            slots_filled=0,
            status=CampaignStatus.CANCELLED.value,
            created_at=now,
        )
        seed.add_all([live_campaign, draft_campaign, cancelled_campaign])
        await seed.flush()

        claim_open = CampaignClaimModel(
            id="claim-open-a",
            campaign_id=live_campaign.id,
            clipper_user_id=IDENTITIES["clipper_a"]["id"],
            status=ClaimStatus.CLAIMED.value,
            claimed_at=now,
            deadline_at=now + timedelta(days=5),
        )
        claim_submitted = CampaignClaimModel(
            id="claim-sub-a",
            campaign_id=live_campaign.id,
            clipper_user_id=IDENTITIES["clipper_a"]["id"],
            status=ClaimStatus.SUBMITTED.value,
            claimed_at=now,
            submitted_at=now,
            deadline_at=now + timedelta(days=5),
        )
        seed.add_all([claim_open, claim_submitted])
        await seed.flush()

        seed.add(
            CampaignClipModel(
                id="clip-sub-a",
                campaign_id=live_campaign.id,
                claim_id=claim_submitted.id,
                clipper_user_id=IDENTITIES["clipper_a"]["id"],
                title="Submitted clip A",
                hook="Opening hook line",
                caption="Caption body text",
                platform="tiktok",
                posted_url="https://example.test/video/1",
                duration_s=30,
                status="submitted",
                submitted_at=now,
            )
        )
        await seed.commit()

    async def override_session():
        async with maker() as db_session:
            yield db_session

    async def fake_verify(token: str) -> dict[str, Any]:
        if token == EXPIRED_BEARER:
            raise HTTPException(status_code=401, detail="Your session is invalid or expired")
        if token.startswith("tok-"):
            alias = token[4:]
            spec = IDENTITIES.get(alias)
            if spec is not None:
                confirmed = spec.get("email_confirmed_at", "2026-12-01T00:05:00Z")
                return {
                    "id": spec["auth_user_id"],
                    "email": spec["email"],
                    "email_confirmed_at": confirmed,
                    "created_at": "2026-12-01T00:00:00Z",
                    "user_metadata": {"name": spec["name"]},
                }
        raise HTTPException(status_code=401, detail="Your session is invalid or expired")

    monkeypatch.setattr(auth_utils, "JWT_SECRET", JWT_SECRET)
    monkeypatch.setattr(auth_utils, "COOKIE_SECURE", True)
    monkeypatch.setattr(db, "async_session", maker)
    monkeypatch.setattr(admin_router, "async_session", maker)
    monkeypatch.setattr(auth_router, "get_verified_supabase_user", fake_verify)
    monkeypatch.setattr(auth_router, "is_supabase_auth_configured", lambda: True)
    monkeypatch.setenv("PIPELINE_ROLE", "api")

    main.app.dependency_overrides[db.get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app),
            base_url="https://relativclips.com",
        ) as client:
            yield {"client": client, "maker": maker}
    finally:
        main.app.dependency_overrides.pop(db.get_session, None)
        await engine.dispose()


# ─── Supabase Auth bridge failure modes ────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status_code", "payload", "expected_status"),
    [
        (401, {"msg": "token is expired"}, 401),
        (403, {"msg": "forbidden"}, 401),
        (502, {"msg": "upstream down"}, 503),
        (200, {"id": "only-id-no-email"}, 401),
    ],
)
async def test_supabase_auth_bridge_rejects_expired_or_invalid_responses(
    monkeypatch, status_code: int, payload: dict[str, Any], expected_status: int
):
    monkeypatch.setattr(supabase_auth, "SUPABASE_URL", "https://supabase.example.test")
    monkeypatch.setattr(supabase_auth, "SUPABASE_PUBLISHABLE_KEY", "synthetic-key")

    class _FakeClient:
        def __init__(self, **_kwargs: Any):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc: Any):
            return False

        async def get(self, *_args: Any, **_kwargs: Any):
            return httpx.Response(status_code, json=payload)

    monkeypatch.setattr(supabase_auth.httpx, "AsyncClient", _FakeClient)
    with pytest.raises(HTTPException) as exc_info:
        await supabase_auth.get_verified_supabase_user(EXPIRED_BEARER)
    assert exc_info.value.status_code == expected_status


@pytest.mark.asyncio
async def test_supabase_auth_bridge_fails_closed_on_network_error(monkeypatch):
    monkeypatch.setattr(supabase_auth, "SUPABASE_URL", "https://supabase.example.test")
    monkeypatch.setattr(supabase_auth, "SUPABASE_PUBLISHABLE_KEY", "synthetic-key")

    class _DownClient:
        def __init__(self, **_kwargs: Any):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc: Any):
            return False

        async def get(self, *_args: Any, **_kwargs: Any):
            raise httpx.ConnectError("offline")

    monkeypatch.setattr(supabase_auth.httpx, "AsyncClient", _DownClient)
    with pytest.raises(HTTPException) as exc_info:
        await supabase_auth.get_verified_supabase_user(EXPIRED_BEARER)
    assert exc_info.value.status_code == 503


# ─── Expired / missing / legacy / revoked sessions on real routes ──────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/auth/me",
        "/api/v1/dashboard/brand",
        "/api/v1/dashboard/clipper",
        "/api/v1/dashboard/creator",
        "/api/v1/taste/preferences",
        "/api/v1/taste/profile",
        "/api/v1/me/claims",
        "/api/v1/me/clips",
        "/api/v1/clips/pending-review",
        "/api/v1/admin/overview",
        "/api/v1/admin/edit-ops",
        "/api/v1/admin/records?collection=users",
        "/api/v1/admin/outreach/keys",
        "/api/v1/intake/counts",
    ],
)
async def test_missing_and_expired_supabase_sessions_fail_with_401(auth_env, path: str):
    client = auth_env["client"]
    assert (await client.get(path)).status_code == 401
    expired = await client.get(path, headers={"Authorization": f"Bearer {EXPIRED_BEARER}"})
    assert expired.status_code == 401
    assert (await client.get(path, headers={"Authorization": "Basic dXNlcjpwYXNz"})).status_code == 401
    assert (await client.get(path, headers={"Authorization": "Bearer   "})).status_code == 401


@pytest.mark.asyncio
async def test_public_campaigns_route_with_expired_bearer_only_exposes_live_campaigns(auth_env):
    client = auth_env["client"]
    res = await client.get(
        "/api/v1/campaigns",
        headers={"Authorization": f"Bearer {EXPIRED_BEARER}"},
    )
    assert res.status_code == 200
    ids = {item["id"] for item in res.json()["items"]}
    assert ids == {"camp-live-a"}
    assert "camp-draft-a" not in ids
    assert "camp-cancelled-a" not in ids


@pytest.mark.asyncio
async def test_legacy_cookie_disabled_and_unverified_accounts_are_rejected(auth_env):
    client = auth_env["client"]
    maker = auth_env["maker"]

    # Non-passkey legacy JWT cookie (no amr) must fail closed when Supabase Auth is enabled.
    legacy_tok, legacy_jti, legacy_exp = auth_utils.create_access_token(
        user_id=IDENTITIES["creator"]["id"],
        role=UserRole.CREATOR.value,
        email=IDENTITIES["creator"]["email"],
    )
    async with maker() as session:
        session.add(
            SessionModel(
                id="legacy-sess-1",
                user_id=IDENTITIES["creator"]["id"],
                jwt_jti=legacy_jti,
                expires_at=legacy_exp,
            )
        )
        await session.commit()

    legacy_res = await client.get("/api/v1/auth/me", cookies={"relativ_session": legacy_tok})
    assert legacy_res.status_code == 401

    # Unconfirmed email and disabled accounts fail with 403 even with a live Supabase token.
    assert (await client.get("/api/v1/auth/me", headers=_bearer("unconfirmed_supabase"))).status_code == 403
    assert (await client.get("/api/v1/auth/me", headers=_bearer("disabled_creator"))).status_code == 403


@pytest.mark.asyncio
async def test_expired_and_revoked_admin_passkey_cookies_fail_with_401(auth_env):
    client = auth_env["client"]
    maker = auth_env["maker"]
    founder = IDENTITIES["founder_brand"]
    twofa = auth_utils.create_admin_2fa_token(user_id=founder["id"], email=founder["email"])

    now = datetime.now(timezone.utc)
    expired_passkey = jwt.encode(
        {
            "sub": founder["id"],
            "role": founder["role"],
            "email": founder["email"],
            "jti": "expired-passkey-jti",
            "amr": "passkey",
            "iat": int((now - timedelta(hours=2)).timestamp()),
            "exp": int((now - timedelta(minutes=5)).timestamp()),
        },
        JWT_SECRET,
        algorithm=auth_utils.JWT_ALGORITHM,
    )
    assert (
        await client.get(
            "/api/v1/admin/overview",
            cookies={"relativ_session": expired_passkey, "relativ_admin_2fa": twofa},
        )
    ).status_code == 401

    revoked_tok, revoked_jti, revoked_exp = auth_utils.create_access_token(
        user_id=founder["id"],
        role=founder["role"],
        email=founder["email"],
        auth_method="passkey",
    )
    async with maker() as session:
        session.add(
            SessionModel(
                id="revoked-passkey-sess",
                user_id=founder["id"],
                jwt_jti=revoked_jti,
                expires_at=revoked_exp,
                revoked_at=datetime.utcnow(),
            )
        )
        await session.commit()

    assert (
        await client.get(
            "/api/v1/admin/overview",
            cookies={"relativ_session": revoked_tok, "relativ_admin_2fa": twofa},
        )
    ).status_code == 401


# ─── Admin route dependency wiring & permission isolation ──────────────────


def test_private_admin_outreach_and_intake_routes_depend_on_require_admin():
    public_admin_paths = {
        "/api/v1/admin/2fa/challenge",
        "/api/v1/admin/2fa/verify",
        "/api/v1/admin/recovery/start",
        "/api/v1/admin/passkey/status",
        "/api/v1/admin/passkey/register/options",
        "/api/v1/admin/passkey/register/verify",
        "/api/v1/admin/passkey/login/options",
        "/api/v1/admin/passkey/login/verify",
    }
    checked = 0
    # FastAPI stores included APIRouters as _IncludedRouter wrappers on app.routes,
    # so inspect the real mounted router objects' APIRoute dependants directly.
    for route in (*admin_router.router.routes, *outreach_router.router.routes, *intake_router.router.routes):
        path = getattr(route, "path", "")
        dependant = getattr(route, "dependant", None)
        if not dependant:
            continue
        must_require_admin = (
            path.startswith("/api/v1/admin/outreach")
            or path == "/api/v1/intake/counts"
            or (path.startswith("/api/v1/admin/") and path not in public_admin_paths)
        )
        if must_require_admin:
            assert require_admin in _collect_dependency_calls(dependant), f"Missing require_admin on {path}"
            checked += 1
    assert checked >= 25


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/admin/overview",
        "/api/v1/admin/edit-ops",
        "/api/v1/admin/records?collection=users",
        "/api/v1/admin/outreach/keys",
        "/api/v1/admin/outreach/overview",
        "/api/v1/intake/counts",
    ],
)
@pytest.mark.parametrize("alias", ["creator", "brand_a", "clipper_a", "fake_admin", "unlisted_staff", "founder_unverified"])
async def test_non_admin_and_unverified_identities_get_403_on_admin_routes(auth_env, path: str, alias: str):
    client = auth_env["client"]
    spec = IDENTITIES[alias]
    # Even if an attacker somehow presented a signed 2FA cookie for their own account,
    # _require_admin_identity must still reject them with 403.
    forged_own_2fa = auth_utils.create_admin_2fa_token(user_id=spec["id"], email=spec["email"])
    res = await client.get(
        path,
        headers=_bearer(alias),
        cookies={"relativ_admin_2fa": forged_own_2fa},
    )
    assert res.status_code == 403, f"{alias} unexpectedly got {res.status_code} on {path}: {res.text}"


@pytest.mark.asyncio
async def test_unverified_founder_passkey_session_is_denied_by_require_admin(auth_env):
    client = auth_env["client"]
    maker = auth_env["maker"]
    founder = IDENTITIES["founder_unverified"]
    tok, jti, exp = auth_utils.create_access_token(
        user_id=founder["id"],
        role=founder["role"],
        email=founder["email"],
        auth_method="passkey",
    )
    async with maker() as session:
        session.add(
            SessionModel(
                id="unverified-founder-passkey",
                user_id=founder["id"],
                jwt_jti=jti,
                expires_at=exp,
            )
        )
        await session.commit()
    twofa = auth_utils.create_admin_2fa_token(user_id=founder["id"], email=founder["email"])
    res = await client.get(
        "/api/v1/admin/overview",
        cookies={"relativ_session": tok, "relativ_admin_2fa": twofa},
    )
    assert res.status_code == 403
    assert "Verify this email" in res.json()["detail"]


@pytest.mark.asyncio
async def test_admin_2fa_cookie_missing_expired_wrong_user_and_wrong_purpose_denied(auth_env):
    client = auth_env["client"]
    founder = IDENTITIES["founder_brand"]
    headers = _bearer("founder_brand")

    assert (await client.get("/api/v1/admin/overview", headers=headers)).status_code == 403

    other_user_2fa = auth_utils.create_admin_2fa_token(
        user_id=IDENTITIES["creator"]["id"],
        email=IDENTITIES["creator"]["email"],
    )
    assert (
        await client.get("/api/v1/admin/overview", headers=headers, cookies={"relativ_admin_2fa": other_user_2fa})
    ).status_code == 403

    now = datetime.now(timezone.utc)
    expired_2fa = jwt.encode(
        {
            "sub": founder["id"],
            "email": founder["email"],
            "purpose": "admin_2fa",
            "iat": int((now - timedelta(hours=14)).timestamp()),
            "exp": int((now - timedelta(hours=1)).timestamp()),
        },
        JWT_SECRET,
        algorithm=auth_utils.JWT_ALGORITHM,
    )
    assert (
        await client.get("/api/v1/admin/overview", headers=headers, cookies={"relativ_admin_2fa": expired_2fa})
    ).status_code == 403

    session_tok, _, _ = auth_utils.create_access_token(
        user_id=founder["id"],
        role=founder["role"],
        email=founder["email"],
    )
    assert (
        await client.get("/api/v1/admin/overview", headers=headers, cookies={"relativ_admin_2fa": session_tok})
    ).status_code == 403

    valid_2fa = auth_utils.create_admin_2fa_token(user_id=founder["id"], email=founder["email"])
    for path in (
        "/api/v1/admin/overview",
        "/api/v1/admin/edit-ops",
        "/api/v1/admin/outreach/keys",
        "/api/v1/intake/counts",
    ):
        ok = await client.get(path, headers=headers, cookies={"relativ_admin_2fa": valid_2fa})
        assert ok.status_code == 200, f"{path}: {ok.text}"


@pytest.mark.asyncio
async def test_admin_2fa_challenge_denies_non_admins_and_logs_audit_event(auth_env):
    client = auth_env["client"]
    maker = auth_env["maker"]

    res = await client.post("/api/v1/admin/2fa/challenge", headers=_bearer("fake_admin"))
    assert res.status_code == 403

    async with maker() as session:
        rows = (
            await session.execute(
                select(AuditLogModel).where(
                    AuditLogModel.actor_user_id == IDENTITIES["fake_admin"]["id"],
                    AuditLogModel.action == "admin.2fa_denied",
                )
            )
        ).scalars().all()
    assert len(rows) == 1
    assert rows[0].status == "failure"


# ─── Role & ownership isolation across dashboards, taste & marketplace ─────


@pytest.mark.asyncio
async def test_dashboard_and_taste_role_isolation(auth_env):
    client = auth_env["client"]

    # Brand dashboard
    assert (await client.get("/api/v1/dashboard/brand", headers=_bearer("brand_a"))).status_code == 200
    assert (await client.get("/api/v1/dashboard/brand", headers=_bearer("creator"))).status_code == 403
    assert (await client.get("/api/v1/dashboard/brand", headers=_bearer("clipper_a"))).status_code == 403

    # Clipper dashboard
    assert (await client.get("/api/v1/dashboard/clipper", headers=_bearer("clipper_a"))).status_code == 200
    assert (await client.get("/api/v1/dashboard/clipper", headers=_bearer("creator"))).status_code == 403
    assert (await client.get("/api/v1/dashboard/clipper", headers=_bearer("brand_a"))).status_code == 403

    # Creator dashboard (founders are explicitly allowed regardless of stored role)
    assert (await client.get("/api/v1/dashboard/creator", headers=_bearer("creator"))).status_code == 200
    assert (await client.get("/api/v1/dashboard/creator", headers=_bearer("founder_brand"))).status_code == 200
    assert (await client.get("/api/v1/dashboard/creator", headers=_bearer("brand_a"))).status_code == 403
    assert (await client.get("/api/v1/dashboard/creator", headers=_bearer("clipper_a"))).status_code == 403

    # Taste endpoints are creator-only
    for alias in ("brand_a", "clipper_a"):
        assert (await client.get("/api/v1/taste/preferences", headers=_bearer(alias))).status_code == 403
        assert (await client.get("/api/v1/taste/profile", headers=_bearer(alias))).status_code == 403
        assert (
            await client.post(
                "/api/v1/taste/preferences",
                headers=_bearer(alias),
                json={"niche": "finance"},
            )
        ).status_code == 403
    assert (await client.get("/api/v1/taste/preferences", headers=_bearer("creator"))).status_code == 200
    assert (await client.get("/api/v1/taste/profile", headers=_bearer("creator"))).status_code == 200


@pytest.mark.asyncio
async def test_campaign_claim_and_clip_role_and_owner_isolation(auth_env):
    client = auth_env["client"]

    # Campaigns: only brands create; only owner updates/lifecycle-mutates
    campaign_body = {
        "name": "Isolated Test Campaign",
        "brief": "Produce concise 30 second highlights.",
        "cpm_cents": 800,
        "budget_cents": 10_000,
        "slots_total": 4,
    }
    assert (await client.post("/api/v1/campaigns", headers=_bearer("creator"), json=campaign_body)).status_code == 403
    assert (await client.post("/api/v1/campaigns", headers=_bearer("clipper_a"), json=campaign_body)).status_code == 403
    assert (await client.post("/api/v1/campaigns", headers=_bearer("brand_a"), json=campaign_body)).status_code == 201

    assert (await client.get("/api/v1/campaigns/camp-draft-a", headers=_bearer("clipper_a"))).status_code == 403
    assert (await client.get("/api/v1/campaigns/camp-cancelled-a", headers=_bearer("brand_b"))).status_code == 404
    assert (await client.get("/api/v1/campaigns/camp-draft-a", headers=_bearer("brand_a"))).status_code == 200

    for alias in ("brand_b", "creator", "clipper_a"):
        assert (
            await client.patch(
                "/api/v1/campaigns/camp-live-a",
                headers=_bearer(alias),
                json={"name": "Hijacked Name"},
            )
        ).status_code == 403
        assert (await client.post("/api/v1/campaigns/camp-live-a/pause", headers=_bearer(alias))).status_code == 403
        assert (await client.delete("/api/v1/campaigns/camp-live-a", headers=_bearer(alias))).status_code == 403

    # Claims: only clippers claim/release/view /me/claims; only brand owner lists campaign claims
    for alias in ("brand_a", "creator"):
        assert (await client.post("/api/v1/campaigns/camp-live-a/claim", headers=_bearer(alias))).status_code == 403
        assert (await client.delete("/api/v1/campaigns/camp-live-a/claim", headers=_bearer(alias))).status_code == 403
        assert (await client.get("/api/v1/me/claims", headers=_bearer(alias))).status_code == 403
    assert (await client.get("/api/v1/me/claims", headers=_bearer("clipper_a"))).status_code == 200
    assert (await client.post("/api/v1/campaigns/camp-live-a/claim", headers=_bearer("clipper_b"))).status_code == 201

    assert (await client.get("/api/v1/campaigns/camp-live-a/claims", headers=_bearer("brand_a"))).status_code == 200
    for alias in ("brand_b", "clipper_a", "creator"):
        assert (await client.get("/api/v1/campaigns/camp-live-a/claims", headers=_bearer(alias))).status_code == 403

    # Clips: submit/pending-review/me-clips/get/approve/reject isolation
    clip_body = {
        "title": "Clip submission test",
        "hook": "Strong opening line",
        "caption": "Short body caption",
        "platform": "tiktok",
        "posted_url": "https://example.test/video/2",
        "duration_s": 25,
    }
    for alias in ("brand_a", "creator", "clipper_b"):
        assert (
            await client.post("/api/v1/claims/claim-open-a/clips", headers=_bearer(alias), json=clip_body)
        ).status_code == 403
    assert (
        await client.post("/api/v1/claims/claim-open-a/clips", headers=_bearer("clipper_a"), json=clip_body)
    ).status_code == 201

    assert (await client.get("/api/v1/clips/pending-review", headers=_bearer("brand_a"))).status_code == 200
    assert (await client.get("/api/v1/clips/pending-review", headers=_bearer("clipper_a"))).status_code == 403
    assert (await client.get("/api/v1/clips/pending-review", headers=_bearer("creator"))).status_code == 403

    assert (await client.get("/api/v1/me/clips", headers=_bearer("clipper_a"))).status_code == 200
    assert (await client.get("/api/v1/me/clips", headers=_bearer("brand_a"))).status_code == 403
    assert (await client.get("/api/v1/me/clips", headers=_bearer("creator"))).status_code == 403

    assert (await client.get("/api/v1/clips/clip-sub-a", headers=_bearer("brand_a"))).status_code == 200
    assert (await client.get("/api/v1/clips/clip-sub-a", headers=_bearer("clipper_a"))).status_code == 200
    assert (await client.get("/api/v1/clips/clip-sub-a", headers=_bearer("brand_b"))).status_code == 403
    assert (await client.get("/api/v1/clips/clip-sub-a", headers=_bearer("clipper_b"))).status_code == 403

    for alias in ("brand_b", "clipper_a", "creator"):
        assert (await client.post("/api/v1/clips/clip-sub-a/approve", headers=_bearer(alias))).status_code == 403
        assert (
            await client.post(
                "/api/v1/clips/clip-sub-a/reject",
                headers=_bearer(alias),
                json={"reason": "Unauthorized review attempt"},
            )
        ).status_code == 403
    assert (await client.post("/api/v1/clips/clip-sub-a/approve", headers=_bearer("brand_a"))).status_code == 200
    assert (await client.post("/api/v1/campaigns/camp-live-a/pause", headers=_bearer("brand_a"))).status_code == 200
