"""Admin outreach console + public feedback form endpoints."""
from __future__ import annotations

import csv
import html
import io
import os
import secrets
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import (
    ClipModel,
    OutreachCampaignModel,
    OutreachDraftModel,
    OutreachLeadModel,
    TaskModel,
    UserFeedbackRequestModel,
    UserModel,
)
from ..database.session import get_session
from ..outreach.agent import generate_draft, rule_fit
from ..outreach.feedback import build_feedback_email, personalized_context
from ..outreach.providers import (
    AllProvidersFailed,
    NoProviderKeys,
    OutreachProviderError,
    key_ring,
)
from ..services.email_service import OutgoingEmail, send_with_status
from ..utils.admin_access import ADMIN_EMAILS
from ..utils.audit import record_audit_event
from .admin_router import require_admin

router = APIRouter(prefix="/api/v1/admin/outreach", tags=["admin-outreach"])
public_router = APIRouter(prefix="/api/v1/feedback", tags=["feedback-request"])


def _iso(value: Any) -> Any:
    return value.isoformat() if value and hasattr(value, "isoformat") else value


def _lead_dict(lead: OutreachLeadModel) -> dict[str, Any]:
    return {
        "id": lead.id,
        "campaign_id": lead.campaign_id,
        "name": lead.name,
        "email": lead.email,
        "platform": lead.platform,
        "channel_url": lead.channel_url,
        "subscriber_count": lead.subscriber_count,
        "recent_video_title": lead.recent_video_title,
        "recent_video_url": lead.recent_video_url,
        "niche": lead.niche,
        "notes": lead.notes,
        "fit_score": lead.fit_score,
        "fit_reasons": lead.fit_reasons or [],
        "status": lead.status,
        "created_at": _iso(lead.created_at),
        "updated_at": _iso(lead.updated_at),
    }


def _campaign_dict(campaign: OutreachCampaignModel) -> dict[str, Any]:
    return {
        "id": campaign.id,
        "name": campaign.name,
        "goal": campaign.goal,
        "ideal_customer": campaign.ideal_customer,
        "offer": campaign.offer,
        "tone": campaign.tone,
        "message_format": campaign.message_format,
        "status": campaign.status,
        "created_at": _iso(campaign.created_at),
        "updated_at": _iso(campaign.updated_at),
    }


def _draft_dict(draft: OutreachDraftModel) -> dict[str, Any]:
    return {
        "id": draft.id,
        "lead_id": draft.lead_id,
        "campaign_id": draft.campaign_id,
        "subject": draft.subject,
        "body": draft.body,
        "model": draft.model,
        "provider": draft.provider,
        "prompt_version": draft.prompt_version,
        "risk_flags": draft.risk_flags or [],
        "confidence": draft.confidence,
        "status": draft.status,
        "created_at": _iso(draft.created_at),
        "updated_at": _iso(draft.updated_at),
    }


# ─── Keys ───────────────────────────────────────────────────────────────────


class KeysIn(BaseModel):
    api_keys: list[str] = Field(default_factory=list)
    base_url: Optional[str] = None
    model: Optional[str] = None


@router.get("/keys")
async def outreach_keys_status(_admin: UserModel = Depends(require_admin)) -> dict:
    return await key_ring.status()


@router.post("/keys")
async def outreach_keys_configure(
    body: KeysIn,
    admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        status = await key_ring.configure(body.api_keys, base_url=body.base_url, model=body.model)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await record_audit_event(
        session,
        action="admin.outreach_keys_loaded",
        actor_user_id=admin.id,
        actor_email=admin.email,
        resource_type="outreach_provider",
        status="success",
        details={"key_count": len(status["keys"]), "model": status["model"], "base_url": status["base_url"]},
    )
    return status


@router.delete("/keys")
async def outreach_keys_clear(
    admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    await key_ring.clear()
    await record_audit_event(
        session,
        action="admin.outreach_keys_cleared",
        actor_user_id=admin.id,
        actor_email=admin.email,
        resource_type="outreach_provider",
        status="success",
    )
    return {"ok": True}


@router.post("/keys/test")
async def outreach_keys_test(_admin: UserModel = Depends(require_admin)) -> dict:
    try:
        result = await key_ring.chat(
            [
                {"role": "system", "content": "Return JSON only."},
                {"role": "user", "content": 'Reply with {"ok": true}.'},
            ],
            temperature=0,
            max_tokens=30,
        )
    except NoProviderKeys as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AllProvidersFailed as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"ok": True, "key": result["key"], "model": result["model"], "usage": result.get("usage", {})}


# ─── Campaigns ──────────────────────────────────────────────────────────────


class CampaignIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    goal: str = Field(default="", max_length=4000)
    ideal_customer: str = Field(default="", max_length=4000)
    offer: str = Field(default="", max_length=4000)
    tone: str = Field(default="direct, warm, specific", max_length=40)
    message_format: str = Field(default="", max_length=8000)


class CampaignPatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    goal: Optional[str] = None
    ideal_customer: Optional[str] = None
    offer: Optional[str] = None
    tone: Optional[str] = None
    message_format: Optional[str] = None
    status: Optional[str] = None


@router.get("/campaigns")
async def list_campaigns(
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    rows = (
        await session.execute(
            select(OutreachCampaignModel).order_by(OutreachCampaignModel.created_at.desc()).limit(50)
        )
    ).scalars().all()
    return {"campaigns": [_campaign_dict(row) for row in rows]}


@router.post("/campaigns", status_code=201)
async def create_campaign(
    body: CampaignIn,
    admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    campaign = OutreachCampaignModel(
        created_by=admin.id,
        name=body.name.strip(),
        goal=body.goal.strip(),
        ideal_customer=body.ideal_customer.strip(),
        offer=body.offer.strip(),
        tone=body.tone.strip() or "direct, warm, specific",
        message_format=body.message_format.strip(),
    )
    session.add(campaign)
    await session.commit()
    await session.refresh(campaign)
    return {"campaign": _campaign_dict(campaign)}


@router.patch("/campaigns/{campaign_id}")
async def update_campaign(
    campaign_id: str,
    body: CampaignPatch,
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    campaign = await session.get(OutreachCampaignModel, campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    for field in ("name", "goal", "ideal_customer", "offer", "tone", "message_format", "status"):
        value = getattr(body, field)
        if value is not None:
            setattr(campaign, field, value.strip() if isinstance(value, str) else value)
    await session.commit()
    await session.refresh(campaign)
    return {"campaign": _campaign_dict(campaign)}


# ─── Leads ──────────────────────────────────────────────────────────────────


class LeadIn(BaseModel):
    name: str = Field(default="", max_length=200)
    email: str = Field(..., min_length=3, max_length=320)
    platform: str = Field(default="youtube", max_length=40)
    channel_url: str = Field(default="", max_length=1000)
    subscriber_count: Optional[int] = Field(default=None, ge=0)
    recent_video_title: str = Field(default="", max_length=1000)
    recent_video_url: str = Field(default="", max_length=1000)
    niche: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=4000)


class LeadImport(BaseModel):
    campaign_id: str
    rows: list[LeadIn] = Field(default_factory=list, max_length=500)


class LeadPatch(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    platform: Optional[str] = None
    channel_url: Optional[str] = None
    subscriber_count: Optional[int] = None
    recent_video_title: Optional[str] = None
    recent_video_url: Optional[str] = None
    niche: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None


@router.get("/leads")
async def list_leads(
    campaign_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    query = select(OutreachLeadModel)
    if campaign_id:
        query = query.where(OutreachLeadModel.campaign_id == campaign_id)
    if status:
        query = query.where(OutreachLeadModel.status == status)
    rows = (
        await session.execute(
            query.order_by(OutreachLeadModel.created_at.desc()).limit(limit)
        )
    ).scalars().all()
    return {"leads": [_lead_dict(row) for row in rows]}


@router.post("/leads", status_code=201)
async def create_lead(
    campaign_id: str,
    body: LeadIn,
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    campaign = await session.get(OutreachCampaignModel, campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    email = body.email.strip().lower()
    existing = (
        await session.execute(
            select(OutreachLeadModel).where(
                OutreachLeadModel.campaign_id == campaign_id,
                func.lower(OutreachLeadModel.email) == email,
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="This lead is already in the campaign")
    lead = OutreachLeadModel(
        campaign_id=campaign_id,
        name=body.name.strip(),
        email=email,
        platform=body.platform.strip() or "youtube",
        channel_url=body.channel_url.strip(),
        subscriber_count=body.subscriber_count,
        recent_video_title=body.recent_video_title.strip(),
        recent_video_url=body.recent_video_url.strip(),
        niche=body.niche.strip(),
        notes=body.notes.strip(),
    )
    score, reasons = rule_fit(_lead_dict(lead))
    lead.fit_score = score
    lead.fit_reasons = reasons
    session.add(lead)
    await session.commit()
    await session.refresh(lead)
    return {"lead": _lead_dict(lead)}


@router.post("/leads/import")
async def import_leads(
    body: LeadImport,
    admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    campaign = await session.get(OutreachCampaignModel, body.campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if not body.rows:
        raise HTTPException(status_code=400, detail="Add at least one lead row")

    existing = {
        str(email).lower()
        for email in (
            await session.execute(
                select(OutreachLeadModel.email).where(OutreachLeadModel.campaign_id == body.campaign_id)
            )
        ).scalars().all()
    }
    created = 0
    skipped = 0
    for row in body.rows:
        email = row.email.strip().lower()
        if not email or "@" not in email or email in existing:
            skipped += 1
            continue
        lead = OutreachLeadModel(
            campaign_id=body.campaign_id,
            name=row.name.strip(),
            email=email,
            platform=row.platform.strip() or "youtube",
            channel_url=row.channel_url.strip(),
            subscriber_count=row.subscriber_count,
            recent_video_title=row.recent_video_title.strip(),
            recent_video_url=row.recent_video_url.strip(),
            niche=row.niche.strip(),
            notes=row.notes.strip(),
        )
        score, reasons = rule_fit(_lead_dict(lead))
        lead.fit_score = score
        lead.fit_reasons = reasons
        session.add(lead)
        existing.add(email)
        created += 1
    await session.commit()
    await record_audit_event(
        session,
        action="admin.outreach_leads_imported",
        actor_user_id=admin.id,
        actor_email=admin.email,
        resource_type="outreach_campaign",
        resource_id=body.campaign_id,
        status="success",
        details={"created": created, "skipped": skipped},
    )
    return {"created": created, "skipped": skipped}


@router.patch("/leads/{lead_id}")
async def update_lead(
    lead_id: str,
    body: LeadPatch,
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    lead = await session.get(OutreachLeadModel, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    for field in ("name", "email", "platform", "channel_url", "subscriber_count", "recent_video_title", "recent_video_url", "niche", "notes", "status"):
        value = getattr(body, field)
        if value is not None:
            setattr(lead, field, value.strip().lower() if field == "email" else (value.strip() if isinstance(value, str) else value))
    await session.commit()
    await session.refresh(lead)
    return {"lead": _lead_dict(lead)}


@router.delete("/leads/{lead_id}", status_code=204)
async def delete_lead(
    lead_id: str,
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> Response:
    lead = await session.get(OutreachLeadModel, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    await session.delete(lead)
    await session.commit()
    return Response(status_code=204)


@router.post("/leads/{lead_id}/score")
async def score_lead(
    lead_id: str,
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    lead = await session.get(OutreachLeadModel, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    score, reasons = rule_fit(_lead_dict(lead))
    lead.fit_score = score
    lead.fit_reasons = reasons
    await session.commit()
    return {"lead": _lead_dict(lead)}


# ─── Drafts ─────────────────────────────────────────────────────────────────


class GenerateIn(BaseModel):
    campaign_id: str
    lead_ids: list[str] = Field(default_factory=list, max_length=10)
    limit: int = Field(default=3, ge=1, le=10)


class DraftPatch(BaseModel):
    subject: Optional[str] = Field(default=None, max_length=300)
    body: Optional[str] = Field(default=None, max_length=5000)
    status: Optional[str] = None


@router.get("/drafts")
async def list_drafts(
    campaign_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    query = select(OutreachDraftModel)
    if campaign_id:
        query = query.where(OutreachDraftModel.campaign_id == campaign_id)
    if status:
        query = query.where(OutreachDraftModel.status == status)
    rows = (
        await session.execute(
            query.order_by(OutreachDraftModel.created_at.desc()).limit(limit)
        )
    ).scalars().all()
    return {"drafts": [_draft_dict(row) for row in rows]}


@router.post("/drafts/generate")
async def generate_drafts(
    body: GenerateIn,
    admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    campaign = await session.get(OutreachCampaignModel, body.campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    query = select(OutreachLeadModel).where(OutreachLeadModel.campaign_id == body.campaign_id)
    if body.lead_ids:
        query = query.where(OutreachLeadModel.id.in_(body.lead_ids))
    else:
        query = query.where(OutreachLeadModel.status.in_(["new", "qualified"]))
    leads = (
        await session.execute(
            query.order_by(OutreachLeadModel.fit_score.desc().nullslast()).limit(body.limit)
        )
    ).scalars().all()
    if not leads:
        raise HTTPException(status_code=409, detail="No eligible leads. Import leads or qualify existing ones first.")

    campaign_data = _campaign_dict(campaign)
    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for lead in leads:
        try:
            generated = await generate_draft(campaign_data, _lead_dict(lead))
        except (NoProviderKeys, AllProvidersFailed, OutreachProviderError, ValueError) as exc:
            errors.append({"lead_id": lead.id, "email": lead.email, "error": str(exc)})
            continue
        except Exception as exc:  # keep one bad lead from killing the batch
            errors.append({"lead_id": lead.id, "email": lead.email, "error": type(exc).__name__})
            continue

        draft = OutreachDraftModel(
            lead_id=lead.id,
            campaign_id=campaign.id,
            subject=generated["subject"],
            body=generated["email_body"],
            model=generated["model"],
            provider=generated["provider"],
            prompt_version=generated["prompt_version"],
            risk_flags=generated["risk_flags"],
            confidence=generated["confidence"],
            status="draft",
        )
        lead.fit_score = generated["fit_score"]
        lead.fit_reasons = generated["fit_reasons"]
        lead.status = "drafted"
        session.add(draft)
        await session.flush()
        results.append({**_draft_dict(draft), "key": generated["key"], "fit_reasons": generated["fit_reasons"]})
    await session.commit()
    await record_audit_event(
        session,
        action="admin.outreach_drafts_generated",
        actor_user_id=admin.id,
        actor_email=admin.email,
        resource_type="outreach_campaign",
        resource_id=campaign.id,
        status="success" if results else "failure",
        details={"drafts": len(results), "errors": len(errors)},
    )
    return {"drafts": results, "errors": errors}


@router.patch("/drafts/{draft_id}")
async def update_draft(
    draft_id: str,
    body: DraftPatch,
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    draft = await session.get(OutreachDraftModel, draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")
    for field in ("subject", "body", "status"):
        value = getattr(body, field)
        if value is not None:
            setattr(draft, field, value.strip() if isinstance(value, str) else value)
    if body.status == "approved":
        lead = await session.get(OutreachLeadModel, draft.lead_id)
        if lead:
            lead.status = "approved"
    await session.commit()
    await session.refresh(draft)
    return {"draft": _draft_dict(draft)}


@router.get("/drafts/export.csv")
async def export_drafts(
    campaign_id: Optional[str] = Query(default=None),
    status: str = Query(default="approved"),
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> Response:
    query = (
        select(OutreachDraftModel, OutreachLeadModel)
        .join(OutreachLeadModel, OutreachDraftModel.lead_id == OutreachLeadModel.id)
        .where(OutreachDraftModel.status == status)
    )
    if campaign_id:
        query = query.where(OutreachDraftModel.campaign_id == campaign_id)
    rows = (await session.execute(query.order_by(OutreachDraftModel.created_at.desc()))).all()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["email", "name", "subject", "body", "fit_score", "status"])
    for draft, lead in rows:
        writer.writerow([lead.email, lead.name, draft.subject, draft.body, lead.fit_score or "", draft.status])
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="relativ-outreach-approved.csv"'},
    )


# ─── Overview ───────────────────────────────────────────────────────────────


@router.get("/overview")
async def outreach_overview(
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    async def count(model, *conditions) -> int:
        query = select(func.count()).select_from(model)
        if conditions:
            query = query.where(*conditions)
        return int((await session.execute(query)).scalar_one() or 0)

    campaigns = await count(OutreachCampaignModel)
    leads = await count(OutreachLeadModel)
    drafts = await count(OutreachDraftModel, OutreachDraftModel.status == "draft")
    approved = await count(OutreachDraftModel, OutreachDraftModel.status == "approved")
    feedback_sent = await count(UserFeedbackRequestModel, UserFeedbackRequestModel.status == "sent")
    feedback_responses = await count(UserFeedbackRequestModel, UserFeedbackRequestModel.status == "submitted")
    key_status = await key_ring.status()

    recent_leads = (
        await session.execute(
            select(OutreachLeadModel).order_by(OutreachLeadModel.created_at.desc()).limit(6)
        )
    ).scalars().all()
    recent_drafts = (
        await session.execute(
            select(OutreachDraftModel).order_by(OutreachDraftModel.created_at.desc()).limit(6)
        )
    ).scalars().all()

    return {
        "counts": {
            "campaigns": campaigns,
            "leads": leads,
            "drafts_pending": drafts,
            "drafts_approved": approved,
            "feedback_sent": feedback_sent,
            "feedback_responses": feedback_responses,
        },
        "keys": key_status,
        "recent_leads": [_lead_dict(row) for row in recent_leads],
        "recent_drafts": [_draft_dict(row) for row in recent_drafts],
    }


# ─── Personalized feedback requests ─────────────────────────────────────────


class FeedbackRequestIn(BaseModel):
    user_ids: list[str] = Field(default_factory=list, max_length=100)
    emails: list[str] = Field(default_factory=list, max_length=100)
    all_users: bool = False
    limit: int = Field(default=25, ge=1, le=50)
    custom_note: str = Field(default="", max_length=1000)
    resend: bool = False


def _mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    if not domain:
        return "•••"
    return f"{local[:2]}•••@{domain}"


@router.post("/feedback/requests")
async def create_feedback_requests(
    body: FeedbackRequestIn,
    admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    query = select(UserModel).where(
        UserModel.is_active.is_(True),
        UserModel.is_verified.is_(True),
        UserModel.email_verified_at.is_not(None),
    )
    if body.user_ids:
        query = query.where(UserModel.id.in_(body.user_ids))
    elif body.emails:
        lowered = [email.strip().lower() for email in body.emails if email.strip()]
        query = query.where(func.lower(UserModel.email).in_(lowered))
    elif body.all_users:
        query = query.order_by(UserModel.created_at.desc())
    else:
        raise HTTPException(status_code=400, detail="Choose users, emails, or all_users")

    users = (await session.execute(query.limit(body.limit))).scalars().all()
    if not users:
        raise HTTPException(status_code=404, detail="No verified users matched")

    sent: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    for user in users:
        if not user.email:
            continue
        existing = (
            await session.execute(
                select(UserFeedbackRequestModel)
                .where(
                    UserFeedbackRequestModel.user_id == user.id,
                    UserFeedbackRequestModel.status.in_(["sent", "submitted"]),
                )
                .order_by(UserFeedbackRequestModel.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing and not body.resend:
            failed.append({"email": user.email, "error": "already invited"})
            continue

        clips_created = int((await session.execute(
            select(func.count()).select_from(ClipModel).join(
                TaskModel, ClipModel.task_id == TaskModel.task_id
            ).where(TaskModel.user_id == user.id)
        )).scalar_one() or 0)
        last_task = (await session.execute(
            select(TaskModel.url).where(TaskModel.user_id == user.id).order_by(TaskModel.created_at.desc()).limit(1)
        )).scalar_one_or_none()

        token = secrets.token_urlsafe(32)
        request_row = UserFeedbackRequestModel(
            token=token,
            user_id=user.id,
            email=user.email.lower(),
            status="queued",
            expires_at=datetime.utcnow() + timedelta(days=30),
            context=personalized_context(user, clips_created=clips_created, last_task=last_task),
        )
        session.add(request_row)
        await session.flush()

        message = build_feedback_email(
            to=user.email,
            token=token,
            context=request_row.context or {},
            custom_note=body.custom_note,
        )
        ok, backend_name, detail = await send_with_status(message)
        if ok:
            request_row.status = "sent"
            request_row.sent_at = datetime.utcnow()
            sent.append({"email": user.email, "backend": backend_name})
        else:
            request_row.status = "failed"
            failed.append({"email": user.email, "error": detail[:200]})
        await session.flush()

    await session.commit()
    await record_audit_event(
        session,
        action="admin.feedback_requests_sent",
        actor_user_id=admin.id,
        actor_email=admin.email,
        resource_type="user_feedback",
        status="success" if sent else "failure",
        details={"sent": len(sent), "failed": len(failed)},
    )
    return {"sent": sent, "failed": failed}


@router.get("/feedback/requests")
async def list_feedback_requests(
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _admin: UserModel = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    query = select(UserFeedbackRequestModel)
    if status:
        query = query.where(UserFeedbackRequestModel.status == status)
    rows = (
        await session.execute(
            query.order_by(UserFeedbackRequestModel.created_at.desc()).limit(limit)
        )
    ).scalars().all()
    return {
        "requests": [
            {
                "id": row.id,
                "email": row.email,
                "status": row.status,
                "score": row.score,
                "comments": row.comments,
                "responses": row.responses or {},
                "context": row.context or {},
                "sent_at": _iso(row.sent_at),
                "responded_at": _iso(row.responded_at),
                "created_at": _iso(row.created_at),
            }
            for row in rows
        ]
    }


# ─── Public form ────────────────────────────────────────────────────────────


class FeedbackAnswerIn(BaseModel):
    score: int = Field(..., ge=1, le=10)
    what_broken: str = Field(default="", max_length=4000)
    most_useful: str = Field(default="", max_length=4000)
    improve: str = Field(default="", max_length=4000)
    comments: str = Field(default="", max_length=4000)


async def _feedback_row_by_token(token: str, session: AsyncSession) -> UserFeedbackRequestModel:
    row = (
        await session.execute(
            select(UserFeedbackRequestModel).where(UserFeedbackRequestModel.token == token)
        )
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="This feedback link is not valid")
    return row


@public_router.get("/request/{token}")
async def get_feedback_request(token: str, session: AsyncSession = Depends(get_session)) -> dict:
    row = await _feedback_row_by_token(token, session)
    expired = bool(row.expires_at and row.expires_at < datetime.utcnow())
    if row.status == "sent" and expired:
        row.status = "expired"
        await session.commit()
    context = row.context or {}
    return {
        "email": _mask_email(row.email),
        "name": context.get("name") or "",
        "status": "expired" if expired else row.status,
        "score": row.score,
        "submitted": row.status == "submitted",
    }


@public_router.post("/request/{token}")
async def submit_feedback_request(
    token: str,
    body: FeedbackAnswerIn,
    session: AsyncSession = Depends(get_session),
) -> dict:
    row = await _feedback_row_by_token(token, session)
    if row.status == "submitted":
        raise HTTPException(status_code=409, detail="Feedback was already submitted for this link")
    if row.expires_at and row.expires_at < datetime.utcnow():
        raise HTTPException(status_code=410, detail="This feedback link has expired")

    row.status = "submitted"
    row.responded_at = datetime.utcnow()
    row.score = body.score
    row.comments = body.comments.strip()
    row.responses = {
        "what_broken": body.what_broken.strip(),
        "most_useful": body.most_useful.strip(),
        "improve": body.improve.strip(),
        "comments": body.comments.strip(),
    }
    await session.commit()

    notify_to = (
        os.getenv("FEEDBACK_NOTIFY_EMAIL")
        or next(iter(sorted(ADMIN_EMAILS)), "")
        or "deepraj@relativclips.com"
    )
    context = row.context or {}
    summary = (
        f"New RelatiV feedback from {row.email} ({context.get('name', '')})\n"
        f"Score: {body.score}/10\n\n"
        f"What is breaking:\n{body.what_broken or '—'}\n\n"
        f"Most useful:\n{body.most_useful or '—'}\n\n"
        f"How to improve:\n{body.improve or '—'}\n\n"
        f"Extra comments:\n{body.comments or '—'}\n"
    )
    if notify_to:
        await send_with_status(
            OutgoingEmail(
                to=notify_to,
                subject=f"RelatiV feedback · {body.score}/10 · {row.email}",
                html=(
                    "<div style='font-family:sans-serif;padding:24px;background:#111318;color:#fff;border-radius:12px;'>"
                    f"<h2 style='color:#FFCC00;margin-top:0;'>New product feedback</h2>"
                    f"<p><b>{html.escape(row.email)}</b> · score <b>{body.score}/10</b></p>"
                    f"<h3>What is breaking</h3><p>{html.escape(body.what_broken) or '—'}</p>"
                    f"<h3>Most useful</h3><p>{html.escape(body.most_useful) or '—'}</p>"
                    f"<h3>How to improve</h3><p>{html.escape(body.improve) or '—'}</p>"
                    f"<h3>Extra comments</h3><p>{html.escape(body.comments) or '—'}</p>"
                    "</div>"
                ),
                text=summary,
            )
        )
    return {"ok": True}
