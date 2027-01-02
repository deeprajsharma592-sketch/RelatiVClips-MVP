#!/usr/bin/env python3
"""Local Step 8 edit benchmark & private evidence bundling helper.

Offline-friendly Python standard-library tool for comparing baseline vs. candidate
runs across the three core RelatiV Edit workloads:
  - ``qwen`` (semantic vision / VLM analysis with GPU lock-wait vs. inference split)
  - ``render`` (compositor / FFmpeg export)
  - ``take_selection`` (narrative cut / best-take selection)

Capabilities:
  - Repeat-run median, IQR, MAD, p90, mean, min, max (warmup runs discarded).
  - Deterministic seeded bootstrap speedup confidence intervals (unpaired or paired).
  - Control noise % (from A/A control pairs, control runs, or baseline repeat runs).
  - Minimum gain gate combining minimum reduction %, noise floor multiplier, CI parity
    exclusion, and optional CPU / peak RAM regression guardrails.
  - GPU wait vs. inference breakdown aligned with
    ``backend/pipeline/unified_edit/semantic_vision.py`` ``perf_telemetry`` fields,
    separating cold Ollama load, unaccounted wall overhead, and cache hits.
  - CPU time vs. peak RAM comparisons using per-child ``os.wait4`` rusage (macOS
    bytes vs. Linux KiB normalized explicitly) or honestly labeled ``tracemalloc``
    for in-process callables.
  - Isolated input copies (SHA-256 verified before and after; originals untouched).
  - Private evidence bundles (``0o700`` dirs / ``0o600`` files) containing results,
    timestamped preview/export frames, test artifacts, decision notes (with blank
    human-rubric placeholders), and SHA-256 checksums, with secret-hygiene checks
    and refusal to write into unignored git worktree paths by default.

No live models, network calls, or secrets are used by this script.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform as platform_mod
import random
import re
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

EVIDENCE_SCHEMA_VERSION = "1.0"
KNOWN_STAGES: Tuple[str, ...] = ("qwen", "render", "take_selection")
DEFAULT_BOOTSTRAP_ITERS = 2000
DEFAULT_CONFIDENCE_LEVEL = 0.95
DEFAULT_MIN_GAIN_PCT = 5.0
DEFAULT_NOISE_MULTIPLIER = 2.0
DEFAULT_COLD_LOAD_THRESHOLD_MS = 500.0
DEFAULT_LOW_SAMPLE_THRESHOLD = 5
DEFAULT_ALLOWED_FRAME_EXTS: Tuple[str, ...] = (".png", ".jpg", ".jpeg", ".webp")
MAX_ARTIFACT_BYTES = 50 * 1024 * 1024  # 50 MiB guardrail per copied artifact/frame

FORBIDDEN_SECRET_EXACT_NAMES = frozenset(
    {
        ".env",
        ".env.server",
        ".env.local",
        ".env.production",
        ".env.staging",
        ".envnanano",
        ".residential_token",
        "cookies.txt",
        "youtube_cookies_working.txt",
        "id_rsa",
        "id_ed25519",
        "id_ecdsa",
        "credentials.json",
    }
)
FORBIDDEN_SECRET_GLOB_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"^\.env(\..+)?$", re.IGNORECASE),
    re.compile(r"^cookies\.txt(\..+)?$", re.IGNORECASE),
    re.compile(r"^cookies\.import\.txt.*$", re.IGNORECASE),
    re.compile(r".*\.playwright-auth\.json$", re.IGNORECASE),
    re.compile(r".*\.(pem|key|p12|pfx)$", re.IGNORECASE),
)
SECRET_CONTENT_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("private_key_block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-+/=]{20,}")),
    ("openai_or_api_sk_key", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("jwt_like_token", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    (
        "secret_assignment",
        re.compile(
            r"(?i)\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|secret[_-]?key)\s*[:=]\s*['\"]?[A-Za-z0-9._\-+/=]{12,}"
        ),
    ),
)

_SAFE_SLUG_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _round_opt(value: Optional[float], digits: int = 3) -> Optional[float]:
    if value is None or not math.isfinite(value):
        return None
    return round(float(value), digits)


def _as_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _as_int(value: Any, default: int = 0) -> int:
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Section 1: Statistics (median, dispersion, bootstrap CI, noise, min gain)
# ---------------------------------------------------------------------------


def percentile(values: Sequence[float], q: float) -> Optional[float]:
    """Compute linear-interpolated percentile for ``q`` in ``[0.0, 100.0]``."""
    clean = sorted(float(v) for v in values if math.isfinite(float(v)))
    if not clean:
        return None
    if q <= 0.0:
        return clean[0]
    if q >= 100.0:
        return clean[-1]
    pos = (len(clean) - 1) * (q / 100.0)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return clean[lo]
    weight = pos - lo
    return clean[lo] * (1.0 - weight) + clean[hi] * weight


def summarize_series(values: Sequence[Optional[float]]) -> Dict[str, Any]:
    """Return robust summary statistics for a numeric series without fabricating zeros."""
    clean = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    n = len(clean)
    if n == 0:
        return {
            "n": 0,
            "median": None,
            "mean": None,
            "min": None,
            "max": None,
            "p25": None,
            "p75": None,
            "p90": None,
            "iqr": None,
            "stdev": None,
            "mad": None,
        }
    med = float(statistics.median(clean))
    mean = float(statistics.fmean(clean))
    p25 = percentile(clean, 25.0)
    p75 = percentile(clean, 75.0)
    p90 = percentile(clean, 90.0)
    iqr = (p75 - p25) if (p25 is not None and p75 is not None) else None
    stdev = float(statistics.stdev(clean)) if n >= 2 else None
    mad = float(statistics.median([abs(v - med) for v in clean])) if n >= 2 else None
    return {
        "n": n,
        "median": _round_opt(med, 3),
        "mean": _round_opt(mean, 3),
        "min": _round_opt(min(clean), 3),
        "max": _round_opt(max(clean), 3),
        "p25": _round_opt(p25, 3),
        "p75": _round_opt(p75, 3),
        "p90": _round_opt(p90, 3),
        "iqr": _round_opt(iqr, 3),
        "stdev": _round_opt(stdev, 3),
        "mad": _round_opt(mad, 3),
    }


def compute_control_noise(
    baseline: Sequence[Optional[float]],
    *,
    control: Optional[Sequence[Optional[float]]] = None,
    control_a: Optional[Sequence[Optional[float]]] = None,
    control_b: Optional[Sequence[Optional[float]]] = None,
) -> Dict[str, Any]:
    """Estimate relative control noise % from A/A pairs, control runs, or baseline repeats.

    Uses robust scaled MAD (``1.4826 * MAD / median * 100``) and reports CV %, IQR %,
    range %, and (when explicit ``control_a``/``control_b`` runs exist) the A/A median
    drift %. The returned ``noise_pct`` is the conservative max of robust repeat noise
    and observed A/A drift.
    """
    def _clean(seq: Optional[Sequence[Optional[float]]]) -> List[float]:
        if not seq:
            return []
        return [float(v) for v in seq if v is not None and math.isfinite(float(v))]

    ca = _clean(control_a)
    cb = _clean(control_b)
    ctrl = _clean(control)
    base = _clean(baseline)

    def _dispersion(samples: List[float]) -> Dict[str, Optional[float]]:
        if len(samples) < 2:
            return {
                "mad_pct": None,
                "cv_pct": None,
                "iqr_pct": None,
                "range_pct": None,
            }
        stats = summarize_series(samples)
        med = stats["median"]
        mean = stats["mean"]
        if med is None or med <= 0.0:
            mad_pct = None
            iqr_pct = None
            range_pct = None
        else:
            mad = stats["mad"] or 0.0
            iqr = stats["iqr"] or 0.0
            span = (stats["max"] or 0.0) - (stats["min"] or 0.0)
            mad_pct = (1.4826 * mad / med) * 100.0
            iqr_pct = (iqr / med) * 100.0
            range_pct = (span / med) * 100.0
        cv_pct = ((stats["stdev"] or 0.0) / abs(mean) * 100.0) if (mean and mean != 0.0) else None
        return {
            "mad_pct": _round_opt(mad_pct, 3),
            "cv_pct": _round_opt(cv_pct, 3),
            "iqr_pct": _round_opt(iqr_pct, 3),
            "range_pct": _round_opt(range_pct, 3),
        }

    aa_delta_pct: Optional[float] = None
    source = "unavailable"
    reference_samples: List[float] = []
    if ca and cb:
        source = "aa_control"
        reference_samples = ca + cb
        med_a = float(statistics.median(ca))
        med_b = float(statistics.median(cb))
        if med_a > 0.0:
            aa_delta_pct = abs(med_b - med_a) / med_a * 100.0
        # Compute dispersion within the larger arm when both have repeats; otherwise pooled.
        disp_a = _dispersion(ca)
        disp_b = _dispersion(cb)
        arm_mad_pcts = [d["mad_pct"] for d in (disp_a, disp_b) if d["mad_pct"] is not None]
        disp = _dispersion(reference_samples)
        if arm_mad_pcts:
            disp["mad_pct"] = _round_opt(max(arm_mad_pcts), 3)
    elif len(ctrl) >= 2:
        source = "control_runs"
        reference_samples = ctrl
        disp = _dispersion(reference_samples)
    elif len(base) >= 2:
        source = "baseline_repeat_runs"
        reference_samples = base
        disp = _dispersion(reference_samples)
    else:
        return {
            "source": "unavailable",
            "status": "insufficient_samples",
            "sample_count": len(ca) + len(cb) if (ca or cb) else len(ctrl) or len(base),
            "noise_pct": None,
            "mad_pct": None,
            "cv_pct": None,
            "iqr_pct": None,
            "range_pct": None,
            "aa_delta_pct": _round_opt(aa_delta_pct, 3),
        }

    candidates = [x for x in (disp["mad_pct"], aa_delta_pct) if x is not None]
    noise_pct = max(candidates) if candidates else None
    if noise_pct is None:
        return {
            "source": source,
            "status": "invalid_median",
            "sample_count": len(reference_samples),
            "noise_pct": None,
            "mad_pct": disp["mad_pct"],
            "cv_pct": disp["cv_pct"],
            "iqr_pct": disp["iqr_pct"],
            "range_pct": disp["range_pct"],
            "aa_delta_pct": _round_opt(aa_delta_pct, 3),
        }
    return {
        "source": source,
        "status": "ok",
        "sample_count": len(reference_samples),
        "noise_pct": _round_opt(noise_pct, 3),
        "mad_pct": disp["mad_pct"],
        "cv_pct": disp["cv_pct"],
        "iqr_pct": disp["iqr_pct"],
        "range_pct": disp["range_pct"],
        "aa_delta_pct": _round_opt(aa_delta_pct, 3),
    }


def bootstrap_speedup_ci(
    baseline: Sequence[Optional[float]],
    candidate: Sequence[Optional[float]],
    *,
    iterations: int = DEFAULT_BOOTSTRAP_ITERS,
    confidence_level: float = DEFAULT_CONFIDENCE_LEVEL,
    seed: int = 42,
    paired: bool = False,
) -> Dict[str, Any]:
    """Compute a seeded percentile bootstrap CI for ``median(baseline) / median(candidate)``.

    Values ``> 1.0`` indicate the candidate is faster (lower metric value).
    Also reports ``reduction_pct = (median(b) - median(c)) / median(b) * 100`` and its CI.
    """
    if iterations < 1:
        raise ValueError("iterations must be >= 1")
    if not (0.0 < confidence_level < 1.0):
        raise ValueError("confidence_level must be strictly between 0 and 1")

    if paired:
        if len(baseline) != len(candidate):
            raise ValueError(
                f"Paired bootstrap requires equal sample counts ({len(baseline)} vs {len(candidate)})"
            )
        pairs = [
            (float(b), float(c))
            for b, c in zip(baseline, candidate)
            if b is not None and c is not None and math.isfinite(float(b)) and math.isfinite(float(c))
        ]
        b_clean = [p[0] for p in pairs]
        c_clean = [p[1] for p in pairs]
    else:
        b_clean = [float(v) for v in baseline if v is not None and math.isfinite(float(v))]
        c_clean = [float(v) for v in candidate if v is not None and math.isfinite(float(v))]

    n_b = len(b_clean)
    n_c = len(c_clean)
    if n_b == 0 or n_c == 0:
        return {
            "status": "insufficient_samples",
            "paired": paired,
            "seed": seed,
            "iterations": iterations,
            "valid_resamples": 0,
            "confidence_level": confidence_level,
            "n_baseline": n_b,
            "n_candidate": n_c,
            "low_sample_warning": True,
            "baseline_median": None,
            "candidate_median": None,
            "speedup_ratio": None,
            "speedup_ci_low": None,
            "speedup_ci_high": None,
            "reduction_pct": None,
            "reduction_ci_low_pct": None,
            "reduction_ci_high_pct": None,
            "ci_direction": "inconclusive",
        }

    base_med = float(statistics.median(b_clean))
    cand_med = float(statistics.median(c_clean))
    if base_med <= 0.0 or cand_med <= 0.0:
        return {
            "status": "non_positive_median",
            "paired": paired,
            "seed": seed,
            "iterations": iterations,
            "valid_resamples": 0,
            "confidence_level": confidence_level,
            "n_baseline": n_b,
            "n_candidate": n_c,
            "low_sample_warning": min(n_b, n_c) < DEFAULT_LOW_SAMPLE_THRESHOLD,
            "baseline_median": _round_opt(base_med, 3),
            "candidate_median": _round_opt(cand_med, 3),
            "speedup_ratio": None,
            "speedup_ci_low": None,
            "speedup_ci_high": None,
            "reduction_pct": None,
            "reduction_ci_low_pct": None,
            "reduction_ci_high_pct": None,
            "ci_direction": "inconclusive",
        }

    speedup_obs = base_med / cand_med
    reduction_obs = (base_med - cand_med) / base_med * 100.0
    rng = random.Random(seed)
    boot_ratios: List[float] = []
    boot_reductions: List[float] = []

    if paired:
        n_pairs = n_b
        for _ in range(iterations):
            idxs = [rng.randrange(n_pairs) for _ in range(n_pairs)]
            mb = float(statistics.median([b_clean[i] for i in idxs]))
            mc = float(statistics.median([c_clean[i] for i in idxs]))
            if mb > 0.0 and mc > 0.0:
                boot_ratios.append(mb / mc)
                boot_reductions.append((mb - mc) / mb * 100.0)
    else:
        for _ in range(iterations):
            mb = float(statistics.median(rng.choices(b_clean, k=n_b)))
            mc = float(statistics.median(rng.choices(c_clean, k=n_c)))
            if mb > 0.0 and mc > 0.0:
                boot_ratios.append(mb / mc)
                boot_reductions.append((mb - mc) / mb * 100.0)

    if not boot_ratios:
        return {
            "status": "degenerate_resamples",
            "paired": paired,
            "seed": seed,
            "iterations": iterations,
            "valid_resamples": 0,
            "confidence_level": confidence_level,
            "n_baseline": n_b,
            "n_candidate": n_c,
            "low_sample_warning": min(n_b, n_c) < DEFAULT_LOW_SAMPLE_THRESHOLD,
            "baseline_median": _round_opt(base_med, 3),
            "candidate_median": _round_opt(cand_med, 3),
            "speedup_ratio": _round_opt(speedup_obs, 4),
            "speedup_ci_low": None,
            "speedup_ci_high": None,
            "reduction_pct": _round_opt(reduction_obs, 3),
            "reduction_ci_low_pct": None,
            "reduction_ci_high_pct": None,
            "ci_direction": "inconclusive",
        }

    alpha_half = (1.0 - confidence_level) * 50.0
    ratio_lo = percentile(boot_ratios, alpha_half)
    ratio_hi = percentile(boot_ratios, 100.0 - alpha_half)
    red_lo = percentile(boot_reductions, alpha_half)
    red_hi = percentile(boot_reductions, 100.0 - alpha_half)

    if ratio_lo is not None and ratio_lo > 1.0:
        ci_direction = "faster"
    elif ratio_hi is not None and ratio_hi < 1.0:
        ci_direction = "slower"
    else:
        ci_direction = "inconclusive"

    return {
        "status": "ok",
        "paired": paired,
        "seed": seed,
        "iterations": iterations,
        "valid_resamples": len(boot_ratios),
        "confidence_level": confidence_level,
        "n_baseline": n_b,
        "n_candidate": n_c,
        "low_sample_warning": min(n_b, n_c) < DEFAULT_LOW_SAMPLE_THRESHOLD,
        "baseline_median": _round_opt(base_med, 3),
        "candidate_median": _round_opt(cand_med, 3),
        "speedup_ratio": _round_opt(speedup_obs, 4),
        "speedup_ci_low": _round_opt(ratio_lo, 4),
        "speedup_ci_high": _round_opt(ratio_hi, 4),
        "reduction_pct": _round_opt(reduction_obs, 3),
        "reduction_ci_low_pct": _round_opt(red_lo, 3),
        "reduction_ci_high_pct": _round_opt(red_hi, 3),
        "ci_direction": ci_direction,
    }


def evaluate_comparison(
    baseline: Sequence[Optional[float]],
    candidate: Sequence[Optional[float]],
    *,
    control: Optional[Sequence[Optional[float]]] = None,
    control_a: Optional[Sequence[Optional[float]]] = None,
    control_b: Optional[Sequence[Optional[float]]] = None,
    min_gain_pct: float = DEFAULT_MIN_GAIN_PCT,
    noise_multiplier: float = DEFAULT_NOISE_MULTIPLIER,
    bootstrap_iters: int = DEFAULT_BOOTSTRAP_ITERS,
    confidence_level: float = DEFAULT_CONFIDENCE_LEVEL,
    seed: int = 42,
    paired: bool = False,
) -> Dict[str, Any]:
    """Compare baseline vs. candidate with median, bootstrap CI, noise %, and min-gain verdict."""
    base_stats = summarize_series(baseline)
    cand_stats = summarize_series(candidate)
    noise = compute_control_noise(
        baseline, control=control, control_a=control_a, control_b=control_b
    )
    boot = bootstrap_speedup_ci(
        baseline,
        candidate,
        iterations=bootstrap_iters,
        confidence_level=confidence_level,
        seed=seed,
        paired=paired,
    )

    noise_pct = noise["noise_pct"]
    noise_floor_pct = (
        noise_multiplier * noise_pct if noise_pct is not None else None
    )
    effective_min_gain_pct = (
        max(float(min_gain_pct), noise_floor_pct)
        if noise_floor_pct is not None
        else float(min_gain_pct)
    )
    reduction_pct = boot["reduction_pct"]
    ci_direction = boot["ci_direction"]

    meets_ci_min_gain = (
        boot["reduction_ci_low_pct"] is not None
        and boot["reduction_ci_low_pct"] >= min_gain_pct
    )

    if boot["status"] != "ok" or reduction_pct is None:
        verdict = "insufficient_data"
        reason = f"Bootstrap comparison unavailable ({boot['status']})."
    elif ci_direction == "slower":
        verdict = "regression"
        reason = (
            f"Candidate slower: speedup {boot['speedup_ratio']}x "
            f"(CI [{boot['speedup_ci_low']}, {boot['speedup_ci_high']}] excludes 1.0 below)."
        )
    elif noise_pct is not None and abs(reduction_pct) < noise_pct:
        verdict = "within_noise"
        reason = (
            f"Observed shift {reduction_pct:+.2f}% is smaller than control noise "
            f"{noise_pct:.2f}% ({noise['source']})."
        )
    elif ci_direction == "faster" and reduction_pct >= effective_min_gain_pct:
        verdict = "improved"
        reason = (
            f"Reduction {reduction_pct:.2f}% meets effective minimum gain "
            f"{effective_min_gain_pct:.2f}% (min {min_gain_pct:.2f}%, "
            f"noise floor {noise_floor_pct:.2f}%) and CI excludes 1.0."
            if noise_floor_pct is not None
            else f"Reduction {reduction_pct:.2f}% meets minimum gain "
            f"{effective_min_gain_pct:.2f}% and CI excludes 1.0 (control noise unavailable)."
        )
    elif ci_direction == "inconclusive" and reduction_pct < effective_min_gain_pct:
        verdict = "within_noise" if noise_pct is not None else "below_min_gain"
        reason = (
            f"CI [{boot['speedup_ci_low']}, {boot['speedup_ci_high']}] crosses 1.0 "
            f"and reduction {reduction_pct:+.2f}% is below effective minimum gain "
            f"{effective_min_gain_pct:.2f}%."
        )
    elif ci_direction == "inconclusive":
        verdict = "within_noise"
        reason = (
            f"Reduction {reduction_pct:+.2f}% clears point threshold "
            f"{effective_min_gain_pct:.2f}%, but CI "
            f"[{boot['speedup_ci_low']}, {boot['speedup_ci_high']}] still crosses 1.0."
        )
    else:
        verdict = "below_min_gain"
        reason = (
            f"CI excludes 1.0, but reduction {reduction_pct:.2f}% is below effective "
            f"minimum gain {effective_min_gain_pct:.2f}%."
        )

    return {
        "baseline": base_stats,
        "candidate": cand_stats,
        "control_noise": noise,
        "bootstrap": boot,
        "min_gain_pct": _round_opt(float(min_gain_pct), 3),
        "noise_multiplier": _round_opt(float(noise_multiplier), 3),
        "noise_floor_pct": _round_opt(noise_floor_pct, 3),
        "effective_min_gain_pct": _round_opt(effective_min_gain_pct, 3),
        "meets_ci_lower_bound_min_gain": bool(meets_ci_min_gain),
        "verdict": verdict,
        "reason": reason,
    }


# ---------------------------------------------------------------------------
# Section 2: Telemetry normalization, GPU wait vs inference, CPU vs peak RAM
# ---------------------------------------------------------------------------


def _extract_gpu_telemetry(raw: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Extract GPU wait vs. inference telemetry using ``semantic_vision.py`` keys."""
    perf = raw.get("perf_telemetry")
    perf_map: Mapping[str, Any] = perf if isinstance(perf, Mapping) else {}

    def _pick(*keys: str) -> Optional[float]:
        for src in (perf_map, raw):
            for k in keys:
                if k in src and src[k] is not None:
                    val = _as_float(src[k])
                    if val is not None:
                        return val
        return None

    wait_ms = _pick("lock_wait_ms_total", "gpu_wait_ms", "lock_wait_ms")
    inf_ms = _pick("inference_ms_total", "inference_ms")
    load_ms = _pick("load_ms_total", "load_ms")
    cache_hit = bool(perf_map.get("cache_hit", raw.get("cache_hit", False)))

    has_any = (
        wait_ms is not None
        or inf_ms is not None
        or load_ms is not None
        or "cache_hit" in perf_map
        or "cache_hit" in raw
    )
    if not has_any:
        return None

    wall_ms = _as_float(raw.get("wall_ms"))
    if wall_ms is None:
        wall_sec = _as_float(raw.get("wall_sec"))
        if wall_sec is not None:
            wall_ms = wall_sec * 1000.0

    thread_wait_ms = _pick("thread_lock_wait_ms_total", "thread_lock_wait_ms")
    file_wait_ms = _pick("file_lock_wait_ms_total", "file_lock_wait_ms")
    lock_hold_ms = _pick("lock_hold_ms_total", "lock_hold_ms")
    prompt_eval_ms = _pick("prompt_eval_ms_total", "prompt_eval_ms")
    eval_ms = _pick("eval_ms_total", "eval_ms")

    wait_v = wait_ms if wait_ms is not None else 0.0
    inf_v = inf_ms if inf_ms is not None else 0.0
    load_v = load_ms if load_ms is not None else 0.0

    gpu_total_ms = (wait_v + inf_v) if (wait_ms is not None or inf_ms is not None) else None
    wait_share_pct = (
        (wait_v / gpu_total_ms * 100.0)
        if (gpu_total_ms is not None and gpu_total_ms > 0.0)
        else None
    )
    inf_share_pct = (
        (inf_v / gpu_total_ms * 100.0)
        if (gpu_total_ms is not None and gpu_total_ms > 0.0)
        else None
    )
    http_minus_load_ms = max(0.0, inf_v - load_v) if inf_ms is not None else None
    unaccounted_wall_ms = (
        max(0.0, wall_ms - gpu_total_ms)
        if (wall_ms is not None and gpu_total_ms is not None)
        else None
    )
    wait_to_inf_ratio = (wait_v / inf_v) if (wait_ms is not None and inf_ms is not None and inf_v > 0.0) else None

    explicit_resident = perf_map.get("model_resident", raw.get("model_resident"))
    if explicit_resident is False:
        cold_load = True
    elif load_ms is not None:
        cold_load = load_v >= DEFAULT_COLD_LOAD_THRESHOLD_MS
    else:
        cold_load = False

    return {
        "cache_hit": cache_hit,
        "gpu_wait_ms": _round_opt(wait_ms, 3),
        "thread_lock_wait_ms": _round_opt(thread_wait_ms, 3),
        "file_lock_wait_ms": _round_opt(file_wait_ms, 3),
        "lock_hold_ms": _round_opt(lock_hold_ms, 3),
        "inference_ms": _round_opt(inf_ms, 3),
        "load_ms": _round_opt(load_ms, 3),
        "http_minus_load_ms": _round_opt(http_minus_load_ms, 3),
        "prompt_eval_ms": _round_opt(prompt_eval_ms, 3),
        "eval_ms": _round_opt(eval_ms, 3),
        "gpu_total_ms": _round_opt(gpu_total_ms, 3),
        "wait_share_pct": _round_opt(wait_share_pct, 2),
        "inference_share_pct": _round_opt(inf_share_pct, 2),
        "wait_to_inference_ratio": _round_opt(wait_to_inf_ratio, 4),
        "unaccounted_wall_ms": _round_opt(unaccounted_wall_ms, 3),
        "cold_load": cold_load,
        "contention_events": _as_int(perf_map.get("contention_events", raw.get("contention_events", 0))),
        "lock_timeouts": _as_int(perf_map.get("lock_timeouts", raw.get("lock_timeouts", 0))),
        "inference_timeouts": _as_int(perf_map.get("inference_timeouts", raw.get("inference_timeouts", 0))),
        "deadline_timeouts": _as_int(perf_map.get("deadline_timeouts", raw.get("deadline_timeouts", 0))),
        "retry_count": _as_int(perf_map.get("retry_count", raw.get("retry_count", 0))),
        "degraded": bool(perf_map.get("degraded", raw.get("degraded", False))),
        "degraded_reason": str(perf_map.get("degraded_reason", raw.get("degraded_reason", "")) or ""),
    }


def normalize_run(raw: Mapping[str, Any], *, index: int = 0) -> Dict[str, Any]:
    """Normalize a single benchmark run record across wall, CPU, peak RAM, and GPU fields."""
    wall_ms = _as_float(raw.get("wall_ms"))
    if wall_ms is None:
        wall_sec = _as_float(raw.get("wall_sec"))
        if wall_sec is not None:
            wall_ms = wall_sec * 1000.0

    cpu_user_ms = _as_float(raw.get("cpu_user_ms"))
    cpu_system_ms = _as_float(raw.get("cpu_system_ms"))
    cpu_total_ms = _as_float(raw.get("cpu_total_ms"))
    if cpu_total_ms is None and (cpu_user_ms is not None or cpu_system_ms is not None):
        cpu_total_ms = (cpu_user_ms or 0.0) + (cpu_system_ms or 0.0)
    cpu_util_pct = (
        (cpu_total_ms / wall_ms * 100.0)
        if (cpu_total_ms is not None and wall_ms is not None and wall_ms > 0.0)
        else None
    )

    peak_rss_bytes = _as_float(raw.get("peak_rss_bytes"))
    if peak_rss_bytes is None:
        peak_rss_mib = _as_float(raw.get("peak_rss_mib"))
        if peak_rss_mib is None:
            peak_rss_mib = _as_float(raw.get("peak_rss_mb"))
        if peak_rss_mib is not None:
            peak_rss_bytes = peak_rss_mib * 1024.0 * 1024.0
    peak_rss_mib_out = (peak_rss_bytes / (1024.0 * 1024.0)) if peak_rss_bytes is not None else None
    peak_ram_source = str(
        raw.get("peak_ram_source") or ("reported" if peak_rss_bytes is not None else "unavailable")
    )

    return {
        "run_id": str(raw.get("run_id") or f"run_{index + 1}"),
        "ok": bool(raw.get("ok", True)),
        "exit_code": raw.get("exit_code"),
        "wall_ms": _round_opt(wall_ms, 3),
        "cpu_user_ms": _round_opt(cpu_user_ms, 3),
        "cpu_system_ms": _round_opt(cpu_system_ms, 3),
        "cpu_total_ms": _round_opt(cpu_total_ms, 3),
        "cpu_utilization_pct": _round_opt(cpu_util_pct, 2),
        "peak_rss_bytes": int(round(peak_rss_bytes)) if peak_rss_bytes is not None else None,
        "peak_rss_mib": _round_opt(peak_rss_mib_out, 3),
        "peak_ram_source": peak_ram_source,
        "gpu": _extract_gpu_telemetry(raw),
        "notes": str(raw.get("notes") or ""),
    }


def summarize_gpu_arm(runs: Sequence[Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
    """Summarize GPU wait vs. inference telemetry for one arm (baseline or candidate)."""
    gpu_rows = [r["gpu"] for r in runs if isinstance(r.get("gpu"), Mapping)]
    if not gpu_rows:
        return None
    cache_hits = [g for g in gpu_rows if g.get("cache_hit")]
    uncached = [g for g in gpu_rows if not g.get("cache_hit")]
    target = uncached if uncached else gpu_rows
    return {
        "total_runs": len(gpu_rows),
        "uncached_runs": len(uncached),
        "cache_hit_runs": len(cache_hits),
        "all_cache_hit": len(uncached) == 0 and len(cache_hits) > 0,
        "cold_load_count": sum(1 for g in target if g.get("cold_load")),
        "contention_events_total": sum(int(g.get("contention_events") or 0) for g in target),
        "lock_timeouts_total": sum(int(g.get("lock_timeouts") or 0) for g in target),
        "inference_timeouts_total": sum(int(g.get("inference_timeouts") or 0) for g in target),
        "deadline_timeouts_total": sum(int(g.get("deadline_timeouts") or 0) for g in target),
        "retry_count_total": sum(int(g.get("retry_count") or 0) for g in target),
        "degraded_count": sum(1 for g in target if g.get("degraded")),
        "gpu_wait_ms": summarize_series([g.get("gpu_wait_ms") for g in target]),
        "inference_ms": summarize_series([g.get("inference_ms") for g in target]),
        "load_ms": summarize_series([g.get("load_ms") for g in target]),
        "http_minus_load_ms": summarize_series([g.get("http_minus_load_ms") for g in target]),
        "unaccounted_wall_ms": summarize_series([g.get("unaccounted_wall_ms") for g in target]),
        "wait_share_pct": summarize_series([g.get("wait_share_pct") for g in target]),
        "inference_share_pct": summarize_series([g.get("inference_share_pct") for g in target]),
        "wait_to_inference_ratio": summarize_series([g.get("wait_to_inference_ratio") for g in target]),
    }


def _compare_gpu(
    base_runs: Sequence[Mapping[str, Any]],
    cand_runs: Sequence[Mapping[str, Any]],
    *,
    bootstrap_iters: int,
    confidence_level: float,
    seed: int,
    paired: bool,
) -> Optional[Dict[str, Any]]:
    base_arm = summarize_gpu_arm(base_runs)
    cand_arm = summarize_gpu_arm(cand_runs)
    if base_arm is None and cand_arm is None:
        return None

    base_has_cache = bool(base_arm and base_arm["cache_hit_runs"] > 0)
    cand_has_cache = bool(cand_arm and cand_arm["cache_hit_runs"] > 0)
    base_has_uncached = bool(base_arm and base_arm["uncached_runs"] > 0)
    cand_has_uncached = bool(cand_arm and cand_arm["uncached_runs"] > 0)

    mixed_cache_warning = (
        (base_has_cache and base_has_uncached)
        or (cand_has_cache and cand_has_uncached)
        or (base_has_cache != cand_has_cache)
    )

    def _uncached_vals(runs: Sequence[Mapping[str, Any]], key: str) -> List[Optional[float]]:
        rows = [
            r["gpu"]
            for r in runs
            if isinstance(r.get("gpu"), Mapping) and not r["gpu"].get("cache_hit")
        ]
        return [g.get(key) for g in rows]

    wait_vals_b = _uncached_vals(base_runs, "gpu_wait_ms")
    wait_vals_c = _uncached_vals(cand_runs, "gpu_wait_ms")
    inf_vals_b = _uncached_vals(base_runs, "inference_ms")
    inf_vals_c = _uncached_vals(cand_runs, "inference_ms")
    http_nl_b = _uncached_vals(base_runs, "http_minus_load_ms")
    http_nl_c = _uncached_vals(cand_runs, "http_minus_load_ms")

    use_paired_wait = paired and len(wait_vals_b) == len(wait_vals_c)
    use_paired_inf = paired and len(inf_vals_b) == len(inf_vals_c)
    use_paired_nl = paired and len(http_nl_b) == len(http_nl_c)

    wait_cmp = bootstrap_speedup_ci(
        wait_vals_b, wait_vals_c,
        iterations=bootstrap_iters, confidence_level=confidence_level,
        seed=seed + 11, paired=use_paired_wait,
    )
    inf_cmp = bootstrap_speedup_ci(
        inf_vals_b, inf_vals_c,
        iterations=bootstrap_iters, confidence_level=confidence_level,
        seed=seed + 17, paired=use_paired_inf,
    )
    http_nl_cmp = bootstrap_speedup_ci(
        http_nl_b, http_nl_c,
        iterations=bootstrap_iters, confidence_level=confidence_level,
        seed=seed + 23, paired=use_paired_nl,
    )

    wait_med_b = base_arm["gpu_wait_ms"]["median"] if base_arm else None
    wait_med_c = cand_arm["gpu_wait_ms"]["median"] if cand_arm else None
    inf_med_b = base_arm["inference_ms"]["median"] if base_arm else None
    inf_med_c = cand_arm["inference_ms"]["median"] if cand_arm else None
    wait_share_b = base_arm["wait_share_pct"]["median"] if base_arm else None
    wait_share_c = cand_arm["wait_share_pct"]["median"] if cand_arm else None

    if mixed_cache_warning:
        dominant_driver = "mixed_cache_review_required"
    elif base_arm and cand_arm and base_arm["all_cache_hit"] and cand_arm["all_cache_hit"]:
        dominant_driver = "cache_hit_only"
    elif (
        wait_med_b is not None
        and wait_med_c is not None
        and inf_med_b is not None
        and inf_med_c is not None
    ):
        wait_delta = wait_med_b - wait_med_c
        inf_delta = inf_med_b - inf_med_c
        if abs(wait_delta) > abs(inf_delta) * 1.5 and (wait_share_b or 0.0) >= 25.0:
            dominant_driver = "gpu_lock_wait_driven"
        elif abs(inf_delta) > abs(wait_delta) * 1.5:
            dominant_driver = "inference_driven"
        else:
            dominant_driver = "balanced_or_unchanged"
    else:
        dominant_driver = "insufficient_gpu_telemetry"

    return {
        "baseline": base_arm,
        "candidate": cand_arm,
        "mixed_cache_hit_warning": mixed_cache_warning,
        "dominant_driver": dominant_driver,
        "wait_share_delta_pp": (
            _round_opt(wait_share_c - wait_share_b, 2)
            if (wait_share_b is not None and wait_share_c is not None)
            else None
        ),
        "gpu_wait_bootstrap": wait_cmp,
        "inference_bootstrap": inf_cmp,
        "http_minus_load_bootstrap": http_nl_cmp,
    }


def _classify_compute_bound(cpu_util_median: Optional[float]) -> str:
    if cpu_util_median is None:
        return "unknown"
    if cpu_util_median >= 70.0:
        return "cpu_bound"
    if cpu_util_median <= 35.0:
        return "wait_or_io_bound"
    return "mixed"


def _compare_cpu_ram(
    base_runs: Sequence[Mapping[str, Any]],
    cand_runs: Sequence[Mapping[str, Any]],
    *,
    wall_verdict: str,
    bootstrap_iters: int,
    confidence_level: float,
    seed: int,
    paired: bool,
    max_peak_ram_increase_pct: Optional[float] = None,
    max_cpu_increase_pct: Optional[float] = None,
) -> Dict[str, Any]:
    cpu_b = [r.get("cpu_total_ms") for r in base_runs]
    cpu_c = [r.get("cpu_total_ms") for r in cand_runs]
    ram_b = [r.get("peak_rss_mib") for r in base_runs]
    ram_c = [r.get("peak_rss_mib") for r in cand_runs]
    util_b = [r.get("cpu_utilization_pct") for r in base_runs]
    util_c = [r.get("cpu_utilization_pct") for r in cand_runs]

    cpu_stats_b = summarize_series(cpu_b)
    cpu_stats_c = summarize_series(cpu_c)
    ram_stats_b = summarize_series(ram_b)
    ram_stats_c = summarize_series(ram_c)
    util_stats_b = summarize_series(util_b)
    util_stats_c = summarize_series(util_c)

    cpu_boot = bootstrap_speedup_ci(
        cpu_b, cpu_c,
        iterations=bootstrap_iters, confidence_level=confidence_level,
        seed=seed + 31, paired=paired and len(cpu_b) == len(cpu_c),
    )
    ram_boot = bootstrap_speedup_ci(
        ram_b, ram_c,
        iterations=bootstrap_iters, confidence_level=confidence_level,
        seed=seed + 37, paired=paired and len(ram_b) == len(ram_c),
    )

    def _delta_pct(b_med: Optional[float], c_med: Optional[float]) -> Optional[float]:
        if b_med is None or c_med is None or b_med <= 0.0:
            return None
        return (c_med - b_med) / b_med * 100.0

    cpu_delta_pct = _delta_pct(cpu_stats_b["median"], cpu_stats_c["median"])
    ram_delta_pct = _delta_pct(ram_stats_b["median"], ram_stats_c["median"])
    ram_delta_mib = (
        ram_stats_c["median"] - ram_stats_b["median"]
        if (ram_stats_b["median"] is not None and ram_stats_c["median"] is not None)
        else None
    )

    guardrail_failures: List[str] = []
    if (
        max_peak_ram_increase_pct is not None
        and ram_delta_pct is not None
        and ram_delta_pct > max_peak_ram_increase_pct
    ):
        guardrail_failures.append(
            f"ram_guardrail_exceeded: peak RAM +{ram_delta_pct:.2f}% > max +{max_peak_ram_increase_pct:.2f}%"
        )
    if (
        max_cpu_increase_pct is not None
        and cpu_delta_pct is not None
        and cpu_delta_pct > max_cpu_increase_pct
    ):
        guardrail_failures.append(
            f"cpu_guardrail_exceeded: CPU time +{cpu_delta_pct:.2f}% > max +{max_cpu_increase_pct:.2f}%"
        )

    if wall_verdict == "insufficient_data" or ram_stats_b["median"] is None or ram_stats_c["median"] is None:
        tradeoff = "insufficient_data"
    elif wall_verdict == "improved":
        if ram_delta_pct is not None and ram_delta_pct <= -5.0:
            tradeoff = "faster_less_ram"
        elif ram_delta_pct is not None and ram_delta_pct >= 5.0:
            tradeoff = "faster_more_ram"
        else:
            tradeoff = "faster_same_ram"
    elif wall_verdict == "regression":
        if ram_delta_pct is not None and ram_delta_pct <= -5.0:
            tradeoff = "slower_less_ram"
        else:
            tradeoff = "regression"
    else:
        if ram_delta_pct is not None and ram_delta_pct <= -5.0:
            tradeoff = "neutral_wall_less_ram"
        elif ram_delta_pct is not None and ram_delta_pct >= 5.0:
            tradeoff = "neutral_wall_more_ram"
        else:
            tradeoff = "neutral"

    sources = sorted(
        {r["peak_ram_source"] for r in list(base_runs) + list(cand_runs) if r.get("peak_ram_source")}
    )

    return {
        "cpu_total_ms": {
            "baseline": cpu_stats_b,
            "candidate": cpu_stats_c,
            "delta_pct": _round_opt(cpu_delta_pct, 3),
            "bootstrap": cpu_boot,
        },
        "peak_rss_mib": {
            "baseline": ram_stats_b,
            "candidate": ram_stats_c,
            "delta_mib": _round_opt(ram_delta_mib, 3),
            "delta_pct": _round_opt(ram_delta_pct, 3),
            "bootstrap": ram_boot,
            "sources": sources,
        },
        "cpu_utilization_pct": {
            "baseline": util_stats_b,
            "candidate": util_stats_c,
            "baseline_profile": _classify_compute_bound(util_stats_b["median"]),
            "candidate_profile": _classify_compute_bound(util_stats_c["median"]),
        },
        "tradeoff": tradeoff,
        "guardrail_failures": guardrail_failures,
    }


def analyze_stage(
    stage_name: str,
    stage_data: Mapping[str, Any],
    *,
    default_min_gain_pct: float = DEFAULT_MIN_GAIN_PCT,
    default_noise_multiplier: float = DEFAULT_NOISE_MULTIPLIER,
    default_bootstrap_iters: int = DEFAULT_BOOTSTRAP_ITERS,
    default_confidence_level: float = DEFAULT_CONFIDENCE_LEVEL,
    default_seed: int = 42,
    default_paired: bool = False,
) -> Dict[str, Any]:
    """Analyze a single benchmark stage (``qwen``, ``render``, or ``take_selection``)."""
    opts = stage_data.get("options") if isinstance(stage_data.get("options"), Mapping) else {}
    min_gain_pct = float(opts.get("min_gain_pct", default_min_gain_pct))
    noise_multiplier = float(opts.get("noise_multiplier", default_noise_multiplier))
    bootstrap_iters = int(opts.get("bootstrap_iters", default_bootstrap_iters))
    confidence_level = float(opts.get("confidence_level", default_confidence_level))
    seed = int(opts.get("seed", default_seed))
    paired = bool(opts.get("paired", default_paired))
    max_ram_inc = _as_float(opts.get("max_peak_ram_increase_pct"))
    max_cpu_inc = _as_float(opts.get("max_cpu_increase_pct"))

    base_runs = [normalize_run(r, index=i) for i, r in enumerate(stage_data.get("baseline") or ())]
    cand_runs = [normalize_run(r, index=i) for i, r in enumerate(stage_data.get("candidate") or ())]
    ctrl_runs = [normalize_run(r, index=i) for i, r in enumerate(stage_data.get("control") or ())]
    ctrl_a_runs = [normalize_run(r, index=i) for i, r in enumerate(stage_data.get("control_a") or ())]
    ctrl_b_runs = [normalize_run(r, index=i) for i, r in enumerate(stage_data.get("control_b") or ())]

    warnings: List[str] = []
    if any(not r["ok"] for r in base_runs + cand_runs):
        failed_b = sum(1 for r in base_runs if not r["ok"])
        failed_c = sum(1 for r in cand_runs if not r["ok"])
        warnings.append(f"failed_runs_excluded_or_flagged: baseline={failed_b}, candidate={failed_c}")

    base_ok = [r for r in base_runs if r["ok"]]
    cand_ok = [r for r in cand_runs if r["ok"]]
    ctrl_ok = [r for r in ctrl_runs if r["ok"]]
    ctrl_a_ok = [r for r in ctrl_a_runs if r["ok"]]
    ctrl_b_ok = [r for r in ctrl_b_runs if r["ok"]]

    wall_cmp = evaluate_comparison(
        [r["wall_ms"] for r in base_ok],
        [r["wall_ms"] for r in cand_ok],
        control=[r["wall_ms"] for r in ctrl_ok] if ctrl_ok else None,
        control_a=[r["wall_ms"] for r in ctrl_a_ok] if ctrl_a_ok else None,
        control_b=[r["wall_ms"] for r in ctrl_b_ok] if ctrl_b_ok else None,
        min_gain_pct=min_gain_pct,
        noise_multiplier=noise_multiplier,
        bootstrap_iters=bootstrap_iters,
        confidence_level=confidence_level,
        seed=seed,
        paired=paired,
    )
    if wall_cmp["bootstrap"]["low_sample_warning"]:
        warnings.append(
            f"low_sample_count: n_baseline={wall_cmp['bootstrap']['n_baseline']}, "
            f"n_candidate={wall_cmp['bootstrap']['n_candidate']} (< {DEFAULT_LOW_SAMPLE_THRESHOLD})"
        )

    gpu_cmp = _compare_gpu(
        base_ok,
        cand_ok,
        bootstrap_iters=bootstrap_iters,
        confidence_level=confidence_level,
        seed=seed,
        paired=paired,
    )
    if gpu_cmp and gpu_cmp["mixed_cache_hit_warning"]:
        warnings.append(
            "mixed_cache_hit_warning: cache hits mixed with uncached runs; "
            "compare uncached inference separately from warm-cache reuse."
        )

    cpu_ram = _compare_cpu_ram(
        base_ok,
        cand_ok,
        wall_verdict=wall_cmp["verdict"],
        bootstrap_iters=bootstrap_iters,
        confidence_level=confidence_level,
        seed=seed,
        paired=paired,
        max_peak_ram_increase_pct=max_ram_inc,
        max_cpu_increase_pct=max_cpu_inc,
    )

    overall_verdict = wall_cmp["verdict"]
    overall_reason = wall_cmp["reason"]
    if overall_verdict == "improved" and cpu_ram["guardrail_failures"]:
        overall_verdict = "tradeoff_review"
        overall_reason = (
            f"{wall_cmp['reason']} Guardrails exceeded: {'; '.join(cpu_ram['guardrail_failures'])}"
        )

    if stage_data.get("isolation"):
        isolation = dict(stage_data["isolation"])
    else:
        isolation = None

    return {
        "stage": stage_name,
        "verdict": overall_verdict,
        "reason": overall_reason,
        "wall_ms": wall_cmp,
        "gpu_wait_vs_inference": gpu_cmp,
        "cpu_vs_peak_ram": cpu_ram,
        "isolation": isolation,
        "warnings": warnings,
        "raw_runs": {
            "baseline": base_runs,
            "candidate": cand_runs,
            "control": ctrl_runs,
            "control_a": ctrl_a_runs,
            "control_b": ctrl_b_runs,
        },
        "warmup_discarded": dict(stage_data.get("warmup_discarded") or {}),
    }


def analyze_benchmark(
    payload: Mapping[str, Any],
    *,
    min_gain_pct: float = DEFAULT_MIN_GAIN_PCT,
    noise_multiplier: float = DEFAULT_NOISE_MULTIPLIER,
    bootstrap_iters: int = DEFAULT_BOOTSTRAP_ITERS,
    confidence_level: float = DEFAULT_CONFIDENCE_LEVEL,
    seed: int = 42,
    paired: bool = False,
) -> Dict[str, Any]:
    """Analyze all stages in a benchmark payload."""
    stages_in = payload.get("stages")
    if not isinstance(stages_in, Mapping) or not stages_in:
        raise ValueError("Benchmark payload must include a non-empty 'stages' mapping.")

    stages_out: Dict[str, Dict[str, Any]] = {}
    stage_seed = seed
    for name, data in stages_in.items():
        if not isinstance(data, Mapping):
            raise ValueError(f"Stage {name!r} must be a mapping.")
        stages_out[str(name)] = analyze_stage(
            str(name),
            data,
            default_min_gain_pct=min_gain_pct,
            default_noise_multiplier=noise_multiplier,
            default_bootstrap_iters=bootstrap_iters,
            default_confidence_level=confidence_level,
            default_seed=stage_seed,
            default_paired=paired,
        )
        stage_seed += 101

    return {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "benchmark_id": str(payload.get("benchmark_id") or "local-step8-evidence"),
        "recording_id": str(payload.get("recording_id") or "unspecified"),
        "created_utc": str(payload.get("created_utc") or _utc_now_iso()),
        "offline_only": True,
        "environment": {
            "python_version": platform_mod.python_version(),
            "system": platform_mod.system(),
            "machine": platform_mod.machine(),
            "cpu_count": os.cpu_count(),
            "ffmpeg_available": shutil.which("ffmpeg") is not None,
        },
        "defaults": {
            "min_gain_pct": min_gain_pct,
            "noise_multiplier": noise_multiplier,
            "bootstrap_iters": bootstrap_iters,
            "confidence_level": confidence_level,
            "seed": seed,
            "paired": paired,
        },
        "stage_order": list(stages_out.keys()),
        "stages": stages_out,
        "human_rubric_status": "pending_separate_human_review",
    }


# ---------------------------------------------------------------------------
# Section 3: Isolated copies & local subprocess/callable measurement
# ---------------------------------------------------------------------------


def rusage_maxrss_to_bytes(ru_maxrss: int, *, sys_platform: Optional[str] = None) -> int:
    """Normalize ``resource.rusage.ru_maxrss`` (bytes on macOS, KiB on Linux) to bytes."""
    plat = sys_platform if sys_platform is not None else sys.platform
    raw = max(0, int(ru_maxrss))
    if plat == "darwin":
        return raw
    return raw * 1024


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file in streaming chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True)
class IsolatedWorkspace:
    """Isolated copy directory and integrity metadata for a single benchmark run."""

    root: Path
    copies_dir: Path
    env: Dict[str, str]
    source_manifest: Dict[str, Dict[str, Any]]
    copied_paths: Dict[str, Path]


def _ensure_private_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def _write_private_bytes(path: Path, data: bytes) -> None:
    _ensure_private_dir(path.parent)
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    with tmp_path.open("wb") as fh:
        fh.write(data)
    try:
        os.chmod(tmp_path, 0o600)
    except OSError:
        pass
    os.replace(tmp_path, path)


def _write_private_text(path: Path, text: str) -> None:
    _write_private_bytes(path, text.encode("utf-8"))


def stage_isolated_copy(
    source_paths: Sequence[str | Path],
    work_root: str | Path,
    *,
    label: str = "run",
    base_dir: Optional[str | Path] = None,
    env_overrides: Optional[Mapping[str, str]] = None,
) -> IsolatedWorkspace:
    """Copy source files into a fresh private ``0o700`` isolated directory.

    Rejects symlinks that escape ``base_dir`` (when supplied) or forbidden secret
    filenames. Records source SHA-256 and copied SHA-256 so callers can verify
    originals were never modified.
    """
    root = Path(work_root).resolve() / f"{sanitize_slug(label)}_{os.getpid()}_{time.monotonic_ns()}"
    copies_dir = root / "copies"
    store_dir = root / "store"
    tx_cache_dir = root / "tx_v2_cache"
    vlm_cache_dir = root / "vlm_cache"
    for d in (root, copies_dir, store_dir, tx_cache_dir, vlm_cache_dir):
        _ensure_private_dir(d)

    resolved_base = Path(base_dir).resolve() if base_dir is not None else None
    source_manifest: Dict[str, Dict[str, Any]] = {}
    copied_paths: Dict[str, Path] = {}
    used_names: Dict[str, int] = {}

    for src_item in source_paths:
        raw_src = Path(src_item)
        if not raw_src.exists():
            raise FileNotFoundError(f"Source input does not exist: {raw_src}")
        if raw_src.is_symlink():
            target = raw_src.resolve(strict=True)
            if resolved_base is not None:
                try:
                    target.relative_to(resolved_base)
                except ValueError as exc:
                    raise ValueError(f"Symlink escapes allowed base_dir: {raw_src} -> {target}") from exc
            src = target
        else:
            src = raw_src.resolve(strict=True)
            if resolved_base is not None:
                try:
                    src.relative_to(resolved_base)
                except ValueError as exc:
                    raise ValueError(f"Source escapes allowed base_dir: {src}") from exc

        if not src.is_file():
            raise ValueError(f"Isolated copy currently supports regular files only: {src}")
        if is_forbidden_secret_file(src):
            raise ValueError(f"Refusing to stage forbidden secret file: {src.name}")

        base_name = sanitize_slug(src.name)
        count = used_names.get(base_name, 0)
        used_names[base_name] = count + 1
        dest_name = base_name if count == 0 else f"{count}_{base_name}"
        dest = (copies_dir / dest_name).resolve()
        dest.relative_to(copies_dir.resolve())

        src_stat = src.stat()
        src_hash = sha256_file(src)
        shutil.copy2(src, dest)
        try:
            os.chmod(dest, 0o600)
        except OSError:
            pass
        dst_hash = sha256_file(dest)
        if src_hash != dst_hash:
            raise RuntimeError(f"Copy integrity mismatch for {src.name}")

        key = str(src)
        source_manifest[key] = {
            "source_name": src.name,
            "dest_name": dest_name,
            "size_bytes": src_stat.st_size,
            "mtime_ns": src_stat.st_mtime_ns,
            "source_sha256": src_hash,
            "copy_sha256": dst_hash,
        }
        copied_paths[key] = dest

    env: Dict[str, str] = {
        "UNIFIED_EDIT_STORE_DIR": str(store_dir),
        "UNIFIED_TRANSCRIPT_CACHE_DIR": str(tx_cache_dir),
        "UNIFIED_VLM_CACHE_DIR": str(vlm_cache_dir),
        "RELATIV_GPU_LOCK_FILE": str(root / "gpu.lock"),
        "EDIT_EVIDENCE_ISOLATED_ROOT": str(root),
        "EDIT_EVIDENCE_COPIES_DIR": str(copies_dir),
        "EDIT_EVIDENCE_TELEMETRY_FILE": str(root / "telemetry.json"),
    }
    if env_overrides:
        for k, v in env_overrides.items():
            env[str(k)] = str(v)

    return IsolatedWorkspace(
        root=root,
        copies_dir=copies_dir,
        env=env,
        source_manifest=source_manifest,
        copied_paths=copied_paths,
    )


def verify_sources_unchanged(workspace: IsolatedWorkspace) -> Dict[str, Any]:
    """Confirm every original source file still matches its pre-run SHA-256 and mtime."""
    violations: List[str] = []
    for src_str, meta in workspace.source_manifest.items():
        src = Path(src_str)
        if not src.exists():
            violations.append(f"missing_source:{meta['source_name']}")
            continue
        if sha256_file(src) != meta["source_sha256"]:
            violations.append(f"sha256_changed:{meta['source_name']}")
        if src.stat().st_mtime_ns != meta["mtime_ns"]:
            violations.append(f"mtime_changed:{meta['source_name']}")
    return {
        "ok": len(violations) == 0,
        "checked_files": len(workspace.source_manifest),
        "violations": violations,
    }


def run_command_measured(
    cmd: Sequence[str],
    *,
    cwd: Optional[str | Path] = None,
    env: Optional[Mapping[str, str]] = None,
    timeout_sec: Optional[float] = None,
    run_id: str = "run_1",
    telemetry_file: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Run a local argv command (``shell=False``) and capture per-child wall, CPU, and peak RSS.

    Uses ``os.wait4`` so peak RSS belongs strictly to that child process instead of
    the cumulative high-water mark returned by ``getrusage(RUSAGE_CHILDREN)``.
    """
    if not isinstance(cmd, (list, tuple)) or not cmd or not all(isinstance(a, str) for a in cmd):
        raise ValueError("cmd must be a non-empty list/tuple of strings (shell=False).")

    child_env = os.environ.copy()
    if env:
        child_env.update({str(k): str(v) for k, v in env.items()})

    t0 = time.perf_counter()
    proc = subprocess.Popen(
        list(cmd),
        cwd=str(cwd) if cwd is not None else None,
        env=child_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        shell=False,
    )
    timed_out = False
    rusage: Optional[resource.struct_rusage] = None
    exit_code: Optional[int] = None
    deadline = (t0 + timeout_sec) if timeout_sec is not None else None
    while True:
        waited_pid, status, ru = os.wait4(proc.pid, os.WNOHANG if deadline is not None else 0)
        if waited_pid == proc.pid:
            rusage = ru
            exit_code = os.waitstatus_to_exitcode(status)
            proc.returncode = exit_code
            break
        if deadline is not None and time.perf_counter() >= deadline:
            timed_out = True
            proc.kill()
            _, status, ru = os.wait4(proc.pid, 0)
            rusage = ru
            exit_code = os.waitstatus_to_exitcode(status)
            proc.returncode = exit_code
            break
        time.sleep(0.01)

    wall_ms = max(0.0, (time.perf_counter() - t0) * 1000.0)
    cpu_user_ms = (rusage.ru_utime * 1000.0) if rusage is not None else None
    cpu_system_ms = (rusage.ru_stime * 1000.0) if rusage is not None else None
    peak_rss_bytes = rusage_maxrss_to_bytes(rusage.ru_maxrss) if rusage is not None else None

    record: Dict[str, Any] = {
        "run_id": run_id,
        "ok": (not timed_out) and (exit_code == 0),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "wall_ms": wall_ms,
        "cpu_user_ms": cpu_user_ms,
        "cpu_system_ms": cpu_system_ms,
        "peak_rss_bytes": peak_rss_bytes,
        "peak_ram_source": "rusage_wait4" if peak_rss_bytes is not None else "unavailable",
    }

    t_path = Path(telemetry_file) if telemetry_file is not None else None
    if t_path is not None and t_path.is_file():
        extra = json.loads(t_path.read_text(encoding="utf-8"))
        if isinstance(extra, Mapping):
            for key in ("perf_telemetry", "gpu_wait_ms", "inference_ms", "load_ms", "cache_hit"):
                if key in extra:
                    record[key] = extra[key]
    return record


def run_callable_measured(
    fn: Callable[[], Any],
    *,
    run_id: str = "run_1",
) -> Dict[str, Any]:
    """Measure an in-process callable using wall clock, ``RUSAGE_SELF`` CPU, and ``tracemalloc``.

    Honestly marks ``peak_ram_source="tracemalloc"`` (Python heap peak, not OS RSS).
    """
    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()
    else:
        tracemalloc.reset_peak()

    ru_before = resource.getrusage(resource.RUSAGE_SELF)
    t0 = time.perf_counter()
    ok = True
    returned: Any = None
    err_name = ""
    try:
        returned = fn()
    except Exception as exc:
        ok = False
        err_name = type(exc).__name__
    wall_ms = max(0.0, (time.perf_counter() - t0) * 1000.0)
    ru_after = resource.getrusage(resource.RUSAGE_SELF)
    _, peak_bytes = tracemalloc.get_traced_memory()
    if not was_tracing:
        tracemalloc.stop()

    record: Dict[str, Any] = {
        "run_id": run_id,
        "ok": ok,
        "exit_code": 0 if ok else 1,
        "wall_ms": wall_ms,
        "cpu_user_ms": max(0.0, (ru_after.ru_utime - ru_before.ru_utime) * 1000.0),
        "cpu_system_ms": max(0.0, (ru_after.ru_stime - ru_before.ru_stime) * 1000.0),
        "peak_rss_bytes": int(peak_bytes),
        "peak_ram_source": "tracemalloc",
        "notes": err_name,
    }
    if isinstance(returned, Mapping):
        for key in (
            "perf_telemetry",
            "gpu_wait_ms",
            "inference_ms",
            "load_ms",
            "cache_hit",
            "peak_rss_bytes",
            "peak_ram_source",
            "cpu_total_ms",
        ):
            if key in returned:
                record[key] = returned[key]
    return record


def _expand_cmd(cmd: Sequence[str], workspace: IsolatedWorkspace) -> List[str]:
    copy_list = [str(p) for p in workspace.copied_paths.values()]
    first_copy = copy_list[0] if copy_list else ""
    mapping = {
        "{isolated_root}": str(workspace.root),
        "{copies_dir}": str(workspace.copies_dir),
        "{first_copy}": first_copy,
        "{telemetry_file}": workspace.env["EDIT_EVIDENCE_TELEMETRY_FILE"],
    }
    out: List[str] = []
    for token in cmd:
        if token == "{copies}":
            out.extend(copy_list)
            continue
        replaced = token
        for placeholder, val in mapping.items():
            replaced = replaced.replace(placeholder, val)
        out.append(replaced)
    return out


def run_benchmark_config(
    config: Mapping[str, Any],
    *,
    work_root: Optional[str | Path] = None,
    min_gain_pct: float = DEFAULT_MIN_GAIN_PCT,
    noise_multiplier: float = DEFAULT_NOISE_MULTIPLIER,
    bootstrap_iters: int = DEFAULT_BOOTSTRAP_ITERS,
    confidence_level: float = DEFAULT_CONFIDENCE_LEVEL,
    seed: int = 42,
    paired: bool = False,
) -> Dict[str, Any]:
    """Execute local benchmark commands in fresh isolated copies and return full analysis."""
    stages_cfg = config.get("stages")
    if not isinstance(stages_cfg, Mapping) or not stages_cfg:
        raise ValueError("Config must include a non-empty 'stages' mapping.")

    own_tmp: Optional[tempfile.TemporaryDirectory[str]] = None
    if work_root is None:
        own_tmp = tempfile.TemporaryDirectory(prefix="relativ-edit-evidence-")
        resolved_work = Path(own_tmp.name)
    else:
        resolved_work = Path(work_root).resolve()
        _ensure_private_dir(resolved_work)

    try:
        stages_payload: Dict[str, Any] = {}
        for stage_name, sc in stages_cfg.items():
            if not isinstance(sc, Mapping):
                raise ValueError(f"Stage config {stage_name!r} must be a mapping.")
            inputs = list(sc.get("inputs") or ())
            base_dir = sc.get("base_dir")
            repeats = max(1, int(sc.get("repeats", config.get("repeats", 3))))
            warmup = max(0, int(sc.get("warmup", config.get("warmup", 1))))
            timeout_sec = _as_float(sc.get("timeout_sec", config.get("timeout_sec")))
            env_overrides = sc.get("env") if isinstance(sc.get("env"), Mapping) else None

            arm_results: Dict[str, List[Dict[str, Any]]] = {}
            warmup_counts: Dict[str, int] = {}
            isolation_checks: List[Dict[str, Any]] = []

            for arm_name in ("baseline", "candidate", "control", "control_a", "control_b"):
                cmd_key = f"{arm_name}_cmd"
                if cmd_key not in sc or not sc[cmd_key]:
                    continue
                cmd_tpl = sc[cmd_key]
                if not isinstance(cmd_tpl, list) or not all(isinstance(t, str) for t in cmd_tpl):
                    raise ValueError(f"{stage_name}.{cmd_key} must be a list of strings (shell=False).")

                warmup_counts[arm_name] = warmup
                for w_idx in range(warmup):
                    ws = stage_isolated_copy(
                        inputs, resolved_work,
                        label=f"{stage_name}_{arm_name}_warmup{w_idx + 1}",
                        base_dir=base_dir, env_overrides=env_overrides,
                    )
                    expanded = _expand_cmd(cmd_tpl, ws)
                    run_command_measured(
                        expanded, cwd=ws.root, env=ws.env, timeout_sec=timeout_sec,
                        run_id=f"{arm_name}_warmup_{w_idx + 1}",
                        telemetry_file=ws.env["EDIT_EVIDENCE_TELEMETRY_FILE"],
                    )
                    isolation_checks.append(verify_sources_unchanged(ws))
                    shutil.rmtree(ws.root, ignore_errors=True)

                measured: List[Dict[str, Any]] = []
                for r_idx in range(repeats):
                    ws = stage_isolated_copy(
                        inputs, resolved_work,
                        label=f"{stage_name}_{arm_name}_r{r_idx + 1}",
                        base_dir=base_dir, env_overrides=env_overrides,
                    )
                    expanded = _expand_cmd(cmd_tpl, ws)
                    rec = run_command_measured(
                        expanded, cwd=ws.root, env=ws.env, timeout_sec=timeout_sec,
                        run_id=f"{arm_name}_{r_idx + 1}",
                        telemetry_file=ws.env["EDIT_EVIDENCE_TELEMETRY_FILE"],
                    )
                    check = verify_sources_unchanged(ws)
                    isolation_checks.append(check)
                    measured.append(rec)
                    shutil.rmtree(ws.root, ignore_errors=True)
                arm_results[arm_name] = measured

            all_ok = all(c["ok"] for c in isolation_checks)
            violations = [v for c in isolation_checks for v in c["violations"]]
            stages_payload[stage_name] = {
                **arm_results,
                "options": dict(sc.get("options") or {}),
                "warmup_discarded": warmup_counts,
                "isolation": {
                    "isolated_copies_used": True,
                    "source_files_per_run": len(inputs),
                    "total_checks": len(isolation_checks),
                    "originals_unchanged": all_ok,
                    "violations": violations,
                },
            }

        return analyze_benchmark(
            {
                "benchmark_id": config.get("benchmark_id", "local-step8-evidence"),
                "recording_id": config.get("recording_id", "unspecified"),
                "stages": stages_payload,
            },
            min_gain_pct=min_gain_pct,
            noise_multiplier=noise_multiplier,
            bootstrap_iters=bootstrap_iters,
            confidence_level=confidence_level,
            seed=seed,
            paired=paired,
        )
    finally:
        if own_tmp is not None:
            own_tmp.cleanup()


# ---------------------------------------------------------------------------
# Section 4: Secret hygiene, repo guard, timestamped frames & private bundle
# ---------------------------------------------------------------------------


def sanitize_slug(value: str) -> str:
    cleaned = _SAFE_SLUG_RE.sub("_", str(value or "item").strip()).strip("._-")
    return cleaned or "item"


def is_forbidden_secret_file(path: Path) -> bool:
    name = path.name
    if name in FORBIDDEN_SECRET_EXACT_NAMES:
        return True
    return any(pat.match(name) for pat in FORBIDDEN_SECRET_GLOB_PATTERNS)


def detect_secret_patterns(text: str) -> List[str]:
    """Return names of any secret-like patterns found in text (never echoes matched secrets)."""
    hits: List[str] = []
    for label, pattern in SECRET_CONTENT_PATTERNS:
        if pattern.search(text):
            hits.append(label)
    return hits


def _find_git_root(path: Path) -> Optional[Path]:
    probe = path.resolve()
    if not probe.exists():
        probe = probe.parent
    for candidate in (probe, *probe.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def is_unignored_repo_path(target_dir: Path) -> bool:
    """Return True if ``target_dir`` sits inside a git worktree and is not gitignored."""
    git_root = _find_git_root(target_dir)
    if git_root is None:
        return False
    try:
        rel = str(target_dir.resolve().relative_to(git_root))
    except ValueError:
        return False
    if rel in ("", "."):
        return True
    try:
        proc = subprocess.run(
            ["git", "-C", str(git_root), "check-ignore", "-q", "--", rel],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=5,
        )
        return proc.returncode != 0
    except (OSError, subprocess.TimeoutExpired):
        # Fail closed when git cannot confirm the path is ignored.
        return True


def format_frame_filename(
    *,
    recording_id: str,
    role: str,
    timestamp_sec: float,
    label: str,
    ext: str,
) -> str:
    """Return a chronologically sortable timestamped preview/export frame filename."""
    norm_role = role.lower().strip()
    if norm_role not in ("preview", "export"):
        raise ValueError(f"Frame role must be 'preview' or 'export', got {role!r}")
    if timestamp_sec < 0.0 or not math.isfinite(timestamp_sec):
        raise ValueError(f"timestamp_sec must be finite and >= 0, got {timestamp_sec!r}")
    t_ms = int(round(timestamp_sec * 1000.0))
    clean_ext = ext.lower() if ext.startswith(".") else f".{ext.lower()}"
    if clean_ext not in DEFAULT_ALLOWED_FRAME_EXTS:
        raise ValueError(f"Unsupported frame extension {clean_ext!r}; allowed: {DEFAULT_ALLOWED_FRAME_EXTS}")
    return f"{sanitize_slug(recording_id)}_{norm_role}_{t_ms:07d}ms_{sanitize_slug(label)}{clean_ext}"


def extract_frame_ffmpeg(video_path: Path, *, timestamp_sec: float, output_path: Path) -> Dict[str, Any]:
    """Extract a single frame locally with ``ffmpeg`` if installed; honest failure otherwise."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"ok": False, "status": "ffmpeg_unavailable", "error": "ffmpeg not found on PATH"}
    if not video_path.is_file():
        return {"ok": False, "status": "source_missing", "error": f"Video not found: {video_path}"}
    _ensure_private_dir(output_path.parent)
    cmd = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{max(0.0, timestamp_sec):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        str(output_path),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=30)
    if proc.returncode != 0 or not output_path.is_file():
        return {
            "ok": False,
            "status": "ffmpeg_failed",
            "error": proc.stderr.decode("utf-8", errors="replace").strip()[:300],
        }
    try:
        os.chmod(output_path, 0o600)
    except OSError:
        pass
    return {"ok": True, "status": "extracted", "path": str(output_path)}


def collect_frames(
    frame_specs: Sequence[Mapping[str, Any]],
    frames_dir: Path,
    *,
    default_recording_id: str = "R01",
) -> Dict[str, Any]:
    """Copy or extract timestamped preview/export frames privately and match pairs."""
    _ensure_private_dir(frames_dir)
    entries: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []

    for idx, spec in enumerate(frame_specs):
        recording_id = str(spec.get("recording_id") or default_recording_id)
        role = str(spec.get("role") or "").lower().strip()
        timestamp_sec = _as_float(spec.get("timestamp_sec"))
        if timestamp_sec is None:
            raise ValueError(f"Frame spec #{idx} missing numeric timestamp_sec")
        label = str(spec.get("label") or f"frame_{idx + 1}")
        pair_id = str(spec.get("pair_id") or "")

        if spec.get("path"):
            src = Path(str(spec["path"])).resolve()
            if not src.is_file():
                raise FileNotFoundError(f"Frame file not found: {src}")
            if is_forbidden_secret_file(src):
                raise ValueError(f"Refusing to bundle forbidden secret file: {src.name}")
            if src.stat().st_size > MAX_ARTIFACT_BYTES:
                raise ValueError(f"Frame exceeds max size ({MAX_ARTIFACT_BYTES} bytes): {src.name}")
            ext = src.suffix.lower() or ".png"
            dest_name = format_frame_filename(
                recording_id=recording_id, role=role, timestamp_sec=timestamp_sec, label=label, ext=ext
            )
            dest = frames_dir / dest_name
            shutil.copy2(src, dest)
            try:
                os.chmod(dest, 0o600)
            except OSError:
                pass
            source_kind = "copied"
        elif spec.get("video_path"):
            video_src = Path(str(spec["video_path"])).resolve()
            if is_forbidden_secret_file(video_src):
                raise ValueError(f"Refusing to read forbidden secret file: {video_src.name}")
            ext = str(spec.get("ext") or ".png")
            dest_name = format_frame_filename(
                recording_id=recording_id, role=role, timestamp_sec=timestamp_sec, label=label, ext=ext
            )
            dest = frames_dir / dest_name
            res = extract_frame_ffmpeg(video_src, timestamp_sec=timestamp_sec, output_path=dest)
            if not res["ok"]:
                skipped.append(
                    {
                        "recording_id": recording_id,
                        "role": role,
                        "timestamp_sec": _round_opt(timestamp_sec, 3),
                        "label": label,
                        "status": res["status"],
                        "error": res.get("error", ""),
                    }
                )
                continue
            source_kind = "ffmpeg_extracted"
        else:
            raise ValueError(f"Frame spec #{idx} must provide 'path' or 'video_path'")

        entries.append(
            {
                "recording_id": recording_id,
                "role": role,
                "timestamp_sec": _round_opt(timestamp_sec, 3),
                "timestamp_ms": int(round(timestamp_sec * 1000.0)),
                "label": label,
                "pair_id": pair_id or None,
                "file": f"frames/{dest.name}",
                "size_bytes": dest.stat().st_size,
                "sha256": sha256_file(dest),
                "source_kind": source_kind,
            }
        )

    entries.sort(key=lambda e: (e["recording_id"], e["timestamp_ms"], e["role"], e["file"]))

    # Match preview ↔ export pairs by explicit pair_id first, else closest timestamp per recording.
    pairs: List[Dict[str, Any]] = []
    used_exports: set[str] = set()
    by_pair_id: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for e in entries:
        if e["pair_id"]:
            by_pair_id.setdefault(e["pair_id"], {})[e["role"]] = e

    for pid, grp in sorted(by_pair_id.items()):
        if "preview" in grp and "export" in grp:
            p, ex = grp["preview"], grp["export"]
            used_exports.add(ex["file"])
            pairs.append(
                {
                    "pair_id": pid,
                    "recording_id": p["recording_id"],
                    "preview_file": p["file"],
                    "export_file": ex["file"],
                    "preview_timestamp_ms": p["timestamp_ms"],
                    "export_timestamp_ms": ex["timestamp_ms"],
                    "timestamp_delta_ms": abs(ex["timestamp_ms"] - p["timestamp_ms"]),
                }
            )

    for p in entries:
        if p["role"] != "preview" or (p["pair_id"] and p["pair_id"] in by_pair_id):
            continue
        candidates = [
            ex for ex in entries
            if ex["role"] == "export"
            and ex["recording_id"] == p["recording_id"]
            and ex["file"] not in used_exports
            and not ex["pair_id"]
        ]
        if not candidates:
            continue
        best = min(candidates, key=lambda ex: abs(ex["timestamp_ms"] - p["timestamp_ms"]))
        used_exports.add(best["file"])
        pairs.append(
            {
                "pair_id": f"auto_{p['recording_id']}_{p['timestamp_ms']}ms",
                "recording_id": p["recording_id"],
                "preview_file": p["file"],
                "export_file": best["file"],
                "preview_timestamp_ms": p["timestamp_ms"],
                "export_timestamp_ms": best["timestamp_ms"],
                "timestamp_delta_ms": abs(best["timestamp_ms"] - p["timestamp_ms"]),
            }
        )

    return {"frames": entries, "pairs": pairs, "skipped": skipped}


def _fmt(val: Any, suffix: str = "") -> str:
    if val is None:
        return "n/a"
    return f"{val}{suffix}"


def render_summary_md(report: Mapping[str, Any], frames_info: Mapping[str, Any]) -> str:
    """Render concise Markdown summary keeping automated metrics separate from human review."""
    lines: List[str] = [
        f"# Step 8 Edit Benchmark Evidence — {report['benchmark_id']}",
        "",
        f"- **Recording ID:** `{report['recording_id']}`",
        f"- **Created (UTC):** `{report['created_utc']}`",
        f"- **Privacy:** Private local evidence bundle (`0o700`/`0o600`). Do not commit.",
        f"- **Human creative rubric:** `{report['human_rubric_status']}`",
        "",
        "## Stage Summary (Repeat-Run Median, Bootstrap CI, Control Noise & Min Gain)",
        "",
        "| Stage | Verdict | Base Med (ms) | Cand Med (ms) | Speedup (95% CI) | Shift (%) | Control Noise (%) | Eff. Min Gain (%) |",
        "|---|---|---:|---:|---|---:|---:|---:|",
    ]
    for name in report["stage_order"]:
        st = report["stages"][name]
        w = st["wall_ms"]
        b = w["bootstrap"]
        ci_txt = (
            f"{b['speedup_ratio']}x [{b['speedup_ci_low']}, {b['speedup_ci_high']}]"
            if b["speedup_ratio"] is not None
            else "n/a"
        )
        lines.append(
            f"| `{name}` | `{st['verdict']}` | {_fmt(w['baseline']['median'])} | "
            f"{_fmt(w['candidate']['median'])} | {ci_txt} | "
            f"{_fmt(b['reduction_pct'], '%')} | {_fmt(w['control_noise']['noise_pct'], '%')} | "
            f"{_fmt(w['effective_min_gain_pct'], '%')} |"
        )

    lines.extend(["", "## GPU Wait vs. Inference Time", ""])
    any_gpu = False
    for name in report["stage_order"]:
        gpu = report["stages"][name].get("gpu_wait_vs_inference")
        if not gpu:
            continue
        any_gpu = True
        b = gpu.get("baseline") or {}
        c = gpu.get("candidate") or {}
        lines.extend(
            [
                f"### `{name}` — driver: `{gpu['dominant_driver']}`",
                "",
                "| Arm | Uncached / Cache Hits | GPU Wait Med (ms) | Inference Med (ms) | Load Med (ms) | Wait Share (%) | Unacct. Wall (ms) | Timeouts (L/I/D) |",
                "|---|---|---:|---:|---:|---:|---:|---|",
            ]
        )
        for arm_label, arm in (("baseline", b), ("candidate", c)):
            if not arm:
                lines.append(f"| {arm_label} | 0 / 0 | n/a | n/a | n/a | n/a | n/a | 0/0/0 |")
                continue
            lines.append(
                f"| {arm_label} | {arm['uncached_runs']} / {arm['cache_hit_runs']} | "
                f"{_fmt(arm['gpu_wait_ms']['median'])} | {_fmt(arm['inference_ms']['median'])} | "
                f"{_fmt(arm['load_ms']['median'])} | {_fmt(arm['wait_share_pct']['median'], '%')} | "
                f"{_fmt(arm['unaccounted_wall_ms']['median'])} | "
                f"{arm['lock_timeouts_total']}/{arm['inference_timeouts_total']}/{arm['deadline_timeouts_total']} |"
            )
        if gpu["mixed_cache_hit_warning"]:
            lines.append("")
            lines.append("> WARNING: Cache hits mixed with uncached runs. Do not treat cache reuse as inference speedup.")
        lines.append("")
    if not any_gpu:
        lines.append("No GPU telemetry supplied in this run.")
        lines.append("")

    lines.extend(
        [
            "## CPU vs. Peak RAM Comparisons",
            "",
            "| Stage | CPU Base → Cand (ms) | CPU Δ (%) | Peak RAM Base → Cand (MiB) | RAM Δ (%) | Profile (Base / Cand) | Tradeoff |",
            "|---|---|---:|---|---:|---|---|",
        ]
    )
    for name in report["stage_order"]:
        cr = report["stages"][name]["cpu_vs_peak_ram"]
        lines.append(
            f"| `{name}` | {_fmt(cr['cpu_total_ms']['baseline']['median'])} → "
            f"{_fmt(cr['cpu_total_ms']['candidate']['median'])} | "
            f"{_fmt(cr['cpu_total_ms']['delta_pct'], '%')} | "
            f"{_fmt(cr['peak_rss_mib']['baseline']['median'])} → "
            f"{_fmt(cr['peak_rss_mib']['candidate']['median'])} | "
            f"{_fmt(cr['peak_rss_mib']['delta_pct'], '%')} | "
            f"{cr['cpu_utilization_pct']['baseline_profile']} / {cr['cpu_utilization_pct']['candidate_profile']} | "
            f"`{cr['tradeoff']}` |"
        )

    lines.extend(["", "## Bundled Preview & Export Frames", ""])
    frames = frames_info.get("frames") or []
    pairs = frames_info.get("pairs") or []
    skipped = frames_info.get("skipped") or []
    if frames:
        lines.append(f"- Captured frames: `{len(frames)}` · Matched preview/export pairs: `{len(pairs)}` · Skipped: `{len(skipped)}`")
        lines.append("")
        lines.append("| Recording | Role | Timestamp (ms) | File | SHA-256 (12) |")
        lines.append("|---|---|---:|---|---|")
        for f in frames:
            lines.append(
                f"| `{f['recording_id']}` | `{f['role']}` | {f['timestamp_ms']} | `{f['file']}` | `{f['sha256'][:12]}` |"
            )
    else:
        lines.append("No preview/export frames bundled.")
    if skipped:
        lines.append("")
        lines.append("Skipped frame requests:")
        for s in skipped:
            lines.append(f"- `{s['recording_id']}` `{s['role']}` @ {s['timestamp_sec']}s — `{s['status']}`")

    lines.append("")
    return "\n".join(lines)


def render_decision_notes_md(report: Mapping[str, Any], *, user_notes: str = "") -> str:
    """Generate structured decision notes keeping human evaluation explicitly pending."""
    lines = [
        f"# Decision Notes — {report['benchmark_id']}",
        "",
        f"- **Recording ID:** `{report['recording_id']}`",
        f"- **Created (UTC):** `{report['created_utc']}`",
        f"- **Classification:** Private local evidence (do not commit media, identities, or raw notes).",
        "",
        "## Automated Technical Verdicts",
        "",
    ]
    for name in report["stage_order"]:
        st = report["stages"][name]
        lines.append(f"- **`{name}`:** `{st['verdict']}` — {st['reason']}")
        for w in st.get("warnings") or []:
            lines.append(f"  - Warning: {w}")

    lines.extend(
        [
            "",
            "## Operator Notes",
            "",
            user_notes.strip() if user_notes.strip() else "_No operator decision notes supplied._",
            "",
            "## Pending Human Creative Review (Keep Separate From Automated Metrics)",
            "",
            "- Reviewer ID: _blank_",
            "- Review date (UTC): _blank_",
            "- Story clarity (1–5): _blank_",
            "- Pacing (1–5): _blank_",
            "- Visual relevance (1–5): _blank_",
            "- Caption quality & timing (1–5): _blank_",
            "- Would publish (yes/no): _blank_",
            "- Important content lost (timestamps): _blank_",
            "- Keep / revert / investigate decision: _blank_",
            "",
        ]
    )
    return "\n".join(lines)


def _build_checksums(bundle_dir: Path) -> List[Tuple[str, str, int]]:
    rows: List[Tuple[str, str, int]] = []
    for path in sorted(bundle_dir.rglob("*")):
        if not path.is_file() or path.name == "checksums.sha256":
            continue
        rel = path.relative_to(bundle_dir).as_posix()
        rows.append((sha256_file(path), rel, path.stat().st_size))
    return rows


def write_private_bundle(
    report: Mapping[str, Any],
    bundle_dir: str | Path,
    *,
    frame_specs: Optional[Sequence[Mapping[str, Any]]] = None,
    artifact_paths: Optional[Sequence[str | Path]] = None,
    decision_notes: str = "",
    allow_repo_path: bool = False,
) -> Dict[str, Any]:
    """Write a private ``0o700``/``0o600`` evidence bundle with checksums and hygiene checks."""
    out = Path(bundle_dir).resolve()
    if not allow_repo_path and is_unignored_repo_path(out):
        raise ValueError(
            f"Refusing to write private evidence bundle inside unignored git worktree path: {out}. "
            "Use a private directory outside Git (or a gitignored path), or pass --allow-repo-path."
        )

    note_hits = detect_secret_patterns(decision_notes)
    if note_hits:
        raise ValueError(
            f"Refusing to bundle decision notes containing secret-like pattern(s): {', '.join(note_hits)}"
        )
    report_hits = detect_secret_patterns(json.dumps(report, sort_keys=True))
    if report_hits:
        raise ValueError(
            f"Refusing to bundle report containing secret-like pattern(s): {', '.join(report_hits)}"
        )

    _ensure_private_dir(out)
    frames_dir = out / "frames"
    artifacts_dir = out / "artifacts"
    _ensure_private_dir(frames_dir)
    _ensure_private_dir(artifacts_dir)

    frames_info = collect_frames(
        frame_specs or (),
        frames_dir,
        default_recording_id=str(report.get("recording_id") or "R01"),
    )

    bundled_artifacts: List[Dict[str, Any]] = []
    for ap in artifact_paths or ():
        src = Path(ap).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"Artifact not found: {src}")
        if is_forbidden_secret_file(src):
            raise ValueError(f"Refusing to bundle forbidden secret file: {src.name}")
        if src.stat().st_size > MAX_ARTIFACT_BYTES:
            raise ValueError(f"Artifact exceeds max size ({MAX_ARTIFACT_BYTES} bytes): {src.name}")
        dest_name = sanitize_slug(src.name)
        dest = artifacts_dir / dest_name
        shutil.copy2(src, dest)
        try:
            os.chmod(dest, 0o600)
        except OSError:
            pass
        bundled_artifacts.append(
            {
                "file": f"artifacts/{dest.name}",
                "original_name": src.name,
                "size_bytes": dest.stat().st_size,
                "sha256": sha256_file(dest),
            }
        )

    _write_private_text(out / "report.json", json.dumps(report, indent=2, sort_keys=True) + "\n")
    _write_private_text(out / "summary.md", render_summary_md(report, frames_info))
    _write_private_text(
        out / "decision_notes.md",
        render_decision_notes_md(report, user_notes=decision_notes),
    )

    manifest = {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "private": True,
        "do_not_commit": True,
        "created_utc": report.get("created_utc") or _utc_now_iso(),
        "benchmark_id": report.get("benchmark_id"),
        "recording_id": report.get("recording_id"),
        "stage_verdicts": {
            name: report["stages"][name]["verdict"] for name in report.get("stage_order", [])
        },
        "frames": frames_info,
        "artifacts": bundled_artifacts,
        "files": [],
    }
    _write_private_text(out / "manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    # Compute checksums covering report/summary/decision_notes/frames/artifacts, then embed into manifest
    # and write checksums.sha256 covering manifest too.
    pre_rows = _build_checksums(out)
    manifest["files"] = [
        {"path": rel, "sha256": digest, "size_bytes": size}
        for digest, rel, size in pre_rows
        if rel != "manifest.json"
    ]
    _write_private_text(out / "manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    final_rows = _build_checksums(out)
    checksum_lines = [f"{digest}  {rel}" for digest, rel, _ in final_rows]
    _write_private_text(out / "checksums.sha256", "\n".join(checksum_lines) + "\n")

    return {
        "bundle_dir": str(out),
        "manifest_path": str(out / "manifest.json"),
        "report_path": str(out / "report.json"),
        "summary_path": str(out / "summary.md"),
        "decision_notes_path": str(out / "decision_notes.md"),
        "checksums_path": str(out / "checksums.sha256"),
        "file_count": len(final_rows) + 1,
        "frame_count": len(frames_info["frames"]),
        "pair_count": len(frames_info["pairs"]),
        "artifact_count": len(bundled_artifacts),
    }


def verify_bundle(bundle_dir: str | Path) -> Dict[str, Any]:
    """Verify private bundle permissions, symlink containment, secret hygiene, and SHA-256 sums."""
    root = Path(bundle_dir).resolve()
    issues: List[str] = []
    if not root.is_dir():
        return {"ok": False, "bundle_dir": str(root), "issues": ["bundle_dir_missing"]}

    if os.name == "posix":
        mode = root.stat().st_mode & 0o777
        if mode & 0o077:
            issues.append(f"loose_dir_permissions:{oct(mode)}:{root.name}")

    checksum_path = root / "checksums.sha256"
    if not checksum_path.is_file():
        issues.append("missing_checksums_sha256")
        return {"ok": False, "bundle_dir": str(root), "issues": issues}

    expected: Dict[str, str] = {}
    for line in checksum_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("  ", 1)
        if len(parts) != 2:
            issues.append(f"malformed_checksum_line:{line[:40]}")
            continue
        digest, rel = parts
        expected[rel] = digest

    checked = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            issues.append(f"symlink_not_allowed:{path.relative_to(root).as_posix()}")
            continue
        rel = path.relative_to(root).as_posix()
        if os.name == "posix":
            mode = path.stat().st_mode & 0o777
            if path.is_dir() and (mode & 0o077):
                issues.append(f"loose_dir_permissions:{oct(mode)}:{rel}")
            elif path.is_file() and (mode & 0o077):
                issues.append(f"loose_file_permissions:{oct(mode)}:{rel}")
        if path.is_file():
            if is_forbidden_secret_file(path):
                issues.append(f"forbidden_secret_file:{rel}")
            if path.name != "checksums.sha256":
                exp = expected.get(rel)
                if exp is None:
                    issues.append(f"unlisted_file:{rel}")
                else:
                    actual = sha256_file(path)
                    checked += 1
                    if actual != exp:
                        issues.append(f"checksum_mismatch:{rel}")

    for rel in sorted(expected):
        candidate = (root / rel).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            issues.append(f"path_traversal_in_checksums:{rel}")
            continue
        if not candidate.is_file():
            issues.append(f"missing_file:{rel}")

    return {
        "ok": len(issues) == 0,
        "bundle_dir": str(root),
        "checked_files": checked,
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# Section 5: CLI
# ---------------------------------------------------------------------------


def _add_common_stats_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--out", required=True, help="Private output bundle directory")
    p.add_argument("--notes", help="Optional path to operator decision notes markdown/text file")
    p.add_argument("--frames", help="Optional JSON list of timestamped preview/export frame specs")
    p.add_argument("--artifact", action="append", default=[], help="Optional test result file to bundle (repeatable)")
    p.add_argument("--min-gain-pct", type=float, default=DEFAULT_MIN_GAIN_PCT)
    p.add_argument("--noise-multiplier", type=float, default=DEFAULT_NOISE_MULTIPLIER)
    p.add_argument("--bootstrap-iters", type=int, default=DEFAULT_BOOTSTRAP_ITERS)
    p.add_argument("--confidence", type=float, default=DEFAULT_CONFIDENCE_LEVEL)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--paired", action="store_true", help="Use paired bootstrap resampling")
    p.add_argument(
        "--allow-repo-path",
        action="store_true",
        help="Allow writing bundle inside an unignored git worktree path (discouraged)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Local Step 8 edit benchmark & private evidence bundler (offline, stdlib-only)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_analyze = sub.add_parser("analyze", help="Analyze recorded offline JSON runs and write a private bundle.")
    p_analyze.add_argument("--input", required=True, help="Path to benchmark runs JSON")
    _add_common_stats_args(p_analyze)

    p_run = sub.add_parser("run", help="Run local benchmark commands in isolated copies and write a private bundle.")
    p_run.add_argument("--config", required=True, help="Path to benchmark config JSON")
    p_run.add_argument("--work-root", help="Optional private scratch directory for isolated copies")
    _add_common_stats_args(p_run)

    p_verify = sub.add_parser("verify", help="Verify permissions, checksums, and secret hygiene of a bundle.")
    p_verify.add_argument("--bundle", required=True, help="Path to private evidence bundle directory")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "verify":
        result = verify_bundle(args.bundle)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1

    if args.command == "analyze":
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
        report = analyze_benchmark(
            payload,
            min_gain_pct=args.min_gain_pct,
            noise_multiplier=args.noise_multiplier,
            bootstrap_iters=args.bootstrap_iters,
            confidence_level=args.confidence,
            seed=args.seed,
            paired=args.paired,
        )
    else:
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
        report = run_benchmark_config(
            config,
            work_root=args.work_root,
            min_gain_pct=args.min_gain_pct,
            noise_multiplier=args.noise_multiplier,
            bootstrap_iters=args.bootstrap_iters,
            confidence_level=args.confidence,
            seed=args.seed,
            paired=args.paired,
        )

    notes_text = Path(args.notes).read_text(encoding="utf-8") if args.notes else ""
    frame_specs = json.loads(Path(args.frames).read_text(encoding="utf-8")) if args.frames else []
    bundle_info = write_private_bundle(
        report,
        args.out,
        frame_specs=frame_specs,
        artifact_paths=args.artifact,
        decision_notes=notes_text,
        allow_repo_path=args.allow_repo_path,
    )
    print(
        json.dumps(
            {
                "benchmark_id": report["benchmark_id"],
                "stage_verdicts": {n: report["stages"][n]["verdict"] for n in report["stage_order"]},
                "bundle": bundle_info,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
