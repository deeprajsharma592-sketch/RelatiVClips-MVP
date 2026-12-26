"""Regression coverage for YouTube live/shorts/mobile/embed URL parsing and submission."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from backend.caching.service import canonicalize_youtube_url
from backend.pipeline.ingestion import extract_video_id
from backend.pipeline.source_window import youtube_id
from backend.pipeline.transcript_fetcher import _extract_video_id as tf_extract
from backend.pipeline.url_analyzer import _extract_video_id as analyzer_extract
from backend.routers import youtube_router
from backend.services.monid_client import _extract_video_id as monid_extract
from backend.signals.youtube_replay import extract_youtube_video_id as replay_extract
from backend.utils.youtube_urls import (
    YOUTUBE_URL_REGEX,
    extract_youtube_video_id,
    is_valid_youtube_url,
    search_youtube_id,
)


VALID_CASES = [
    ("https://www.youtube.com/live/iqaqNA77Vj0?si=rDLvi6OBAT9sWmmq", "iqaqNA77Vj0"),
    ("https://youtube.com/live/iqaqNA77Vj0", "iqaqNA77Vj0"),
    ("https://www.youtube.com/live/iqaqNA77Vj0/?feature=share", "iqaqNA77Vj0"),
    ("https://m.youtube.com/live/iqaqNA77Vj0?t=60", "iqaqNA77Vj0"),
    ("https://www.youtube.com/watch?v=iqaqNA77Vj0", "iqaqNA77Vj0"),
    ("https://www.youtube.com/watch?list=PL123&v=iqaqNA77Vj0&t=30s", "iqaqNA77Vj0"),
    ("https://music.youtube.com/watch?v=iqaqNA77Vj0", "iqaqNA77Vj0"),
    ("https://youtu.be/iqaqNA77Vj0?si=abc", "iqaqNA77Vj0"),
    ("https://www.youtube.com/shorts/iqaqNA77Vj0", "iqaqNA77Vj0"),
    ("https://www.youtube.com/embed/iqaqNA77Vj0", "iqaqNA77Vj0"),
    ("https://www.youtube.com/v/iqaqNA77Vj0", "iqaqNA77Vj0"),
    ("https://www.youtube-nocookie.com/embed/iqaqNA77Vj0", "iqaqNA77Vj0"),
    ("youtube.com/live/iqaqNA77Vj0", "iqaqNA77Vj0"),
]


@pytest.mark.parametrize("url,expected", VALID_CASES)
def test_all_extractors_accept_live_and_standard_urls(url, expected):
    assert is_valid_youtube_url(url) is True
    assert extract_youtube_video_id(url) == expected
    assert YOUTUBE_URL_REGEX.match(url)
    assert youtube_id(url) == expected
    assert extract_video_id(url) == expected
    assert tf_extract(url) == expected
    assert analyzer_extract(url) == expected
    assert replay_extract(url) == expected
    assert monid_extract(url) == expected
    assert canonicalize_youtube_url(url) == (f"https://www.youtube.com/watch?v={expected}", expected)


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "https://www.youtube.com/@IShowSpeed",
        "https://www.youtube.com/live/too_short",
        "https://www.youtube.com/live/iqaqNA77Vj0_toolong",
        "https://www.youtube.com/live/iqaqNA77Vj0/extra",
        "https://evil.com/live/iqaqNA77Vj0",
        "https://youtube.com.evil.com/watch?v=iqaqNA77Vj0",
        "https://user:pass@youtube.com/live/iqaqNA77Vj0",
        "javascript:youtube.com/live/iqaqNA77Vj0",
        "/tmp/live/iqaqNA77Vj0.mp4",
    ],
)
def test_invalid_or_spoofed_urls_rejected(bad_url):
    assert is_valid_youtube_url(bad_url) is False
    assert extract_youtube_video_id(bad_url) is None
    assert search_youtube_id(bad_url) is None


@pytest.mark.asyncio
async def test_process_youtube_url_accepts_live_url_with_range(monkeypatch):
    from backend.services import dispatch

    monkeypatch.setattr(dispatch, "role", lambda: "api")
    admit = AsyncMock(return_value={"task_id": "live-range-task", "status": "queued"})
    monkeypatch.setattr(dispatch, "admit", admit)

    url = "https://www.youtube.com/live/iqaqNA77Vj0?si=rDLvi6OBAT9sWmmq"
    resp = await youtube_router.process_youtube_url(
        {"url": url, "start_sec": 0, "end_sec": 1800, "clip_count": 2},
        user=SimpleNamespace(id="kartikey", email="k@example.com", is_admin=False, plan_tier="creator_go"),
        session=AsyncMock(),
    )

    assert resp == {"task_id": "live-range-task", "status": "queued"}
    assert admit.await_args.kwargs["source"] == url
    assert admit.await_args.kwargs["duration_s"] == 1800
    assert admit.await_args.kwargs["options"]["creative_options"]["source_window"] == (0, 1800)


@pytest.mark.asyncio
async def test_process_youtube_url_rejects_spoofed_live_url():
    with pytest.raises(HTTPException) as exc:
        await youtube_router.process_youtube_url(
            {"url": "https://evil.com/live/iqaqNA77Vj0"},
            user=SimpleNamespace(id="u1"),
            session=AsyncMock(),
        )
    assert exc.value.status_code == 400
    assert "Invalid YouTube URL format" in exc.value.detail


@pytest.mark.asyncio
async def test_youtube_title_endpoint_accepts_live_url(monkeypatch):
    monkeypatch.setattr(youtube_router, "_get_youtube_video_title", lambda vid: f"Title for {vid}")
    res = await youtube_router.get_youtube_title_endpoint(
        url="https://www.youtube.com/live/iqaqNA77Vj0?si=rDLvi6OBAT9sWmmq"
    )
    assert res == {
        "video_id": "iqaqNA77Vj0",
        "title": "Title for iqaqNA77Vj0",
        "formatted": 'Youtube Video : "Title for iqaqNA77Vj0"',
    }
