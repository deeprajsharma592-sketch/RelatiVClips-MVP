"""Edit Go / Edit Pro model profiles.

One place decides which model runs an edit. The product tier is a *policy*
("go" or "pro"); the profile turns that policy into a provider, endpoint,
model id and token budget. Swapping a model is an env change:

    EDIT_TIER=go|pro              # default tier when a request does not name one
    EDIT_GO_MODEL=...             # default: EDIT_LLM_MODEL, then DeepSeek V4.1 Flash
    EDIT_PRO_MODEL=...            # default: claude-opus-5-6
    EDIT_GO_BASE_URL / EDIT_PRO_BASE_URL
    EDIT_GO_API_KEY  / EDIT_PRO_API_KEY   # falls back to provider keys

Nothing here renders or validates a document. It only builds the request
function that :mod:`backend.pipeline.edit_llm` and the creative director use,
so tests can pass a fake and production can swap providers without touching
the pipeline.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .creative_director import DirectorModelConfig, DirectorModelGateway

DEFAULT_GO_MODEL = "deepseek-v4.1-flash-1214"
DEFAULT_PRO_MODEL = "claude-opus-5-6"
DEFAULT_GLM_MODEL = "glm-5.4"
DEFAULT_JARVISLABS_BASE_URL = "https://models.jarvislabs.net/v1"
DEFAULT_ANTHROPIC_BASE_URL = "https://api.anthropic.com/v1/messages"

# Effort is a token budget, not a different prompt. Keep the multipliers
# boring so a "high" run cannot silently cost 10x a "low" run.
_EFFORT_MULTIPLIER = {"low": 0.5, "medium": 1.0, "high": 1.5}
_EFFORT_FLOOR = 1024
_EFFORT_CEILING = 16384


def _first_env(*names: str) -> str:
    for name in names:
        value = os.getenv(name)
        if value and value.strip():
            return value.strip()
    return ""


@dataclass(frozen=True)
class EditModelProfile:
    """Resolved connection + budget for one edit tier."""

    tier: str
    label: str
    provider: str
    model: str
    base_url: str
    api_key: str
    max_tokens: int
    temperature: float
    timeout: float
    max_attempts: int
    send_temperature: bool = True
    extra_body: Mapping[str, Any] | None = None

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def tokens_for(self, effort: str = "medium") -> int:
        multiplier = _EFFORT_MULTIPLIER.get(str(effort).lower(), 1.0)
        budget = int(round(self.max_tokens * multiplier))
        return max(_EFFORT_FLOOR, min(_EFFORT_CEILING, budget))

    def public(self) -> dict[str, Any]:
        """Safe for an authenticated API response: never includes the key."""
        return {
            "tier": self.tier,
            "label": self.label,
            "provider": self.provider,
            "model": self.model,
            "max_tokens": self.max_tokens,
            "available": self.available,
        }

    def gateway(self, effort: str = "medium") -> DirectorModelGateway:
        config = DirectorModelConfig(
            provider=self.provider,
            model=self.model,
            api_key=self.api_key or None,
            base_url=self.base_url or None,
            max_tokens=self.tokens_for(effort),
            temperature=self.temperature,
            timeout=self.timeout,
            send_temperature=self.send_temperature,
            extra_body=dict(self.extra_body or {}),
        )
        return DirectorModelGateway(config)

    def request_fn(self, effort: str = "medium") -> Callable[[str], str]:
        """Return ``prompt -> text`` for :func:`generate_edit_document`."""
        gateway = self.gateway()
        max_tokens = self.tokens_for(effort)

        def _call(prompt: str) -> str:
            response = gateway.complete(
                [{"role": "user", "content": prompt}],
                max_tokens=max_tokens,
                temperature=self.temperature,
            )
            text = (response.text or "").strip()
            if not text:
                raise RuntimeError("edit model returned an empty response")
            return text

        return _call


def _go_profile() -> EditModelProfile:
    base_url = _first_env("EDIT_GO_BASE_URL", "EDIT_LLM_BASE_URL", "JARVISLABS_BASE_URL")
    api_key = _first_env("EDIT_GO_API_KEY", "EDIT_LLM_API_KEY", "JARVISLABS_API_KEY")
    model = _first_env("EDIT_GO_MODEL", "EDIT_LLM_MODEL", "JARVISLABS_MODEL") or DEFAULT_GO_MODEL
    return EditModelProfile(
        tier="go",
        label="Edit Go",
        provider="openai",
        model=model,
        base_url=base_url or DEFAULT_JARVISLABS_BASE_URL,
        api_key=api_key,
        max_tokens=int(_first_env("EDIT_GO_MAX_TOKENS") or 8192),
        temperature=0.3,
        timeout=float(_first_env("EDIT_GO_TIMEOUT") or 90.0),
        max_attempts=max(1, min(3, int(_first_env("EDIT_GO_ATTEMPTS") or 2))),
        # DeepSeek V4.1 Flash spends its budget on reasoning by default, which
        # can leave an empty content field at low max_tokens. The editor wants
        # the JSON answer, not the thinking trace.
        extra_body={
            "reasoning_effort": (
                _first_env("EDIT_GO_REASONING_EFFORT", "EDIT_LLM_REASONING_EFFORT") or "none"
            )
        },
    )


def _pro_profile() -> EditModelProfile:
    base_url = _first_env("EDIT_PRO_BASE_URL")
    api_key = _first_env("EDIT_PRO_API_KEY", "ANTHROPIC_API_KEY", "DIRECTOR_API_KEY")
    model = _first_env("EDIT_PRO_MODEL") or DEFAULT_PRO_MODEL
    return EditModelProfile(
        tier="pro",
        label="Edit Pro",
        provider="anthropic",
        model=model,
        base_url=base_url or DEFAULT_ANTHROPIC_BASE_URL,
        api_key=api_key,
        max_tokens=int(_first_env("EDIT_PRO_MAX_TOKENS") or 16384),
        temperature=float(_first_env("EDIT_PRO_TEMPERATURE") or 0.7),
        timeout=float(_first_env("EDIT_PRO_TIMEOUT") or 180.0),
        max_attempts=max(1, min(3, int(_first_env("EDIT_PRO_ATTEMPTS") or 2))),
        # Opus 5.6 snapshots reject ``temperature``; keep the knob in the
        # profile so a future model can turn it back on without a code change.
        send_temperature=_first_env("EDIT_PRO_TEMPERATURE") != "",
    )


def glm_trial_profile() -> EditModelProfile:
    """Opt-in OpenAI-compatible GLM 5.4 trial profile (never routes to Anthropic/Claude)."""
    enabled = _first_env("EDIT_GLM_TRIAL_ENABLED").lower() in {"1", "true", "yes"}
    base_url = _first_env("EDIT_GLM_BASE_URL", "EDIT_LLM_BASE_URL", "JARVISLABS_BASE_URL")
    api_key = _first_env("EDIT_GLM_API_KEY", "EDIT_LLM_API_KEY", "JARVISLABS_API_KEY") if enabled else ""
    model = _first_env("EDIT_GLM_MODEL") or DEFAULT_GLM_MODEL
    return EditModelProfile(
        tier="glm_trial",
        label="GLM 5.4 Trial",
        provider="openai",
        model=model,
        base_url=base_url or DEFAULT_JARVISLABS_BASE_URL,
        api_key=api_key,
        max_tokens=int(_first_env("EDIT_GLM_MAX_TOKENS") or 8192),
        temperature=float(_first_env("EDIT_GLM_TEMPERATURE") or 0.3),
        timeout=float(_first_env("EDIT_GLM_TIMEOUT") or 90.0),
        max_attempts=1,
        send_temperature=True,
        extra_body={"stream": False},
    )


def resolve_profile(tier: str | None = None, effort: str = "medium") -> EditModelProfile:
    """Return the profile for a tier, falling back to Go when Pro/GLM is absent."""
    chosen = (tier or os.getenv("EDIT_TIER") or "go").strip().lower()
    if chosen in {"glm", "glm_trial", "glm-5.4"}:
        profile = glm_trial_profile()
        if profile.available:
            return profile
        return _go_profile()
    if chosen == "pro":
        profile = _pro_profile()
        if profile.available:
            return profile
        return _go_profile()
    return _go_profile()


def profile_catalog() -> list[dict[str, Any]]:
    return [_go_profile().public(), _pro_profile().public()]


def request_fn_for(
    tier: str | None = None,
    effort: str = "medium",
    *,
    profile: EditModelProfile | None = None,
) -> Callable[[str], str]:
    """Convenience for callers that do not need the profile object."""
    return (profile or resolve_profile(tier, effort)).request_fn(effort)


def describe_context(brief: Mapping[str, Any] | None) -> str:
    """One-line direction block for a JSON-edit prompt. Empty when absent."""
    if not isinstance(brief, Mapping):
        return ""
    prompt = " ".join(str(brief.get("prompt") or "").split())
    if not prompt:
        return ""
    parts = [f"Creator direction: {prompt}"]
    reference = brief.get("reference_url")
    if isinstance(reference, str) and reference.strip():
        parts.append(f"Reference video: {reference.strip()}")
    return "\n".join(parts)


__all__ = [
    "DEFAULT_GO_MODEL",
    "DEFAULT_PRO_MODEL",
    "EditModelProfile",
    "describe_context",
    "profile_catalog",
    "request_fn_for",
    "resolve_profile",
]
