"""Public video timing only. No media, browser sessions or signed URLs."""
import asyncio
from collections import OrderedDict
import gzip
from html import unescape
import json
import re
import time
import urllib.request

import httpx

from ..utils import residential_downloader as bridge

TTL = 900
MAX_ENTRIES = 512
TRANSIENT = {408, 429, 500, 502, 503, 504}
LOOKUP_TIMEOUT = 18.0
_VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
_ISO_DURATION_RE = re.compile(r"^PT(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?(?:(?P<s>\d+)S)?$")
_META_DURATION_RE = re.compile(
    r'<meta[^>]+itemprop=["\']duration["\'][^>]+content=["\'](PT[^"\']+)["\']'
    r'|<meta[^>]+content=["\'](PT[^"\']+)["\'][^>]+itemprop=["\']duration["\']',
    re.IGNORECASE,
)
_META_IDENTIFIER_RE = re.compile(
    r'<meta[^>]+itemprop=["\']identifier["\'][^>]+content=["\']([^"\']+)["\']'
    r'|<meta[^>]+content=["\']([^"\']+)["\'][^>]+itemprop=["\']identifier["\']',
    re.IGNORECASE,
)
_META_TITLE_RE = re.compile(
    r'<meta[^>]+name=["\']title["\'][^>]+content=["\']([^"\']*)["\']'
    r'|<meta[^>]+content=["\']([^"\']*)["\'][^>]+name=["\']title["\']',
    re.IGNORECASE,
)


def _decode_body(raw: bytes) -> str:
    if raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except OSError:
            return ""
    return raw.decode("utf-8", errors="ignore")


def _parse_iso_duration(value: str) -> int | None:
    match = _ISO_DURATION_RE.fullmatch((value or "").strip())
    if not match:
        return None
    total = (
        int(match.group("h") or 0) * 3600
        + int(match.group("m") or 0) * 60
        + int(match.group("s") or 0)
    )
    return total if 0 < total < 10**9 else None


def _parse_video_details(video_id: str, details: object) -> dict | None:
    if not isinstance(details, dict):
        return None
    if details.get("videoId") != video_id or details.get("isLive") or details.get("isLiveNow"):
        return None
    seconds = details.get("lengthSeconds")
    if not re.fullmatch(r"[1-9][0-9]{0,8}", str(seconds)):
        return None
    return {
        "video_id": video_id,
        "duration": int(seconds),
        "title": str(details.get("title") or "")[:300],
        "frames": [],
    }


def innertube_player(video_id: str) -> dict | None:
    """Fast (~150ms on residential IP) YouTube InnerTube player metadata lookup."""
    if not _VIDEO_ID_RE.fullmatch(video_id):
        raise ValueError("Invalid video ID")
    payload = json.dumps(
        {
            "videoId": video_id,
            "context": {
                "client": {
                    "clientName": "WEB",
                    "clientVersion": "2.20260401.01.00",
                    "hl": "en",
                    "gl": "US",
                }
            },
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://www.youtube.com/youtubei/v1/player?prettyPrint=false",
        data=payload,
        method="POST",
        headers={
            "User-Agent": _USER_AGENT,
            "Content-Type": "application/json",
            "Accept-Encoding": "gzip",
            "Accept-Language": "en-US,en;q=0.9",
            "Origin": "https://www.youtube.com",
            "Referer": f"https://www.youtube.com/watch?v={video_id}",
        },
    )
    with urllib.request.urlopen(req, timeout=4) as resp:
        text = _decode_body(resp.read(1_000_000))
    if not text:
        return None
    data = json.loads(text)
    if not isinstance(data, dict):
        return None
    return _parse_video_details(video_id, data.get("videoDetails"))


def watch_page(video_id: str) -> dict | None:
    if not _VIDEO_ID_RE.fullmatch(video_id):
        raise ValueError("Invalid video ID")
    req = urllib.request.Request(
        f"https://www.youtube.com/watch?v={video_id}&hl=en",
        headers={
            "User-Agent": _USER_AGENT,
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip",
            "Cookie": "SOCS=CAI",
        },
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        html = _decode_body(resp.read(2_500_000))
    if not html:
        return None
    decoder = json.JSONDecoder()
    saw_matching_details = False
    saw_any_video_id = False
    for marker in re.finditer(r'"videoDetails"\s*:\s*\{', html):
        try:
            details, _ = decoder.raw_decode(html, marker.end() - 1)
        except json.JSONDecodeError:
            continue
        if not isinstance(details, dict):
            continue
        found_id = details.get("videoId")
        if found_id:
            saw_any_video_id = True
        if found_id != video_id:
            continue
        saw_matching_details = True
        parsed = _parse_video_details(video_id, details)
        if parsed:
            return parsed
        return None

    if saw_matching_details or saw_any_video_id:
        return None
    if re.search(r'"isLive(?:Now)?"\s*:\s*true', html):
        return None
    dur_match = _META_DURATION_RE.search(html)
    if not dur_match:
        return None
    ident_match = _META_IDENTIFIER_RE.search(html)
    if ident_match:
        found_ident = (ident_match.group(1) or ident_match.group(2) or "").strip()
        if found_ident and found_ident != video_id:
            return None
    duration = _parse_iso_duration(dur_match.group(1) or dur_match.group(2) or "")
    if not duration:
        return None
    title_match = _META_TITLE_RE.search(html)
    title = unescape((title_match.group(1) or title_match.group(2) or "").strip()) if title_match else ""
    return {"video_id": video_id, "duration": duration, "title": title[:300], "frames": []}


def fast_preview(video_id: str) -> dict | None:
    """Try lightweight InnerTube player API first, then gzipped watch page."""
    try:
        data = innertube_player(video_id)
        if data:
            return data
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    return watch_page(video_id)


def _validate_bridge_payload(video_id: str, data: object) -> dict | None:
    if not isinstance(data, dict) or data.get("video_id") != video_id:
        return None
    duration = data.get("duration")
    if type(duration) is not int or not 0 < duration < 10**9:
        return None
    return {
        "duration": duration,
        "video_id": video_id,
        "frames": [],
        "title": str(data.get("title") or "")[:300],
    }


async def residential_preview(video_id: str) -> dict | None:
    if not bridge.is_configured() or not bridge.RESIDENTIAL_DOWNLOAD_TOKEN:
        return None
    async with httpx.AsyncClient(timeout=httpx.Timeout(6.5, connect=2.0), follow_redirects=False,
                                 trust_env=False) as client:
        for attempt in range(2):
            try:
                response = await client.get(f"{bridge.BASE_URL}/preview",
                                            params={"video_id": video_id}, headers=bridge._headers())
                if response.status_code == 200:
                    return _validate_bridge_payload(video_id, response.json())
                if response.status_code not in TRANSIENT:
                    return None
            except httpx.TransportError:
                pass
            except (ValueError, httpx.HTTPError):
                return None
            if not attempt:
                await asyncio.sleep(0.25)
    return None


def residential_preview_sync(video_id: str) -> dict | None:
    if not bridge.is_configured() or not bridge.RESIDENTIAL_DOWNLOAD_TOKEN:
        return None
    with httpx.Client(timeout=httpx.Timeout(6.5, connect=2.0), follow_redirects=False,
                      trust_env=False) as client:
        for attempt in range(2):
            try:
                response = client.get(f"{bridge.BASE_URL}/preview",
                                      params={"video_id": video_id}, headers=bridge._headers())
                if response.status_code == 200:
                    return _validate_bridge_payload(video_id, response.json())
                if response.status_code not in TRANSIENT:
                    return None
            except httpx.TransportError:
                pass
            except (ValueError, httpx.HTTPError):
                return None
            if not attempt:
                time.sleep(0.25)
    return None


class PreviewCache:
    """One FastAPI event loop per process. A disconnected client cannot cancel another's lookup."""

    def __init__(self, lookup_timeout: float = LOOKUP_TIMEOUT):
        self.entries = OrderedDict()
        self.pending = {}
        self.lookup_timeout = lookup_timeout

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
            try:
                data = await asyncio.wait_for(lookup(video_id), timeout=self.lookup_timeout)
            except asyncio.TimeoutError:
                return None
            if data and type(data.get("duration")) is int and data["duration"] > 0:
                self.entries[video_id] = (time.monotonic() + TTL, data)
                self.entries.move_to_end(video_id)
                if len(self.entries) > MAX_ENTRIES:
                    self.entries.popitem(last=False)
            return data
        finally:
            self.pending.pop(video_id, None)
