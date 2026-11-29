import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.database.models import AuditLogModel
from backend.services.email_service import OutgoingEmail, send_via_smtp
from backend.utils.audit import record_audit_event


@pytest.mark.asyncio
async def test_record_audit_event_persists_row():
    session = MagicMock()
    session.add = MagicMock()
    session.commit = AsyncMock()

    await record_audit_event(
        session,
        action="admin.smtp_test",
        actor_user_id="u_1",
        actor_email="deepraj@relativclips.com",
        resource_type="email",
        resource_id="deepraj@relativclips.com",
        status="success",
        ip_address="127.0.0.1",
        details={"detail": "Sent via smtp.example.com:587"},
    )

    session.add.assert_called_once()
    row = session.add.call_args.args[0]
    assert isinstance(row, AuditLogModel)
    assert row.action == "admin.smtp_test"
    assert row.actor_email == "deepraj@relativclips.com"
    assert row.resource_id == "deepraj@relativclips.com"
    assert "smtp.example.com" in (row.details or "")
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_send_via_smtp_requires_host():
    with patch.dict(os.environ, {"SMTP_HOST": ""}, clear=False):
        ok, detail = await send_via_smtp(
            OutgoingEmail(to="deepraj@relativclips.com", subject="Test", html="<p>Hi</p>")
        )
        assert ok is False
        assert "SMTP_HOST" in detail


@pytest.mark.asyncio
async def test_send_via_smtp_sends_with_starttls():
    mock_smtp = MagicMock()
    mock_ctx = MagicMock()
    mock_ctx.__enter__.return_value = mock_smtp
    mock_ctx.__exit__.return_value = False

    with patch.dict(
        os.environ,
        {
            "SMTP_HOST": "smtp.example.com",
            "SMTP_PORT": "587",
            "SMTP_USER": "mailer@relativclips.com",
            "SMTP_PASSWORD": "secret",
        },
        clear=False,
    ), patch("smtplib.SMTP", return_value=mock_ctx) as smtp_cls:
        ok, detail = await send_via_smtp(
            OutgoingEmail(to="deepraj@relativclips.com", subject="Test", html="<p>Hi</p>")
        )
        assert ok is True
        assert "smtp.example.com:587" in detail
        smtp_cls.assert_called_once_with("smtp.example.com", 587, timeout=15)
        mock_smtp.starttls.assert_called_once()
        mock_smtp.login.assert_called_once_with("mailer@relativclips.com", "secret")
        mock_smtp.send_message.assert_called_once()
        sent_msg = mock_smtp.send_message.call_args.args[0]
        assert sent_msg["From"] == "RelatiV <mailer@relativclips.com>"


@pytest.mark.asyncio
async def test_send_with_status_reports_missing_provider():
    from backend.services.email_service import send_with_status

    with patch.dict(
        os.environ,
        {"RESEND_API_KEY": "", "POSTMARK_TOKEN": "", "SMTP_HOST": ""},
        clear=False,
    ):
        ok, backend_name, detail = await send_with_status(
            OutgoingEmail(to="deepraj@relativclips.com", subject="Test", html="<p>Hi</p>")
        )
        assert ok is False
        assert backend_name == "console"
        assert "No email provider configured" in detail


def test_admin_domain_lock_and_2fa_token():
    import backend.auth_utils as auth_utils
    from backend.utils.admin_access import is_admin_email, is_allowed_admin_domain, is_allowed_admin_identity

    assert is_allowed_admin_domain("deepraj@relativclips.com") is True
    assert is_allowed_admin_domain("siddharth@relativclips.com") is True
    assert is_allowed_admin_domain("deeprajsharma592@gmail.com") is False
    assert is_admin_email("deepraj@relativclips.com") is True
    assert is_admin_email("deeprajsharma592@gmail.com") is True
    assert is_allowed_admin_identity("deeprajsharma592@gmail.com") is True
    assert is_admin_email("random@gmail.com") is False

    with patch.object(auth_utils, "JWT_SECRET", "test-secret-for-2fa-at-least-32-bytes-long"):
        token = auth_utils.create_admin_2fa_token(user_id="u_1", email="deepraj@relativclips.com")
        assert auth_utils.verify_admin_2fa_token(token, user_id="u_1", email="deepraj@relativclips.com") is True
        assert auth_utils.verify_admin_2fa_token(token, user_id="u_2", email="deepraj@relativclips.com") is False
        assert auth_utils.verify_admin_2fa_token(token, user_id="u_1", email="other@relativclips.com") is False
