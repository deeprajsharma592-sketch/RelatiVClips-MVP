"""Short-lived signed URLs for clip media.

Media bytes are served directly by the origin backend (the user's own server)
so they never transit the Vercel edge proxy. A ticket is an HMAC-signed JWT
bound to one clip and one user, valid for a few minutes — long enough to start
playback or a download, useless if shared afterwards.
"""
from __future__ import annotations

import time
from typing import Optional

import jwt

from ..auth_utils import JWT_ALGORITHM, ensure_secret

DOWNLOAD_TOKEN_TTL_SECONDS = 900  # 15 minutes


def create_download_token(*, clip_id: str, user_id: str, ttl_seconds: int = DOWNLOAD_TOKEN_TTL_SECONDS) -> str:
    now = int(time.time())
    payload = {
        "purpose": "clip_download",
        "clip": clip_id,
        "sub": user_id,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    return jwt.encode(payload, ensure_secret(), algorithm=JWT_ALGORITHM)


def verify_download_token(token: Optional[str], *, clip_id: str) -> bool:
    """True when the token is valid, unexpired, and issued for this clip."""
    if not token:
        return False
    try:
        payload = jwt.decode(token, ensure_secret(), algorithms=[JWT_ALGORITHM])
    except jwt.InvalidTokenError:
        return False
    return (
        payload.get("purpose") == "clip_download"
        and payload.get("clip") == clip_id
        and bool(payload.get("sub"))
    )


def backend_public_base(request) -> str:
    """The origin URL browsers should use to reach this backend directly.

    Only an explicitly configured public origin is safe. Forwarded host
    headers identify the frontend, whose /download route does not exist.
    """
    import os

    env_base = (os.getenv("PUBLIC_BACKEND_URL") or "").strip().rstrip("/")
    if env_base.startswith(("http://", "https://")):
        return env_base
    return ""
