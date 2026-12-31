import os
from pathlib import Path
from dotenv import load_dotenv

# Ensure .env is loaded from project root even if session.py is imported first
_root_env = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(_root_env)
load_dotenv()

import urllib.parse
from fastapi import HTTPException
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

def sanitize_db_url(url: str) -> str:
    """Safely URL-encode special characters in the password (e.g. '@', '#')."""
    if "://" in url and "@" in url:
        prefix, _, rest = url.partition("://")
        userinfo, _, hostinfo = rest.rpartition("@")
        if ":" in userinfo:
            user, _, password = userinfo.partition(":")
            encoded_password = urllib.parse.quote(urllib.parse.unquote(password))
            return f"{prefix}://{user}:{encoded_password}@{hostinfo}"
    return url

DATABASE_URL = sanitize_db_url(os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://relativ_admin:relativ_secure_pass@localhost:5432/relativ_db"
))



_database_url = make_url(DATABASE_URL)
if _database_url.drivername in ("postgres", "postgresql"):
    _database_url = _database_url.set(drivername="postgresql+asyncpg")
# Supabase dashboard connection strings typically use libpq's sslmode query
# parameter. asyncpg expects the equivalent `ssl` parameter instead.
_database_query = dict(_database_url.query)
if "sslmode" in _database_query and "ssl" not in _database_query:
    _database_query["ssl"] = _database_query.pop("sslmode")
    _database_url = _database_url.set(query=_database_query)
DATABASE_URL = _database_url.render_as_string(hide_password=False)

_db_host = (_database_url.host or "").lower()
_uses_pgbouncer = (
    "asyncpg" in (_database_url.drivername or "")
    and ("pooler" in _db_host or _database_url.port == 6543 or "pgbouncer" in _database_query)
)
_connect_args = {"statement_cache_size": 0} if _uses_pgbouncer else {}


def _db_pool_limits() -> tuple[int, int]:
    role = os.getenv("PIPELINE_ROLE", "legacy").strip().lower()
    default_size, default_overflow = (1, 1) if role in {"free", "premium"} else (2, 3)
    pool_size = max(1, int(os.getenv("DB_POOL_SIZE", str(default_size))))
    max_overflow = max(0, int(os.getenv("DB_MAX_OVERFLOW", str(default_overflow))))
    return pool_size, max_overflow


_POOL_SIZE, _MAX_OVERFLOW = _db_pool_limits()

# Supabase's pooler drops idle server-side connections (seen as asyncpg
# ConnectionDoesNotExistError mid-query). Pre-ping revalidates pooled
# connections and recycling keeps them younger than the pooler idle timeout.
# Transaction-mode PgBouncer also requires disabling asyncpg's statement cache.
engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    pool_size=_POOL_SIZE,
    max_overflow=_MAX_OVERFLOW,
    pool_pre_ping=True,
    pool_recycle=240,
    pool_timeout=30,
    connect_args=_connect_args,
)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

_DB_AVAILABLE = False


async def get_session() -> AsyncSession:
    if not _DB_AVAILABLE:
        raise HTTPException(
            status_code=503,
            detail="Database unavailable — running in memory-only mode"
        )
    async with async_session() as session:
        try:
            yield session
        finally:
            await session.close()


async def migrate_referrals(conn):
    from .models import ReferralModel

    await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS referral_code VARCHAR(12)"))
    await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS referral_eligible_until TIMESTAMP"))
    # Older API images insert users without naming this column. A server-side
    # default keeps those signups eligible even if they restart before the
    # trigger below is redeployed.
    await conn.execute(text(
        "ALTER TABLE users ALTER COLUMN referral_eligible_until "
        "SET DEFAULT (now() + interval '24 hours')"
    ))
    await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_referral_code ON users (referral_code)"))
    await conn.run_sync(lambda connection: ReferralModel.__table__.create(connection, checkfirst=True))
    await conn.execute(text("ALTER TABLE referrals ENABLE ROW LEVEL SECURITY"))
    for role in ("anon", "authenticated"):
        if await conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": role}):
            await conn.execute(text(f"REVOKE ALL ON TABLE referrals FROM {role}"))


async def _encrypt_legacy_tokens() -> None:
    """Backfill: encrypt social tokens stored as plaintext by older builds.

    New writes are always encrypted by ``EncryptedText``. Legacy rows become
    readable plaintext through the same type, so re-assigning the value and
    flagging it modified rewrites the column as ciphertext.
    """
    from sqlalchemy import select
    from sqlalchemy.orm.attributes import flag_modified

    from ..services.token_cipher import PREFIX
    from .models import SocialAccountModel

    async with async_session() as session:
        rows = (await session.execute(select(SocialAccountModel))).scalars().all()
        changed = False
        for row in rows:
            for field in ("access_token", "refresh_token", "api_key"):
                value = getattr(row, field, None)
                if value and not value.startswith(PREFIX):
                    setattr(row, field, value)
                    flag_modified(row, field)
                    changed = True
        if changed:
            await session.commit()


async def init_db():
    global _DB_AVAILABLE
    from .models import Base
    from ..caching.models import VideoCacheModel
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await migrate_referrals(conn)
        # Additive bridge columns let existing app records link to Supabase
        # identities without replacing user IDs or marketplace foreign keys.
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS auth_user_id VARCHAR(36)"))
        await conn.execute(text(
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS credit_balance INTEGER NOT NULL DEFAULT 400"
        ))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS credit_unit_version INTEGER NOT NULL DEFAULT 1"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS plan_tier VARCHAR(20) NOT NULL DEFAULT 'free'"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS is_admin BOOLEAN NOT NULL DEFAULT false"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS polar_customer_id VARCHAR(80)"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS polar_subscription_id VARCHAR(80)"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS polar_subscription_status VARCHAR(24) NOT NULL DEFAULT 'none'"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS polar_current_period_end TIMESTAMP"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS polar_cancel_at_period_end BOOLEAN NOT NULL DEFAULT false"))
        await conn.execute(text("ALTER TABLE tasks ADD COLUMN IF NOT EXISTS user_id VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL"))
        await conn.execute(text("ALTER TABLE tasks ADD COLUMN IF NOT EXISTS folder_task_id VARCHAR(36)"))
        await conn.execute(text("ALTER TABLE tasks ADD COLUMN IF NOT EXISTS clips_requested INTEGER"))
        await conn.execute(text("ALTER TABLE tasks ADD COLUMN IF NOT EXISTS clips_selected INTEGER"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS request_counters JSON"))
        await conn.execute(text("""ALTER TABLE tasks
            ADD COLUMN IF NOT EXISTS request_label VARCHAR(32),
            ADD COLUMN IF NOT EXISTS job_kind VARCHAR(24),
            ADD COLUMN IF NOT EXISTS job_payload JSONB,
            ADD COLUMN IF NOT EXISTS worker_pool VARCHAR(16),
            ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0,
            ADD COLUMN IF NOT EXISTS claim_token VARCHAR(36),
            ADD COLUMN IF NOT EXISTS lease_until TIMESTAMP,
            ADD COLUMN IF NOT EXISTS available_at TIMESTAMP,
            ADD COLUMN IF NOT EXISTS submission_key VARCHAR(128),
            ADD COLUMN IF NOT EXISTS request_hash VARCHAR(64)"""))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_tasks_dispatch ON tasks(worker_pool, status, created_at) WHERE worker_pool IS NOT NULL"))
        await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_tasks_request_label ON tasks(user_id, request_label) WHERE request_label IS NOT NULL"))
        await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_tasks_submission ON tasks(user_id, submission_key) WHERE submission_key IS NOT NULL"))
        # One-time denomination migration: old credits represented clips; v2
        # represents 1/200th of a clip. The version flag makes this idempotent.
        await conn.execute(text("UPDATE users SET credit_balance = credit_balance * 200, credit_unit_version = 2 WHERE credit_unit_version = 1"))
        await conn.execute(text("ALTER TABLE users ALTER COLUMN credit_balance SET DEFAULT 400"))
        await conn.execute(text("ALTER TABLE users ALTER COLUMN credit_unit_version SET DEFAULT 2"))
        await conn.execute(text("UPDATE users SET is_admin = true WHERE lower(email) = 'deeprajsharma592@gmail.com'"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_tasks_user_id ON tasks(user_id)"))
        await conn.execute(text("DROP INDEX IF EXISTS uq_tasks_one_active_per_user"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_users_polar_customer_id ON users(polar_customer_id)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_users_polar_subscription_id ON users(polar_subscription_id)"))
        await conn.execute(text("ALTER TABLE users ALTER COLUMN hashed_password DROP NOT NULL"))
        await conn.execute(text("ALTER TABLE clips ADD COLUMN IF NOT EXISTS description TEXT"))
        await conn.execute(text("ALTER TABLE clips ADD COLUMN IF NOT EXISTS caption_words JSONB"))
        await conn.execute(text("ALTER TABLE clips ADD COLUMN IF NOT EXISTS caption_style JSONB"))
        await conn.execute(text("ALTER TABLE clips ADD COLUMN IF NOT EXISTS caption_layout JSONB"))
        await conn.execute(text("ALTER TABLE clips ADD COLUMN IF NOT EXISTS copyright_check JSONB"))
        await conn.execute(text("ALTER TABLE clips ADD COLUMN IF NOT EXISTS subject_track JSONB"))
        await conn.execute(text("ALTER TABLE clips ADD COLUMN IF NOT EXISTS storage_url TEXT"))
        await conn.execute(text("ALTER TABLE clips ADD COLUMN IF NOT EXISTS thumb_storage_url TEXT"))
        await conn.execute(text("ALTER TABLE clips ADD COLUMN IF NOT EXISTS storage_key VARCHAR(500)"))
        # The Edit workspace stores the frozen edit document on the clip. Added
        # after the clips table shipped, so create_all() cannot supply it.
        await conn.execute(text("ALTER TABLE clips ADD COLUMN IF NOT EXISTS edit_document JSONB"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS feedback_consent BOOLEAN NOT NULL DEFAULT true"))
        await conn.execute(text(
            "ALTER TABLE admin_passkeys ADD COLUMN IF NOT EXISTS rp_id VARCHAR(255) NOT NULL DEFAULT 'relativclips.com'"
        ))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_admin_passkeys_rp_id ON admin_passkeys(rp_id)"
        ))
        await conn.execute(text(
            "ALTER TABLE outreach_campaigns ADD COLUMN IF NOT EXISTS message_format TEXT NOT NULL DEFAULT ''"
        ))
        await conn.execute(text("ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS youtube_auto_upload JSONB"))
        await conn.execute(text("ALTER TABLE scheduled_posts ADD COLUMN IF NOT EXISTS auto_upload_grant VARCHAR(36)"))
        await conn.execute(text("ALTER TABLE scheduled_posts ADD COLUMN IF NOT EXISTS youtube_publish_at TIMESTAMP"))
        await conn.execute(text("ALTER TABLE youtube_upload_approvals ADD COLUMN IF NOT EXISTS youtube_publish_at TIMESTAMP"))
        # Per-upload YouTube approvals. create_all() makes the table; this keeps
        # existing databases in sync with the link column.
        await conn.execute(text("ALTER TABLE scheduled_posts ADD COLUMN IF NOT EXISTS youtube_approval_id VARCHAR(36)"))
        # Retire every stored auto-upload preference. Uploads now require a
        # preview + confirmation for each clip, so no account may keep a grant.
        await conn.execute(text("UPDATE social_accounts SET youtube_auto_upload = NULL WHERE youtube_auto_upload IS NOT NULL"))
        await conn.execute(text("UPDATE scheduled_posts SET auto_upload_grant = NULL WHERE auto_upload_grant IS NOT NULL"))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_scheduled_posts_youtube_approval_id "
            "ON scheduled_posts(youtube_approval_id)"
        ))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_youtube_upload_approvals_user_clip "
            "ON youtube_upload_approvals(user_id, clip_id)"
        ))
        await conn.execute(text("ALTER TABLE scheduled_posts ADD COLUMN IF NOT EXISTS target_accounts JSONB"))
        await conn.execute(text(
            "ALTER TABLE scheduled_posts ADD COLUMN IF NOT EXISTS privacy_status VARCHAR(20) NOT NULL DEFAULT 'public'"
        ))
        await conn.execute(text("ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS platform_account_id VARCHAR(120)"))
        await conn.execute(text("ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS followers_text VARCHAR(80)"))
        await conn.execute(text("ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS api_key TEXT"))
        await conn.execute(text("ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS scopes TEXT"))
        await conn.execute(text("ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS extra_metadata JSONB"))
        await conn.execute(text("ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_feedback_events_clip_id ON clip_feedback_events(clip_id)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_feedback_events_creator_created ON clip_feedback_events(creator_id, created_at)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_feedback_events_user_clip ON clip_feedback_events(user_id, clip_id)"))
        await conn.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_auth_user_id "
            "ON users (auth_user_id)"
        ))

        # Supabase's auth.users trigger mirrors identities into the existing
        # application profile table, so the admin panel and business models
        # remain SQLAlchemy-backed on Supabase Postgres.
        from ..services.supabase_auth import is_supabase_auth_configured
        if is_supabase_auth_configured():
            try:
                has_auth_users = (await conn.execute(text(
                    "SELECT to_regclass('auth.users') IS NOT NULL"
                ))).scalar_one()
                if has_auth_users:
                    await conn.execute(text(r"""
                        CREATE OR REPLACE FUNCTION public.sync_relativ_auth_user()
                        RETURNS trigger
                        LANGUAGE plpgsql
                        SECURITY DEFINER
                        SET search_path = public
                        AS $$
                        DECLARE
                            app_user_id VARCHAR(36);
                        BEGIN
                            SELECT id INTO app_user_id
                            FROM public.users
                            WHERE lower(email) = lower(NEW.email)
                            LIMIT 1;

                            IF app_user_id IS NOT NULL THEN
                                UPDATE public.users
                                SET auth_user_id = NEW.id::text,
                                    email = lower(NEW.email),
                                    name = COALESCE(NULLIF(NEW.raw_user_meta_data->>'name', ''), name),
                                    hashed_password = NULL,
                                    is_verified = (NEW.email_confirmed_at IS NOT NULL),
                                    email_verified_at = NEW.email_confirmed_at,
                                    updated_at = now()
                                WHERE id = app_user_id
                                  AND (auth_user_id IS NULL OR auth_user_id = NEW.id::text);
                            ELSE
                                INSERT INTO public.users (
                                    id, auth_user_id, email, hashed_password, role, name,
                                    is_active, is_verified, credit_balance, credit_unit_version,
                                    is_admin, created_at, updated_at, email_verified_at,
                                    referral_eligible_until
                                ) VALUES (
                                    NEW.id::text, NEW.id::text, lower(NEW.email), NULL, 'creator',
                                    COALESCE(NULLIF(NEW.raw_user_meta_data->>'name', ''), split_part(NEW.email, '@', 1)),
                                    true, (NEW.email_confirmed_at IS NOT NULL), 400, 2,
                                    (lower(NEW.email) = 'deeprajsharma592@gmail.com'),
                                    COALESCE(NEW.created_at, now()), now(), NEW.email_confirmed_at,
                                    COALESCE(NEW.created_at, now()) + interval '24 hours'
                                )
                                ON CONFLICT (auth_user_id) DO UPDATE SET
                                    email = EXCLUDED.email,
                                    is_verified = EXCLUDED.is_verified,
                                    email_verified_at = EXCLUDED.email_verified_at,
                                    updated_at = now()
                                RETURNING id INTO app_user_id;
                            END IF;

                            RETURN NEW;
                        END;
                        $$
                    """))
                    await conn.execute(text("DROP TRIGGER IF EXISTS relativ_auth_user_sync ON auth.users"))
                    await conn.execute(text(r"""
                        CREATE TRIGGER relativ_auth_user_sync
                        AFTER INSERT OR UPDATE OF email, email_confirmed_at, raw_user_meta_data
                        ON auth.users
                        FOR EACH ROW EXECUTE FUNCTION public.sync_relativ_auth_user()
                    """))
                    # Accounts created while the auth trigger predated this
                    # column would otherwise stay ineligible forever. Only
                    # identities created within the claiming window qualify,
                    # so legacy rows never reopen.
                    await conn.execute(text("""
                        UPDATE public.users u
                        SET referral_eligible_until = au.created_at + interval '24 hours'
                        FROM auth.users au
                        WHERE u.auth_user_id = au.id::text
                          AND u.referral_eligible_until IS NULL
                          AND au.created_at > now() - interval '24 hours'
                          AND u.created_at > now() - interval '24 hours'
                    """))
            except Exception as trigger_e:
                # In managed Supabase, trigger creation on auth.users requires elevated permissions.
                # Auth router syncs users in Python on sign-in, so this is safe to pass.
                print(f"[DB] Note: auth.users trigger setup skipped: {trigger_e}")

            try:
                # The browser uses Supabase only for Auth. All business-table reads
                # and writes go through FastAPI, so the public Data API gets no
                # implicit access to app records.
                await conn.execute(text(r"""
                    DO $$
                    DECLARE relation record;
                    BEGIN
                        FOR relation IN
                            SELECT tablename FROM pg_tables WHERE schemaname = 'public'
                        LOOP
                            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', relation.tablename);
                        END LOOP;
                    END;
                    $$
                """))
            except Exception as rls_e:
                print(f"[DB] Note: RLS enable skipped: {rls_e}")

    _DB_AVAILABLE = True
    try:
        await _encrypt_legacy_tokens()
    except Exception as exc:
        print(f"[DB] Token encryption backfill skipped: {type(exc).__name__}")


async def close_db():
    global _DB_AVAILABLE
    _DB_AVAILABLE = False
    await engine.dispose()
