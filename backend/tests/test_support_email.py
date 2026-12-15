"""Support contact endpoint: delivery, Reply-To, dedupe and failure handling."""
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import intake_router
from backend.services import email_service
from backend.store import intake


PAYLOAD = {
    "email": "user@example.com",
    "subject": "Cannot export my clip",
    "message": "The download button returns a 500.\n\nPlease advise.",
}


@pytest.fixture(autouse=True)
def reset_support_state():
    intake_router._support_recent.clear()
    with intake_router._rate_lock:
        intake_router._rate_log.clear()
    with intake._lock:
        intake._support_messages.clear()
    yield


@pytest.fixture
def client():
    return TestClient(app)


def test_support_forwards_full_message_with_reply_to(client, monkeypatch):
    sent = []

    async def fake_send(msg):
        sent.append(msg)
        return True, "resend", "Sent via Resend"

    monkeypatch.setattr(email_service, "send_with_status", fake_send)
    r = client.post("/api/v1/support/contact", json=PAYLOAD)

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["id"].startswith("msg_")
    assert body["email_sent"] is True
    assert body["email_provider"] == "resend"

    assert len(sent) == 1
    msg = sent[0]
    assert msg.to == "support@tryrelativ.com"
    assert msg.reply_to == "user@example.com"
    assert msg.subject == "[RelatiV Support] Cannot export my clip"
    assert "The download button returns a 500." in msg.text
    assert "Please advise." in msg.text
    assert body["id"] in msg.text

    # Admin support list sees the same record.
    stored = intake.list_support_messages()
    assert len(stored) == 1
    assert stored[0]["id"] == body["id"]
    assert stored[0]["message"] == PAYLOAD["message"]


def test_support_failure_is_reported_and_retryable(client, monkeypatch):
    calls = []

    async def fake_send(msg):
        calls.append(msg)
        return False, "console", "No email provider configured"

    monkeypatch.setattr(email_service, "send_with_status", fake_send)
    first = client.post("/api/v1/support/contact", json=PAYLOAD).json()
    second = client.post("/api/v1/support/contact", json=PAYLOAD).json()

    assert first["email_sent"] is False
    assert first["email_provider"] == "console"
    assert second["id"] == first["id"]
    assert len(calls) == 2  # a failed send is retried, not silently dropped
    assert len(intake.list_support_messages()) == 1


def test_support_duplicate_success_is_suppressed(client, monkeypatch):
    calls = []

    async def fake_send(msg):
        calls.append(msg)
        return True, "smtp", "Sent via smtp.gmail.com:587"

    monkeypatch.setattr(email_service, "send_with_status", fake_send)
    first = client.post("/api/v1/support/contact", json=PAYLOAD).json()
    second = client.post("/api/v1/support/contact", json=PAYLOAD).json()

    assert first["email_sent"] is True
    assert second["email_sent"] is True
    assert second["deduplicated"] is True
    assert second["id"] == first["id"]
    assert len(calls) == 1
    assert len(intake.list_support_messages()) == 1


def test_configured_provider_names(monkeypatch):
    for key in ("RESEND_API_KEY", "POSTMARK_TOKEN", "SMTP_HOST", "SMTP_PORT", "EMAIL_FROM"):
        monkeypatch.delenv(key, raising=False)
    assert email_service.configured_provider()[0] == "console"

    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    assert email_service.configured_provider()[0] == "resend"

    monkeypatch.delenv("RESEND_API_KEY")
    monkeypatch.setenv("POSTMARK_TOKEN", "pm_test")
    assert email_service.configured_provider()[0] == "postmark"

    monkeypatch.delenv("POSTMARK_TOKEN")
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    provider, detail = email_service.configured_provider()
    assert provider == "smtp"
    assert "smtp.gmail.com:587" in detail
    assert "re_test" not in detail and "pm_test" not in detail


def test_configured_provider_strips_env_quotes(monkeypatch):
    for key in ("RESEND_API_KEY", "POSTMARK_TOKEN", "SMTP_HOST", "SMTP_PORT", "EMAIL_FROM"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("SMTP_HOST", '"smtp.gmail.com"')
    monkeypatch.setenv("SMTP_PORT", '"587"')
    monkeypatch.setenv("EMAIL_FROM", '"RelatiV Support <deepraj@tryrelativ.com>"')
    provider, detail = email_service.configured_provider()
    assert provider == "smtp"
    assert detail == "RelatiV Support <deepraj@tryrelativ.com> via smtp.gmail.com:587"
    assert email_service.default_from_address() == "RelatiV Support <deepraj@tryrelativ.com>"


def test_support_trims_input_and_rejects_bad_email(client, monkeypatch):
    sent = []

    async def fake_send(msg):
        sent.append(msg)
        return True, "smtp", "Sent via smtp.gmail.com:587"

    monkeypatch.setattr(email_service, "send_with_status", fake_send)

    bad = client.post("/api/v1/support/contact", json={
        "email": "not-an-email",
        "subject": "Help",
        "message": "Body",
    })
    assert bad.status_code == 422

    blank = client.post("/api/v1/support/contact", json={
        "email": "user@example.com",
        "subject": "   ",
        "message": "Body",
    })
    assert blank.status_code == 422

    trimmed = client.post("/api/v1/support/contact", json={
        "email": "  user@example.com  ",
        "subject": "  Need help \n now ",
        "message": "  Please check my account.  ",
    })
    assert trimmed.status_code == 200, trimmed.text
    assert len(sent) == 1
    assert sent[0].reply_to == "user@example.com"
    assert sent[0].subject == "[RelatiV Support] Need help   now"
    assert intake.list_support_messages()[0]["email_sent"] is True
    assert intake.list_support_messages()[0]["email_provider"] == "smtp"


def test_send_with_status_falls_back_from_failing_provider_to_smtp(monkeypatch):
    monkeypatch.setenv("POSTMARK_TOKEN", "pm_bad")
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)

    async def fake_postmark(_msg, _token):
        return False, "HTTP 422: Sender Signature not confirmed"

    async def fake_smtp(_msg):
        return True, "Sent via smtp.gmail.com:587"

    monkeypatch.setattr(email_service, "_send_postmark_with_detail", fake_postmark)
    monkeypatch.setattr(email_service, "send_via_smtp", fake_smtp)

    import asyncio
    ok, provider, detail = asyncio.run(
        email_service.send_with_status(
            email_service.OutgoingEmail(
                to="support@tryrelativ.com",
                subject="Test",
                html="<p>Hi</p>",
            )
        )
    )
    assert ok is True
    assert provider == "smtp"
    assert "smtp.gmail.com:587" in detail


def test_support_returns_email_sent_false_when_all_providers_fail(client, monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("POSTMARK_TOKEN", raising=False)
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")

    async def fail_smtp(_msg):
        return False, "535 Authentication failed"

    monkeypatch.setattr(email_service, "send_via_smtp", fail_smtp)
    res = client.post("/api/v1/support/contact", json=PAYLOAD)
    assert res.status_code == 200
    body = res.json()
    assert body["email_sent"] is False
    assert body["email_provider"] == "multi"
    assert "535" not in str(body)  # provider error details stay in logs only
    assert intake.list_support_messages()[0]["email_sent"] is False


def test_admin_records_merges_persisted_support_messages(client):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from backend.database.models import SupportMessageModel
    from backend.database.session import get_session
    from backend.routers.admin_router import require_admin

    persisted_row = SupportMessageModel(
        id="msg_persisted_01",
        email="older@example.com",
        subject="Old inquiry",
        message="From before restart",
        ip="1.2.3.4",
        email_sent=True,
        email_provider="smtp",
        submitted_at="2026-12-15T00:00:00+00:00",
        created_at=datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc),
    )

    class _FakeScalars:
        def all(self):
            return [persisted_row]

    class _FakeResult:
        def scalars(self):
            return _FakeScalars()

    class _FakeSession:
        async def execute(self, _stmt):
            return _FakeResult()

    intake._support_messages.append({
        "id": "msg_memory_02",
        "email": "newer@example.com",
        "subject": "Live inquiry",
        "message": "After restart",
        "ip": "5.6.7.8",
        "email_sent": True,
        "email_provider": "smtp",
        "submitted_at": "2026-12-15T01:00:00+00:00",
    })

    app.dependency_overrides[require_admin] = lambda: SimpleNamespace(id="admin-1", email="deepraj@relativclips.com")
    app.dependency_overrides[get_session] = lambda: _FakeSession()
    try:
        res = client.get("/api/v1/admin/records", params={"collection": "support_messages"})
    finally:
        app.dependency_overrides.pop(require_admin, None)
        app.dependency_overrides.pop(get_session, None)

    assert res.status_code == 200, res.text
    data = res.json()
    assert data["total"] == 2
    assert [row["id"] for row in data["records"]] == ["msg_memory_02", "msg_persisted_01"]
    assert data["records"][1]["email_sent"] is True
    assert data["records"][1]["email_provider"] == "smtp"


@pytest.mark.asyncio
async def test_concurrent_support_submissions_share_delivery(monkeypatch):
    import asyncio
    from starlette.requests import Request

    calls = []

    async def persist(record):
        calls.append(("database", record["email_sent"]))
        return True

    async def send(msg):
        calls.append(("email", msg.delivery_key))
        await asyncio.sleep(0)
        return True, "resend", "accepted"

    monkeypatch.setattr(intake_router, "_upsert_support_message_db", persist)
    monkeypatch.setattr(email_service, "send_with_status", send)
    request = Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1234)})
    msg = intake_router.SupportMessage(**PAYLOAD)
    first, second = await asyncio.gather(*(intake_router.support_contact(msg, request) for _ in range(2)))
    assert first == second and first["recorded"]
    assert calls == [("database", False), ("email", first["id"]), ("database", True)]


def test_transient_resend_retry_reuses_ticket_key(client, monkeypatch):
    import httpx
    calls = []

    async def post(self, url, *, headers, json):
        calls.append((headers["Idempotency-Key"], json["reply_to"]))
        return httpx.Response(503 if len(calls) == 1 else 200)

    monkeypatch.setenv("RESEND_API_KEY", "test-only")
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    result = client.post("/api/v1/support/contact", json=PAYLOAD).json()
    assert result["email_sent"]
    assert calls == [(result["id"], PAYLOAD["email"])] * 2
