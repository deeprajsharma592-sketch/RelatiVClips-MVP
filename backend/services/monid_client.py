"""Monid API client — free fallbacks for transcripts and video metadata.

Monid exposes a plain REST API (the CLI is only a wrapper):

    POST https://api.monid.ai/v1/run
    Authorization: Bearer $MONID_API_KEY
    {"provider": "sft", "endpoint": "/free/youtube/transcript",
     "input": {"body": {"video": "<url-or-id>"}}}

Only `/free/*` endpoints are allowed here, so a misconfiguration can never
spend wallet balance. Every failure returns ``None`` — the pipeline falls
through to its existing path (Whisper) instead of raising.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any, Optional

import httpx

log = logging.getLogger("relativ.monid")

DEFAULT_BASE_URL = "https://api.monid.ai"
_FREE_PREFIX = "/free/"


def monid_enabled() -> bool:
    if (os.getenv("MONID_ENABLED", "0") or "0").strip().lower() in {"0", "false", "no", "off"}:
        return False
    return bool((os.getenv("MONID_API_KEY") or "").strip())


def _base_url() -> str:
    return (os.getenv("MONID_API_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")


def _timeout() -> float:
    try:
        return max(5.0, float(os.getenv("MONID_TIMEOUT_SECONDS", "30")))
    except ValueError:
        return 30.0


def _extract_video_id(value: str) -> Optional[str]:
    value = (value or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        return value
    match = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})", value)
    return match.group(1) if match else None


def run_free(endpoint: str, body: dict[str, Any]) -> Optional[dict]:
    """Call a Monid free endpoint. Returns the ``output`` dict or None."""
    if not monid_enabled():
        return None
    if not endpoint.startswith(_FREE_PREFIX):
        log.warning("[monid] refused non-free endpoint %s", endpoint)
        return None
    key = (os.getenv("MONID_API_KEY") or "").strip()
    payload = {"provider": "sft", "endpoint": endpoint, "input": {"body": body}}
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    for attempt in (1, 2):
        try:
            with httpx.Client(timeout=_timeout()) as client:
                response = client.post(f"{_base_url()}/v1/run", json=payload, headers=headers)
            if response.status_code == 200:
                data = response.json()
                status = str(data.get("status") or "").upper()
                output = data.get("output")
                if status == "COMPLETED" and isinstance(output, dict):
                    return output
                log.info("[monid] %s status=%s", endpoint, status or "unknown")
                return None
            if response.status_code in (429, 500, 502, 503, 504) and attempt == 1:
                continue
            log.info("[monid] %s HTTP %s", endpoint, response.status_code)
            return None
        except Exception as exc:  # timeouts, DNS, JSON errors
            if attempt == 1:
                continue
            log.info("[monid] %s failed: %s", endpoint, type(exc).__name__)
            return None
    return None


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def youtube_transcript(video: str) -> Optional[dict]:
    """Return ``{segments:[{start,end,text}], language, source:"monid"}``."""
    video_id = _extract_video_id(video)
    if not video_id:
        return None
    output = run_free("/free/youtube/transcript", {"video": video_id})
    if not output:
        return None

    segments: list[dict[str, Any]] = []
    for raw in output.get("segments") or []:
        text = _clean_text(str(raw.get("text") or ""))
        if not text:
            continue
        try:
            start = float(raw.get("startMs", 0)) / 1000.0
            duration = float(raw.get("durationMs", 0)) / 1000.0
        except (TypeError, ValueError):
            continue
        segments.append({"start": round(start, 3), "end": round(start + max(duration, 0.0), 3), "text": text})

    if not segments:
        return None
    language = str(output.get("language") or "en").strip().lower() or "en"
    return {
        "segments": segments,
        "language": language,
        "source": "monid",
        "video_id": video_id,
    }


def transcript_quality(transcript: Optional[dict], *, min_coverage: float = 0.6) -> bool:
    """Reject short, empty, or non-monotonic auto-captions."""
    if not transcript or not transcript.get("segments"):
        return False
    segments = transcript["segments"]
    if len(segments) < 20 and sum(len(s.get("text", "")) for s in segments) < 120:
        return False
    last_end = 0.0
    words = 0
    for seg in segments:
        start, end = float(seg.get("start", 0)), float(seg.get("end", 0))
        if end < start or start < 0:
            return False
        last_end = max(last_end, end)
        words += len(str(seg.get("text", "")).split())
    if words < 25:
        return False
    duration = float(transcript.get("duration_s") or 0.0)
    if duration > 0 and (last_end / duration) < min_coverage:
        return False
    return True


def youtube_metadata(video: str) -> Optional[dict]:
    """Return ``{title, duration_s, channel, description, source:"monid"}`` or None."""
    video_id = _extract_video_id(video)
    if not video_id:
        return None
    output = run_free("/free/youtube/video", {"video": video_id})
    if not output:
        return None
    try:
        duration = float(output.get("durationSeconds") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    title = _clean_text(str(output.get("title") or ""))
    channel = output.get("channel") or {}
    channel_name = str(
        (channel.get("name") if isinstance(channel, dict) else channel)
        or output.get("channelName")
        or output.get("author")
        or ""
    ).strip()
    description = _clean_text(str(output.get("description") or output.get("shortDescription") or ""))[:400]
    meta = {
        "title": title,
        "duration_s": duration,
        "channel": channel_name,
        "source": "monid",
    }
    if description:
        meta["description"] = description
    return meta


def fetch_youtube_oembed_metadata(video: str) -> Optional[dict]:
    """Fetch public YouTube title + channel name via YouTube's free oEmbed endpoint."""
    video_id = _extract_video_id(video)
    if not video_id:
        return None
    try:
        resp = httpx.get(
            "https://www.youtube.com/oembed",
            params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            timeout=2.5,
            follow_redirects=True,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        if not isinstance(data, dict):
            return None
        title = _clean_text(str(data.get("title") or ""))
        channel = _clean_text(str(data.get("author_name") or ""))
        if not title and not channel:
            return None
        return {
            "title": title,
            "channel": channel,
            "source": "oembed",
        }
    except Exception:
        return None


def resolve_youtube_video_meta(video: str, *, need_duration: bool = False) -> dict:
    """Best-effort title/channel/duration lookup, preferring fast YouTube oEmbed first.

    Only hits Monid when duration is needed or oEmbed could not supply both title
    and channel, avoiding Monid's 30s timeout/retry path on routine jobs.
    """
    meta: dict[str, Any] = {}
    if not need_duration:
        oembed = fetch_youtube_oembed_metadata(video)
        if isinstance(oembed, dict):
            meta.update({k: v for k, v in oembed.items() if v})
        if meta.get("title") and meta.get("channel"):
            return meta
    if monid_enabled():
        try:
            monid = youtube_metadata(video)
            if isinstance(monid, dict):
                for k, v in monid.items():
                    if v and not meta.get(k):
                        meta[k] = v
        except Exception:
            pass
    if need_duration and (not meta.get("title") or not meta.get("channel")):
        oembed = fetch_youtube_oembed_metadata(video)
        if isinstance(oembed, dict):
            if not meta.get("title") and oembed.get("title"):
                meta["title"] = oembed["title"]
            if not meta.get("channel") and oembed.get("channel"):
                meta["channel"] = oembed["channel"]
            meta.setdefault("source", oembed.get("source") or "oembed")
    return meta
