"""
LLM chain with circuit breaker and provider fallback.

Goal: never let a single provider failure take down the pipeline.

The production calibration order is fixed and cannot be configured:
  1. Claude Haiku 5.5 via Anthropic
  2. Claude Haiku 5.5 via OpenRouter
  3. DeepSeek V4.1 Flash 1017 via Jarvislabs (the edit engine's own endpoint)
  4. DeepSeek V4.1 Flash 1017 via OpenRouter

No auto-router, latest alias, MiMo, Groq, MiniMax, or other model is allowed
in this path.

On every LLM call failure we update a per-provider circuit breaker. If a
provider has failed N times in a row (default 3), we skip it for the
cooldown window (default 60s) and try the next one in the chain.

Every provider speaks the same strict-JSON contract: the versioned
RelatiVSauce system prompt plus one request-specific user prompt, with
``response_format={"type": "json_object"}``. Anthropic gets its native
Messages payload; the OpenAI-compatible providers get chat/completions.

If all providers fail (or none are configured), we fall back to the
energy-based heuristic via `taste.selector._fallback_selection` -- but the
reason is logged loudly, never silently.
"""
import logging
import os
import time
from threading import RLock
from typing import Callable, List, Optional, Tuple

# Import config FIRST so load_dotenv() has run before reading env.
from ..utils import config  # noqa: F401 — side effect: load_dotenv
from ..utils.config import (
    LLM_PROVIDER,
    LLM_CIRCUIT_BREAKER_THRESHOLD,
    LLM_CIRCUIT_BREAKER_RESET_S,
    ANTHROPIC_API_KEY,
    OPENROUTER_API_KEY,
    JARVISLABS_BASE_URL,
    JARVISLABS_API_KEY,
    JARVISLABS_MODEL,
)

log = logging.getLogger(__name__)

EMPTY_CHAIN_MESSAGE = "selection chain empty: no LLM key configured"
JARVISLABS_PROVIDER = "jarvislabs_deepseek_v4_1_flash_1017"


# --- Circuit breaker state (per-process, in-memory) ---
# Maps provider name -> {"failures": int, "opened_at": float | None}
_BREAKER_STATE: dict = {}
_BREAKER_LOCK = RLock()
_AVAILABLE_CLAUDE_MODELS: Optional[List[str]] = None


def _get_available_claude_models() -> List[str]:
    """Auto-detect valid models directly from Anthropic API to prevent 404 errors."""
    global _AVAILABLE_CLAUDE_MODELS
    if _AVAILABLE_CLAUDE_MODELS is not None:
        return _AVAILABLE_CLAUDE_MODELS
    import httpx
    try:
        with httpx.Client(timeout=5.0, trust_env=False) as client:
            r = client.get(
                "https://api.anthropic.com/v1/models",
                headers={
                    "x-api-key": ANTHROPIC_API_KEY,
                    "anthropic-version": "2023-06-01",
                },
            )
            if r.status_code == 200:
                data = r.json()
                models = [m.get("id") for m in data.get("data", []) if m.get("id")]
                if models:
                    _AVAILABLE_CLAUDE_MODELS = models
                    log.info(f"Discovered available Anthropic models: {models}")
                    return _AVAILABLE_CLAUDE_MODELS
            else:
                log.warning(f"Anthropic /v1/models returned HTTP {r.status_code}: {r.text[:200]}")
    except Exception as e:
        log.warning(f"Could not auto-fetch Anthropic models list: {e}")
    return []


def _breaker_key(provider_name: str) -> str:
    return provider_name.lower()


def _is_breaker_open(provider_name: str) -> bool:
    """Return True if the breaker is open (provider should be skipped)."""
    key = _breaker_key(provider_name)
    with _BREAKER_LOCK:
        st = _BREAKER_STATE.get(key)
        if not st:
            return False
        if st["failures"] < LLM_CIRCUIT_BREAKER_THRESHOLD:
            return False
        opened_at = st.get("opened_at")
        if opened_at is None:
            return False
        # Auto-reset after cooldown
        if time.monotonic() - opened_at > LLM_CIRCUIT_BREAKER_RESET_S:
            log.info(f"Circuit breaker reset for {provider_name}")
            st["failures"] = 0
            st["opened_at"] = None
            return False
        return True


def _record_success(provider_name: str) -> None:
    with _BREAKER_LOCK:
        _BREAKER_STATE[_breaker_key(provider_name)] = {
            "failures": 0,
            "opened_at": None,
        }


def _record_failure(provider_name: str, error: str) -> None:
    with _BREAKER_LOCK:
        key = _breaker_key(provider_name)
        st = _BREAKER_STATE.setdefault(key, {"failures": 0, "opened_at": None})
        st["failures"] += 1
        if st["failures"] >= LLM_CIRCUIT_BREAKER_THRESHOLD and st["opened_at"] is None:
            st["opened_at"] = time.monotonic()
            log.warning(
                f"Circuit breaker OPENED for {provider_name} after "
                f"{st['failures']} consecutive failures. Last error: {error}"
            )


def breaker_status() -> dict:
    """Snapshot of circuit breaker state (for /healthz-style diagnostics)."""
    with _BREAKER_LOCK:
        return {
            k: {
                "failures": v["failures"],
                "opened_at": v["opened_at"],
                "open": _is_breaker_open(k),
            }
            for k, v in _BREAKER_STATE.items()
        }


# --- Provider callable factory ---


def _build_claude_callable() -> Optional[Callable[[str], str]]:
    """Return a callable that calls Claude, or None if not configured."""
    if not ANTHROPIC_API_KEY:
        return None
    try:
        from .claude_client import _build_viral_prompt
    except ImportError:
        return None
    # Use the existing select_clips_with_claude flow, but extract a plain
    # "prompt → text" callable for the chain. We do this by re-using
    # select_clips_with_claude's internal httpx call pattern is heavy; instead
    # we build a simpler "send prompt, return text" wrapper here.
    def _call(prompt: str) -> str:
        from . import cost_control, model_router
        import httpx
        from ..taste.icl import (
            select_system_prompt,
            selection_max_output_tokens_for_prompt,
        )
        max_out = selection_max_output_tokens_for_prompt(
            prompt, ceiling=cost_control.LLM_MAX_OUTPUT_TOKENS,
        )
        # All approved providers share the dynamic calibration instructions.
        system_prompt = select_system_prompt(prompt)
        candidate_models = ["claude-haiku-5-5"]

        last_error = None
        for current_model in candidate_models:
            try:
                print(f"[Claude] Calling Anthropic API with model: {current_model}...")
                system_payload = (
                    [{
                        "type": "text",
                        "text": system_prompt,
                        "cache_control": {"type": "ephemeral"},
                    }]
                    if len(system_prompt) >= 2000
                    else system_prompt
                )
                with httpx.Client(timeout=45.0, trust_env=False) as client:
                    payload = {
                        "model": current_model,
                        "max_tokens": max_out,
                        # Cache only the long V2 master prompt; short stage-specific
                        # system prompts (V3 / check-pass) are sent as plain text.
                        "system": system_payload,
                        "messages": [{"role": "user", "content": prompt}],
                    }
                    # Claude Haiku 5.5 defaults to extended thinking, which can consume
                    # all max_tokens before emitting JSON. Disable thinking at source.
                    if current_model.startswith("claude-haiku-5-5"):
                        payload["thinking"] = {"type": "disabled"}
                    r = client.post(
                        "https://api.anthropic.com/v1/messages",
                        headers={
                            "x-api-key": ANTHROPIC_API_KEY,
                            "anthropic-version": "2023-06-01",
                            "anthropic-beta": "prompt-caching-2024-07-31",
                            "content-type": "application/json",
                        },
                        json=payload,
                    )
                if r.status_code == 200:
                    body = r.json()
                    usage = body.get("usage", {})
                    in_tok = int(usage.get("input_tokens", 0))
                    out_tok = int(usage.get("output_tokens", 0))
                    cache_read = int(usage.get("cache_read_input_tokens", 0))
                    if in_tok or out_tok:
                        cost_control.record_call(current_model, in_tok, out_tok, cache_read=cache_read)
                        est_cost = cost_control.estimate_cost_usd(
                            current_model, in_tok, out_tok, cache_read=cache_read
                        )
                        model_router.record_pick(current_model, est_cost)
                    for block in body.get("content", []):
                        if block.get("type") == "text":
                            print(f"[Claude] SUCCESS with {current_model} (tokens: in={in_tok}, out={out_tok})")
                            return block.get("text", "")
                    full_text = "".join(b.get("text", "") for b in body.get("content", []) if isinstance(b, dict))
                    if full_text:
                        print(f"[Claude] SUCCESS with {current_model} (combined text, tokens: in={in_tok}, out={out_tok})")
                        return full_text
                    raise RuntimeError(f"Claude returned no text block: {body}")
                last_error = f"Claude API error {r.status_code}: {r.text[:300]}"
                print(f"[Claude] Model {current_model} returned HTTP {r.status_code}: {r.text[:150]}")
                continue
            except Exception as exc:
                last_error = f"Claude model {current_model} call exception: {exc}"
                print(f"[Claude] Model {current_model} exception: {exc}")
                continue
        raise RuntimeError(last_error or "Claude API call failed")

    return _call


def _build_openrouter_haiku_callable() -> Optional[Callable[[str], str]]:
    if not OPENROUTER_API_KEY:
        return None
    from .openrouter_client import generate_haiku
    return generate_haiku


def _jarvislabs_reasoning_effort() -> str:
    """Selection runs with reasoning off by default: taste needs no chain of thought."""
    raw = (os.getenv("JARVISLABS_REASONING_EFFORT", "none") or "none").strip().lower()
    return raw if raw in ("none", "minimal", "low", "medium", "high") else "none"


def _build_jarvislabs_callable() -> Optional[Callable[[str], str]]:
    """DeepSeek V4.1 Flash on Jarvislabs' OpenAI-compatible endpoint.

    Same strict-JSON contract as the OpenRouter transports: byte-stable
    RelatiVSauce system prompt + request-specific user prompt. ``reasoning_effort``
    is sent explicitly (default ``none``); the field is only ever sent to this
    provider, never to Anthropic's native Messages API.
    """
    # ``backend.utils.config`` exposes import-time constants. In the lean edit
    # venv, python-dotenv is intentionally optional, so the key can be loaded
    # later by engine_config. Read the live environment as well, including the
    # edit endpoint fallback used by local and self-hosted deployments.
    api_key = (
        JARVISLABS_API_KEY
        or os.getenv("JARVISLABS_API_KEY", "").strip()
        or os.getenv("EDIT_LLM_API_KEY", "").strip()
    )
    base_url = (
        os.getenv("EDIT_LLM_BASE_URL", "").strip()
        if os.getenv("EDIT_LLM_API_KEY", "").strip() and not os.getenv("JARVISLABS_API_KEY", "").strip()
        else os.getenv("JARVISLABS_BASE_URL", "").strip()
    ) or JARVISLABS_BASE_URL
    model = (
        os.getenv("EDIT_LLM_MODEL", "").strip()
        if os.getenv("EDIT_LLM_API_KEY", "").strip() and not os.getenv("JARVISLABS_API_KEY", "").strip()
        else os.getenv("JARVISLABS_MODEL", "").strip()
    ) or JARVISLABS_MODEL
    if not (api_key and base_url and model):
        return None
    from ..taste.icl import (
        select_system_prompt,
        selection_max_output_tokens_for_prompt,
    )

    endpoint = base_url.rstrip("/")
    if not endpoint.endswith("/chat/completions"):
        endpoint = f"{endpoint}/chat/completions"

    def _call(prompt: str) -> str:
        import httpx

        from . import cost_control

        payload = {
            "model": model,
            "max_tokens": selection_max_output_tokens_for_prompt(
                prompt, ceiling=cost_control.LLM_MAX_OUTPUT_TOKENS,
            ),
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": select_system_prompt(prompt)},
                {"role": "user", "content": prompt},
            ],
        }
        effort = _jarvislabs_reasoning_effort()
        payload["reasoning_effort"] = effort

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        with httpx.Client(timeout=45.0, trust_env=False) as client:
            response = client.post(endpoint, json=payload, headers=headers)
        if response.status_code != 200:
            raise RuntimeError(
                f"Jarvislabs {model} error {response.status_code}: {response.text[:300]}"
            )
        body = response.json()
        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"Jarvislabs {model} response missing content") from exc
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        content = str(content or "")
        if not content.strip():
            raise RuntimeError(f"Jarvislabs {model} returned empty content")

        usage = body.get("usage") or {}
        input_tokens = int(usage.get("prompt_tokens") or 0)
        output_tokens = int(usage.get("completion_tokens") or 0)
        if input_tokens or output_tokens:
            cost_control.record_call(model, input_tokens, output_tokens)
        return content

    return _call


def _build_openrouter_deepseek_callable() -> Optional[Callable[[str], str]]:
    if not OPENROUTER_API_KEY:
        return None
    from .openrouter_client import generate_deepseek
    return generate_deepseek


# --- The chain ---


def _provider_chain(provider_override: Optional[str] = None) -> List[Tuple[str, Callable[[str], str]]]:
    """Return the immutable approved chain; ``provider_override`` is ignored."""
    claude = _build_claude_callable()
    openrouter_haiku = _build_openrouter_haiku_callable()
    jarvislabs_deepseek = _build_jarvislabs_callable()
    openrouter_deepseek = _build_openrouter_deepseek_callable()
    chain: List[Tuple[str, Callable[[str], str]]] = []
    if claude:
        chain.append(("anthropic_direct_haiku_5_5", claude))
    if openrouter_haiku:
        chain.append(("openrouter_haiku_5_5", openrouter_haiku))
    if jarvislabs_deepseek:
        chain.append((JARVISLABS_PROVIDER, jarvislabs_deepseek))
    if openrouter_deepseek:
        chain.append(("openrouter_deepseek_v4_1_flash_1017", openrouter_deepseek))
    return chain


def call_with_fallback(
    prompt: str,
    provider_override: Optional[str] = None,
    *,
    max_clips: Optional[int] = None,
    alternate_clips: Optional[int] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """Try each provider in the chain until one succeeds.

    Returns (response_text, provider_name_used). Both are None on total
    failure — caller must then use the energy-based fallback, and this
    function has already logged why.
    """
    if max_clips is not None or alternate_clips is not None:
        from ..taste.icl import ensure_prompt_clip_targets
        prompt = ensure_prompt_clip_targets(
            prompt,
            max_clips=max_clips,
            alternate_clips=alternate_clips,
        )
    chain = _provider_chain(provider_override)
    if not chain:
        # One loud line: an unconfigured chain means the heuristic fallback is
        # expected. A configured-but-failing chain never takes this path.
        log.warning(EMPTY_CHAIN_MESSAGE)
        return None, None

    deadline = time.monotonic() + 60
    for name, fn in chain:
        if time.monotonic() >= deadline:
            break
        if _is_breaker_open(name):
            log.info(f"Skipping {name}: circuit breaker open")
            continue
        try:
            text = fn(prompt)
            if text:
                _record_success(name)
                log.info(f"LLM call succeeded via {name}")
                return text, name
        except Exception as e:
            _record_failure(name, str(e)[:200])
            log.warning(f"LLM call via {name} failed: {e}")
            continue

    log.warning("All LLM providers failed (or breakers open)")
    return None, None


def available_providers() -> List[str]:
    """Return the names of providers that are configured, in chain order."""
    names = []
    if ANTHROPIC_API_KEY:
        names.append("anthropic_direct_haiku_5_5")
    if OPENROUTER_API_KEY:
        names.append("openrouter_haiku_5_5")
    if JARVISLABS_API_KEY and JARVISLABS_BASE_URL and JARVISLABS_MODEL:
        names.append(JARVISLABS_PROVIDER)
    if OPENROUTER_API_KEY:
        names.append("openrouter_deepseek_v4_1_flash_1017")
    return names


def chain_status() -> dict:
    """Health summary: which providers are configured, breaker states,
    current LLM_PROVIDER mode. Useful for ops dashboards."""
    return {
        "mode": LLM_PROVIDER,
        "providers_configured": available_providers(),
        "circuit_breakers": breaker_status(),
    }
