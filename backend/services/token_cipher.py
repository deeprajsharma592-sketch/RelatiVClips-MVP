"""Encrypt connected-account tokens at rest.

OAuth access/refresh tokens are stored in Postgres through
:class:`EncryptedText`. Callers keep reading and writing plain strings; the
column type encrypts on the way in and decrypts on the way out, so no token is
ever written to disk or returned to a browser in cleartext.

The key comes from ``SOCIAL_TOKEN_ENC_KEY`` (a Fernet key). When it is unset we
derive a stable key from the app's JWT/Supabase secret so a fresh install still
encrypts instead of failing closed on every token write.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

logger = logging.getLogger(__name__)

PREFIX = "enc:v1:"
# Development fallback. Production sets SOCIAL_TOKEN_ENC_KEY or a JWT secret.
_DEV_SECRET = "relativ-local-development-token-key"


def _fernet_key() -> bytes:
    configured = os.getenv("SOCIAL_TOKEN_ENC_KEY", "").strip()
    if configured:
        return configured.encode("utf-8")
    secret = (
        os.getenv("SECRET_KEY")
        or os.getenv("JWT_SECRET")
        or os.getenv("SUPABASE_JWT_SECRET")
        or ""
    ).strip()
    if not secret:
        logger.warning(
            "[Tokens] SOCIAL_TOKEN_ENC_KEY is unset; using the development key. "
            "Set it before storing real connected-account tokens."
        )
        secret = _DEV_SECRET
    digest = hashlib.sha256(("relativ:social-tokens:v1:" + secret).encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    return Fernet(_fernet_key())


def encrypt_token(value: str) -> str:
    """Return ``enc:v1:<ciphertext>`` for a non-empty token."""
    if not value:
        return value
    if value.startswith(PREFIX):
        return value
    return PREFIX + _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_token(value: str) -> str:
    """Decrypt a stored token. Legacy plaintext rows pass through unchanged."""
    if not value or not value.startswith(PREFIX):
        return value
    try:
        return _fernet().decrypt(value[len(PREFIX):].encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        # A rotated key must not crash analytics or publishing. The token is
        # unusable either way; the user reconnects the account.
        logger.error("[Tokens] Cannot decrypt a stored token; the encryption key changed.")
        return ""


class EncryptedText(TypeDecorator):
    """Text column that stores Fernet ciphertext and returns plaintext."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt_token(value) if value else value

    def process_result_value(self, value, dialect):
        return decrypt_token(value) if value else value
