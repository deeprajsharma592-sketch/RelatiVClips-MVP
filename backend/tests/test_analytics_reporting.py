from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from backend.services import social_publishing as social


@pytest.mark.asyncio
@pytest.mark.parametrize("rows,views,retention", [
    ([], None, None),
    ([(0, 0)], 0, None),
    ([(0, 0), (10, 50), (90, 100)], 100, 95),
])
async def test_youtube_report_window(monkeypatch, rows, views, retention):
    async def request(self, url, params, headers):
        start = date.fromisoformat(params["startDate"])
        assert date.fromisoformat(params["endDate"]) - start == timedelta(days=6)
        return httpx.Response(200, json={"rows": [
            [(start + timedelta(days=i)).isoformat(), count, count, 30, pct, 0, 0]
            for i, (count, pct) in enumerate(rows)
        ]})

    account = SimpleNamespace(access_token="fixture", api_key=None, platform_account_id="id",
                              account_name="Test", account_handle="test", extra_metadata={})
    monkeypatch.setattr(social, "refresh_youtube_token", AsyncMock(return_value="fixture"))
    monkeypatch.setattr(social, "fetch_youtube_channel_info", AsyncMock(return_value={}))
    monkeypatch.setattr(httpx.AsyncClient, "get", request)
    result = await social.fetch_youtube_analytics(account)
    assert result["summary"]["views"] == views
    assert result["summary"]["avg_retention_pct"] == retention
    assert result["note"]
