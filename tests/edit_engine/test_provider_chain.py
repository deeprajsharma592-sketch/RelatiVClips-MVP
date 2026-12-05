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
        "EDIT_LLM_API_KEY",
        "EDIT_LLM_BASE_URL",
        "EDIT_LLM_MODEL",
        "SCOUT_LLM_API_KEY",
        "SCOUT_LLM_BASE_URL",
        "SCOUT_LLM_MODEL",
    ):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    importlib.reload(config_module)
    # python-dotenv may repopulate the edit-engine fallback from the developer's
    # local .env during the reload. Keep this test helper hermetic.
    for key in ("EDIT_LLM_API_KEY", "EDIT_LLM_BASE_URL", "EDIT_LLM_MODEL"):
        if key not in env:
            monkeypatch.delenv(key, raising=False)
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


def test_v3_and_check_pass_prompts_do_not_receive_v2_relativsauce_schema(monkeypatch, fake_httpx):
    from backend.taste.icl import (
        CHECK_PASS_LLM_SYSTEM_PROMPT,
        RELATIVSAUCE_SYSTEM_PROMPT,
        SELECTION_PROMPT_MARKER,
        V3_SYSTEM_PROMPT,
    )

    chain = _reload(monkeypatch, {"JARVISLABS_API_KEY": "placeholder-jarvislabs"})
    chain.call_with_fallback(f"{SELECTION_PROMPT_MARKER}\nCANDIDATES (1):\n[1] t=0-20s")
    assert fake_httpx.payloads[0]["json"]["messages"][0]["content"] == V3_SYSTEM_PROMPT

    chain.call_with_fallback('CLIP TO CHECK:\n{"verdict": "pass", "suggested_start": null}')
    assert fake_httpx.payloads[1]["json"]["messages"][0]["content"] == CHECK_PASS_LLM_SYSTEM_PROMPT

    chain.call_with_fallback("NICHE: podcast\nTRANSCRIPT:\nL0000|0.000|A|Hello")
    assert fake_httpx.payloads[2]["json"]["messages"][0]["content"] == RELATIVSAUCE_SYSTEM_PROMPT


def test_jarvislabs_builder_uses_live_env_when_import_time_key_is_empty(monkeypatch, fake_httpx):
    from backend.llm import chain

    monkeypatch.setattr(chain, "JARVISLABS_API_KEY", "")
    monkeypatch.setenv("JARVISLABS_API_KEY", "live-key")
    monkeypatch.setenv("JARVISLABS_BASE_URL", "https://models.jarvislabs.net/v1")
    monkeypatch.setenv("JARVISLABS_MODEL", "deepseek-v4.1-flash-1017")
    call = chain._build_jarvislabs_callable()
    assert call is not None
    call("Return STRICT JSON {\"clips\": []}")
    payload = fake_httpx.payloads[-1]
    assert payload["headers"]["Authorization"] == "Bearer live-key"


def test_story_director_uses_jarvislabs_when_haiku_is_unconfigured(monkeypatch):
    from backend.llm import chain
    from backend.taste import staged_selection

    monkeypatch.setattr(chain, "_build_claude_callable", lambda: None)
    monkeypatch.setattr(chain, "_build_openrouter_haiku_callable", lambda: None)
    monkeypatch.setattr(chain, "_build_jarvislabs_callable", lambda: (lambda _prompt: '{"picks": []}'))
    monkeypatch.setattr(chain, "_build_openrouter_deepseek_callable", lambda: None)

    text, provider = staged_selection.director_generate("selection prompt")
    assert text == '{"picks": []}'
    assert provider == chain.JARVISLABS_PROVIDER


def test_editor_config_prefers_jarvislabs_over_openrouter_without_deepseek_url_mismatch(monkeypatch, tmp_path):
    import engine_config

    monkeypatch.setattr(engine_config, "_DOTENV_LOADED", True)
    for key in (
        "EDIT_LLM_API_KEY", "EDIT_LLM_BASE_URL", "EDIT_LLM_MODEL",
        "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL",
        "JARVISLABS_API_KEY", "JARVISLABS_BASE_URL", "JARVISLABS_MODEL",
        "OPENROUTER_API_KEY", "OPENROUTER_BASE_URL",
    ):
        monkeypatch.delenv(key, raising=False)

    monkeypatch.setenv("JARVISLABS_API_KEY", "jl-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    cfg = engine_config.llm_config("editor")
    assert cfg.api_key == "jl-key"
    assert cfg.base_url == "https://models.jarvislabs.net/v1"
    assert cfg.model == "deepseek-v4.1-flash-1017"

    monkeypatch.delenv("JARVISLABS_API_KEY")
    cfg_or = engine_config.llm_config("editor")
    assert cfg_or.api_key == "or-key"
    assert cfg_or.base_url == "https://openrouter.ai/api/v1"
    assert cfg_or.model == "deepseek/deepseek-v4.1-flash-1017"

    env_file = tmp_path / ".env"
    env_server = tmp_path / ".env.server"
    env_file.write_text("JARVISLABS_MODEL=from-env\n", encoding="utf-8")
    env_server.write_text("JARVISLABS_API_KEY=from-server\nJARVISLABS_MODEL=from-server\n", encoding="utf-8")
    monkeypatch.delenv("JARVISLABS_MODEL", raising=False)
    engine_config.load_dotenv(env_file)
    engine_config.load_dotenv(env_server)
    assert engine_config.os.environ["JARVISLABS_API_KEY"] == "from-server"
    assert engine_config.os.environ["JARVISLABS_MODEL"] == "from-env"
