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
