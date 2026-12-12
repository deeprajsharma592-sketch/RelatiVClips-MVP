"""Price-capped OpenRouter routing and DeepSeek transport fallback."""
import json

import pytest

from backend.llm import chain, cost_control, openrouter_client
from backend.taste import staged_selection


class _Response:
    status_code = 200
    text = ""

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def _body(cost: float = 0.0001) -> dict:
    return {
        "choices": [{"message": {"content": json.dumps({"status": "ok"})}}],
        "usage": {"prompt_tokens": 1200, "completion_tokens": 300, "cost": cost},
        "provider": "Sail Research",
    }


def test_provider_preferences_default(monkeypatch):
    for name in (
        "OPENROUTER_PROVIDER_SORT",
        "OPENROUTER_MAX_INPUT_USD_PER_M",
        "OPENROUTER_MAX_OUTPUT_USD_PER_M",
    ):
        monkeypatch.delenv(name, raising=False)
    assert openrouter_client.provider_preferences() == {
        "sort": "price",
        "max_price": {"prompt": 0.10, "completion": 1.00},
    }


def test_provider_preferences_env_override(monkeypatch):
    monkeypatch.setenv("OPENROUTER_PROVIDER_SORT", "throughput")
    monkeypatch.setenv("OPENROUTER_MAX_INPUT_USD_PER_M", "0.25")
    monkeypatch.setenv("OPENROUTER_MAX_OUTPUT_USD_PER_M", "2.5")
    assert openrouter_client.provider_preferences() == {
        "sort": "throughput",
        "max_price": {"prompt": 0.25, "completion": 2.5},
    }


def test_invalid_sort_falls_back_to_price(monkeypatch):
    monkeypatch.setenv("OPENROUTER_PROVIDER_SORT", "fastest")
    assert openrouter_client.provider_preferences()["sort"] == "price"


def test_generate_sends_price_cap_and_records_billed_cost(monkeypatch):
    captured = {}

    class _Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def post(self, url, json, headers):
            captured.update(json)
            return _Response(_body(cost=0.0001))

    monkeypatch.setattr(openrouter_client, "OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(openrouter_client.httpx, "Client", _Client)
    cost_control.reset_state()

    openrouter_client._generate("prompt", model=openrouter_client.OPENROUTER_DEEPSEEK_MODEL)

    assert captured["provider"] == {
        "sort": "price",
        "max_price": {"prompt": 0.10, "completion": 1.00},
    }
    assert captured["usage"] == {"include": True}
    assert captured["reasoning"] == {"effort": "none"}
    assert cost_control.cost_status()["spent_today_usd"] == pytest.approx(0.0001)


def test_deepseek_selection_prefers_openrouter(monkeypatch):
    calls = []
    monkeypatch.setattr(
        chain,
        "_build_openrouter_deepseek_callable",
        lambda: lambda p: calls.append(("openrouter", p)) or "openrouter",
    )
    monkeypatch.setattr(
        chain,
        "_build_jarvislabs_callable",
        lambda: lambda p: calls.append(("jarvislabs", p)) or "jarvislabs",
    )

    assert chain.deepseek_selection_callable()("hello") == "openrouter"
    assert calls == [("openrouter", "hello")]


def test_deepseek_selection_falls_back_on_price_refusal(monkeypatch):
    calls = []

    def _openrouter(prompt):
        calls.append("openrouter")
        raise RuntimeError("OpenRouter 404: no provider at or below max_price")

    monkeypatch.setattr(chain, "_build_openrouter_deepseek_callable", lambda: _openrouter)
    monkeypatch.setattr(
        chain,
        "_build_jarvislabs_callable",
        lambda: lambda p: calls.append("jarvislabs") or "jarvislabs",
    )

    assert chain.deepseek_selection_callable()("hello") == "jarvislabs"
    assert calls == ["openrouter", "jarvislabs"]


def test_staged_selection_uses_deepseek_router(monkeypatch):
    seen = []
    monkeypatch.setattr(
        "backend.llm.chain.deepseek_selection_callable",
        lambda: lambda prompt: seen.append(prompt) or "{}",
    )
    assert staged_selection.scout_generate("scout") == "{}"
    assert seen == ["scout"]
