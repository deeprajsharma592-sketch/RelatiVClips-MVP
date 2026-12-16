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


@pytest.mark.asyncio
async def test_dashboard_keeps_all_23_uploads_and_separates_channel_views(monkeypatch):
    from unittest.mock import MagicMock
    from backend.routers import socials_router as router

    account = SimpleNamespace(id="channel", platform="youtube", access_token=None, api_key="fixture",
                              platform_account_id="id", account_name="Test", account_handle="test",
                              extra_metadata={"uploads_playlist_id": "uploads"}, updated_at=None, expires_at=None)
    session = MagicMock()
    session.execute = AsyncMock(return_value=MagicMock())
    result = session.execute.return_value
    result.scalars.return_value.all.return_value = [account]
    result.scalar_one_or_none.return_value = account
    monkeypatch.setattr(router, "_serialize_account", lambda a: {"id": a.id})
    monkeypatch.setattr(router, "_analytics_cache", {})
    monkeypatch.setattr(social, "fetch_youtube_channel_info", AsyncMock(return_value={
        "uploads_playlist_id": "uploads", "video_count": 23, "view_count": 4000,
    }))

    async def request(self, url, params, headers):
        if url.endswith("/playlistItems"):
            assert params["playlistId"] == "uploads"
            if params.get("pageToken") == "older":
                return httpx.Response(200, json={"items": [{"contentDetails": {"videoId": "23"}}]})
            return httpx.Response(200, json={"nextPageToken": "older", "items": [
                {"contentDetails": {"videoId": str(i)}} for i in range(23)
            ]})
        assert url.endswith("/videos")
        return httpx.Response(200, json={"items": [
            {"id": i, "snippet": {"publishedAt": "2020-01-01T00:00:00Z"},
             "statistics": {"viewCount": "1" if int(i) < 20 else "1000"}}
            for i in params["id"].split(",")
        ]})

    monkeypatch.setattr(httpx.AsyncClient, "get", request)
    user = SimpleNamespace(id="creator")
    data = await router.get_analytics(7, "all", True, user, session)
    assert len(data["videos"]) == 23
    assert sum(v["views"] for v in data["videos"]) == 3020
    assert data["summary"]["youtube_channel_views"] == 4000
    assert data["summary"]["views"] is None
    page = await router.get_more_youtube_uploads("channel", data["youtube_pages"]["channel"], user, session)
    assert [v["id"] for v in page["videos"]] == ["23"]
    assert page["next_page"] is None
