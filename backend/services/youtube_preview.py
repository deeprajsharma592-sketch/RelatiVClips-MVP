"""Public video timing only. No media, browser sessions or signed URLs."""
import asyncio
from collections import OrderedDict
import json
import re
import time
import urllib.request

import httpx

from ..utils import residential_downloader as bridge

TTL = 900
MAX_ENTRIES = 512
TRANSIENT = {408, 429, 500, 502, 503, 504}


def watch_page(video_id: str) -> dict | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError("Invalid video ID")
    req = urllib.request.Request(
        f"https://www.youtube.com/watch?v={video_id}&hl=en",
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=4) as resp:
        html = resp.read(1_200_000).decode("utf-8", errors="ignore")
    marker = re.search(r'"videoDetails"\s*:\s*\{', html)
    if not marker:
        return None
    details, _ = json.JSONDecoder().raw_decode(html, marker.end() - 1)
    if details.get("videoId") != video_id or details.get("isLive") or details.get("isLiveNow"):
        return None
    seconds = details.get("lengthSeconds")
    if not re.fullmatch(r"[1-9][0-9]{0,8}", str(seconds)):
        return None
    return {"video_id": video_id, "duration": int(seconds),
            "title": str(details.get("title") or "")[:300], "frames": []}


async def residential_preview(video_id: str) -> dict | None:
    if not bridge.is_configured() or not bridge.RESIDENTIAL_DOWNLOAD_TOKEN:
        return None
    async with httpx.AsyncClient(timeout=httpx.Timeout(5, connect=1.5), follow_redirects=False,
                                 trust_env=False) as client:
        for attempt in range(2):
            try:
                response = await client.get(f"{bridge.BASE_URL}/preview",
                                            params={"video_id": video_id}, headers=bridge._headers())
                if response.status_code == 200:
                    data = response.json()
                    if not isinstance(data, dict) or data.get("video_id") != video_id:
                        return None
                    duration = data.get("duration")
                    if type(duration) is not int or not 0 < duration < 10**9:
                        return None
                    return {"duration": duration, "video_id": video_id, "frames": [],
                            "title": str(data.get("title") or "")[:300]}
                if response.status_code not in TRANSIENT:
                    return None
            except httpx.TransportError:
                pass
            except (ValueError, httpx.HTTPError):
                return None
            if not attempt:
                await asyncio.sleep(0.25)
    return None


class PreviewCache:
    """One FastAPI event loop per process. A disconnected client cannot cancel another's lookup."""

    def __init__(self):
        self.entries = OrderedDict()
        self.pending = {}

    async def get(self, video_id, lookup):
        cached = self.entries.get(video_id)
        if cached and cached[0] > time.monotonic():
            self.entries.move_to_end(video_id)
            return cached[1]
        if video_id not in self.pending:
            self.pending[video_id] = asyncio.create_task(self._load(video_id, lookup))
        return await asyncio.shield(self.pending[video_id])

    async def _load(self, video_id, lookup):
        try:
            data = await lookup(video_id)
            if data and type(data.get("duration")) is int and data["duration"] > 0:
                self.entries[video_id] = (time.monotonic() + TTL, data)
                self.entries.move_to_end(video_id)
                if len(self.entries) > MAX_ENTRIES:
                    self.entries.popitem(last=False)
            return data
        finally:
            self.pending.pop(video_id, None)
