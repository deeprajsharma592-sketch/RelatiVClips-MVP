"""Shared YouTube URL parsing, validation, and video ID extraction."""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import parse_qs, urlsplit

_YOUTUBE_HOSTS = frozenset({
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
})
_YOUTU_BE_HOSTS = frozenset({"youtu.be", "www.youtu.be"})
_NOCOOKIE_HOSTS = frozenset({"youtube-nocookie.com", "www.youtube-nocookie.com"})
_ALL_HOSTS = _YOUTUBE_HOSTS | _YOUTU_BE_HOSTS | _NOCOOKIE_HOSTS

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_LOOSE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_PATH_ID_RE = re.compile(r"^/(?:live|shorts|embed|v)/([A-Za-z0-9_-]+)$", re.IGNORECASE)

YOUTUBE_URL_REGEX = re.compile(
    r"^(?:https?://)?"
    r"(?:"
    r"(?:(?:www|m|music)\.)?youtube\.com/(?:watch\?(?:[^#\s]*&)?v=|shorts/|live/|embed/|v/)"
    r"|(?:www\.)?youtube-nocookie\.com/embed/"
    r"|(?:www\.)?youtu\.be/"
    r")"
    r"([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])",
    re.IGNORECASE,
)

YOUTUBE_ID_SEARCH_REGEX = re.compile(
    r"(?:[?&]v=|youtu\.be/|/(?:shorts|embed|live|v)/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])",
    re.ASCII | re.IGNORECASE,
)


def _split_candidate_url(raw: str):
    """Parse a user URL string after validating scheme and basic syntax."""
    candidate = (raw or "").strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        return None
    if "://" in candidate:
        if not candidate.lower().startswith(("http://", "https://")):
            return None
        target = candidate
    else:
        head = candidate.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        if ":" in head:
            _, port = head.rsplit(":", 1)
            if not port.isdecimal():
                return None
        target = f"https://{candidate}"
    try:
        parsed = urlsplit(target)
    except ValueError:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    return parsed


def _extract_from_parsed(parsed) -> Optional[str]:
    host = (parsed.hostname or "").lower().rstrip(".")
    if host not in _ALL_HOSTS:
        return None
    path = parsed.path.rstrip("/")
    if host in _YOUTU_BE_HOSTS:
        vid = path.lstrip("/")
        return vid if "/" not in vid and _LOOSE_ID_RE.fullmatch(vid) else None
    if host in _NOCOOKIE_HOSTS:
        match = re.fullmatch(r"/embed/([A-Za-z0-9_-]+)", path, re.IGNORECASE)
        return match.group(1) if match else None
    if path == "/watch":
        values = parse_qs(parsed.query, keep_blank_values=False).get("v", [])
        if len(values) == 1 and _LOOSE_ID_RE.fullmatch(values[0]):
            return values[0]
        return None
    match = _PATH_ID_RE.fullmatch(path)
    return match.group(1) if match else None


def extract_youtube_video_id(url: str) -> Optional[str]:
    """Return the validated 11-char video ID for a YouTube URL, or None."""
    parsed = _split_candidate_url(url)
    if parsed is None:
        return None
    vid = _extract_from_parsed(parsed)
    return vid if vid and _VIDEO_ID_RE.fullmatch(vid) else None


def is_valid_youtube_url(url: str) -> bool:
    """Return True iff *url* is a supported youtube.com or youtu.be video link."""
    return extract_youtube_video_id(url) is not None


def extract_loose_youtube_id(url: str) -> str:
    """Extract a YouTube video ID allowing shorter synthetic IDs used in tests."""
    parsed = _split_candidate_url(url)
    if parsed is not None:
        vid = _extract_from_parsed(parsed)
        if vid:
            return vid
    return ""


def search_youtube_id(text: str, *, allow_bare_id: bool = False) -> Optional[str]:
    """Find an 11-char YouTube video ID inside a URL or descriptive label."""
    candidate = (text or "").strip()
    if not candidate:
        return None
    if allow_bare_id and _VIDEO_ID_RE.fullmatch(candidate):
        return candidate
    strict = extract_youtube_video_id(candidate)
    if strict:
        return strict
    if any(ch.isspace() for ch in candidate):
        for token in candidate.split():
            vid = extract_youtube_video_id(token)
            if vid:
                return vid
    return None
