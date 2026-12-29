"""Admin overview recent jobs + auth credential precedence.

Two production regressions this locks down:

* ``GET /api/v1/admin/overview`` must report a job that produced 1 of 2
  requested clips as exactly that — not as a finished or an empty job.
* A stale ``relativ_session`` passkey cookie must never outrank the explicit
  Supabase bearer the proxy mints for the browser that is actually signed in,
  while passkey-only Control Room sessions keep working.
"""

from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timedelta

import pytest
import pytest_asyncio
from starlette.requests import Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import backend.auth_utils as auth_utils
from backend.database.models import (
    CampaignClipModel,
    CampaignModel,
    ClipModel,
    SessionModel,
    TaskModel,
    UserModel,
)
from backend.routers import auth_router
from backend.routers.admin_router import admin_overview

JWT_SECRET = "test-secret-for-admin-recent-jobs-at-least-32-bytes"
STUDIO_BEARER = "studio-supabase-access-token"  # noqa: S105 - test fixture value
ADMIN_EMAIL = "deepraj@relativclips.com"


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in (
            UserModel,
            TaskModel,
            ClipModel,
            CampaignModel,
            CampaignClipModel,
            SessionModel,
        ):
            await conn.run_sync(model.__table__.create)
    async with AsyncSession(engine, expire_on_commit=False) as db:
        yield db
    await engine.dispose()


def _admin() -> UserModel:
    return UserModel(
        id="admin-user",
        email=ADMIN_EMAIL,
        role="creator",
        is_verified=True,
        email_verified_at=datetime.utcnow(),
        is_admin=True,
        credit_balance=0,
    )


@pytest.mark.asyncio
async def test_overview_recent_jobs_reports_saved_and_requested_clips(session):
    admin = _admin()
    base = datetime(2026, 12, 21, 10, 0, 0)
    tasks = {
        "task-empty": (0, 2, base),
        "task-partial": (1, 2, base + timedelta(minutes=1)),
        "task-full": (2, 2, base + timedelta(minutes=2)),
    }
    session.add(admin)
    await session.flush()
    session.add_all([
        TaskModel(
            task_id=task_id,
            user_id=admin.id,
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            status="complete",
            clips_requested=requested,
            job_kind="youtube",
            created_at=created_at,
            updated_at=created_at,
        )
        for task_id, (_saved, requested, created_at) in tasks.items()
    ])
    await session.flush()
    session.add_all([
        ClipModel(
            clip_id=f"{task_id}-clip-{index}",
            task_id=task_id,
            start=float(index * 30),
            end=float(index * 30 + 30),
            duration_s=30.0,
            viral_title=f"Clip {index}",
        )
        for task_id, (saved, _requested, _created) in tasks.items()
        for index in range(saved)
    ])
    await session.commit()

    overview = await admin_overview(_admin=admin, session=session)
    jobs = {job["id"]: job for job in overview["recent_jobs"]}

    assert jobs["task-empty"]["clips_saved"] == 0
    assert jobs["task-partial"]["clips_saved"] == 1
    assert jobs["task-full"]["clips_saved"] == 2
    assert {job["clips_requested"] for job in overview["recent_jobs"]} == {2}
    # Newest first, so a partial batch reads next to the job it belongs to.
    assert [job["id"] for job in overview["recent_jobs"]][:3] == [
        "task-full",
        "task-partial",
        "task-empty",
    ]


@pytest_asyncio.fixture
async def identities(session, monkeypatch):
    monkeypatch.setattr(auth_utils, "JWT_SECRET", JWT_SECRET)
    studio = UserModel(
        id="studio-user",
        auth_user_id="studio-auth",
        email="studio@example.com",
        role="creator",
        is_verified=True,
        credit_balance=15400,
    )
    admin = _admin()
    session.add_all([studio, admin])
    await session.flush()
    token, jti, expires = auth_utils.create_access_token(
        user_id=admin.id,
        role=admin.role,
        email=admin.email,
        ttl_days=1,
        auth_method="passkey",
    )
    session.add(SessionModel(
        id="passkey-session",
        user_id=admin.id,
        jwt_jti=jti,
        created_at=datetime.utcnow(),
        expires_at=expires,
    ))
    await session.commit()
    return {"session": session, "studio": studio, "admin": admin, "passkey_token": token}


def _request(path: str, *, bearer: str | None = None, cookie: str | None = None) -> Request:
    headers: list[tuple[bytes, bytes]] = [(b"user-agent", b"pytest")]
    if bearer:
        headers.append((b"authorization", f"Bearer {bearer}".encode()))
    if cookie:
        headers.append((b"cookie", f"relativ_session={cookie}".encode()))
    return Request({
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "https",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 5555),
        "server": ("api.relativclips.com", 443),
    })


def _patch_studio_identity(monkeypatch) -> None:
    async def fake_verify(token: str) -> dict:
        assert token == STUDIO_BEARER
        return {
            "id": "studio-auth",
            "email": "studio@example.com",
            "email_confirmed_at": "2026-12-01T00:05:00Z",
            "created_at": "2026-12-01T00:00:00Z",
            "user_metadata": {"name": "Studio"},
        }

    monkeypatch.setattr(auth_router, "get_verified_supabase_user", fake_verify)
    monkeypatch.setattr(auth_router, "is_supabase_auth_configured", lambda: True)


@pytest.mark.asyncio
async def test_bearer_identity_outranks_a_stale_passkey_cookie(identities, monkeypatch):
    session = identities["session"]
    _patch_studio_identity(monkeypatch)

    request = _request(
        "/api/v1/status/43450d1e",
        bearer=STUDIO_BEARER,
        cookie=identities["passkey_token"],
    )
    user = await auth_router.get_current_user(request, session=session)

    assert user.id == identities["studio"].id
    assert user.credit_balance == 15400


@pytest.mark.asyncio
async def test_passkey_cookie_still_authorizes_without_a_bearer(identities):
    session = identities["session"]
    request = _request("/api/v1/status/43450d1e", cookie=identities["passkey_token"])
    user = await auth_router.get_current_user(request, session=session)

    assert user.id == identities["admin"].id


@pytest.mark.asyncio
async def test_passkey_cookie_keeps_control_room_access(identities, monkeypatch):
    session = identities["session"]
    _patch_studio_identity(monkeypatch)
    request = _request("/api/v1/admin/overview", bearer=STUDIO_BEARER, cookie=identities["passkey_token"])
    user = await auth_router.get_current_user(request, session=session)

    assert user.id == identities["admin"].id
    assert auth_router._is_admin_api_path(request) is True


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/api/v1/admin", True),
        ("/api/v1/admin/overview", True),
        ("/api/v1/admin/outreach/threads", True),
        ("/api/v1/adminx", False),
        ("/api/v1/status/b44c43d1", False),
        ("/api/v1/auth/me", False),
        ("/api/v1/vault", False),
    ],
)
def test_admin_api_path_boundary(path, expected):
    """Only the Control Room API may prefer the passkey cookie over a bearer."""
    assert auth_router._is_admin_api_path(_request(path)) is expected


# ─── End-to-end HTTP coverage of the two-identity browser ──────────────────
#
# The production browser carried both identities at once: a Supabase Studio
# session for user A (the creator who started the job) and a ``relativ_session``
# passkey cookie for the founder account B that unlocked ``/admin``. These tests
# drive the real FastAPI app over ASGI to prove Studio endpoints stay pinned to
# A's bearer while the Control Room API keeps authorizing B's passkey cookie.

STUDIO_USER = {
    "id": "studio-0f1b0007",
    "auth_user_id": "studio-auth-0f1b0007",
    "email": "creator@studio.example",
    "name": "Studio Creator",
    "credit_balance": 14600,
    "plan_tier": "creator_go",
}
ADMIN_USER = {
    "id": "admin-563ef26a",
    "auth_user_id": "admin-auth-563ef26a",
    "email": "deepraj@relativclips.com",
    "name": "Founder",
    "credit_balance": 0,
    "plan_tier": "free",
}
STUDIO_TASK = "b44c43d1"
ADMIN_TASK = "43450d1e"


def _make_identity(row: dict, *, admin: bool = False) -> UserModel:
    return UserModel(
        id=row["id"],
        auth_user_id=row["auth_user_id"],
        email=row["email"],
        name=row["name"],
        role="creator",
        is_active=True,
        is_verified=True,
        email_verified_at=datetime.utcnow(),
        is_admin=admin,
        credit_balance=row["credit_balance"],
        plan_tier=row["plan_tier"],
        created_at=datetime.utcnow(),
    )


def _task(task_id: str, owner: str, clips: int = 1) -> TaskModel:
    created = datetime(2026, 12, 21, 9, 0, 0)
    return TaskModel(
        task_id=task_id,
        user_id=owner,
        url=f"https://www.youtube.com/watch?v={task_id}xyz",
        status="complete",
        progress=100,
        clips_requested=clips,
        clips_selected=clips,
        job_kind="youtube",
        worker_pool="premium",
        created_at=created,
        updated_at=created,
    )


@pytest.fixture
def passkey_keypair():
    """P-256 keypair standing in for the Mac Touch ID credential."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    private_key = ec.generate_private_key(ec.SECP256R1())
    spki = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_key, spki


def _passkey_assertion(options: dict, private_key) -> dict:
    """Build the WebAuthn assertion the browser would post for ``options``."""
    import json

    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec

    from backend.utils.webauthn import b64url_encode

    rp_id = options["rpId"]
    client_data = json.dumps(
        {
            "type": "webauthn.get",
            "challenge": options["challenge"],
            "origin": "https://relativclips.com",
            "crossOrigin": False,
        },
        separators=(",", ":"),
    ).encode("utf-8")
    authenticator_data = (
        hashlib.sha256(rp_id.encode("utf-8")).digest() + bytes([0x01]) + (1).to_bytes(4, "big")
    )
    signature = private_key.sign(
        authenticator_data + hashlib.sha256(client_data).digest(),
        ec.ECDSA(hashes.SHA256()),
    )
    return {
        "challenge_id": options["challenge_id"],
        "credential_id": options["allowCredentials"][0]["id"],
        "client_data_json": b64url_encode(client_data),
        "authenticator_data": b64url_encode(authenticator_data),
        "signature": b64url_encode(signature),
    }


@pytest_asyncio.fixture
async def two_identity_app(session, monkeypatch, passkey_keypair, tmp_path):
    """Real FastAPI app on SQLite with user A (Studio) and user B (founder)."""
    import httpx
    from backend import main
    from backend.database import session as db
    from backend.utils import config as backend_config

    from backend.database.models import (
        AdminPasskeyModel,
        AdminTwoFactorChallengeModel,
        AuditLogModel,
        CreatorProfileModel,
        CreditTransactionModel,
    )

    _, spki = passkey_keypair
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in (
            UserModel,
            TaskModel,
            ClipModel,
            CampaignModel,
            CampaignClipModel,
            SessionModel,
            AdminPasskeyModel,
            AdminTwoFactorChallengeModel,
            AuditLogModel,
            CreatorProfileModel,
            CreditTransactionModel,
        ):
            await conn.run_sync(model.__table__.create)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with maker() as seed:
        studio = _make_identity(STUDIO_USER)
        founder = _make_identity(ADMIN_USER, admin=True)
        seed.add_all([studio, founder])
        await seed.flush()
        seed.add(
            AdminPasskeyModel(
                id="passkey-row",
                user_id=founder.id,
                email=founder.email,
                credential_id="mac-touch-id-credential",
                public_key_spki=base64.b64encode(spki).decode("ascii"),
                sign_count=0,
                rp_id="relativclips.com",
                label="Mac Touch ID",
                created_at=datetime.utcnow(),
            )
        )
        seed.add_all([_task(STUDIO_TASK, studio.id), _task(ADMIN_TASK, founder.id)])
        await seed.flush()
        seed.add_all(
            [
                ClipModel(
                    clip_id=f"{STUDIO_TASK}-clip-0",
                    task_id=STUDIO_TASK,
                    start=0.0,
                    end=30.0,
                    duration_s=30.0,
                    viral_title="Studio clip",
                ),
                ClipModel(
                    clip_id=f"{ADMIN_TASK}-clip-0",
                    task_id=ADMIN_TASK,
                    start=0.0,
                    end=30.0,
                    duration_s=30.0,
                    viral_title="Founder clip",
                ),
            ]
        )
        await seed.commit()

    async def override_session():
        async with maker() as db_session:
            yield db_session

    monkeypatch.setattr(auth_utils, "JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("PIPELINE_ROLE", "api")
    monkeypatch.setattr(db, "async_session", maker)

    async def fake_verify(token: str) -> dict:
        assert token == STUDIO_BEARER
        return {
            "id": STUDIO_USER["auth_user_id"],
            "email": STUDIO_USER["email"],
            "email_confirmed_at": "2026-12-01T00:05:00Z",
            "created_at": "2026-12-01T00:00:00Z",
            "user_metadata": {"name": STUDIO_USER["name"]},
        }

    monkeypatch.setattr(auth_router, "get_verified_supabase_user", fake_verify)
    monkeypatch.setattr(auth_router, "is_supabase_auth_configured", lambda: True)
    # Keep source-frame writes inside pytest's temp dir instead of ./outputs.
    monkeypatch.setattr(main, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setattr(backend_config, "OUTPUTS_DIR", tmp_path)

    main.app.dependency_overrides[db.get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app),
            base_url="https://relativclips.com",
        ) as client:
            yield {"client": client, "outputs": tmp_path}
    finally:
        main.app.dependency_overrides.pop(db.get_session, None)
        await engine.dispose()


async def _unlock_control_room(client, private_key) -> dict:
    options_response = await client.post("/api/v1/admin/passkey/login/options")
    assert options_response.status_code == 200, options_response.text
    verify_response = await client.post(
        "/api/v1/admin/passkey/login/verify",
        json=_passkey_assertion(options_response.json(), private_key),
    )
    assert verify_response.status_code == 200, verify_response.text
    return verify_response.json()


@pytest.mark.asyncio
async def test_passkey_unlock_does_not_hijack_studio_endpoints(two_identity_app, passkey_keypair):
    client = two_identity_app["client"]
    private_key, _spki = passkey_keypair

    unlocked = await _unlock_control_room(client, private_key)
    assert unlocked["email"] == ADMIN_USER["email"]
    # The browser now carries user B's passkey cookie alongside A's Supabase token.
    assert client.cookies.get("relativ_session")

    studio_headers = {"Authorization": f"Bearer {STUDIO_BEARER}"}

    status = await client.get(f"/status/{STUDIO_TASK}", headers=studio_headers)
    assert status.status_code == 200, status.text
    assert status.json()["task_id"] == STUDIO_TASK
    assert [clip["clip_id"] for clip in status.json()["clips"]] == [f"{STUDIO_TASK}-clip-0"]

    vault = await client.get("/api/v1/vault", headers=studio_headers)
    assert vault.status_code == 200, vault.text
    vault_task_ids = [project["task_id"] for project in vault.json()["projects"]]
    assert vault_task_ids == [STUDIO_TASK]
    assert vault.json()["projects"][0]["clips"][0]["clip_id"] == f"{STUDIO_TASK}-clip-0"

    credits = await client.get("/api/v1/credits", headers=studio_headers)
    assert credits.status_code == 200, credits.text
    assert credits.json()["balance"] == STUDIO_USER["credit_balance"]

    me = await client.get("/api/v1/auth/me", headers=studio_headers)
    assert me.status_code == 200, me.text
    assert me.json()["user"]["id"] == STUDIO_USER["id"]
    assert me.json()["user"]["email"] == STUDIO_USER["email"]
    assert me.json()["user"]["credit_balance"] == STUDIO_USER["credit_balance"]

    # The founder's job is not visible to the Studio bearer, cookie or not.
    foreign_status = await client.get(f"/status/{ADMIN_TASK}", headers=studio_headers)
    assert foreign_status.status_code == 404

    foreign_vault = await client.get(f"/api/v1/vault", headers=studio_headers)
    assert ADMIN_TASK not in [project["task_id"] for project in foreign_vault.json()["projects"]]

    # The Control Room API still authorizes B's passkey cookie even though A's
    # bearer rides along on every proxied request.
    overview = await client.get("/api/v1/admin/overview", headers=studio_headers)
    assert overview.status_code == 200, overview.text
    assert {job["id"] for job in overview.json()["recent_jobs"]} == {STUDIO_TASK, ADMIN_TASK}


@pytest.mark.asyncio
async def test_passkey_cookie_alone_still_serves_the_founder_jobs(two_identity_app, passkey_keypair):
    client = two_identity_app["client"]
    private_key, _spki = passkey_keypair
    await _unlock_control_room(client, private_key)

    own = await client.get(f"/status/{ADMIN_TASK}")
    assert own.status_code == 200, own.text
    assert own.json()["task_id"] == ADMIN_TASK

    # Without a bearer the passkey cookie answers for B, so A's task is not his.
    foreign = await client.get(f"/status/{STUDIO_TASK}")
    assert foreign.status_code == 404


@pytest.mark.asyncio
async def test_source_thumbnail_owner_uses_the_bearer_account(two_identity_app, passkey_keypair):
    client = two_identity_app["client"]
    private_key, _spki = passkey_keypair
    outputs = two_identity_app["outputs"]
    (outputs / f"{STUDIO_TASK}_source.jpg").write_bytes(b"\xff\xd8\xffstudio-source")
    (outputs / f"{ADMIN_TASK}_source.jpg").write_bytes(b"\xff\xd8\xfffounder-source")

    await _unlock_control_room(client, private_key)

    studio_headers = {"Authorization": f"Bearer {STUDIO_BEARER}"}
    own_thumb = await client.get(f"/source-thumbnail/{STUDIO_TASK}", headers=studio_headers)
    assert own_thumb.status_code == 200

    # B's passkey cookie must not let A's bearer read B's source frame.
    foreign_thumb = await client.get(f"/source-thumbnail/{ADMIN_TASK}", headers=studio_headers)
    assert foreign_thumb.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["legacy", "api"])
async def test_task_and_media_ownership_and_signed_delivery(two_identity_app, monkeypatch, role):
    from backend.routers.local_router import progress_logs

    monkeypatch.setenv("PIPELINE_ROLE", role)
    monkeypatch.setenv("PUBLIC_BACKEND_URL", "https://relativclips.com")
    client = two_identity_app["client"]
    outputs = two_identity_app["outputs"]
    headers = {"Authorization": f"Bearer {STUDIO_BEARER}"}
    for task_id in (STUDIO_TASK, ADMIN_TASK):
        monkeypatch.setitem(progress_logs, task_id, ["Rendering"])
        (outputs / f"{task_id}-clip-0.mp4").write_bytes(b"test-video")
        (outputs / f"{task_id}-clip-0_thumb.jpg").write_bytes(b"test-image")
        (outputs / f"{task_id}_source.jpg").write_bytes(b"test-source")

    for template in (
        "/status/{}", "/logs/{}", "/source-thumbnail/{}", "/thumbnail/{}-clip-0",
        "/download/{}-clip-0", "/api/v1/download-ticket/{}-clip-0",
    ):
        own = template.format(STUDIO_TASK)
        assert (await client.get(own)).status_code == 401
        assert (await client.get(own, headers=headers)).status_code == 200
        assert (await client.get(template.format(ADMIN_TASK), headers=headers)).status_code == 404

    ticket = await client.get(f"/api/v1/download-ticket/{STUDIO_TASK}-clip-0", headers=headers)
    assert (await client.get(ticket.json()["url"])).content == b"test-video"


@pytest.mark.asyncio
async def test_legacy_partial_clip_requires_its_in_memory_owner(two_identity_app, monkeypatch):
    from backend.utils.task_store import task_store

    monkeypatch.setenv("PIPELINE_ROLE", "legacy")
    client = two_identity_app["client"]
    headers = {"Authorization": f"Bearer {STUDIO_BEARER}"}
    (two_identity_app["outputs"] / "partial.mp4").write_bytes(b"partial")
    task = {"user_id": STUDIO_USER["id"], "partial_clips": [{"clip_id": "partial"}]}
    monkeypatch.setitem(task_store._tasks, "pending", task)
    assert (await client.get("/download/partial", headers=headers)).content == b"partial"
    assert (await client.get("/logs/pending", headers=headers)).status_code == 200
    for owner in (ADMIN_USER["id"], None):
        task["user_id"] = owner
        for path in ("/download/partial", "/status/pending", "/logs/pending"):
            assert (await client.get(path, headers=headers)).status_code == 404


@pytest.mark.asyncio
async def test_edit_ops_counts_durable_faceless_jobs(session, monkeypatch):
    from backend.routers import admin_router

    now = datetime.utcnow()
    for kind, age in (("faceless_story", 0), ("faceless_story", 8), ("edit", 1), ("youtube", 1)):
        session.add(TaskModel(task_id=f"{kind}-{age}", job_kind=kind, status="complete",
                              url="fixture", created_at=now - timedelta(days=age)))
    await session.commit()
    monkeypatch.setattr(admin_router, "async_session", async_sessionmaker(session.bind))
    monkeypatch.setenv("EDIT_PUBLIC_LAUNCH", "1")
    monkeypatch.setenv("FACELESS_BETA_GATE", "1")
    ops = await admin_router.admin_edit_ops(_admin())
    assert ops["launch_gate"]["faceless_jobs_private"]
    assert ops["jobs"] == {
        "edit_total": 1, "edit_last_7d": 1, "faceless_total": 2,
        "faceless_last_7d": 1, "db_available": True,
    }
