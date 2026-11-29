"""Server-only founder identity policy for the private admin workspace."""
import os

ALLOWED_ADMIN_DOMAIN = "relativclips.com"

# RelatiV company addresses are the primary admin identity. A small number of
# explicitly listed external addresses (the founder's Gmail) may also enter.
ADMIN_EMAILS = frozenset(
    email.strip().lower()
    for email in os.getenv(
        "ADMIN_EMAILS",
        "siddharth@relativclips.com,deepraj@relativclips.com,deeprajsharma@relativclips.com",
    ).split(",")
    if email.strip() and email.strip().lower().endswith(f"@{ALLOWED_ADMIN_DOMAIN}")
)

ADMIN_EMAIL_OVERRIDES = frozenset(
    email.strip().lower()
    for email in os.getenv(
        "ADMIN_EMAIL_OVERRIDES",
        "deeprajsharma592@gmail.com",
    ).split(",")
    if email.strip()
)


def is_allowed_admin_domain(email: str) -> bool:
    return email.strip().lower().endswith(f"@{ALLOWED_ADMIN_DOMAIN}")


def is_admin_email(email: str) -> bool:
    """Return True for an allowlisted company address or explicit override.

    Company addresses must also appear in ADMIN_EMAILS, so simply owning any
    @relativclips.com mailbox is not enough to reach the control room.
    """
    normalized = email.strip().lower()
    if not normalized:
        return False
    if normalized in ADMIN_EMAIL_OVERRIDES:
        return True
    return is_allowed_admin_domain(normalized) and normalized in ADMIN_EMAILS


def is_allowed_admin_identity(email: str) -> bool:
    """Domain or explicit override, used for friendlier 403 messages."""
    normalized = email.strip().lower()
    return is_allowed_admin_domain(normalized) or normalized in ADMIN_EMAIL_OVERRIDES
