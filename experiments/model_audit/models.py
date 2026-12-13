"""Isolated catalog of the 7 OpenRouter models competing in the clip-selection audit.

Kept strictly separate from ``backend/llm/openrouter_client.py`` so production
allowlists, provider priorities, and fallback chains remain untouched.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence


@dataclass(frozen=True)
class AuditModelSpec:
    slug: str
    short_id: str
    label: str
    input_usd_per_m: float
    output_usd_per_m: float
    is_baseline: bool = False


AUDIT_MODELS: tuple[AuditModelSpec, ...] = (
    AuditModelSpec(
        slug="deepseek/deepseek-v4.1-flash-1017",
        short_id="deepseek_v4_1_flash",
        label="DeepSeek V4.1 Flash 1017",
        input_usd_per_m=0.020,
        output_usd_per_m=0.200,
    ),
    AuditModelSpec(
        slug="thinkingmachines/inkling-2-mini",
        short_id="inkling_2_mini",
        label="Inkling 2 Mini",
        input_usd_per_m=0.060,
        output_usd_per_m=0.240,
    ),
    AuditModelSpec(
        slug="xiaomi/mimo-v2.6-pro",
        short_id="mimo_v2_6_pro",
        label="MiMo V2.6 Pro",
        input_usd_per_m=0.435,
        output_usd_per_m=0.870,
    ),
    AuditModelSpec(
        slug="z-ai/glm-5.4",
        short_id="glm_5_4",
        label="GLM 5.4",
        input_usd_per_m=1.400,
        output_usd_per_m=4.400,
    ),
    AuditModelSpec(
        slug="minimax/minimax-m4",
        short_id="minimax_m4",
        label="MiniMax M4",
        input_usd_per_m=0.800,
        output_usd_per_m=3.100,
    ),
    AuditModelSpec(
        slug="stepfun/step-5",
        short_id="step_5",
        label="Step 5",
        input_usd_per_m=1.000,
        output_usd_per_m=2.700,
    ),
    AuditModelSpec(
        slug="anthropic/claude-haiku-5.5",
        short_id="claude_haiku_5_5",
        label="Claude Haiku 5.5 (Baseline)",
        input_usd_per_m=0.100,
        output_usd_per_m=0.500,
        is_baseline=True,
    ),
)

_BY_SLUG = {m.slug: m for m in AUDIT_MODELS}
_BY_SHORT = {m.short_id: m for m in AUDIT_MODELS}


def get_audit_model(identifier: str) -> AuditModelSpec:
    key = (identifier or "").strip()
    if key in _BY_SLUG:
        return _BY_SLUG[key]
    if key in _BY_SHORT:
        return _BY_SHORT[key]
    allowed = ", ".join(m.slug for m in AUDIT_MODELS)
    raise ValueError(f"Unsupported audit model {identifier!r}. Allowed: {allowed}")


def resolve_audit_models(identifiers: Sequence[str] | Iterable[str] | None = None) -> list[AuditModelSpec]:
    if not identifiers:
        return list(AUDIT_MODELS)
    seen: set[str] = set()
    resolved: list[AuditModelSpec] = []
    for item in identifiers:
        spec = get_audit_model(item)
        if spec.slug not in seen:
            seen.add(spec.slug)
            resolved.append(spec)
    return resolved
