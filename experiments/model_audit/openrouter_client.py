"""Standalone experimental OpenRouter client with strict no-fallback & isolated telemetry."""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import requests

from .models import AuditModelSpec, get_audit_model

OPENROUTER_API = "https://openrouter.ai/api/v1"
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


class AuditBudgetExceeded(RuntimeError):
    """Raised when the isolated benchmark spend cap is reached."""


@dataclass
class CallTelemetry:
    model_slug: str
    stage: str
    attempt_count: int
    latency_s: float
    prompt_tokens: int
    completion_tokens: int
    reasoning_tokens: int
    cached_tokens: int
    cost_usd: float
    cost_estimated: bool
    finish_reason: str | None
    strict_json_ok: bool
    extracted_json_ok: bool
    had_think_block: bool
    had_code_fence: bool
    used_json_mode: bool
    error: str | None
    raw_text: str = ""
    cleaned_text: str = ""

    def summary_dict(self) -> dict[str, Any]:
        return {
            "model_slug": self.model_slug,
            "stage": self.stage,
            "attempt_count": self.attempt_count,
            "latency_s": round(self.latency_s, 3),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "cached_tokens": self.cached_tokens,
            "cost_usd": round(self.cost_usd, 6),
            "cost_estimated": self.cost_estimated,
            "finish_reason": self.finish_reason,
            "strict_json_ok": self.strict_json_ok,
            "extracted_json_ok": self.extracted_json_ok,
            "had_think_block": self.had_think_block,
            "had_code_fence": self.had_code_fence,
            "used_json_mode": self.used_json_mode,
            "error": self.error,
        }


def extract_json_payload(raw_text: str) -> tuple[bool, bool, bool, bool, str]:
    """Return ``(strict_ok, extracted_ok, had_think, had_fence, cleaned_json_text)``."""
    raw = (raw_text or "").strip()
    strict_ok = False
    if raw:
        try:
            parsed = json.loads(raw)
            strict_ok = isinstance(parsed, (dict, list))
        except Exception:
            strict_ok = False

    had_think = bool(re.search(r"<think>[\s\S]*?</think>", raw, flags=re.I))
    text = re.sub(r"<think>[\s\S]*?</think>", "", raw, flags=re.I).strip()
    had_fence = bool(re.search(r"```", text))
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, flags=re.I)
    if fence_match:
        text = fence_match.group(1).strip()
    else:
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.M | re.I).strip()

    try:
        parsed = json.loads(text)
        if isinstance(parsed, (dict, list)):
            return strict_ok, True, had_think, had_fence, text
    except Exception:
        pass

    # Balanced JSON scan so downstream parsers do not fail on leading/trailing prose.
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = text.find(open_ch)
        if start < 0:
            continue
        depth = 0
        in_str = False
        escaped = False
        for idx in range(start, len(text)):
            ch = text[idx]
            if in_str:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    candidate = text[start : idx + 1]
                    try:
                        parsed = json.loads(candidate)
                        if isinstance(parsed, (dict, list)):
                            return strict_ok, True, had_think, had_fence, candidate
                    except Exception:
                        break
    return strict_ok, False, had_think, had_fence, raw


class OpenRouterAuditClient:
    """Strict experimental OpenRouter transport. Never falls back across models."""

    def __init__(
        self,
        api_key: str,
        *,
        max_budget_usd: float = 5.0,
        max_tokens: int = 16384,
        timeout_s: float = 180.0,
        retries: int = 3,
    ) -> None:
        if not (api_key or "").strip():
            raise RuntimeError("Experimental OpenRouter key is required (via OPENROUTER_AUDIT_API_KEY / env)")
        self._api_key = api_key.strip()
        self.max_budget_usd = float(max_budget_usd)
        self.max_tokens = int(max_tokens)
        self.timeout_s = float(timeout_s)
        self.retries = max(1, int(retries))
        self._session = requests.Session()
        self._lock = threading.Lock()
        self._spent_usd = 0.0
        self._catalog: dict[str, dict[str, Any]] = {}
        self.telemetry: list[CallTelemetry] = []

    def _headers(self, include_auth: bool = True) -> dict[str, str]:
        hdrs = {
            "Content-Type": "application/json",
            "HTTP-Referer": "https://relativclips.com",
            "X-Title": "RelatiV Model Audit (Experimental)",
        }
        if include_auth:
            hdrs["Authorization"] = f"Bearer {self._api_key}"
        return hdrs

    def check_key_and_catalog(self, specs: list[AuditModelSpec]) -> dict[str, Any]:
        key_resp = self._session.get(f"{OPENROUTER_API}/key", headers=self._headers(True), timeout=20)
        key_resp.raise_for_status()
        key_data = (key_resp.json() or {}).get("data") or {}

        cat_resp = self._session.get(f"{OPENROUTER_API}/models", headers=self._headers(False), timeout=30)
        cat_resp.raise_for_status()
        self._catalog = {
            m["id"]: m
            for m in (cat_resp.json() or {}).get("data", [])
            if isinstance(m, dict) and "id" in m
        }
        missing = [s.slug for s in specs if s.slug not in self._catalog]
        if missing:
            raise RuntimeError(f"OpenRouter catalog missing model slug(s): {missing}")
        return {
            "label": key_data.get("label"),
            "limit": key_data.get("limit"),
            "limit_remaining": key_data.get("limit_remaining"),
            "include_byok_in_limit": key_data.get("include_byok_in_limit"),
            "expires_at": key_data.get("expires_at"),
            "models_verified": [s.slug for s in specs],
        }

    def probe_model_routing(self, specs: list[AuditModelSpec]) -> dict[str, str | None]:
        """Run a minimal 1-token chat completion probe per model to verify live workspace routing."""
        statuses: dict[str, str | None] = {}
        for spec in specs:
            try:
                resp = self._session.post(
                    f"{OPENROUTER_API}/chat/completions",
                    headers=self._headers(True),
                    json={
                        "model": spec.slug,
                        "max_tokens": 16,
                        "messages": [{"role": "user", "content": "OK"}],
                    },
                    timeout=(10.0, 25.0),
                )
                if resp.status_code < 400:
                    statuses[spec.slug] = None
                else:
                    statuses[spec.slug] = f"HTTP {resp.status_code}: {resp.text[:220]}"
            except Exception as exc:
                statuses[spec.slug] = f"{type(exc).__name__}: {exc}"
        return statuses

    def _compute_cost(self, spec: AuditModelSpec, usage: dict[str, Any]) -> tuple[float, bool]:
        raw_cost = usage.get("cost")
        if raw_cost is not None:
            try:
                return float(raw_cost), False
            except (TypeError, ValueError):
                pass
        in_tok = int(usage.get("prompt_tokens") or 0)
        out_tok = int(usage.get("completion_tokens") or 0)
        cat = self._catalog.get(spec.slug)
        if cat and isinstance(cat.get("pricing"), dict):
            try:
                in_rate = float(cat["pricing"].get("prompt") or 0.0)
                out_rate = float(cat["pricing"].get("completion") or 0.0)
                return in_tok * in_rate + out_tok * out_rate, True
            except (TypeError, ValueError):
                pass
        return (in_tok / 1_000_000.0) * spec.input_usd_per_m + (out_tok / 1_000_000.0) * spec.output_usd_per_m, True

    def spent_usd(self) -> float:
        with self._lock:
            return round(self._spent_usd, 6)

    def generate(self, model_identifier: str, user_prompt: str, *, stage: str) -> str:
        """Call a single audit model through OpenRouter with strict system prompt matching."""
        spec = get_audit_model(model_identifier)
        with self._lock:
            if self._spent_usd >= self.max_budget_usd:
                raise AuditBudgetExceeded(
                    f"Audit budget reached (${self._spent_usd:.4f} >= ${self.max_budget_usd:.4f})"
                )

        from backend.taste.icl import select_system_prompt
        system_prompt = select_system_prompt(user_prompt)

        cat_meta = self._catalog.get(spec.slug) or {}
        supported_params = set(cat_meta.get("supported_parameters") or [])
        allow_temp = not supported_params or "temperature" in supported_params
        allow_json_mode = not supported_params or "response_format" in supported_params

        body: dict[str, Any] = {
            "model": spec.slug,
            "max_tokens": self.max_tokens,
            "usage": {"include": True},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if allow_temp:
            body["temperature"] = 0.2
        if allow_json_mode:
            body["response_format"] = {"type": "json_object"}
        # Selection prompts need the whole budget for JSON, not hidden reasoning.
        # All audit models advertise reasoning/reasoning_effort; none is the
        # reliable setting for a bounded scout/director response.
        allow_reasoning = (
            not supported_params
            or "reasoning" in supported_params
            or "reasoning_effort" in supported_params
        )
        if allow_reasoning:
            body["reasoning"] = {"effort": "none"}

        attempt = 0
        used_json_mode = allow_json_mode
        json_stripped = False
        temp_stripped = False
        reasoning_stripped = False
        last_err = "unknown error"
        started = time.monotonic()

        while attempt < self.retries:
            try:
                resp = self._session.post(
                    f"{OPENROUTER_API}/chat/completions",
                    headers=self._headers(True),
                    json=body,
                    timeout=(15.0, self.timeout_s),
                )
                if resp.status_code == 400 and "response_format" in body and not json_stripped:
                    body.pop("response_format")
                    json_stripped = True
                    used_json_mode = False
                    continue
                if resp.status_code == 400 and "temperature" in body and not temp_stripped:
                    body.pop("temperature")
                    temp_stripped = True
                    continue
                if resp.status_code == 400 and "reasoning" in body and not reasoning_stripped:
                    body.pop("reasoning")
                    reasoning_stripped = True
                    continue
                if resp.status_code in RETRYABLE_STATUS:
                    last_err = f"HTTP {resp.status_code}: {resp.text[:240]}"
                    attempt += 1
                    if attempt < self.retries:
                        retry_after = resp.headers.get("Retry-After")
                        wait_s = float(retry_after) if retry_after and retry_after.isdigit() else (2 ** attempt) * 2
                        time.sleep(min(wait_s, 30.0))
                    continue
                if resp.status_code >= 400:
                    last_err = f"HTTP {resp.status_code}: {resp.text[:300]}"
                    break

                payload = resp.json()
                if "error" in payload:
                    err_obj = payload["error"]
                    last_err = json.dumps(err_obj) if isinstance(err_obj, dict) else str(err_obj)
                    attempt += 1
                    if attempt < self.retries:
                        time.sleep(min(2 ** attempt, 15.0))
                    continue

                choice = (payload.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                raw_text = msg.get("content") or ""
                usage = payload.get("usage") or {}
                out_details = usage.get("completion_tokens_details") or {}
                in_details = usage.get("prompt_tokens_details") or {}

                in_tok = int(usage.get("prompt_tokens") or 0)
                out_tok = int(usage.get("completion_tokens") or 0)
                reasoning_tok = int(out_details.get("reasoning_tokens") or 0)
                cached_tok = int(in_details.get("cached_tokens") or 0)
                cost_usd, estimated = self._compute_cost(spec, usage)
                latency_s = time.monotonic() - started

                strict_ok, extracted_ok, had_think, had_fence, cleaned_text = extract_json_payload(raw_text)
                err_msg = None if raw_text.strip() else f"empty content (finish_reason={choice.get('finish_reason')})"

                tel = CallTelemetry(
                    model_slug=spec.slug,
                    stage=stage,
                    attempt_count=attempt + 1,
                    latency_s=latency_s,
                    prompt_tokens=in_tok,
                    completion_tokens=out_tok,
                    reasoning_tokens=reasoning_tok,
                    cached_tokens=cached_tok,
                    cost_usd=cost_usd,
                    cost_estimated=estimated,
                    finish_reason=choice.get("finish_reason"),
                    strict_json_ok=strict_ok,
                    extracted_json_ok=extracted_ok,
                    had_think_block=had_think,
                    had_code_fence=had_fence,
                    used_json_mode=used_json_mode,
                    error=err_msg,
                    raw_text=raw_text,
                    cleaned_text=cleaned_text,
                )
                with self._lock:
                    self._spent_usd += cost_usd
                    self.telemetry.append(tel)
                if not err_msg:
                    return cleaned_text
                last_err = err_msg
                attempt += 1
                if attempt < self.retries:
                    time.sleep(min(2 ** attempt, 15.0))
                    continue
                raise RuntimeError(f"Audit model {spec.slug} ({stage}) failed without fallback: {last_err}")
            except AuditBudgetExceeded:
                raise
            except RuntimeError as exc:
                if f"Audit model {spec.slug} ({stage}) failed without fallback:" in str(exc):
                    raise
                last_err = f"{type(exc).__name__}: {exc}"
                attempt += 1
                if attempt < self.retries:
                    time.sleep(min(2 ** attempt, 15.0))
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                attempt += 1
                if attempt < self.retries:
                    time.sleep(min(2 ** attempt, 15.0))

        latency_s = time.monotonic() - started
        tel = CallTelemetry(
            model_slug=spec.slug,
            stage=stage,
            attempt_count=max(1, attempt),
            latency_s=latency_s,
            prompt_tokens=0,
            completion_tokens=0,
            reasoning_tokens=0,
            cached_tokens=0,
            cost_usd=0.0,
            cost_estimated=False,
            finish_reason=None,
            strict_json_ok=False,
            extracted_json_ok=False,
            had_think_block=False,
            had_code_fence=False,
            used_json_mode=used_json_mode,
            error=last_err,
        )
        with self._lock:
            self.telemetry.append(tel)
        raise RuntimeError(f"Audit model {spec.slug} ({stage}) failed without fallback: {last_err}")

    def telemetry_for(self, model_slug: str) -> list[CallTelemetry]:
        with self._lock:
            return [t for t in self.telemetry if t.model_slug == model_slug]
