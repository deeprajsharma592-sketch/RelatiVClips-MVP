"""Beta access and model-tier policy for the RelatiV Edit product.

The Edit workspace is a separate product surface from Clip Vault. During the
five-user test it is *gated by email*, not by plan: a tester must be signed in
with an address in ``EDIT_BETA_EMAILS`` (or be an admin). Opening the gate is a
config change (``EDIT_BETA_GATE=0``), never a code change.

This is a beta feature gate, not an authorization boundary for media. Every
media route keeps its own ownership checks; the gate only decides who may see
and use the new workspace.
"""

from __future__ import annotations

import os
import re
from typing import Any, Mapping

EDIT_TIERS: tuple[str, ...] = ("go", "pro")
EDIT_EFFORTS: tuple[str, ...] = ("low", "medium", "high")

# Asset Library tokens minted by ``/upload/clip-asset``. The brief only ever
# carries this opaque id; routers resolve it to a server path after an
# ownership check, so a client can never point a render at an arbitrary file.
_BROLL_TOKEN = re.compile(r"[0-9a-f]{32}\.(audio|image|video)")
_BROLL_MODES: tuple[str, ...] = ("fullscreen", "pip")
MAX_BROLL_CLIPS = 6

# Two named testers plus the founder override. Keep this list small and
# explicit: an empty env value means "nobody extra", not "everybody".
_DEFAULT_BETA_EMAILS = (
    "deeprajsharma592@gmail.com",
    "siddharthc050505@gmail.com",
)


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def public_launch_enabled() -> bool:
    return os.getenv("EDIT_PUBLIC_LAUNCH", "").strip() == "1"


def faceless_gate_enabled() -> bool:
    return os.getenv("FACELESS_BETA_GATE", "1").strip().lower() not in {"0", "false", "off", "no"}


def beta_gate_enabled() -> bool:
    return not public_launch_enabled() and _env_flag("EDIT_BETA_GATE", True)


def beta_emails() -> frozenset[str]:
    raw = os.getenv("EDIT_BETA_EMAILS")
    if raw is None:
        values = _DEFAULT_BETA_EMAILS
    else:
        values = tuple(part.strip() for part in raw.split(",") if part.strip())
    cohort = os.getenv("EDIT_ALLOWED_EMAILS", "").split(",")
    return frozenset(value.strip().lower() for value in (*values, *cohort) if value.strip())


def is_edit_beta_user(email: str | None, *, is_admin: bool = False) -> bool:
    if not beta_gate_enabled():
        return True
    if is_admin:
        return True
    normalized = (email or "").strip().lower()
    return bool(normalized) and normalized in beta_emails()


def default_tier() -> str:
    tier = (os.getenv("EDIT_DEFAULT_TIER") or "go").strip().lower()
    return tier if tier in EDIT_TIERS else "go"


def pro_enabled() -> bool:
    """Pro (Claude Opus 5.6) ships after Go has a measured quality baseline."""
    return _env_flag("EDIT_PRO_ENABLED", False)


def available_tiers() -> tuple[str, ...]:
    return EDIT_TIERS if pro_enabled() else ("go",)


def resolve_tier(requested: str | None = None) -> str:
    """Pick a tier that is both requested and actually available."""
    tier = (requested or "").strip().lower()
    if tier not in EDIT_TIERS:
        tier = default_tier()
    return tier if tier in available_tiers() else "go"


def access_payload(email: str | None, *, is_admin: bool = False) -> dict[str, Any]:
    """Public (secret-free) access description for the workspace UI."""
    allowed = is_edit_beta_user(email, is_admin=is_admin)
    tiers = available_tiers()
    return {
        "allowed": allowed,
        "remotion_skills": allowed and (public_launch_enabled() or (email or "").strip().lower() in beta_emails()),
        "gate_enabled": beta_gate_enabled(),
        "default_tier": resolve_tier(None),
        "tiers": [
            {
                "id": "go",
                "label": "Edit Go",
                "available": "go" in tiers,
                "model_hint": "DeepSeek V4.1 Flash",
            },
            {
                "id": "pro",
                "label": "Edit Pro",
                "available": "pro" in tiers,
                "model_hint": "Claude Opus 5.6",
            },
        ],
    }


def sanitize_broll(value: Any) -> list[dict[str, Any]]:
    """Validate b-roll cutaways from a brief without trusting any path/URL.

    Accepted shape (also written into ``meta.style_overrides.broll_cutaways``
    by the document builder)::

        {"asset_id": "<32 hex>.<video|image|audio>", "label": "B-roll",
         "mode": "fullscreen" | "pip", "t0": 1.2, "t1": 3.4}

    ``t0``/``t1`` are clip-relative seconds. Anything unparseable is dropped
    rather than rejected so a bad entry cannot lose the whole brief.
    """
    if not isinstance(value, (list, tuple)):
        return []
    cutaways: list[dict[str, Any]] = []
    for item in value[:MAX_BROLL_CLIPS]:
        if not isinstance(item, Mapping):
            continue
        asset_id = str(item.get("asset_id") or "").strip().lower()
        if not _BROLL_TOKEN.fullmatch(asset_id):
            continue
        mode = str(item.get("mode") or "fullscreen").strip().lower()
        entry: dict[str, Any] = {
            "asset_id": asset_id,
            "mode": mode if mode in _BROLL_MODES else "fullscreen",
        }
        label = " ".join(str(item.get("label") or "").split())[:60]
        if label:
            entry["label"] = label
        for key in ("t0", "t1"):
            raw = item.get(key)
            if raw is None or isinstance(raw, bool):
                continue
            try:
                seconds = float(raw)
            except (TypeError, ValueError):
                continue
            if 0.0 <= seconds <= 3600.0:
                entry[key] = round(seconds, 3)
        if "t0" in entry and "t1" in entry and entry["t1"] <= entry["t0"]:
            entry.pop("t1", None)
        cutaways.append(entry)
    return cutaways


def sanitize_brief(value: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return the small, transport-safe subset of a brief for the pipeline.

    The full brief (id, timestamps, status) lives in the Edit workspace store.
    Only direction + tier + effort + reference + b-roll asset ids travel with a
    render so the cache key and the LLM context stay predictable. A brief with
    b-roll but no direction is still valid: the cutaways are the instruction.
    """
    if not isinstance(value, Mapping):
        return {}
    prompt = " ".join(str(value.get("prompt") or "").split())[:800]
    broll = sanitize_broll(value.get("broll"))
    if not prompt and not broll:
        return {}
    tier = str(value.get("tier") or "").strip().lower()
    effort = str(value.get("effort") or "").strip().lower()
    reference = value.get("reference_url")
    clean: dict[str, Any] = {}
    if prompt:
        clean["prompt"] = prompt
    from ..pipeline.edit_skills import selected_skill
    skill = selected_skill(value)
    if skill:
        clean["skill"] = skill
        if value.get("creative"):
            from ..pipeline.creative_profile import clean_profile
            clean["creative"] = clean_profile(value["creative"])
        if skill == "faceless":
            from ..pipeline.faceless import resolve_mode
            clean["faceless_mode"] = resolve_mode({"faceless_mode": str(value.get("faceless_mode") or "")})
            from .faceless_voice import normalize_language
            clean["language"] = normalize_language(str(value.get("language") or "en"))
    if tier in EDIT_TIERS:
        clean["tier"] = tier
    if effort in EDIT_EFFORTS:
        clean["effort"] = effort
    if isinstance(reference, str) and reference.startswith(("https://", "http://")):
        clean["reference_url"] = reference.strip()[:500]
    if broll:
        clean["broll"] = broll
    return clean


__all__ = [
    "EDIT_TIERS",
    "EDIT_EFFORTS",
    "MAX_BROLL_CLIPS",
    "access_payload",
    "available_tiers",
    "beta_emails",
    "beta_gate_enabled",
    "default_tier",
    "is_edit_beta_user",
    "public_launch_enabled",
    "pro_enabled",
    "resolve_tier",
    "sanitize_brief",
    "sanitize_broll",
]


def check_skill_access(user, brief):
    from fastapi import HTTPException

    if brief.get("skill") and not public_launch_enabled() and (user.email or "").strip().lower() not in beta_emails():
        raise HTTPException(403, "Remotion skills are invite-only.")
    if brief.get("skill") == "faceless":
        for entry in brief.get("broll", []):
            if not entry["asset_id"].endswith(".image"):
                raise HTTPException(422, "Faceless accepts photos only.")
            if not entry.get("label") and "t0" not in entry:
                raise HTTPException(422, "Add a spoken keyword or scene time to each photo.")
    if brief.get("skill") in {"th1", "th3"} and brief.get("broll"):
        raise HTTPException(422, "Use TH2 or Standard for attached B-roll.")


def submission_options(user, raw):
    """Gate shared processing routes before admission or credit reservation."""
    from fastapi import HTTPException
    from ..pipeline.library_media import resolve_brief_assets

    if raw is None:
        return {}
    if not is_edit_beta_user(user.email, is_admin=bool(user.is_admin)):
        raise HTTPException(403, "Edit is invite-only.")
    brief, assets = resolve_brief_assets(user.id, sanitize_brief(raw))
    if not brief.get("prompt") and not brief.get("broll"):
        raise HTTPException(422, "Provide an edit direction or an available B-roll asset.")
    check_skill_access(user, brief)
    brief["tier"] = resolve_tier(brief.get("tier"))
    return {"brief": brief, **({"broll_assets": assets} if assets else {})}
