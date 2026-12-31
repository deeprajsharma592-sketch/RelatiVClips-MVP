"""Dedicated pure-2D Faceless story API (`/api/v1/faceless/*`).

Kept completely separate from ``edit_router.py`` so Faceless story planning,
keyframe generation, narration synthesis, and durable job intake evolve
independently of talking-head edits.
"""

from __future__ import annotations

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import mimetypes
import os
import re
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import ClipModel, CreditTransactionModel, TaskModel, UserModel
from ..database.session import get_session
from ..services import dispatch
from ..services.clip_storage import resolve_clip_urls
from ..services.credits import CreditReservation
from ..services.edit_access import _DEFAULT_BETA_EMAILS, faceless_gate_enabled, is_edit_beta_user
from ..services.entitlements import (
    FACELESS_MONTHLY_KLEIN_CAP, concurrency_limit, effective_plan_tier, normalize_plan_key,
)
from ..utils.config import TEMP_DIR
from .auth_router import get_current_user

router = APIRouter(prefix="/api/v1/faceless", tags=["faceless"])

ALLOWED_ASPECT_RATIOS = frozenset({"9:16", "1:1", "4:5", "16:9"})
_MAX_IMAGES_IN_FLIGHT_PER_USER = 3
_IMAGES_IN_FLIGHT_LOCK = threading.Lock()
_IMAGES_IN_FLIGHT: dict[str, int] = {}

FACELESS_NICHES: tuple[dict[str, str], ...] = (
    {"id": "crime_heist", "label": "Crime & Heist"},
    {"id": "mystery", "label": "Mystery"},
    {"id": "business_money", "label": "Business & Money"},
    {"id": "science_body", "label": "Science & Body"},
    {"id": "survival", "label": "Survival"},
    {"id": "history", "label": "History"},
    {"id": "psychology", "label": "Psychology"},
    {"id": "tech", "label": "Tech"},
    {"id": "xperiment_diary", "label": "XPERIMENT · Hostel Diary"},
)

FACELESS_GOALS: tuple[dict[str, str], ...] = (
    {"id": "max_views", "label": "Max views"},
    {"id": "comments", "label": "Comments"},
    {"id": "shares", "label": "Shares"},
    {"id": "authority", "label": "Authority"},
)

FACELESS_ENDING_TYPES: tuple[dict[str, str], ...] = (
    {"id": "cliffhanger_ab", "label": "A/B Cliffhanger"},
    {"id": "standalone_twist", "label": "Standalone Twist"},
)

_SAFE_FRAME_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def _require_faceless_access(user: UserModel, *, unmetered: bool = False) -> None:
    invited = (user.email or "").strip().lower() in _DEFAULT_BETA_EMAILS
    private = faceless_gate_enabled()
    # Opening the paid job queue never opens direct provider calls without settlement.
    if not invited and (unmetered or private or not is_edit_beta_user(user.email)):
        raise HTTPException(
            status_code=403,
            detail="The Faceless workspace is in a private test. Ask for an invite.",
        )


async def _claim_preview(user: UserModel, units: int = 1) -> None:
    """Share the browser quota. Commit before any provider call, including batches."""
    from ..database.session import async_session

    if not user.auth_user_id or not 1 <= units <= 7:
        raise HTTPException(403, "Sign in with your verified tester account.")
    async with async_session() as session:
        used = await session.scalar(text("""
            INSERT INTO public.riv_faceless_daily AS d (owner_id, day_utc, requests)
            VALUES (CAST(:owner AS uuid), (statement_timestamp() AT TIME ZONE 'UTC')::date, :units)
            ON CONFLICT (owner_id) DO UPDATE SET
                day_utc = excluded.day_utc,
                requests = CASE WHEN d.day_utc < excluded.day_utc THEN excluded.requests
                                ELSE d.requests + excluded.requests END
            WHERE d.day_utc < excluded.day_utc OR
                  (d.day_utc = excluded.day_utc AND d.requests + excluded.requests <= 36)
            RETURNING requests
        """), {"owner": user.auth_user_id, "units": units})
        if used is None:
            raise HTTPException(429, "Daily generation limit reached. Resets at midnight UTC.")
        await session.commit()


def _owner_hash(user: UserModel) -> str:
    return hashlib.sha256(str(user.id).encode("utf-8")).hexdigest()[:16]


def _owner_cache_dir(user: UserModel) -> Path:
    cache_dir = (TEMP_DIR / "faceless_cache" / _owner_hash(user)).resolve()
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def _owner_temp_dir(user: UserModel) -> Path:
    tmp_dir = (TEMP_DIR / "faceless_tmp" / _owner_hash(user) / uuid.uuid4().hex).resolve()
    tmp_dir.mkdir(parents=True, exist_ok=True)
    return tmp_dir


def _validate_image_model(model: str, *, allow_none: bool = False) -> str:
    from ..pipeline.faceless.images import ALLOWED_IMAGE_MODELS

    cleaned = (model or "").strip()
    if allow_none and cleaned.lower() == "none":
        return "none"
    if cleaned not in ALLOWED_IMAGE_MODELS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported image model: {cleaned!r}.",
        )
    return cleaned


def _images_credit_estimate(model: str, frame_count: int) -> int:
    from ..pipeline.faceless.images import BUDGET_IMAGE_MODEL
    from ..services.entitlements import (
        FACELESS_BUDGET_STORY_CREDITS,
        FACELESS_FRAME_REDRAW_KLEIN_CREDITS,
        FACELESS_FRAME_REDRAW_SCHNELL_CREDITS,
        FACELESS_STANDARD_STORY_CREDITS,
    )

    if frame_count <= 1:
        return (
            FACELESS_FRAME_REDRAW_SCHNELL_CREDITS
            if model == BUDGET_IMAGE_MODEL
            else FACELESS_FRAME_REDRAW_KLEIN_CREDITS
        )
    return (
        FACELESS_BUDGET_STORY_CREDITS
        if model == BUDGET_IMAGE_MODEL
        else FACELESS_STANDARD_STORY_CREDITS
    )


class FacelessStoryRequest(BaseModel):
    topic: str = Field(default="", max_length=500)
    script: str = Field(default="", max_length=3200)
    style: str = Field(default="noir_thriller", max_length=48)
    niche: str = Field(default="crime_heist", max_length=48)
    goal: str = Field(default="max_views", max_length=48)
    ending_type: str = Field(default="cliffhanger_ab", max_length=48)
    language: str = Field(default="en", max_length=16)
    part_number: int = Field(default=1, ge=1, le=99)
    previous_choice: str = Field(default="", max_length=200)
    image_model: str = Field(default="black-forest-labs/flux.2-klein-4b", max_length=120)
    keyframe_count: int = Field(default=6, ge=4, le=7)
    taste_context: dict[str, Any] | list[str] | str | None = None


class FacelessKeyframeInput(BaseModel):
    id: str = Field(min_length=1, max_length=32)
    prompt: str = Field(min_length=1, max_length=1200)
    label: str | None = Field(default=None, max_length=80)
    subject: str | None = Field(default=None, max_length=160)
    mood: str | None = Field(default=None, max_length=120)
    default_focus: str | None = Field(default=None, max_length=24)

    @field_validator("id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not _SAFE_FRAME_ID.fullmatch(cleaned):
            raise ValueError("Keyframe id must contain only letters, numbers, '-' or '_'.")
        return cleaned


class FacelessImagesRequest(BaseModel):
    keyframes: list[FacelessKeyframeInput] = Field(min_length=1, max_length=7)
    visual_bible: dict[str, Any] | None = None
    model: str = Field(default="black-forest-labs/flux.2-klein-4b", max_length=120)
    aspect_ratio: str = Field(default="9:16", max_length=16)
    force_refresh: bool = False


class FacelessNarrationRequest(BaseModel):
    script: str = Field(min_length=1, max_length=3200)
    voice: str | None = Field(default=None, max_length=80)
    language: str = Field(default="en", max_length=16)
    allow_paid_fallback: bool = True

    @field_validator("script")
    @classmethod
    def _non_blank_script(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Script must not be empty.")
        return cleaned


class FacelessJobRequest(BaseModel):
    topic: str = Field(default="", max_length=500)
    script: str = Field(default="", max_length=3200)
    style: str = Field(default="noir_thriller", max_length=48)
    niche: str = Field(default="crime_heist", max_length=48)
    goal: str = Field(default="max_views", max_length=48)
    ending_type: str = Field(default="cliffhanger_ab", max_length=48)
    language: str = Field(default="en", max_length=16)
    part_number: int = Field(default=1, ge=1, le=99)
    previous_choice: str = Field(default="", max_length=200)
    image_model: str = Field(default="black-forest-labs/flux.2-klein-4b", max_length=120)
    keyframe_count: int = Field(default=6, ge=4, le=7)
    include_images: bool = True
    voice: str | None = Field(default=None, max_length=80)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


@router.get("/presets")
async def get_faceless_presets() -> dict[str, Any]:
    """Return public Faceless styles, models, languages, and credit rates."""
    from ..pipeline.faceless.images import (
        ALLOWED_IMAGE_MODELS,
        BUDGET_IMAGE_MODEL,
        DEFAULT_IMAGE_MODEL,
    )
    from ..pipeline.faceless.story import STYLE_PRESETS
    from ..services.entitlements import (
        FACELESS_BUDGET_STORY_CREDITS,
        FACELESS_FRAME_REDRAW_KLEIN_CREDITS,
        FACELESS_FRAME_REDRAW_SCHNELL_CREDITS,
        FACELESS_SCRIPT_ONLY_CREDITS,
        FACELESS_STANDARD_STORY_CREDITS,
    )
    from ..services.faceless_voice import LANGUAGE_SPECS

    languages = [
        {
            "code": code,
            "label": spec["label"],
            "fonts": list(spec.get("fonts", [])),
            "rtl": bool(spec.get("rtl", False)),
        }
        for code, spec in LANGUAGE_SPECS.items()
    ]
    return {
        "styles": STYLE_PRESETS,
        "niches": list(FACELESS_NICHES),
        "goals": list(FACELESS_GOALS),
        "ending_types": list(FACELESS_ENDING_TYPES),
        "languages": languages,
        "image_models": ALLOWED_IMAGE_MODELS,
        "default_image_model": DEFAULT_IMAGE_MODEL,
        "budget_image_model": BUDGET_IMAGE_MODEL,
        "credits": {
            "script_only": FACELESS_SCRIPT_ONLY_CREDITS,
            "budget_story": FACELESS_BUDGET_STORY_CREDITS,
            "standard_story": FACELESS_STANDARD_STORY_CREDITS,
            "frame_redraw_schnell": FACELESS_FRAME_REDRAW_SCHNELL_CREDITS,
            "frame_redraw_klein": FACELESS_FRAME_REDRAW_KLEIN_CREDITS,
        },
    }


@router.post("/story")
async def create_faceless_story(
    req: FacelessStoryRequest,
    user: UserModel = Depends(get_current_user),
) -> dict[str, Any]:
    """Generate a pure-2D Faceless story plan with anti-slop gating."""
    _require_faceless_access(user, unmetered=True)
    from ..pipeline.faceless.story import generate_story_plan, normalize_style

    image_model = _validate_image_model(req.image_model, allow_none=True)
    style = normalize_style(req.style)

    await _claim_preview(user)
    return await asyncio.to_thread(
        generate_story_plan,
        req.topic.strip(),
        script=req.script.strip(),
        style=style,
        niche=req.niche.strip(),
        goal=req.goal.strip(),
        ending_type=req.ending_type.strip(),
        language=req.language.strip() or "en",
        part_number=req.part_number,
        previous_choice=req.previous_choice.strip(),
        image_model=image_model,
        keyframe_count=req.keyframe_count,
        taste_context=req.taste_context,
    )


@router.post("/images")
async def create_faceless_images(
    req: FacelessImagesRequest,
    user: UserModel = Depends(get_current_user),
) -> dict[str, Any]:
    """Generate or redraw 2D Faceless keyframes into an owner-isolated cache.

    Note: server-side image billing requires durable job settlement before
    opening this endpoint beyond private beta.
    """
    _require_faceless_access(user, unmetered=True)
    from ..pipeline.faceless.images import generate_keyframe, generate_keyframes

    model = _validate_image_model(req.model, allow_none=False)
    aspect_ratio = req.aspect_ratio.strip()
    if aspect_ratio not in ALLOWED_ASPECT_RATIOS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported aspect ratio: {aspect_ratio!r}.",
        )

    seen_ids: set[str] = set()
    duplicate_ids: list[str] = []
    for kf in req.keyframes:
        if kf.id in seen_ids:
            duplicate_ids.append(kf.id)
        seen_ids.add(kf.id)
    if duplicate_ids:
        raise HTTPException(
            status_code=422,
            detail=f"Duplicate keyframe ids are not allowed: {', '.join(sorted(set(duplicate_ids)))}.",
        )

    user_key = str(user.id)
    with _IMAGES_IN_FLIGHT_LOCK:
        in_flight = _IMAGES_IN_FLIGHT.get(user_key, 0)
        if in_flight >= _MAX_IMAGES_IN_FLIGHT_PER_USER:
            raise HTTPException(
                status_code=429,
                detail="Too many concurrent Faceless image requests. Wait for an active batch to finish.",
            )
        _IMAGES_IN_FLIGHT[user_key] = in_flight + 1

    try:
        await _claim_preview(user, len(req.keyframes))
        cache_dir = _owner_cache_dir(user)
        keyframe_items = [kf.model_dump(exclude_none=True) for kf in req.keyframes]

        def _run_generation() -> list[dict[str, Any]]:
            if len(req.keyframes) == 1:
                kf = req.keyframes[0]
                frame = generate_keyframe(
                    kf.id,
                    kf.prompt,
                    visual_bible=req.visual_bible,
                    model=model,
                    aspect_ratio=aspect_ratio,
                    cache_dir=cache_dir,
                    force_refresh=req.force_refresh,
                )
                return [frame.as_dict()]
            if req.force_refresh or aspect_ratio != "9:16":
                def _one(kf: FacelessKeyframeInput) -> dict[str, Any]:
                    return generate_keyframe(
                        kf.id,
                        kf.prompt,
                        visual_bible=req.visual_bible,
                        model=model,
                        aspect_ratio=aspect_ratio,
                        cache_dir=cache_dir,
                        force_refresh=req.force_refresh,
                    ).as_dict()

                with ThreadPoolExecutor(max_workers=min(3, len(req.keyframes))) as executor:
                    return list(executor.map(_one, req.keyframes))
            frames = generate_keyframes(
                keyframe_items,
                visual_bible=req.visual_bible,
                model=model,
                cache_dir=cache_dir,
                max_workers=3,
            )
            return [frame.as_dict() for frame in frames]

        frames = await asyncio.to_thread(_run_generation)
    finally:
        with _IMAGES_IN_FLIGHT_LOCK:
            remaining = _IMAGES_IN_FLIGHT.get(user_key, 1) - 1
            if remaining <= 0:
                _IMAGES_IN_FLIGHT.pop(user_key, None)
            else:
                _IMAGES_IN_FLIGHT[user_key] = remaining

    for item in frames:
        item.pop("path", None)
    total_cost_usd = round(
        sum(float(item.get("cost_usd", 0.0) or 0.0) for item in frames),
        6,
    )
    cache_hits = sum(1 for item in frames if bool(item.get("cached")))
    fallback_count = sum(1 for item in frames if bool(item.get("fallback")))
    return {
        "frames": frames,
        "total_cost_usd": total_cost_usd,
        "credits_estimate": _images_credit_estimate(model, len(frames)),
        "cache_hits": cache_hits,
        "fallback_count": fallback_count,
        "billing_note": "Server-side image billing requires durable job settlement before opening beyond beta.",
    }


@router.post("/narration")
async def create_faceless_narration(
    req: FacelessNarrationRequest,
    user: UserModel = Depends(get_current_user),
) -> dict[str, Any]:
    """Synthesize Faceless narration audio and return base64 audio + word timings."""
    _require_faceless_access(user, unmetered=True)
    from ..services.faceless_voice import resolve_faceless_voice

    await _claim_preview(user)
    tmp_dir = _owner_temp_dir(user)
    try:
        try:
            result = await asyncio.to_thread(
                resolve_faceless_voice,
                req.script,
                output_dir=tmp_dir,
                language=req.language.strip() or "en",
                voice=req.voice,
                allow_paid_fallback=req.allow_paid_fallback,
            )
        except RuntimeError as exc:
            raise HTTPException(
                status_code=502,
                detail="Narration is unavailable. Try a WAV recording.",
            ) from exc

        payload = result.as_dict()
        audio_path = Path(str(payload.pop("audio_path", "")))
        if not audio_path.is_file():
            raise HTTPException(status_code=502, detail="Narration audio file was not produced.")
        audio_bytes = audio_path.read_bytes()
        mime_type, _ = mimetypes.guess_type(audio_path.name)
        if not mime_type:
            mime_type = "audio/wav" if audio_path.suffix.lower() == ".wav" else "audio/mpeg"

        return {
            "audio_base64": base64.b64encode(audio_bytes).decode("ascii"),
            "mime_type": mime_type,
            "filename": audio_path.name,
            "word_timings": payload.get("word_timings", []),
            "duration_s": payload.get("duration_s", 0.0),
            "provider": payload.get("provider", ""),
            "model": payload.get("model", ""),
            "language": payload.get("language", req.language),
            "fallback_reasons": payload.get("fallback_reasons", []),
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _faceless_job_credit_cost(image_model: str, *, include_images: bool) -> int:
    from ..pipeline.faceless.images import BUDGET_IMAGE_MODEL
    from ..services.entitlements import (
        FACELESS_BUDGET_STORY_CREDITS,
        FACELESS_SCRIPT_ONLY_CREDITS,
        FACELESS_STANDARD_STORY_CREDITS,
    )

    if not include_images or image_model == "none":
        return FACELESS_SCRIPT_ONLY_CREDITS
    if image_model == BUDGET_IMAGE_MODEL:
        return FACELESS_BUDGET_STORY_CREDITS
    return FACELESS_STANDARD_STORY_CREDITS


def _faceless_job_submission_payload(row: TaskModel) -> dict[str, Any]:
    reservation = (row.job_payload or {}).get("reservation") or {}
    return {
        "job_id": row.task_id,
        "request_label": row.request_label,
        "task_id": row.task_id,
        "status": row.status,
        "worker_pool": row.worker_pool,
        "credits_reserved": int(reservation.get("reserved", 0)),
        "credits_remaining": reservation.get("balance_after"),
        "position": row.position,
    }


@router.post("/jobs", status_code=202)
async def create_faceless_job(
    req: FacelessJobRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Atomically reserve credits and enqueue a durable pure-2D Faceless story job."""
    _require_faceless_access(user)
    if dispatch.role() != "api":
        raise HTTPException(503, "Faceless rendering requires the durable API and workers.")
    from ..pipeline.faceless.images import DEFAULT_IMAGE_MODEL, GEMINI_IMAGE_MODEL
    from ..pipeline.faceless.story import normalize_style

    topic = req.topic.strip()
    script = req.script.strip()
    if not topic and not script:
        raise HTTPException(
            status_code=422,
            detail="Provide either a topic or a script for the Faceless story.",
        )

    image_model = _validate_image_model(req.image_model, allow_none=True)
    if not req.include_images:
        image_model = "none"
    if image_model == GEMINI_IMAGE_MODEL:
        raise HTTPException(422, "Premium images are not priced for durable jobs.")
    if image_model == "none" and req.language.strip().lower().split("-")[0] in {"ar", "ja"}:
        raise HTTPException(422, "Arabic and Japanese graphic cards require browser export.")
    effective_include_images = bool(req.include_images and image_model != "none")
    style = normalize_style(req.style)
    cost = _faceless_job_credit_cost(image_model, include_images=effective_include_images)

    niche_clean = req.niche.strip()
    options_dict: dict[str, Any] = {
        "topic": topic,
        "script": script,
        "style": style,
        "niche": niche_clean or "crime_heist",
        "goal": req.goal.strip() or "max_views",
        "ending_type": req.ending_type.strip() or "cliffhanger_ab",
        "language": req.language.strip() or "en",
        "part_number": req.part_number,
        "previous_choice": req.previous_choice.strip(),
        "image_model": image_model,
        "keyframe_count": req.keyframe_count,
        "include_images": effective_include_images,
    }
    if req.voice and req.voice.strip():
        options_dict["voice"] = req.voice.strip()

    fingerprint = hashlib.sha256(
        json.dumps(
            ["faceless_story", options_dict],
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    db_user = (
        await session.execute(
            select(UserModel)
            .where(UserModel.id == user.id)
            .execution_options(populate_existing=True)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if db_user is None:
        raise HTTPException(status_code=404, detail="User account not found")

    # During the private rollout only Azure has the Faceless worker.
    pool = "premium" if faceless_gate_enabled() else dispatch.pool_for(db_user)

    if req.idempotency_key:
        prior = (
            await session.execute(
                select(TaskModel)
                .where(
                    TaskModel.user_id == db_user.id,
                    TaskModel.submission_key == req.idempotency_key,
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if prior is not None:
            if prior.job_kind != "faceless_story" or prior.request_hash != fingerprint:
                raise HTTPException(
                    status_code=409,
                    detail="Idempotency key already used for different settings.",
                )
            payload = _faceless_job_submission_payload(prior)
            await session.commit()
            return payload
    else:
        prior = (
            await session.execute(
                select(TaskModel)
                .where(
                    TaskModel.user_id == db_user.id,
                    TaskModel.job_kind == "faceless_story",
                    TaskModel.request_hash == fingerprint,
                    TaskModel.status.in_(dispatch.ACTIVE),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if prior is not None:
            payload = _faceless_job_submission_payload(prior)
            await session.commit()
            return payload

    if os.getenv("PIPELINE_PAUSED", "0") == "1" or os.getenv(f"PIPELINE_{pool.upper()}_PAUSED", "0") == "1":
        raise HTTPException(
            status_code=503,
            detail="Processing is temporarily paused. Please retry later.",
            headers={"Retry-After": "60"},
        )

    # User row is locked above. Replays return before this check, and failed
    # or cancelled jobs release their slot. Count UTC calendar months.
    plan_key = (normalize_plan_key(effective_plan_tier(db_user)) or "").removeprefix("creator_")
    cap = FACELESS_MONTHLY_KLEIN_CAP.get(plan_key)
    if image_model == DEFAULT_IMAGE_MODEL and cap is not None:
        month_start = datetime.now(timezone.utc).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0, tzinfo=None,
        )
        used = await session.scalar(
            select(func.count()).select_from(TaskModel).where(
                TaskModel.user_id == db_user.id,
                TaskModel.job_kind == "faceless_story",
                TaskModel.status.in_((*dispatch.ACTIVE, "complete")),
                TaskModel.created_at >= month_start,
                TaskModel.job_payload["options"]["image_model"].as_string() == DEFAULT_IMAGE_MODEL,
            )
        )
        if (used or 0) >= cap:
            raise HTTPException(429, detail={
                "code": "FACELESS_MONTHLY_KLEIN_CAP",
                "message": f"Your monthly limit of {cap} Standard stories is reached. Try Budget or graphic cards.",
                "limit": cap,
            })

    active_query = select(func.count()).select_from(TaskModel).where(TaskModel.status.in_(dispatch.ACTIVE))
    user_active = int(await session.scalar(active_query.where(TaskModel.user_id == db_user.id)) or 0)
    if user_active >= concurrency_limit(effective_plan_tier(db_user)):
        raise HTTPException(
            status_code=409,
            detail={"code": "ACTIVE_JOB_LIMIT", "message": "Your plan's processing slots are in use."},
        )

    bind = getattr(session, "bind", None)
    if bind is not None and getattr(getattr(bind, "dialect", None), "name", None) == "postgresql":
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:scope))"),
            {"scope": f"relativ:pool:{pool}"},
        )
    depth = int(await session.scalar(active_query.where(TaskModel.worker_pool == pool)) or 0)
    if depth >= dispatch.max_queue_depth(pool):
        raise HTTPException(
            status_code=429,
            detail="Processing queue full. Please retry later.",
            headers={"Retry-After": "60"},
        )

    if (
        db_user.plan_tier == "free"
        and str(db_user.polar_subscription_status or "").lower() in {"canceled", "revoked", "ended"}
    ):
        raise HTTPException(
            status_code=402,
            detail={
                "code": "SUBSCRIPTION_INACTIVE",
                "message": "Your subscription has ended. Upgrade to continue processing clips.",
                "balance": db_user.credit_balance,
            },
        )
    if db_user.credit_balance < cost:
        raise HTTPException(
            status_code=402,
            detail={
                "code": "INSUFFICIENT_CREDITS",
                "message": f"This job requires {cost} credits; you have {db_user.credit_balance}.",
                "required": cost,
                "balance": db_user.credit_balance,
            },
        )

    task_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    db_user.credit_balance -= cost
    session.add(
        CreditTransactionModel(
            user_id=db_user.id,
            amount=-cost,
            balance_after=db_user.credit_balance,
            kind="faceless_reservation",
            reference_id=f"task:{task_id}:reserve",
            details={
                "task_id": task_id,
                "job_kind": "faceless_story",
                "style": style,
                "image_model": image_model,
                "include_images": effective_include_images,
                "requested_clips": 1,
                "base_clip_cost": cost,
                "editing_clip_cost": 0,
                "remake_fee": 0,
            },
            created_at=now,
        )
    )
    reservation = CreditReservation(
        user_id=db_user.id,
        task_id=task_id,
        reserved=cost,
        requested_clips=1,
        is_remake=False,
        balance_after=db_user.credit_balance,
        enable_editing=False,
        base_clip_cost=cost,
        editing_clip_cost=0,
        remake_fee=0,
    )
    row = TaskModel(
        task_id=task_id,
        user_id=db_user.id,
        url=f"faceless://{style}/{niche_clean or 'general'}",
        status="queued",
        position=depth + 1,
        current_step="Waiting for a worker",
        step_name="Queued",
        clips_requested=1,
        worker_pool=pool,
        job_kind="faceless_story",
        request_label=await dispatch.assign_request_label(session, "Faceless"),
        submission_key=req.idempotency_key,
        request_hash=fingerprint,
        created_at=now,
        updated_at=now,
        job_payload={
            "options": options_dict,
            "reservation": asdict(reservation),
        },
    )
    session.add(row)
    await session.commit()
    return {
        "job_id": row.task_id,
        "request_label": row.request_label,
        "task_id": row.task_id,
        "status": row.status,
        "worker_pool": row.worker_pool,
        "credits_reserved": reservation.reserved,
        "credits_remaining": reservation.balance_after,
        "position": row.position,
    }


@router.get("/jobs/{job_id}")
async def get_faceless_job(
    job_id: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Return durable Faceless story job status and any staged clips."""
    _require_faceless_access(user)
    row = (
        await session.execute(
            select(TaskModel).where(
                TaskModel.task_id == job_id,
                TaskModel.user_id == user.id,
                TaskModel.job_kind == "faceless_story",
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Faceless job not found.")

    clips = (
        await session.execute(
            select(ClipModel)
            .where(ClipModel.task_id == row.task_id)
            .order_by(ClipModel.id)
        )
    ).scalars().all()

    serialized_clips: list[dict[str, Any]] = []
    for c in clips:
        resolved_url, resolved_thumb = resolve_clip_urls(
            c.storage_key,
            c.storage_url,
            c.thumb_storage_url,
        )
        serialized_clips.append(
            {
                "clip_id": c.clip_id,
                "duration_s": c.duration_s,
                "viral_title": c.viral_title,
                "caption": c.caption,
                "storage_url": resolved_url,
                "thumb_storage_url": resolved_thumb,
                "storage_key": c.storage_key,
                "file_size_mb": c.file_size_mb,
            }
        )

    return {
        "job_id": row.task_id,
        "request_label": row.request_label,
        "task_id": row.task_id,
        "status": row.status,
        "progress": int(row.progress or 0),
        "step_number": int(row.step_number or 0),
        "step_name": row.step_name,
        "current_step": row.current_step,
        "error": "Rendering failed. Check your credits and try again." if row.error else None,
        "worker_pool": row.worker_pool,
        "credits_reserved": int((row.job_payload or {}).get("reservation", {}).get("reserved", 0)),
        "clips": serialized_clips,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
