"""Add privacy_status to scheduled_posts (YouTube public/unlisted/private)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path


def _database_url() -> str:
    env_path = Path(__file__).resolve().parents[2] / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("DATABASE_URL="):
                value = line.split("=", 1)[1].strip().strip('"').strip("'")
                if value:
                    return value
    value = os.getenv("DATABASE_URL", "").strip()
    if not value:
        raise RuntimeError("DATABASE_URL is not configured")
    return value


async def main() -> None:
    import asyncpg

    dsn = _database_url()
    for prefix in ("postgresql+asyncpg://", "postgres://"):
        if dsn.startswith(prefix):
            dsn = "postgresql://" + dsn[len(prefix):]
            break
    conn = await asyncpg.connect(dsn=dsn, timeout=30)
    try:
        await conn.execute(
            "alter table public.scheduled_posts "
            "add column if not exists privacy_status varchar(20) not null default 'public'"
        )
        print("scheduled_posts.privacy_status ready")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
