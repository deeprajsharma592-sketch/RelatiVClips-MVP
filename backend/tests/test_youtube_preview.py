import asyncio
import io
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException

from backend.routers import youtube_router as router
from backend.services import youtube_preview as preview

VID = "YOvXZq54a-k"
DATA = {"video_id": VID, "duration": 797, "title": "Example", "frames": []}


@pytest.mark.parametrize("extra,ok", [({}, True), ({"videoId": "abcdefghijk"}, False),
                                      ({"lengthSeconds": "0"}, False), ({"isLive": True}, False)])
def test_watch_page(monkeypatch, extra, ok):
    details = {"videoId": VID, "title": "Example", "lengthSeconds": "797", **extra}
    page = json.dumps({"videoDetails": details}).encode()
    monkeypatch.setattr(preview.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(page))
    assert preview.watch_page(VID) == (DATA if ok else None)


@pytest.mark.parametrize("statuses,success", [([503, 200], True), ([429, 503], False),
                                              ([401], False), ([404], False), ([0, 200], True)])
def test_bridge_retries_only_transient(monkeypatch, statuses, success):
    monkeypatch.setattr(preview.bridge, "BASE_URL", "http://loq.invalid")
    monkeypatch.setattr(preview.bridge, "RESIDENTIAL_DOWNLOAD_TOKEN", "test")
    monkeypatch.setenv("PIPELINE_ROLE", "api")
    monkeypatch.setattr(preview.asyncio, "sleep", AsyncMock())

    async def get(self, url, params, headers):
        assert url == "http://loq.invalid/preview" and params == {"video_id": VID}
        assert headers["X-RelatiV-Proxy-Token"] == "test"
        code = statuses.pop(0)
        if not code:
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(code, json={**DATA, "secret": "discard"})

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    assert asyncio.run(preview.residential_preview(VID)) == (DATA if success else None)
    assert not statuses


@pytest.mark.asyncio
async def test_route_coalesces_caches_and_refreshes(monkeypatch):
    cache = preview.PreviewCache()
    monkeypatch.setattr(router, "_preview_cache", cache)
    lookup = AsyncMock(return_value=DATA)
    monkeypatch.setattr(preview, "residential_preview", lookup)
    monkeypatch.setattr(router, "_source_preview", lambda *_: pytest.fail("unexpected fallback"))
    assert await asyncio.gather(*(router.youtube_preview(VID) for _ in range(4))) == [DATA] * 4
    assert await router.youtube_preview(VID) == DATA
    lookup.assert_awaited_once_with(VID)
    cache.entries[VID] = (0, DATA)
    assert await router.youtube_preview(VID) == DATA
    assert lookup.await_count == 2


@pytest.mark.asyncio
async def test_unavailable_is_not_cached_and_fallback_works(monkeypatch):
    monkeypatch.setattr(router, "_preview_cache", preview.PreviewCache())
    monkeypatch.setattr(preview, "residential_preview", AsyncMock(return_value=None))
    monkeypatch.setattr(router, "_source_preview", lambda *_: (_ for _ in ()).throw(ValueError()))
    monkeypatch.setattr(preview, "watch_page", lambda *_: None)
    monkeypatch.setenv("MONID_ENABLED", "0")
    with pytest.raises(HTTPException) as error:
        await router.youtube_preview(VID)
    assert error.value.status_code == 503
    monkeypatch.setattr(router, "_source_preview", lambda *_: DATA)
    assert await router.youtube_preview(VID) == DATA


def test_watch_page_handles_gzip_past_1_2mb_empty_stub_and_meta_fallback(monkeypatch):
    import gzip

    # 1. Gzipped watch page with an empty videoDetails stub followed by real videoDetails past 1.2 MB
    padding = " " * 1_250_000
    payload = (
        '{"videoDetails":{}}'
        + padding
        + json.dumps({"videoDetails": {"videoId": VID, "title": "Example", "lengthSeconds": "797"}})
    ).encode()
    gz_payload = gzip.compress(payload)
    monkeypatch.setattr(preview.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(gz_payload))
    assert preview.watch_page(VID) == DATA

    # 2. Fallback to ISO-8601 <meta itemprop="duration"> when videoDetails is absent
    html = (
        f'<html><head><meta itemprop="identifier" content="{VID}">'
        '<meta itemprop="duration" content="PT13M17S">'
        '<meta name="title" content="Example"></head></html>'
    ).encode()
    monkeypatch.setattr(preview.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(html))
    assert preview.watch_page(VID) == DATA


def test_innertube_player_and_fast_preview(monkeypatch):
    import gzip

    resp = gzip.compress(
        json.dumps({"videoDetails": {"videoId": VID, "title": "Example", "lengthSeconds": "797"}}).encode()
    )
    monkeypatch.setattr(preview.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(resp))
    assert preview.innertube_player(VID) == DATA
    monkeypatch.setattr(preview, "watch_page", lambda *_: pytest.fail("watch_page should not run"))
    assert preview.fast_preview(VID) == DATA

    # Fallback to watch_page if innertube fails
    monkeypatch.setattr(preview, "innertube_player", lambda *_: (_ for _ in ()).throw(OSError("down")))
    monkeypatch.setattr(preview, "watch_page", lambda *_: DATA)
    assert preview.fast_preview(VID) == DATA


@pytest.mark.asyncio
async def test_preview_cache_releases_hung_lookup_after_timeout():
    cache = preview.PreviewCache(lookup_timeout=0.05)

    async def hang(_vid):
        await asyncio.sleep(5)
        return DATA

    assert await cache.get(VID, hang) is None
    assert VID not in cache.pending
    assert await cache.get(VID, AsyncMock(return_value=DATA)) == DATA
