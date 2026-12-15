"""
Intake router — backs the new UI forms:
  POST /api/v1/clippers/apply   → save a clipper application
  POST /api/v1/brands/contact   → save a brand campaign contact
  POST /api/v1/campaigns/quote  → server-authoritative CPM quote
  GET  /api/v1/intake/counts    → debug helper (admin)

Storage: in-memory via backend/store/intake.py. Swap to Postgres on
Day 3 once the DB is online.
"""

import asyncio
import hashlib
import html
import logging
import os
import time
from collections import defaultdict
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from ..database.models import UserModel
from .admin_router import require_admin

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
async def intake_counts(_admin: UserModel = Depends(require_admin)) -> dict:
    """
    Admin helper: how many clipper apps / brand contacts / quotes have
    come in. Used by ops dashboards.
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

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        cleaned = value.strip()
        if any(ch in cleaned for ch in ("\r", "\n")) or any(ch.isspace() for ch in cleaned):
            raise ValueError("Please enter a valid email address.")
        local, sep, domain = cleaned.partition("@")
        if not sep or not local or "." not in domain or domain.startswith(".") or domain.endswith("."):
            raise ValueError("Please enter a valid email address.")
        return cleaned

    @field_validator("subject")
    @classmethod
    def _validate_subject(cls, value: str) -> str:
        cleaned = value.replace("\r", " ").replace("\n", " ").strip()
        if not cleaned:
            raise ValueError("Subject cannot be empty.")
        return cleaned

    @field_validator("message")
    @classmethod
    def _validate_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty.")
        return cleaned


# A browser retry, a double-click, or a proxy timeout must not create a
# second email. Successful sends are cached for five minutes under a hash of
# the normalized message; failed attempts stay retryable and reuse the record.
_SUPPORT_DEDUPE_SECONDS = 300
_support_lock = Lock()
_support_recent: dict[str, dict] = {}


def _support_dedupe_key(email: str, subject: str, message: str) -> str:
    raw = f"{email.strip().lower()}\0{subject.strip()}\0{message.strip()}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _prune_support_cache(now: float) -> None:
    stale = [k for k, v in _support_recent.items() if now - v["at"] > _SUPPORT_DEDUPE_SECONDS]
    for key in stale:
        _support_recent.pop(key, None)


async def _upsert_support_message_db(record: dict) -> bool:
    """Persist or update the support inquiry in Postgres when the DB pool is active."""
    from ..database import session as db_session
    from ..database.models import SupportMessageModel

    if not db_session._DB_AVAILABLE:
        return False
    try:
        async with asyncio.timeout(2), db_session.async_session() as db:
            existing = await db.get(SupportMessageModel, record["id"])
            if existing is None:
                db.add(
                    SupportMessageModel(
                        id=record["id"],
                        email=record["email"],
                        subject=record["subject"],
                        message=record["message"],
                        ip=record.get("ip", ""),
                        email_sent=bool(record.get("email_sent", False)),
                        email_provider=str(record.get("email_provider", "none")),
                        submitted_at=str(record.get("submitted_at", "")),
                    )
                )
            else:
                existing.email_sent = bool(record.get("email_sent", False))
                existing.email_provider = str(record.get("email_provider", "none"))
            await db.commit()
            return True
    except Exception as exc:
        logging.getLogger("relativ.support").warning(
            "Support persistence failed id=%s reason=%s", record["id"], type(exc).__name__
        )
        return False


@router.post("/support/contact")
async def support_contact(msg: SupportMessage, request: Request) -> dict:
    """
    Receive a support message from /contact or /help-center.
    Persists to intake store and Postgres (visible in /admin -> Support messages),
    and forwards it to support@tryrelativ.com.
    """
    ip = _client_ip(request)
    _check_rate_limit(ip, "/support/contact")
    logger = logging.getLogger("relativ.support")

    dedupe_key = _support_dedupe_key(msg.email, msg.subject, msg.message)
    now = time.monotonic()
    with _support_lock:
        _prune_support_cache(now)
        cached = _support_recent.get(dedupe_key)
        if cached and cached.get("response") and cached["response"].get("email_sent"):
            logger.info("support_message duplicate id=%s suppressed", cached["record"]["id"])
            return {**cached["response"], "deduplicated": True}
        if cached:
            # Retry of a failed delivery: reuse the same reference instead of
            # creating a second admin record, and try the provider again.
            record = cached["record"]
        else:
            record = intake.save_support_message(
                email=msg.email,
                subject=msg.subject,
                message=msg.message,
                ip=ip,
            )
            _support_recent[dedupe_key] = {"at": now, "record": record, "response": None}

        entry = _support_recent[dedupe_key]
        delivery = entry.get("delivery")
        if delivery is None or delivery.done():
            delivery = asyncio.create_task(_deliver_support(record, entry))
            entry["delivery"] = delivery

    # A client disconnect must not cancel delivery or trigger a second send.
    return await asyncio.shield(delivery)


async def _deliver_support(record: dict, entry: dict) -> dict:
    logger = logging.getLogger("relativ.support")
    msg = SupportMessage.model_validate(record)
    saved = await _upsert_support_message_db(record)
    support_to = email_service._unquote(os.getenv("SUPPORT_EMAIL")) or "support@tryrelativ.com"
    safe_email = html.escape(msg.email)
    safe_subject = html.escape(msg.subject)
    safe_message = html.escape(msg.message).replace("\n", "<br>")
    email_sent = False
    email_provider = "none"
    try:
        outgoing = email_service.OutgoingEmail(
            to=support_to,
            subject=f"[RelatiV Support] {msg.subject}",
            reply_to=msg.email,
            delivery_key=record["id"],
            html=(
                f"<h3>New support message ({html.escape(record['id'])})</h3>"
                f"<p><strong>From:</strong> {safe_email}</p>"
                f"<p><strong>Subject:</strong> {safe_subject}</p>"
                f"<hr><p>{safe_message}</p>"
            ),
            text=(
                f"New support message ({record['id']})\n"
                f"From: {msg.email}\n"
                f"Subject: {msg.subject}\n"
                "\n"
                f"{msg.message}"
            ),
        )
        email_sent, email_provider, _ = await asyncio.wait_for(
            email_service.send_with_status(outgoing), timeout=17
        )
    except Exception as exc:
        logger.warning("Support forwarding failed id=%s reason=%s", record["id"], type(exc).__name__)

    logger.info("Support id=%s provider=%s accepted=%s", record["id"], email_provider, email_sent)
    record.update(email_sent=email_sent, email_provider=email_provider)
    intake.update_support_message_delivery(record["id"], email_sent, email_provider)
    saved = await _upsert_support_message_db(record) or saved
    response = {
        "ok": True,
        "id": record["id"],
        "recorded": saved,
        "email_sent": email_sent,
        "email_provider": email_provider,
        "message": "Sent to support." if email_sent else "Email delivery could not be confirmed.",
    }
    if email_sent:
        with _support_lock:
            entry["response"] = response
    return response
