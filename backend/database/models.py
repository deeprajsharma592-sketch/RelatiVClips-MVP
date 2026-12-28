import uuid
from datetime import datetime, timezone
from sqlalchemy import CheckConstraint, Column, String, Float, Integer, DateTime, JSON, Text, Boolean, Enum as SAEnum, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from typing import Optional, List
import enum

from ..services.token_cipher import EncryptedText
from .base import Base


class TaskStatus(str, enum.Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETE = "complete"
    FAILED = "failed"


class UserRole(str, enum.Enum):
    """The 3 user types in RelatiV's marketplace.

    - CREATOR: owns source content (YouTube, podcasts, etc.). Uploads videos
      for clipping. Earns a share of CPM when brands pay.
    - BRAND: D2C brand, agency, or campaign sponsor. Posts campaigns, sets
      CPM, approves clips, pays invoices.
    - CLIPPER: Pro/Elite subscriber who creates clips for brand campaigns.
      Pays a monthly subscription ($19 Pro, $99 Elite). 70/30 revenue share.

    Clippers-as-applicants (free, not yet approved) are tracked separately
    in the intake store — they don't have user accounts until accepted.
    """
    CREATOR = "creator"
    BRAND = "brand"
    CLIPPER = "clipper"


class TaskModel(Base):
    __tablename__ = "tasks"

    task_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=TaskStatus.QUEUED)
    position: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    current_step: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    step_number: Mapped[int] = mapped_column(Integer, default=0)
    step_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    step_times: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    folder_task_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    clips_requested: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    clips_selected: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    job_kind: Mapped[Optional[str]] = mapped_column(String(24))
    job_payload: Mapped[Optional[dict]] = mapped_column(JSON)
    worker_pool: Mapped[Optional[str]] = mapped_column(String(16))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    claim_token: Mapped[Optional[str]] = mapped_column(String(36))
    lease_until: Mapped[Optional[datetime]] = mapped_column(DateTime)
    available_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    submission_key: Mapped[Optional[str]] = mapped_column(String(128))
    request_hash: Mapped[Optional[str]] = mapped_column(String(64))

    clips = relationship("ClipModel", back_populates="task", cascade="all, delete-orphan")


class ClipModel(Base):
    __tablename__ = "clips"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    clip_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("tasks.task_id"), nullable=False)
    start: Mapped[float] = mapped_column(Float, nullable=False)
    end: Mapped[float] = mapped_column(Float, nullable=False)
    duration_s: Mapped[float] = mapped_column(Float, nullable=False)
    caption: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    viral_title: Mapped[str] = mapped_column(String(200), default="")
    hashtags: Mapped[str] = mapped_column(String(500), default="")
    file_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    file_size_mb: Mapped[float] = mapped_column(Float, default=0)
    story_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    storage_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    thumb_storage_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    storage_key: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    caption_words: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    caption_style: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    caption_layout: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    copyright_check: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    subject_track: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    edit_document: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    task = relationship("TaskModel", back_populates="clips")


# ─────────────────────────────────────────────────────────────────────────────
# Auth models (Day 4 — creators, D2C brands, paying clippers)
# Clipping-economy data (clippers/apply form) is owned by the founder and
# will be wired in after v1 has run for a while. Auth here is for the
# other 3 user types: CREATOR, BRAND, CLIPPER (paying).
# ─────────────────────────────────────────────────────────────────────────────


class UserModel(Base):
    """Core user account. The role determines which Profile row joins
    (`creator_profiles`, `brand_profiles`, or `clipper_profiles`)."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    auth_user_id: Mapped[Optional[str]] = mapped_column(String(36), unique=True, nullable=True, index=True)
    referral_code: Mapped[Optional[str]] = mapped_column(String(12), unique=True, index=True)
    referral_eligible_until: Mapped[Optional[datetime]] = mapped_column(DateTime)
    email: Mapped[str] = mapped_column(String(200), unique=True, nullable=False, index=True)
    # Passwords are managed by Supabase Auth. Nullable while legacy accounts
    # are linked; new identities never store a password hash in the app DB.
    hashed_password: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # UserRole enum
    name: Mapped[str] = mapped_column(String(200), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    # New accounts receive two clips' worth of credits (2 * 200).
    credit_balance: Mapped[int] = mapped_column(Integer, default=400, nullable=False)
    credit_unit_version: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    plan_tier: Mapped[str] = mapped_column(String(20), default="free", nullable=False, index=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    polar_customer_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    polar_subscription_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    polar_subscription_status: Mapped[str] = mapped_column(String(24), default="none", nullable=False)
    polar_current_period_end: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    polar_cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # User privacy consent for feedback data collection & preference personalization
    feedback_consent: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Email verification (added in tier 1.2)
    # The token is a random URL-safe string; null after successful verify.
    email_verification_token: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    email_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Password reset (added in tier 1.2)
    # Token + expiry; nulled out after use or expiry.
    password_reset_token: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    password_reset_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # 1:1 profile per role. Nullable because each user has only one.
    creator_profile = relationship("CreatorProfileModel", back_populates="user", uselist=False, cascade="all, delete-orphan")
    brand_profile = relationship("BrandProfileModel", back_populates="user", uselist=False, cascade="all, delete-orphan")
    clipper_profile = relationship("ClipperProfileModel", back_populates="user", uselist=False, cascade="all, delete-orphan")

    # Marketplace relations (added in tier 1.1)
    campaigns_as_brand = relationship("CampaignModel", back_populates="brand", cascade="all, delete-orphan", foreign_keys="CampaignModel.brand_user_id")
    claims_as_clipper = relationship("CampaignClaimModel", back_populates="clipper", cascade="all, delete-orphan", foreign_keys="CampaignClaimModel.clipper_user_id")
    clips_as_clipper = relationship("CampaignClipModel", back_populates="clipper", cascade="all, delete-orphan", foreign_keys="CampaignClipModel.clipper_user_id")


class ReferralModel(Base):
    __tablename__ = "referrals"
    __table_args__ = (
        CheckConstraint("referrer_user_id <> referred_user_id"),
        CheckConstraint("status IN ('pending', 'awarded')"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    referrer_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    referred_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    code_used: Mapped[str] = mapped_column(String(12))
    credits_awarded: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(12), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    awarded_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class CreditTransactionModel(Base):
    """Immutable credit ledger. ``amount`` is signed: charges are negative,
    grants/refunds are positive. ``reference_id`` makes every mutation
    idempotent across retries and process restarts.
    """

    __tablename__ = "credit_transactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    reference_id: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    details: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)


class CreatorProfileModel(Base):
    """Creator-specific data. A creator is a content owner — YouTuber,
    podcaster, news outlet — who wants their long-form video clipped."""

    __tablename__ = "creator_profiles"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    # Public handle and platform links
    handle: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    primary_platform: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)  # youtube, spotify, etc.
    channel_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    # Perks
    revenue_share_bps: Mapped[int] = mapped_column(Integer, default=1500)  # 15% default; basis points
    auto_approve_clips: Mapped[bool] = mapped_column(Boolean, default=False)
    # Aggregates
    total_videos_uploaded: Mapped[int] = mapped_column(Integer, default=0)
    total_views_earned: Mapped[int] = mapped_column(Integer, default=0)
    total_revenue_cents: Mapped[int] = mapped_column(Integer, default=0)

    # ── TASTE PREFERENCES (Phase 1: onboarding) ──────────────────────────
    # Target platform for clips
    target_platform: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)  # tiktok | instagram | youtube_shorts | twitter
    # Audience demographics
    audience_age: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)  # "13-17" | "18-24" | "25-34" | "35-44" | "45+"
    audience_location: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)  # comma-separated: "India, US, UK"
    # Clip style preferences
    clip_style: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)  # hype | educational | storytelling | music_only | raw
    hook_style: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)  # question | statement | music_drop | face_forward | text_overlay
    preferred_duration_s: Mapped[int] = mapped_column(Integer, default=30)  # 15 | 30 | 45 | 60
    # What to avoid
    avoid_topics: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)  # comma-separated
    # Content niche
    niche: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)  # rap | tech | gaming | finance | etc.
    # Onboarding complete flag
    taste_onboarded: Mapped[bool] = mapped_column(Boolean, default=False)
    # When preferences were last updated
    taste_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    user = relationship("UserModel", back_populates="creator_profile")


class BrandProfileModel(Base):
    """Brand-specific data. A brand is a D2C company, agency, or campaign
    sponsor that posts campaigns and pays clippers for views."""

    __tablename__ = "brand_profiles"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    company_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    website: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    industry: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    # Billing
    billing_email: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    stripe_customer_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    payment_terms: Mapped[str] = mapped_column(String(20), default="net15")  # prepay, net15, net30
    credit_limit_cents: Mapped[int] = mapped_column(Integer, default=0)
    # Aggregates
    total_campaigns_run: Mapped[int] = mapped_column(Integer, default=0)
    total_spend_cents: Mapped[int] = mapped_column(Integer, default=0)

    user = relationship("UserModel", back_populates="brand_profile")


class ClipperProfileModel(Base):
    """Paying clipper data. Subscription tier + earnings + payout info.
    Free / unvetted clippers do NOT have user accounts — they apply via
    the public form and wait for review."""

    __tablename__ = "clipper_profiles"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    handle: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    specialty: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    subscription_tier: Mapped[str] = mapped_column(String(20), default="pro")  # pro, elite
    subscription_status: Mapped[str] = mapped_column(String(20), default="active")  # active, paused, cancelled, past_due
    subscription_renews_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    stripe_customer_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    stripe_subscription_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    # Payout
    payout_method: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)  # upi, paypal, usdc, ach
    payout_handle: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    # Aggregates
    lifetime_earnings_cents: Mapped[int] = mapped_column(Integer, default=0)
    pending_payout_cents: Mapped[int] = mapped_column(Integer, default=0)

    user = relationship("UserModel", back_populates="clipper_profile")


class SessionModel(Base):
    """Server-side session. JWT is the client cookie, but we keep a
    server row so we can revoke sessions (sign out everywhere, ban user,
    expire leaked tokens)."""

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # random opaque
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    jwt_jti: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)  # matches JWT jti claim
    user_agent: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    ip_hash: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)  # hashed, not raw
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


# ─────────────────────────────────────────────────────────────────────────────
# Marketplace models (added in tier 1.1)
# The 3-sided economy: brands post campaigns, clippers claim slots, clippers
# submit clips for brand approval, payouts run weekly. These tables back the
# /api/v1/dashboard/{brand,clipper,creator} endpoints that the dashboards read.
# ─────────────────────────────────────────────────────────────────────────────


class CampaignStatus(str, enum.Enum):
    DRAFT = "draft"
    LIVE = "live"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class ClaimStatus(str, enum.Enum):
    CLAIMED = "claimed"      # slot reserved, not yet submitted
    SUBMITTED = "submitted"  # clip submitted, awaiting brand review
    APPROVED = "approved"    # brand approved, clip is live
    REJECTED = "rejected"    # brand rejected
    EXPIRED = "expired"      # claim expired without submission


class CampaignClipStatus(str, enum.Enum):
    SUBMITTED = "submitted"
    APPROVED = "approved"
    LIVE = "live"
    REJECTED = "rejected"
    VERIFIED = "verified"    # view-count bot confirmed public views
    PAID = "paid"            # weekly payout cycle complete


class CampaignModel(Base):
    """A brand's campaign — the unit of work in the marketplace.

    Lifecycle: draft → live → (paused ↔ live) → completed.
    Clippers claim slots in a 1:1 fashion (one claim = one clip attempt).
    """

    __tablename__ = "campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    brief: Mapped[str] = mapped_column(Text, default="")
    vertical: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)  # "Podcasts · Tech"
    source_handle: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)  # "@founderpod"

    # Money (all cents)
    cpm_cents: Mapped[int] = mapped_column(Integer, default=700)  # $7.00 default
    budget_cents: Mapped[int] = mapped_column(Integer, default=0)
    spent_cents: Mapped[int] = mapped_column(Integer, default=0)

    # Slots (claim-based)
    slots_total: Mapped[int] = mapped_column(Integer, default=10)
    slots_filled: Mapped[int] = mapped_column(Integer, default=0)

    # Lifecycle
    status: Mapped[str] = mapped_column(String(20), default=CampaignStatus.LIVE.value, index=True)
    starts_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ends_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    # Relations
    brand = relationship("UserModel", back_populates="campaigns_as_brand", foreign_keys=[brand_user_id])
    claims = relationship("CampaignClaimModel", back_populates="campaign", cascade="all, delete-orphan")
    clips = relationship("CampaignClipModel", back_populates="campaign", cascade="all, delete-orphan")


class CampaignClaimModel(Base):
    """A clipper's claim on a campaign slot. One claim = one clip attempt.

    Lives until the clip is submitted, expires, or is cancelled.
    """

    __tablename__ = "campaign_claims"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    campaign_id: Mapped[str] = mapped_column(String(36), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    clipper_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    status: Mapped[str] = mapped_column(String(20), default=ClaimStatus.CLAIMED.value, index=True)
    deadline_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    claimed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Unique constraint: a clipper can only have one active claim per campaign
    __table_args__ = (
        # SQLAlchemy doesn't enforce this directly via the declarative; we
        # add it in the migration. See backend/scripts/migrate_tier1.py.
    )

    # Relations
    campaign = relationship("CampaignModel", back_populates="claims")
    clipper = relationship("UserModel", back_populates="claims_as_clipper", foreign_keys=[clipper_user_id])
    clips = relationship("CampaignClipModel", back_populates="claim", cascade="all, delete-orphan")


class CampaignClipModel(Base):
    """A clip submitted for a campaign claim. The atomic unit of value.

    Once approved, view-count is tracked → earnings = views × cpm / 1000.
    Weekly payout cycle flips status to 'paid' and updates the clipper's
    lifetime_earnings_cents.
    """

    __tablename__ = "campaign_clips"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    campaign_id: Mapped[str] = mapped_column(String(36), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    claim_id: Mapped[str] = mapped_column(String(36), ForeignKey("campaign_claims.id", ondelete="CASCADE"), nullable=False, index=True)
    clipper_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    # Content
    title: Mapped[str] = mapped_column(String(300), default="")
    hook: Mapped[str] = mapped_column(String(500), default="")
    caption: Mapped[str] = mapped_column(Text, default="")
    platform: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)  # tiktok, instagram, youtube_shorts
    posted_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    duration_s: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    thumbnail_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Status + financials
    status: Mapped[str] = mapped_column(String(20), default=CampaignClipStatus.SUBMITTED.value, index=True)
    views: Mapped[int] = mapped_column(Integer, default=0)
    earnings_cents: Mapped[int] = mapped_column(Integer, default=0)  # computed from views × cpm

    # Lifecycle timestamps
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    rejected_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # view-bot confirmed
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Brand review notes (rejection reason, etc.)
    brand_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relations
    campaign = relationship("CampaignModel", back_populates="clips")
    claim = relationship("CampaignClaimModel", back_populates="clips")
    clipper = relationship("UserModel", back_populates="clips_as_clipper", foreign_keys=[clipper_user_id])


class SocialAccountModel(Base):
    """Linked social account for multi-platform clip publishing and analytics."""

    __tablename__ = "social_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    platform: Mapped[str] = mapped_column(String(30), index=True)  # youtube, tiktok, instagram
    platform_account_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)  # YT channel ID or IG business ID
    account_handle: Mapped[str] = mapped_column(String(100))
    account_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    avatar_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    followers_text: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    api_key: Mapped[Optional[str]] = mapped_column(EncryptedText, nullable=True)
    access_token: Mapped[Optional[str]] = mapped_column(EncryptedText, nullable=True)
    refresh_token: Mapped[Optional[str]] = mapped_column(EncryptedText, nullable=True)
    scopes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Retired: automatic YouTube uploads are gone. The column stays for legacy
    # rows and is always cleared; new code must not read it as a preference.
    youtube_auto_upload: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    auto_publish: Mapped[bool] = mapped_column(Boolean, default=True)
    extra_metadata: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=True)


class ScheduledPostModel(Base):
    """Scheduled or published social post on the publishing calendar."""

    __tablename__ = "scheduled_posts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    clip_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    video_url: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    title: Mapped[str] = mapped_column(String(200), default="RelatiV Clip")
    caption: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    platforms: Mapped[list] = mapped_column(JSON, default=list)  # ["youtube", "instagram"]
    # Retired auto-upload marker. Kept nullable for legacy rows only.
    auto_upload_grant: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    youtube_approval_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    target_accounts: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    privacy_status: Mapped[str] = mapped_column(String(20), default="private")  # youtube: public, unlisted, private
    scheduled_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    timezone_name: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="scheduled", index=True)  # scheduled, publishing, published, failed, cancelled
    publish_results: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class YouTubeUploadApprovalModel(Base):
    """One-time approval for a single YouTube upload.

    A row exists only after the signed-in creator previewed a clip and pressed
    the confirm button. It records exactly what will be published, is bound to
    one user + clip + channel, expires in minutes, and is consumed atomically
    right before ``videos.insert``. It doubles as the durable upload log
    (user_id, clip_id, created_at, used_at).
    """

    __tablename__ = "youtube_upload_approvals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    clip_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    channel_id: Mapped[str] = mapped_column(String(120), nullable=False)
    post_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    privacy_status: Mapped[str] = mapped_column(String(20), default="private")
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    __table_args__ = (
        Index("ix_youtube_upload_approvals_user_clip", "user_id", "clip_id"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Preference & Feedback Models (Append-only events + derived tables)
# ─────────────────────────────────────────────────────────────────────────────


class ClipFeedbackEventModel(Base):
    """Append-only ledger of all user feedback actions (like, dislike, download, etc.).
    
    Never hard-deleted in normal operation. Current reaction state per user is derived
    from their latest like/dislike event, so toggling works without losing historical audit logs.
    """

    __tablename__ = "clip_feedback_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    creator_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    clip_id: Mapped[str] = mapped_column(String(36), nullable=False)
    clip_version: Mapped[str] = mapped_column(String(20), default="1.0", nullable=False)
    model_version: Mapped[str] = mapped_column(String(50), default="relativ-v2.0", nullable=False)
    event_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    points: Mapped[int] = mapped_column(Integer, nullable=False)
    reason_codes: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    reason_other_text: Mapped[Optional[str]] = mapped_column(String(280), nullable=True)
    clip_features: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("ix_feedback_events_clip_id", "clip_id"),
        Index("ix_feedback_events_creator_created", "creator_id", "created_at"),
        Index("ix_feedback_events_user_clip", "user_id", "clip_id"),
    )


class ClipScoreModel(Base):
    """Derived scoring table tracking current net score and reaction counts per clip.
    
    Refreshed asynchronously on feedback events to keep API requests sub-10ms.
    """

    __tablename__ = "clip_scores"

    clip_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    creator_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    net_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    likes_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dislikes_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    downloads_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_events: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_feedback_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class CreatorPreferenceModel(Base):
    """Aggregated preference points and feature affinities per creator for downstream model fine-tuning and ranking."""

    __tablename__ = "creator_preferences"

    creator_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    net_points: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_events: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dislike_reasons: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    feature_affinities: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    top_avoid_reasons: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class AuditLogModel(Base):
    """Durable security and operational audit trail for RelatiV."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    actor_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    actor_email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    resource_type: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    resource_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="success", nullable=False)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class AdminTwoFactorChallengeModel(Base):
    """Short-lived email OTP challenges for admin portal 2FA."""

    __tablename__ = "admin_2fa_challenges"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    consumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class AdminPasskeyModel(Base):
    """WebAuthn / Touch ID passkey credentials for passwordless admin login."""

    __tablename__ = "admin_passkeys"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    credential_id: Mapped[str] = mapped_column(String(512), unique=True, nullable=False, index=True)
    public_key_spki: Mapped[str] = mapped_column(Text, nullable=False)
    sign_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # WebAuthn relying-party ID (host/registrable domain) this credential was
    # created for. Passkeys are origin-bound, so login must only offer
    # credentials matching the host currently serving the admin console.
    rp_id: Mapped[str] = mapped_column(String(255), nullable=False, default="relativclips.com", index=True)
    label: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)





class OutreachCampaignModel(Base):
    """A supervised outreach campaign owned by the founder workspace."""

    __tablename__ = "outreach_campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    created_by: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    goal: Mapped[str] = mapped_column(Text, default="")
    ideal_customer: Mapped[str] = mapped_column(Text, default="")
    offer: Mapped[str] = mapped_column(Text, default="")
    tone: Mapped[str] = mapped_column(String(40), default="direct, warm, specific")
    # Founder-authored structure the model must follow (hooks, sections, CTA).
    message_format: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )


class OutreachLeadModel(Base):
    """A creator lead with public research fields and qualification state."""

    __tablename__ = "outreach_leads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    campaign_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("outreach_campaigns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    platform: Mapped[str] = mapped_column(String(40), default="youtube")
    channel_url: Mapped[str] = mapped_column(Text, default="")
    subscriber_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    recent_video_title: Mapped[str] = mapped_column(Text, default="")
    recent_video_url: Mapped[str] = mapped_column(Text, default="")
    niche: Mapped[str] = mapped_column(String(120), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    fit_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fit_reasons: Mapped[Optional[list]] = mapped_column(JSON, nullable=True, default=list)
    status: Mapped[str] = mapped_column(String(24), default="new", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    __table_args__ = (
        Index("ix_outreach_leads_campaign_email", "campaign_id", "email", unique=True),
        Index("ix_outreach_leads_campaign_status", "campaign_id", "status"),
    )


class OutreachDraftModel(Base):
    """A model-generated, human-reviewable outreach message."""

    __tablename__ = "outreach_drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    lead_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("outreach_leads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    campaign_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("outreach_campaigns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(120), default="")
    provider: Mapped[str] = mapped_column(String(80), default="deepseek")
    prompt_version: Mapped[str] = mapped_column(String(40), default="outreach-v1")
    risk_flags: Mapped[Optional[list]] = mapped_column(JSON, nullable=True, default=list)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )


class UserFeedbackRequestModel(Base):
    """A personalized product-feedback request and its response."""

    __tablename__ = "user_feedback_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    token: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    responded_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    responses: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    comments: Mapped[str] = mapped_column(Text, default="")
    context: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class SupportMessageModel(Base):
    """Public support contact inquiries from /contact and /help-center."""

    __tablename__ = "support_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    ip: Mapped[str] = mapped_column(String(64), default="")
    email_sent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    email_provider: Mapped[str] = mapped_column(String(40), default="none", nullable=False)
    submitted_at: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class EditCorrectionModel(Base):
    """One typed edit correction (see ``backend/services/edit_taste.py``).

    A row is the *minimal changed subtree* for one kind, not a whole document
    snapshot: captions, cuts, graphics, transitions, zoom, b-roll, audio cues,
    mattes and hero text each get their own row. The table is append-only by
    policy; replay and rule extraction read it, nothing rewrites history.
    """

    __tablename__ = "edit_correction_events"
    __table_args__ = (
        Index("ix_edit_correction_user_clip", "user_id", "clip_id"),
        Index("ix_edit_correction_user_kind", "user_id", "kind"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    clip_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    run_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(16), default="user", nullable=False)
    model_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    scene_ref: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    before: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    after: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    t_on_timeline: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    doc_hash_before: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    doc_hash_after: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class EditTasteRuleModel(Base):
    """A durable, content-relative preference derived from corrections.

    ``rule_key`` is ``extract_rules``' deterministic id (creator + predicate),
    so re-extraction updates support instead of creating duplicate rules. The
    canonical JSON lives in ``rule_json``; ``kind``/``support``/``version`` are
    denormalised only so the workspace can list and filter rules cheaply.
    """

    __tablename__ = "edit_taste_rules"
    __table_args__ = (
        UniqueConstraint("user_id", "rule_key", name="uq_edit_taste_rule_user_key"),
        Index("ix_edit_taste_rule_user_kind", "user_id", "kind"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rule_key: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    support: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    version: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    rule_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )


class EditProjectModel(Base):
    """Owner-scoped RelatiV Edit project holding the latest revision pointer."""

    __tablename__ = "edit_projects"
    __table_args__ = (
        Index("ix_edit_projects_user_clip", "user_id", "clip_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    clip_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    look_version: Mapped[str] = mapped_column(String(64), default="1.0.0", nullable=False)
    latest_revision_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    latest_revision_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )


class EditRevisionModel(Base):
    """Immutable revision of an EditDocument (V1 or V2) with optional sidecar & QC verdict."""

    __tablename__ = "edit_revisions"
    __table_args__ = (
        UniqueConstraint("project_id", "revision_number", name="uq_edit_revision_project_num"),
        UniqueConstraint("project_id", "operation_id", name="uq_edit_revision_project_op"),
        Index("ix_edit_revisions_project_created", "project_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("edit_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_revision_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    operation_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    doc_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    schema_version: Mapped[str] = mapped_column(String(16), default="1.0.0", nullable=False)
    document_json: Mapped[str] = mapped_column(Text, nullable=False)
    sidecar_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    qc_verdict: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    qc_report_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor: Mapped[str] = mapped_column(String(16), default="user", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class EditPreferenceModel(Base):
    """Owner-scoped Edit preferences: content-free Look, reference style, sound cues.

    One row per creator. The Look snapshot intentionally stores style/timing
    parameters only (never transcript content, claims, paths or asset ids).
    """

    __tablename__ = "edit_preferences"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_edit_preferences_user"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    look_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reference_style_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sound_cues_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
