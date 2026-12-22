"""Fallback behaviour of the runtime-only outreach key ring."""
from unittest.mock import patch

import httpx
import pytest

from backend.outreach import providers
from backend.outreach.providers import AllProvidersFailed, KeyRing, NoProviderKeys


def _handler_factory(calls: list[str], statuses: dict[str, int]):
    def handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("Authorization", "")
        calls.append(auth)
        status = statuses.get(auth, 200)
        if status != 200:
            return httpx.Response(status, json={"error": "boom"})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"ok": true}'}}],
                "model": "deepseek-flash",
                "usage": {"total_tokens": 12},
            },
        )
    return handler


@pytest.mark.asyncio
async def test_keys_fall_through_in_order_and_never_leak():
    calls: list[str] = []
    statuses = {"Bearer sk-first": 401, "Bearer sk-second": 429}
    real_client = httpx.AsyncClient

    def factory(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(_handler_factory(calls, statuses)), **kwargs)

    with patch.object(providers.httpx, "AsyncClient", factory):
        ring = KeyRing()
        await ring.configure(
            ["sk-first", "sk-second", "sk-third"],
            base_url="https://api.deepseek.com/v1",
            model="deepseek-flash",
        )
        result = await ring.chat([{"role": "user", "content": "hi"}])
        status = await ring.status()

    assert [call.replace("Bearer ", "") for call in calls] == ["sk-first", "sk-second", "sk-third"]
    assert result["content"] == '{"ok": true}'
    # No raw key material anywhere in status or errors.
    assert "sk-first" not in str(status) and "sk-second" not in str(status)
    assert status["keys"][0]["available"] is False  # auth failure → cooldown
    assert status["keys"][1]["available"] is False  # rate limit → cooldown
    assert status["keys"][2]["available"] is True


@pytest.mark.asyncio
async def test_all_failed_and_no_keys_paths():
    ring = KeyRing()
    with pytest.raises(NoProviderKeys):
        await ring.chat([{"role": "user", "content": "hi"}])

    calls: list[str] = []
    real_client = httpx.AsyncClient

    def factory(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(_handler_factory(calls, {"Bearer sk-bad": 500})), **kwargs)

    with patch.object(providers.httpx, "AsyncClient", factory):
        await ring.configure(["sk-bad"], base_url="https://api.deepseek.com/v1")
        with pytest.raises(AllProvidersFailed):
            await ring.chat([{"role": "user", "content": "hi"}])


@pytest.mark.asyncio
async def test_retired_v3_model_is_replaced_per_provider():
    ring = KeyRing()
    await ring.configure(
        ["sk-test"],
        base_url="https://api.deepseek.com/v1",
        model="deepseek-chat",
    )
    assert (await ring.status())["model"] == "deepseek-flash"

    await ring.configure(
        ["sk-test"],
        base_url="https://openrouter.ai/api/v1",
        model="deepseek/deepseek-chat",
    )
    assert (await ring.status())["model"] == "deepseek/deepseek-v4.1-flash-1017"

    await ring.configure(["sk-test"], base_url="https://openrouter.ai/api/v1")
    assert (await ring.status())["model"] == "deepseek/deepseek-v4.1-flash-1017"
