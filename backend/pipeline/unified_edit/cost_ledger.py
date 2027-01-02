"""Full unit-economics & cost-per-successful-export ledger (Decision #5).

Tracks every stage of an edit job:
  - transcription
  - visual_analysis
  - planning
  - chat_revisions
  - retrieval
  - generation
  - failures_retries
  - storage
  - rendering

Distinguishes `actual_spend_usd` (e.g., $0 when using existing free/prepaid credits or
local LOQ compute) from `commercial_cost_usd` (normal market commercial rate), and
explicitly labels unknowns instead of silently reporting $0.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional

COST_SCHEMA_VERSION = "1.0"

COST_STAGES = (
    "transcription",
    "visual_analysis",
    "planning",
    "chat_revisions",
    "retrieval",
    "generation",
    "failures_retries",
    "storage",
    "rendering",
)

# Reference normal commercial pricing assumptions (USD) — labeled explicitly in reports
# so commercial projections stay transparent and auditable even during free-credit periods.
COMMERCIAL_RATE_TABLE_USD: Dict[str, Dict[str, float]] = {
    "deepseek-v4.1-flash-1214": {"input_per_1m": 0.14, "output_per_1m": 0.28},
    "claude-sonnet-5-6": {"input_per_1m": 3.00, "output_per_1m": 15.00},
    "whisper_transcription_per_min": {"per_min": 0.006},
    "local_vlm_gpu_per_sec": {"per_sec": 0.00035},
    "cpu_render_per_sec": {"per_sec": 0.00012},
    "r2_storage_per_gb_month": {"per_gb_month": 0.015},
    "ai_image_gen_per_image": {"per_image": 0.04},
}


def estimate_llm_commercial_usd(model: str, prompt_tokens: int, completion_tokens: int) -> Optional[float]:
    rates = COMMERCIAL_RATE_TABLE_USD.get(model)
    if not rates:
        return None
    cost = (prompt_tokens / 1_000_000.0) * rates["input_per_1m"] + (completion_tokens / 1_000_000.0) * rates["output_per_1m"]
    return round(cost, 6)


@dataclass
class CostEntry:
    stage: str
    provider: str
    model_or_op: str
    actual_spend_usd: Optional[float]
    commercial_cost_usd: Optional[float]
    unknown_cost: bool = False
    unknown_reason: str = ""
    success: bool = True
    is_retry: bool = False
    elapsed_sec: float = 0.0
    units: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class ExportCostLedger:
    """Cost ledger attached to a single edit session / export attempt."""

    job_id: str
    version: str = COST_SCHEMA_VERSION
    successful_exports: int = 0
    entries: List[CostEntry] = field(default_factory=list)

    def record(
        self,
        *,
        stage: str,
        provider: str,
        model_or_op: str,
        actual_spend_usd: Optional[float],
        commercial_cost_usd: Optional[float],
        unknown_reason: str = "",
        success: bool = True,
        is_retry: bool = False,
        elapsed_sec: float = 0.0,
        units: Optional[Mapping[str, Any]] = None,
    ) -> CostEntry:
        if stage not in COST_STAGES:
            raise ValueError(f"Unknown cost stage {stage!r}; expected one of {COST_STAGES}")
        unknown = (actual_spend_usd is None) or (commercial_cost_usd is None) or bool(unknown_reason)
        if unknown and not unknown_reason:
            unknown_reason = "rate_not_verified"
        entry = CostEntry(
            stage=stage,
            provider=provider,
            model_or_op=model_or_op,
            actual_spend_usd=None if actual_spend_usd is None else round(float(actual_spend_usd), 6),
            commercial_cost_usd=None if commercial_cost_usd is None else round(float(commercial_cost_usd), 6),
            unknown_cost=unknown,
            unknown_reason=unknown_reason,
            success=bool(success),
            is_retry=bool(is_retry),
            elapsed_sec=round(float(elapsed_sec), 3),
            units=dict(units or {}),
        )
        self.entries.append(entry)
        return entry

    def mark_export_succeeded(self) -> None:
        self.successful_exports += 1

    def summary(self) -> Dict[str, Any]:
        by_stage: Dict[str, Dict[str, Any]] = {}
        actual_total = 0.0
        commercial_total = 0.0
        unknown_stages: List[Dict[str, str]] = []
        failed_attempts = 0
        retries = 0

        for e in self.entries:
            bucket = by_stage.setdefault(
                e.stage,
                {"actual_spend_usd": 0.0, "commercial_cost_usd": 0.0, "calls": 0, "unknown": False},
            )
            bucket["calls"] += 1
            if e.actual_spend_usd is not None:
                bucket["actual_spend_usd"] = round(bucket["actual_spend_usd"] + e.actual_spend_usd, 6)
                actual_total += e.actual_spend_usd
            if e.commercial_cost_usd is not None:
                bucket["commercial_cost_usd"] = round(bucket["commercial_cost_usd"] + e.commercial_cost_usd, 6)
                commercial_total += e.commercial_cost_usd
            if e.unknown_cost:
                bucket["unknown"] = True
                unknown_stages.append({"stage": e.stage, "op": e.model_or_op, "reason": e.unknown_reason})
            if not e.success:
                failed_attempts += 1
            if e.is_retry:
                retries += 1

        missing_stages = [s for s in COST_STAGES if s not in by_stage]
        denom = max(1, self.successful_exports)
        return {
            "version": self.version,
            "job_id": self.job_id,
            "successful_exports": self.successful_exports,
            "actual_spend_usd": round(actual_total, 6),
            "commercial_cost_usd": round(commercial_total, 6),
            "actual_cost_per_successful_export_usd": (
                round(actual_total / denom, 6) if self.successful_exports > 0 else None
            ),
            "commercial_cost_per_successful_export_usd": (
                round(commercial_total / denom, 6) if self.successful_exports > 0 else None
            ),
            "failed_attempts": failed_attempts,
            "retries": retries,
            "by_stage": by_stage,
            "unknown_items": unknown_stages,
            "unmeasured_stages": missing_stages,
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            **self.summary(),
            "entries": [asdict(e) for e in self.entries],
        }


__all__ = [
    "COMMERCIAL_RATE_TABLE_USD",
    "COST_SCHEMA_VERSION",
    "COST_STAGES",
    "CostEntry",
    "ExportCostLedger",
    "estimate_llm_commercial_usd",
]
