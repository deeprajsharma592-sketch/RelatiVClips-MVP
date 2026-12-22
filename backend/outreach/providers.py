"""Runtime-only DeepSeek key ring with ordered fallback.

Keys are supplied by the founder from the admin console and are held in
process memory only. They are never written to the database, disk, logs, or
audit records. A backend restart clears them by design.

Fallback behaviour:
- keys are tried in the order the founder entered them
- a failing key is put on a short cooldown and the next key is tried
- authentication / billing failures cool down for an hour, rate limits for a
  minute, and transient/network failures for five minutes
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

import httpx

log = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
# DeepSeek V3 (`deepseek-chat` / `deepseek-reasoner`) was retired 2026-07-24.
# Native DeepSeek serves V4.1 Flash as ``deepseek-flash``; OpenRouter uses the
# namespaced slug. Never fall back to a V3 ID, even from a stale admin draft.
NATIVE_DEFAULT_MODEL = "deepseek-flash"
OPENROUTER_DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash-1017"
DEFAULT_MODEL = NATIVE_DEFAULT_MODEL
KEY_TTL_SECONDS = 12 * 60 * 60
_RETIRED_MODEL_RE = re.compile(
    r"(?:^|/)(?:deepseek-chat|deepseek-reasoner|deepseek-r1|deepseek-v3)(?:$|[.\-:/])",
    re.IGNORECASE,
)


def is_retired_model(model: str) -> bool:
    """True for V3-era DeepSeek IDs that must never be called again."""
    return bool(_RETIRED_MODEL_RE.search((model or "").strip()))


def default_model_for(base_url: str) -> str:
    return (
        OPENROUTER_DEFAULT_MODEL
        if "openrouter.ai" in (base_url or "").lower()
        else NATIVE_DEFAULT_MODEL
    )


def resolve_model(model: Optional[str], base_url: str) -> str:
    """Replace an empty or retired model with the current provider default."""
    candidate = (model or "").strip()
    if candidate and not is_retired_model(candidate):
        return candidate
    fallback = default_model_for(base_url)
    if candidate:
        log.warning("Ignoring retired outreach model %r; using %s", candidate, fallback)
    return fallback


_COOLDOWN_AUTH = 60 * 60
_COOLDOWN_RATE = 60
_COOLDOWN_TRANSIENT = 5 * 60


class OutreachProviderError(RuntimeError):
    """Base error for outreach model calls."""


class NoProviderKeys(OutreachProviderError):
    pass


class AllProvidersFailed(OutreachProviderError):
    pass


def mask_key(key: str) -> str:
    cleaned = key.strip()
    if len(cleaned) <= 8:
        return "••••"
    return f"{cleaned[:4]}…{cleaned[-4:]}"


@dataclass
class KeyState:
    key: str
    added_at: float = field(default_factory=time.time)
    cooldown_until: float = 0.0
    last_error: str = ""
    failures: int = 0
    successes: int = 0

    def available(self, now: Optional[float] = None) -> bool:
        return (now or time.time()) >= self.cooldown_until

    def public(self) -> dict[str, Any]:
        now = time.time()
        return {
            "masked": mask_key(self.key),
            "available": self.available(now),
            "cooldown_seconds": max(0, int(self.cooldown_until - now)),
            "failures": self.failures,
            "successes": self.successes,
            "last_error": self.last_error[:240],
        }


class KeyRing:
    def __init__(self) -> None:
        self._keys: list[KeyState] = []
        self._base_url = DEFAULT_BASE_URL
        self._model = DEFAULT_MODEL
        self._configured_at = 0.0
        self._lock = asyncio.Lock()

    def _expired(self) -> bool:
        return bool(self._keys) and (time.time() - self._configured_at) > KEY_TTL_SECONDS

    def _prune(self) -> None:
        if self._expired():
            self._keys = []
            self._configured_at = 0.0

    async def configure(
        self,
        keys: Iterable[str],
        *,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
    ) -> dict[str, Any]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in keys:
            for part in str(raw).replace("\n", ",").split(","):
                key = part.strip()
                if key and key not in seen:
                    seen.add(key)
                    cleaned.append(key)
        if not cleaned:
            raise ValueError("At least one API key is required")

        url = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
        if not url.startswith(("https://", "http://localhost", "http://127.0.0.1")):
            raise ValueError("Provider base URL must use HTTPS (or localhost for development)")

        async with self._lock:
            self._keys = [KeyState(key=key) for key in cleaned]
            self._base_url = url
            self._model = resolve_model(model, url)
            self._configured_at = time.time()
            return self._status_locked()

    async def clear(self) -> None:
        async with self._lock:
            self._keys = []
            self._configured_at = 0.0

    def _status_locked(self) -> dict[str, Any]:
        self._prune()
        return {
            "configured": bool(self._keys),
            "base_url": self._base_url,
            "model": self._model,
            "keys": [state.public() for state in self._keys],
            "expires_in_seconds": (
                max(0, int(KEY_TTL_SECONDS - (time.time() - self._configured_at)))
                if self._keys else 0
            ),
        }

    async def status(self) -> dict[str, Any]:
        async with self._lock:
            return self._status_locked()

    def _snapshot(self) -> tuple[list[KeyState], str, str]:
        self._prune()
        return list(self._keys), self._base_url, self._model

    async def _record_failure(self, key: str, message: str, cooldown: int) -> None:
        async with self._lock:
            for state in self._keys:
                if state.key == key:
                    state.failures += 1
                    state.last_error = message
                    state.cooldown_until = time.time() + cooldown
                    break

    async def _record_success(self, key: str) -> None:
        async with self._lock:
            for state in self._keys:
                if state.key == key:
                    state.successes += 1
                    state.cooldown_until = 0.0
                    state.last_error = ""
                    break

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.4,
        max_tokens: int = 1400,
        json_mode: bool = True,
    ) -> dict[str, Any]:
        """Call the first healthy key, falling back in order on failure."""
        keys, base_url, model = self._snapshot()
        if not keys:
            raise NoProviderKeys(
                "No outreach API keys are loaded. Add 2–3 DeepSeek keys in the admin console; they stay in memory only."
            )

        errors: list[str] = []
        for state in keys:
            if not state.available():
                errors.append(f"{mask_key(state.key)} cooling down")
                continue

            payload: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "stream": False,
            }
            if json_mode:
                payload["response_format"] = {"type": "json_object"}

            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(75.0, connect=15.0)) as client:
                    response = await client.post(
                        f"{base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {state.key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                if response.status_code == 401 or response.status_code == 402 or response.status_code == 403:
                    await self._record_failure(state.key, f"HTTP {response.status_code}", _COOLDOWN_AUTH)
                    errors.append(f"{mask_key(state.key)} rejected ({response.status_code})")
                    continue
                if response.status_code == 429:
                    await self._record_failure(state.key, "HTTP 429 rate limited", _COOLDOWN_RATE)
                    errors.append(f"{mask_key(state.key)} rate limited")
                    continue
                if response.status_code >= 500:
                    await self._record_failure(state.key, f"HTTP {response.status_code}", _COOLDOWN_TRANSIENT)
                    errors.append(f"{mask_key(state.key)} provider error ({response.status_code})")
                    continue
                if response.status_code >= 400:
                    await self._record_failure(state.key, f"HTTP {response.status_code}", _COOLDOWN_TRANSIENT)
                    errors.append(f"{mask_key(state.key)} request rejected ({response.status_code})")
                    continue

                body = response.json()
                content = (
                    body.get("choices", [{}])[0]
                    .get("message", {})
                    .get("content", "")
                )
                if not content:
                    await self._record_failure(state.key, "Empty completion", _COOLDOWN_TRANSIENT)
                    errors.append(f"{mask_key(state.key)} returned an empty completion")
                    continue

                await self._record_success(state.key)
                return {
                    "content": content,
                    "model": body.get("model") or model,
                    "provider": "deepseek-compatible",
                    "key": mask_key(state.key),
                    "usage": body.get("usage") or {},
                }
            except httpx.TimeoutException:
                await self._record_failure(state.key, "Request timed out", _COOLDOWN_TRANSIENT)
                errors.append(f"{mask_key(state.key)} timed out")
            except httpx.HTTPError as exc:
                await self._record_failure(state.key, type(exc).__name__, _COOLDOWN_TRANSIENT)
                errors.append(f"{mask_key(state.key)} network error")
            except Exception as exc:  # malformed response, JSON decode, etc.
                await self._record_failure(state.key, type(exc).__name__, _COOLDOWN_TRANSIENT)
                errors.append(f"{mask_key(state.key)} failed: {type(exc).__name__}")

        raise AllProvidersFailed(
            "Every outreach key failed. " + "; ".join(errors[-4:]) + ". Add a fresh key or retry after cooldown."
        )


key_ring = KeyRing()
