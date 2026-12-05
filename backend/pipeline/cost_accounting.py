"""Phase 13 cost accounting: LLM token usage, render time, and budget caps.

Tracks per-clip and per-job costs across model calls and renders, and enforces
configurable USD and render-time budget caps via :class:`BudgetExceededError`.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional


class BudgetExceededError(RuntimeError):
    """Raised when a clip or job exceeds its configured cost or render budget."""

    def __init__(
        self,
        scope: str,
        current_cost_usd: float,
        cap_usd: float,
        *,
        clip_id: Optional[str] = None,
        metric: str = "cost_usd",
        detail: Optional[str] = None,
    ) -> None:
        self.scope = scope
        self.clip_id = clip_id
        self.current_cost_usd = float(current_cost_usd)
        self.cap_usd = float(cap_usd)
        self.metric = metric
        if detail:
            message = detail
        elif clip_id:
            message = (
                f"{scope} budget exceeded for clip '{clip_id}' "
                f"({metric}: {self.current_cost_usd:.6f} > cap {self.cap_usd:.6f})"
            )
        else:
            message = (
                f"{scope} budget exceeded "
                f"({metric}: {self.current_cost_usd:.6f} > cap {self.cap_usd:.6f})"
            )
        super().__init__(message)


@dataclass(frozen=True)
class ModelPricing:
    """Per-million-token pricing (USD) for one LLM model."""

    model: str
    input_cost_per_million: float = 0.0
    output_cost_per_million: float = 0.0
    cached_input_cost_per_million: float = 0.0

    def __post_init__(self) -> None:
        if (
            self.input_cost_per_million < 0
            or self.output_cost_per_million < 0
            or self.cached_input_cost_per_million < 0
        ):
            raise ValueError("ModelPricing rates must be non-negative")

    def compute_cost(
        self,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cached_input_tokens: int = 0,
    ) -> float:
        """Return USD cost for the given token counts."""
        if input_tokens < 0 or output_tokens < 0 or cached_input_tokens < 0:
            raise ValueError("Token counts must be non-negative")
        total = (
            (input_tokens * self.input_cost_per_million)
            + (output_tokens * self.output_cost_per_million)
            + (cached_input_tokens * self.cached_input_cost_per_million)
        ) / 1_000_000.0
        return round(total, 10)

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "input_cost_per_million": self.input_cost_per_million,
            "output_cost_per_million": self.output_cost_per_million,
            "cached_input_cost_per_million": self.cached_input_cost_per_million,
        }


DEFAULT_MODEL_PRICING: dict[str, ModelPricing] = {
    "claude-haiku-5-5": ModelPricing("claude-haiku-5-5", 0.80, 4.00, 0.08),
    "claude-haiku-4-5": ModelPricing("claude-haiku-4-5", 0.80, 4.00, 0.08),
    "claude-sonnet-4-5": ModelPricing("claude-sonnet-4-5", 3.00, 15.00, 0.30),
    "claude-opus-4-5": ModelPricing("claude-opus-4-5", 15.00, 75.00, 1.50),
    "deepseek-v4.1-flash-1017": ModelPricing("deepseek-v4.1-flash-1017", 0.15, 0.60, 0.03),
    "deepseek-chat": ModelPricing("deepseek-chat", 0.27, 1.10, 0.07),
    "gpt-4o": ModelPricing("gpt-4o", 2.50, 10.00, 1.25),
    "gpt-4o-mini": ModelPricing("gpt-4o-mini", 0.15, 0.60, 0.075),
    "gemini-2.5-flash": ModelPricing("gemini-2.5-flash", 0.15, 0.60, 0.0375),
    "gemini-2.5-pro": ModelPricing("gemini-2.5-pro", 1.25, 10.00, 0.3125),
}

DEFAULT_FALLBACK_PRICING = ModelPricing("default", 1.00, 4.00, 0.10)
DEFAULT_RENDER_COST_PER_SECOND = 0.001


@dataclass
class _ModelAccumulator:
    model: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    cost_usd: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "total_tokens": self.input_tokens + self.output_tokens + self.cached_input_tokens,
            "cost_usd": round(self.cost_usd, 8),
        }


@dataclass
class _ClipAccumulator:
    clip_id: str
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    llm_cost_usd: float = 0.0
    render_calls: int = 0
    render_seconds: float = 0.0
    render_cost_usd: float = 0.0
    by_model: dict[str, _ModelAccumulator] = field(default_factory=dict)

    @property
    def total_cost_usd(self) -> float:
        return self.llm_cost_usd + self.render_cost_usd

    def to_dict(self) -> dict[str, Any]:
        return {
            "clip_id": self.clip_id,
            "llm_calls": self.llm_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "total_tokens": self.input_tokens + self.output_tokens + self.cached_input_tokens,
            "llm_cost_usd": round(self.llm_cost_usd, 8),
            "render_calls": self.render_calls,
            "render_seconds": round(self.render_seconds, 6),
            "render_cost_usd": round(self.render_cost_usd, 8),
            "total_cost_usd": round(self.total_cost_usd, 8),
            "by_model": {k: v.to_dict() for k, v in sorted(self.by_model.items())},
        }


def _extract_tokens(
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    cached_input_tokens: Optional[int],
    usage: Optional[Mapping[str, Any]],
) -> tuple[int, int, int]:
    """Resolve token counts from explicit args and/or a provider usage dict."""
    in_tok = input_tokens
    out_tok = output_tokens
    cached_tok = cached_input_tokens

    if usage is not None:
        if in_tok is None:
            for key in ("input_tokens", "prompt_tokens"):
                if key in usage and usage[key] is not None:
                    in_tok = int(usage[key])
                    break
        if out_tok is None:
            for key in ("output_tokens", "completion_tokens"):
                if key in usage and usage[key] is not None:
                    out_tok = int(usage[key])
                    break
        if cached_tok is None:
            for key in ("cached_input_tokens", "cache_read_input_tokens", "cached_tokens"):
                if key in usage and usage[key] is not None:
                    cached_tok = int(usage[key])
                    break

    return int(in_tok or 0), int(out_tok or 0), int(cached_tok or 0)


class CostTracker:
    """Thread-safe tracker for LLM token usage, render time, and budget caps."""

    def __init__(
        self,
        *,
        job_id: str = "default",
        pricing_table: Optional[Mapping[str, ModelPricing]] = None,
        fallback_pricing: Optional[ModelPricing] = None,
        render_cost_per_second: float = DEFAULT_RENDER_COST_PER_SECOND,
        per_clip_budget_usd: Optional[float] = None,
        per_job_budget_usd: Optional[float] = None,
        per_clip_render_seconds_cap: Optional[float] = None,
        per_job_render_seconds_cap: Optional[float] = None,
    ) -> None:
        if render_cost_per_second < 0:
            raise ValueError("render_cost_per_second must be non-negative")
        for cap_name, cap_val in (
            ("per_clip_budget_usd", per_clip_budget_usd),
            ("per_job_budget_usd", per_job_budget_usd),
            ("per_clip_render_seconds_cap", per_clip_render_seconds_cap),
            ("per_job_render_seconds_cap", per_job_render_seconds_cap),
        ):
            if cap_val is not None and cap_val < 0:
                raise ValueError(f"{cap_name} must be non-negative")

        self.job_id = job_id
        self._pricing: dict[str, ModelPricing] = dict(DEFAULT_MODEL_PRICING)
        if pricing_table:
            self._pricing.update(pricing_table)
        self._fallback_pricing = fallback_pricing or DEFAULT_FALLBACK_PRICING
        self.render_cost_per_second = float(render_cost_per_second)
        self.per_clip_budget_usd = per_clip_budget_usd
        self.per_job_budget_usd = per_job_budget_usd
        self.per_clip_render_seconds_cap = per_clip_render_seconds_cap
        self.per_job_render_seconds_cap = per_job_render_seconds_cap

        self._lock = threading.Lock()
        self._clips: dict[str, _ClipAccumulator] = {}
        self._models: dict[str, _ModelAccumulator] = {}

    def get_pricing(self, model: str) -> ModelPricing:
        """Look up :class:`ModelPricing` by exact name, prefix, or fallback."""
        normalized = (model or "").strip()
        if normalized in self._pricing:
            return self._pricing[normalized]
        lowered = normalized.lower()
        for key, pricing in self._pricing.items():
            if lowered.startswith(key.lower()) or key.lower().startswith(lowered):
                if lowered:
                    return pricing
        return self._fallback_pricing

    def register_pricing(self, pricing: ModelPricing) -> None:
        """Add or override pricing for a model."""
        with self._lock:
            self._pricing[pricing.model] = pricing

    def _get_clip(self, clip_id: str) -> _ClipAccumulator:
        key = str(clip_id or "").strip()
        if not key:
            raise ValueError("clip_id must be a non-empty string")
        clip = self._clips.get(key)
        if clip is None:
            clip = _ClipAccumulator(clip_id=key)
            self._clips[key] = clip
        return clip

    def _job_total_cost_unlocked(self) -> float:
        return sum(clip.total_cost_usd for clip in self._clips.values())

    def _job_render_seconds_unlocked(self) -> float:
        return sum(clip.render_seconds for clip in self._clips.values())

    def _check_budget_unlocked(
        self,
        clip_id: Optional[str] = None,
        *,
        additional_cost_usd: float = 0.0,
        additional_render_seconds: float = 0.0,
    ) -> None:
        if clip_id is not None and clip_id in self._clips:
            clip = self._clips[clip_id]
            projected_clip_cost = clip.total_cost_usd + additional_cost_usd
            if (
                self.per_clip_budget_usd is not None
                and projected_clip_cost > self.per_clip_budget_usd + 1e-12
            ):
                raise BudgetExceededError(
                    "clip",
                    projected_clip_cost,
                    self.per_clip_budget_usd,
                    clip_id=clip_id,
                )
            projected_clip_render = clip.render_seconds + additional_render_seconds
            if (
                self.per_clip_render_seconds_cap is not None
                and projected_clip_render > self.per_clip_render_seconds_cap + 1e-12
            ):
                raise BudgetExceededError(
                    "clip",
                    projected_clip_render,
                    self.per_clip_render_seconds_cap,
                    clip_id=clip_id,
                    metric="render_seconds",
                )
        elif clip_id is not None:
            if (
                self.per_clip_budget_usd is not None
                and additional_cost_usd > self.per_clip_budget_usd + 1e-12
            ):
                raise BudgetExceededError(
                    "clip",
                    additional_cost_usd,
                    self.per_clip_budget_usd,
                    clip_id=clip_id,
                )
            if (
                self.per_clip_render_seconds_cap is not None
                and additional_render_seconds > self.per_clip_render_seconds_cap + 1e-12
            ):
                raise BudgetExceededError(
                    "clip",
                    additional_render_seconds,
                    self.per_clip_render_seconds_cap,
                    clip_id=clip_id,
                    metric="render_seconds",
                )

        projected_job_cost = self._job_total_cost_unlocked() + additional_cost_usd
        if (
            self.per_job_budget_usd is not None
            and projected_job_cost > self.per_job_budget_usd + 1e-12
        ):
            raise BudgetExceededError(
                "job",
                projected_job_cost,
                self.per_job_budget_usd,
                clip_id=clip_id,
            )

        projected_job_render = self._job_render_seconds_unlocked() + additional_render_seconds
        if (
            self.per_job_render_seconds_cap is not None
            and projected_job_render > self.per_job_render_seconds_cap + 1e-12
        ):
            raise BudgetExceededError(
                "job",
                projected_job_render,
                self.per_job_render_seconds_cap,
                clip_id=clip_id,
                metric="render_seconds",
            )

    def check_budget(
        self,
        clip_id: Optional[str] = None,
        *,
        additional_cost_usd: float = 0.0,
        additional_render_seconds: float = 0.0,
    ) -> None:
        """Verify that current (plus optional projected) usage is within all caps."""
        with self._lock:
            self._check_budget_unlocked(
                clip_id,
                additional_cost_usd=additional_cost_usd,
                additional_render_seconds=additional_render_seconds,
            )

    def record_llm_usage(
        self,
        clip_id: str,
        model: str,
        input_tokens: Optional[int] = None,
        output_tokens: Optional[int] = None,
        *,
        cached_input_tokens: Optional[int] = None,
        usage: Optional[Mapping[str, Any]] = None,
        enforce_budget: bool = True,
    ) -> float:
        """Record one LLM call's token usage and return its USD cost.

        Raises :class:`BudgetExceededError` if ``enforce_budget`` is True and a
        per-clip or per-job budget cap is exceeded.
        """
        in_tok, out_tok, cached_tok = _extract_tokens(
            input_tokens, output_tokens, cached_input_tokens, usage
        )
        pricing = self.get_pricing(model)
        cost_usd = pricing.compute_cost(
            input_tokens=in_tok,
            output_tokens=out_tok,
            cached_input_tokens=cached_tok,
        )
        model_key = (model or pricing.model).strip() or pricing.model

        with self._lock:
            clip = self._get_clip(clip_id)
            clip.llm_calls += 1
            clip.input_tokens += in_tok
            clip.output_tokens += out_tok
            clip.cached_input_tokens += cached_tok
            clip.llm_cost_usd += cost_usd

            clip_model = clip.by_model.get(model_key)
            if clip_model is None:
                clip_model = _ModelAccumulator(model=model_key)
                clip.by_model[model_key] = clip_model
            clip_model.calls += 1
            clip_model.input_tokens += in_tok
            clip_model.output_tokens += out_tok
            clip_model.cached_input_tokens += cached_tok
            clip_model.cost_usd += cost_usd

            job_model = self._models.get(model_key)
            if job_model is None:
                job_model = _ModelAccumulator(model=model_key)
                self._models[model_key] = job_model
            job_model.calls += 1
            job_model.input_tokens += in_tok
            job_model.output_tokens += out_tok
            job_model.cached_input_tokens += cached_tok
            job_model.cost_usd += cost_usd

            if enforce_budget:
                self._check_budget_unlocked(clip.clip_id)

        return cost_usd

    def record_render_time(
        self,
        clip_id: str,
        duration_seconds: float,
        *,
        enforce_budget: bool = True,
    ) -> float:
        """Record render duration (seconds) for a clip and return its USD cost."""
        seconds = float(duration_seconds)
        if seconds < 0:
            raise ValueError("duration_seconds must be non-negative")
        cost_usd = round(seconds * self.render_cost_per_second, 10)

        with self._lock:
            clip = self._get_clip(clip_id)
            clip.render_calls += 1
            clip.render_seconds += seconds
            clip.render_cost_usd += cost_usd

            if enforce_budget:
                self._check_budget_unlocked(clip.clip_id)

        return cost_usd

    @property
    def total_cost_usd(self) -> float:
        with self._lock:
            return round(self._job_total_cost_unlocked(), 8)

    def clip_cost(self, clip_id: str) -> float:
        with self._lock:
            clip = self._clips.get(clip_id)
            return round(clip.total_cost_usd, 8) if clip is not None else 0.0

    def clip_summary(self, clip_id: str) -> dict[str, Any]:
        with self._lock:
            clip = self._clips.get(clip_id)
            if clip is None:
                return _ClipAccumulator(clip_id=clip_id).to_dict()
            return clip.to_dict()

    def model_summary(self, model: str) -> dict[str, Any]:
        with self._lock:
            acc = self._models.get(model)
            if acc is None:
                return _ModelAccumulator(model=model).to_dict()
            return acc.to_dict()

    def job_summary(self) -> dict[str, Any]:
        with self._lock:
            total_llm = sum(c.llm_cost_usd for c in self._clips.values())
            total_render = sum(c.render_cost_usd for c in self._clips.values())
            total_render_seconds = sum(c.render_seconds for c in self._clips.values())
            total_in = sum(c.input_tokens for c in self._clips.values())
            total_out = sum(c.output_tokens for c in self._clips.values())
            total_cached = sum(c.cached_input_tokens for c in self._clips.values())
            return {
                "job_id": self.job_id,
                "total_cost_usd": round(total_llm + total_render, 8),
                "total_llm_cost_usd": round(total_llm, 8),
                "total_render_cost_usd": round(total_render, 8),
                "total_render_seconds": round(total_render_seconds, 6),
                "total_input_tokens": total_in,
                "total_output_tokens": total_out,
                "total_cached_input_tokens": total_cached,
                "total_tokens": total_in + total_out + total_cached,
                "clip_count": len(self._clips),
                "clips": {k: v.to_dict() for k, v in sorted(self._clips.items())},
                "by_model": {k: v.to_dict() for k, v in sorted(self._models.items())},
                "budget_caps": {
                    "per_clip_budget_usd": self.per_clip_budget_usd,
                    "per_job_budget_usd": self.per_job_budget_usd,
                    "per_clip_render_seconds_cap": self.per_clip_render_seconds_cap,
                    "per_job_render_seconds_cap": self.per_job_render_seconds_cap,
                },
            }

    def reset(self) -> None:
        """Clear all recorded clip and model usage."""
        with self._lock:
            self._clips.clear()
            self._models.clear()


__all__ = [
    "BudgetExceededError",
    "CostTracker",
    "DEFAULT_FALLBACK_PRICING",
    "DEFAULT_MODEL_PRICING",
    "DEFAULT_RENDER_COST_PER_SECOND",
    "ModelPricing",
]
