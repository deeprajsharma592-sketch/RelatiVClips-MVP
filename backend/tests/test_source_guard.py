from backend.services.source_guard import CHALLENGE, OLD_CHALLENGE, public_status, recently_blocked
from backend.worker import failure


def test_same_video_across_link_formats():
    rows = ["https://youtu.be/bC9uegQeWOc?si=example"]
    assert recently_blocked("bC9uegQeWOc", rows)
    assert not recently_blocked("aaaaaaaaaaa", rows)
    assert not recently_blocked(None, rows)


def test_challenge_not_retried_or_exposed():
    assert failure(RuntimeError("YOUTUBE_AUTH_EXPIRED: private")) == {"error": CHALLENGE}
    assert public_status({"error": OLD_CHALLENGE})["error"] == CHALLENGE
    assert "private" not in str(public_status(dict(status="failed", error="private", current_step="private")))


def test_hold_precedes_credit_reservation(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock, Mock
    import pytest
    from fastapi import HTTPException
    from backend.services import dispatch

    monkeypatch.setattr(dispatch, "role", lambda: "api")
    monkeypatch.setattr(dispatch, "pool_for", lambda user: "free")
    reserve = AsyncMock()
    monkeypatch.setattr(dispatch, "reserve_for_job", reserve)
    prior = Mock()
    prior.scalar_one_or_none.return_value = None
    session = AsyncMock()
    session.execute.side_effect = [Mock(), prior]
    session.scalars.return_value = ["https://youtu.be/bC9uegQeWOc"]
    with pytest.raises(HTTPException) as caught:
        asyncio.run(dispatch.admit(session, "owner", kind="youtube", options={}, clip_count=1,
                                   source="https://www.youtube.com/watch?v=bC9uegQeWOc"))
    assert caught.value.status_code == 409 and "Upload" in caught.value.detail
    reserve.assert_not_awaited()


def test_public_status_preserves_cancellation_and_refund_messages():
    cancel = "Generation cancelled. 400 reserved credits were released."
    assert public_status({"status": "cancelled", "error": cancel})["error"] == cancel
    worker_msg = "Worker unavailable. Reserved credits were released. Please retry."
    assert public_status({"status": "failed", "error": worker_msg})["error"] == worker_msg
    faceless_msg = "Faceless 2D video rendering failed. Your credits were refunded. Please retry."
    assert public_status({"status": "failed", "error": faceless_msg})["error"] == faceless_msg
