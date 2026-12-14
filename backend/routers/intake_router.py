"""
Intake router — backs the new UI forms:
  POST /api/v1/clippers/apply   → save a clipper application
  POST /api/v1/brands/contact   → save a brand campaign contact
  POST /api/v1/campaigns/quote  → server-authoritative CPM quote
  GET  /api/v1/intake/counts    → debug helper (admin)

Storage: in-memory via backend/store/intake.py. Swap to Postgres on
Day 3 once the DB is online.
"""

import html
import logging
import os
import time
from collections import defaultdict
from threading import Lock

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, EmailStr

from ..models import (
    BrandContact,
    CampaignQuoteRequest,
    CampaignQuoteResponse,
    ClipperApplication,
)
from ..store import intake
from ..services import email_service


router = APIRouter(prefix="/api/v1", tags=["intake"])


# ─────────────────────────────────────────────────────────────────────────────
# Rate limiting — per-IP, per-endpoint, sliding window
# ─────────────────────────────────────────────────────────────────────────────
# Cap inbound submissions to keep spam/abuse cheap to block before
# it reaches the in-memory store. Limits are intentionally generous for
# v1 launch; tighten in v1.1 once we see real traffic patterns.
RATE_LIMITS: dict[str, tuple[int, int]] = {
    # (max_requests, window_seconds)
    "/clippers/apply": (10, 60),    # 10 per minute per IP
    "/brands/contact": (10, 60),    # 10 per minute per IP
    "/support/contact": (10, 60),   # 10 per minute per IP
    "/campaigns/quote": (60, 60),   # 60 per minute per IP (calculator is a UI call)
}
_rate_log: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
_rate_lock = Lock()


def _check_rate_limit(ip: str, endpoint: str) -> None:
    """Sliding-window rate limiter. Raises 429 if over the cap."""
    cap, window = RATE_LIMITS.get(endpoint, (30, 60))
    now = time.monotonic()
    cutoff = now - window
    with _rate_lock:
        hits = _rate_log[endpoint][ip]
        # Drop expired hits
        _rate_log[endpoint][ip] = [t for t in hits if t > cutoff]
        if len(_rate_log[endpoint][ip]) >= cap:
            retry_after = int(hits[0] + window - now) + 1
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit: {cap} per {window}s. Retry in {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )
        _rate_log[endpoint][ip].append(now)


def _client_ip(request: Request) -> str:
    """Best-effort client IP. X-Forwarded-For is set by Caddy when
    proxying, fall back to direct client."""
    return (
        request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        or (request.client.host if request.client else "unknown")
    )


@router.post("/clippers/apply", response_model=ClipperApplication)
async def apply_clipper(app: ClipperApplication, request: Request) -> ClipperApplication:
    """
    Receive a clipper application. Stores in the in-memory intake
    store and logs to stdout (which the deploy target's log pipeline
    forwards to email/Slack via Vector/Logtail).
    """
    ip = _client_ip(request)
    _check_rate_limit(ip, "/clippers/apply")
    saved = intake.save_clipper_application(app)
    return saved


@router.post("/brands/contact", response_model=BrandContact)
async def brand_contact(contact: BrandContact, request: Request) -> BrandContact:
    """Receive a brand campaign inquiry. Persists + logs."""
    ip = _client_ip(request)
    _check_rate_limit(ip, "/brands/contact")
    saved = intake.save_brand_contact(contact)
    return saved


@router.post("/campaigns/quote", response_model=CampaignQuoteResponse)
async def campaign_quote(req: CampaignQuoteRequest, request: Request) -> CampaignQuoteResponse:
    """
    Server-side mirror of the CPM calculator on /brands. Returns the
    same shape the frontend computes, but server-authoritative so the
    quote can be persisted and audited.

    Math:
      gross_views = (budget / cpm) * 1000
      net_views   = gross_views * (1 - margin)
      clips       = max(1, round(net / 50_000))
      clippers    = ceil(clips / 8)
    """
    ip = _client_ip(request)
    _check_rate_limit(ip, "/campaigns/quote")
    return intake.compute_quote(req)


@router.get("/intake/counts")
async def intake_counts() -> dict:
    """
    Debug helper: how many clipper apps / brand contacts / quotes have
    come in. Used by ops dashboards. Not auth-gated yet — add an admin
    token before exposing publicly.
    """
    return intake.intake_counts()


# ─────────────────────────────────────────────────────────────────────────────
# Public support contact form (backed by /contact page)
# Different from /brands/contact (sales) — this is for general support
# inquiries from any visitor, with a simple {email, subject, message} shape.
# ─────────────────────────────────────────────────────────────────────────────
class SupportMessage(BaseModel):
    email: str = Field(..., min_length=3, max_length=200)
    subject: str = Field(..., min_length=1, max_length=200)
    message: str = Field(..., min_length=1, max_length=4000)


@router.post("/support/contact")
async def support_contact(msg: SupportMessage, request: Request) -> dict:
    """
    Receive a support message from /contact or /help-center.
    Persists to intake store (visible in /admin -> Support messages),
    logs the full inquiry, and forwards it to support@tryrelativ.com.
    """
    ip = _client_ip(request)
    _check_rate_limit(ip, "/support/contact")
    record = intake.save_support_message(
        email=msg.email,
        subject=msg.subject,
        message=msg.message,
        ip=ip,
    )
    logger = logging.getLogger("relativ.support")
    logger.info(
        "support_message id=%s ip=%s email=%s subject=%r message=%r",
        record["id"], ip, msg.email, msg.subject, msg.message,
    )

    support_to = os.getenv("SUPPORT_EMAIL", "support@tryrelativ.com")
    safe_email = html.escape(msg.email)
    safe_subject = html.escape(msg.subject)
    safe_message = html.escape(msg.message).replace("\n", "<br>")
    email_sent = False
    email_provider = "none"
    email_detail = ""
    try:
        email_sent, email_provider, email_detail = await email_service.send_with_status(
            email_service.OutgoingEmail(
                to=support_to,
                subject=f"[RelatiV Support] {msg.subject}",
                reply_to=msg.email,
                html=(
                    f"<h3>New support message ({html.escape(record['id'])})</h3>"
                    f"<p><strong>From:</strong> {safe_email}</p>"
                    f"<p><strong>Subject:</strong> {safe_subject}</p>"
                    f"<p><strong>IP:</strong> {html.escape(ip)}</p>"
                    f"<hr><p>{safe_message}</p>"
                ),
                text=(
                    f"New support message ({record['id']})\n"
                    f"From: {msg.email}\n"
                    f"Subject: {msg.subject}\n"
                    f"IP: {ip}\n\n"
                    f"{msg.message}"
                ),
            )
        )
        if not email_sent:
            logger.error(
                "Support message %s NOT emailed (%s): %s",
                record["id"], email_provider, email_detail,
            )
    except Exception as exc:
        email_detail = str(exc)
        logger.warning("Failed to forward support message %s via email: %s", record["id"], exc)

    return {
        "ok": True,
        "id": record["id"],
        "email_sent": email_sent,
        "email_provider": email_provider,
        "email_detail": email_detail,
        "message": "Message received. We'll respond within 24 hours.",
    }
