"""Provider chain: order, the Jarvislabs link, and the loud empty-chain line.

No test here touches the network: httpx.Client is replaced with a fake that
records the payload. Secrets are never read from a real .env — values are
monkeypatched placeholders.
"""

from __future__ import annotations

import importlib
import logging

import pytest

import backend.llm.chain as chain_module
import backend.utils.config as config_module
from backend.llm.chain import (
    EMPTY_CHAIN_MESSAGE,
    JARVISLABS_PROVIDER,
    available_providers,
    call_with_fallback,
)


def _reload(monkeypatch, env: dict[str, str]):
    for key in (
        "ANTHROPIC_API_KEY",
        "OPENROUTER_API_KEY",
        "DEEPSEEK_API_KEY",
        "JARVISLABS_API_KEY",
        "JARVISLABS_BASE_URL",
        "JARVISLABS_MODEL",
        "JARVISLABS_REASONING_EFFORT",
    ):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    importlib.reload(config_module)
    importlib.reload(chain_module)
    return chain_module


class _FakeResponse:
    status_code = 200

    def __init__(self, content: str = '{"picks": []}'):
        self._content = content
        self.text = content

    def json(self):
        return {
            "model": "deepseek-v4.1-flash-1017",
            "choices": [{"message": {"content": self._content}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 4},
        }


class _FakeHTTPXClient:
    payloads: list[dict] = []

    def __init__(self, *args, **kwargs):
        self.timeout = kwargs.get("timeout")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, json=None, headers=None):
        type(self).payloads.append({"url": url, "json": json, "headers": headers})
        return _FakeResponse()


@pytest.fixture
def fake_httpx(monkeypatch):
    import httpx

    _FakeHTTPXClient.payloads = []
    monkeypatch.setattr(httpx, "Client", _FakeHTTPXClient)
    return _FakeHTTPXClient


def test_only_jarvislabs_key_builds_a_working_chain(monkeypatch, fake_httpx):
    chain = _reload(
        monkeypatch,
        {
            "JARVISLABS_API_KEY": "placeholder-jarvislabs-key",
            "JARVISLABS_BASE_URL": "https://models.example.invalid/v1",
            "JARVISLABS_MODEL": "deepseek-v4.1-flash-1017",
        },
    )

    providers = [name for name, _fn in chain._provider_chain()]
    assert providers == [JARVISLABS_PROVIDER]
    assert JARVISLABS_PROVIDER in chain.available_providers()

    text, provider = chain.call_with_fallback("Return JSON only.")
    assert provider == JARVISLABS_PROVIDER
    assert text == '{"picks": []}'

    payload = fake_httpx.payloads[0]["json"]
    assert payload["model"] == "deepseek-v4.1-flash-1017"
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["reasoning_effort"] == "none"
    assert payload["messages"][0]["role"] == "system"
    assert payload["messages"][1] == {"role": "user", "content": "Return JSON only."}
    assert fake_httpx.payloads[0]["url"].endswith("/chat/completions")


def test_jarvislabs_reasoning_effort_is_overridable(monkeypatch, fake_httpx):
    chain = _reload(
        monkeypatch,
        {
            "JARVISLABS_API_KEY": "placeholder",
            "JARVISLABS_BASE_URL": "https://models.example.invalid/v1",
            "JARVISLABS_MODEL": "deepseek-v4.1-flash-1017",
            "JARVISLABS_REASONING_EFFORT": "low",
        },
    )
    chain.call_with_fallback("prompt")
    assert fake_httpx.payloads[0]["json"]["reasoning_effort"] == "low"


def test_no_keys_returns_none_and_logs_one_clear_line(monkeypatch, caplog):
    chain = _reload(monkeypatch, {})
    assert chain._provider_chain() == []
    assert chain.available_providers() == []

    caplog.set_level(logging.WARNING, logger="backend.llm.chain")
    text, provider = chain.call_with_fallback("prompt")

    assert (text, provider) == (None, None)
    messages = [r.getMessage() for r in caplog.records if r.getMessage() == EMPTY_CHAIN_MESSAGE]
    assert messages == [EMPTY_CHAIN_MESSAGE], "the empty chain must log exactly once, clearly"
    assert "no LLM key configured" in EMPTY_CHAIN_MESSAGE


def test_full_chain_order_is_frozen(monkeypatch):
    chain = _reload(
        monkeypatch,
        {
            "ANTHROPIC_API_KEY": "placeholder-anthropic",
            "OPENROUTER_API_KEY": "placeholder-openrouter",
            "JARVISLABS_API_KEY": "placeholder-jarvislabs",
            "JARVISLABS_BASE_URL": "https://models.example.invalid/v1",
            "JARVISLABS_MODEL": "deepseek-v4.1-flash-1017",
        },
    )

    providers = [name for name, _fn in chain._provider_chain()]
    assert providers == [
        "anthropic_direct_haiku_5_5",
        "openrouter_haiku_5_5",
        JARVISLABS_PROVIDER,
        "openrouter_deepseek_v4_1_flash_1017",
    ]
    assert available_providers() == [
        "anthropic_direct_haiku_5_5",
        "openrouter_haiku_5_5",
        JARVISLABS_PROVIDER,
        "openrouter_deepseek_v4_1_flash_1017",
    ]


def test_unconfigured_providers_are_skipped(monkeypatch):
    chain = _reload(
        monkeypatch,
        {
            "OPENROUTER_API_KEY": "placeholder-openrouter",
        },
    )
    providers = [name for name, _fn in chain._provider_chain()]
    assert providers == ["openrouter_haiku_5_5", "openrouter_deepseek_v4_1_flash_1017"]


def test_deepseek_default_model_is_not_the_retired_one(monkeypatch):
    _reload(monkeypatch, {})
    assert config_module.DEEPSEEK_MODEL != "deepseek-chat"
    assert config_module.DEEPSEEK_MODEL == "deepseek-v4.1-flash-1017"
    assert config_module.JARVISLABS_MODEL == "deepseek-v4.1-flash-1017"
