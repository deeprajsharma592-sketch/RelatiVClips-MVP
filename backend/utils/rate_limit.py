"""Small in-memory rate limiter for the single-process launch topology.

This is deliberately not Redis: the API runs one process behind Caddy for
launch week. It stops a single IP from filling the render queue, exhausting
disk through uploads, or brute-forcing auth. If the API ever scales to more
than one process, move the counters to Postgres/Redis (see docs/DURABLE-QUEUE.md).
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Deque, Dict, Iterable, Optional

MAX_TRACKED_KEYS = 20_000


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: float):
        self.limit = max(1, int(limit))
        self.window_seconds = float(window_seconds)
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> Deque[float]:
        bucket = self._hits.get(key)
        if bucket is None:
            bucket = deque()
            self._hits[key] = bucket
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return bucket

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > MAX_TRACKED_KEYS:
                self._hits.clear()
            bucket = self._prune(key, now)
            if len(bucket) >= self.limit:
                return False
            bucket.append(now)
            return True

    def retry_after(self, key: str) -> int:
        now = time.monotonic()
        with self._lock:
            bucket = self._prune(key, now)
            if not bucket:
                return 0
            return max(1, int(self.window_seconds - (now - bucket[0])) + 1)


class RateLimitRegistry:
    def __init__(self) -> None:
        self._limiters: Dict[str, SlidingWindowLimiter] = {}

    def configure(self, rules: Iterable[tuple[str, int, float]]) -> None:
        for name, limit, window in rules:
            self._limiters[name] = SlidingWindowLimiter(limit, window)

    def get(self, name: str) -> Optional[SlidingWindowLimiter]:
        return self._limiters.get(name)


rate_limits = RateLimitRegistry()

# name -> (requests, window seconds)
DEFAULT_RULES: tuple[tuple[str, int, float], ...] = (
    ("upload", 20, 3600),
    ("process", 30, 3600),
    ("transcript", 30, 3600),
    ("auth", 30, 900),
    ("signup", 10, 3600),
    ("format", 15, 3600),
    ("edit", 60, 3600),
)


def client_key(headers, client_host: str | None) -> str:
    """Best-effort client identity behind Cloudflare/Vercel.

    Vercel sets X-Forwarded-For to the end user before Cloudflare appends its
    own hop, so the first value is the user. Fall back to Cloudflare's
    sanitized header, then the socket peer.
    """
    forwarded = headers.get("x-forwarded-for") if headers else None
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    cf_ip = headers.get("cf-connecting-ip") if headers else None
    if cf_ip:
        return cf_ip.strip()
    real_ip = headers.get("x-real-ip") if headers else None
    if real_ip:
        return real_ip.strip()
    return client_host or "unknown"


def rule_for_path(path: str) -> Optional[str]:
    p = (path or "").rstrip("/") or "/"
    # The backend mounts every router twice: /process/... and /api/v1/process/...
    if p.startswith("/api/v1/"):
        p = p[len("/api/v1"):]
    if p in ("/upload", "/upload/clip-asset"):
        return "upload"
    if p in ("/process/youtube", "/process/local"):
        return "process"
    if p == "/transcript":
        return "transcript"
    if p in ("/auth/login", "/auth/register", "/auth/forgot-password"):
        return "auth"
    if p in ("/auth/signup", "/auth/register"):
        return "signup"
    if p == "/format/analyze":
        return "format"
    if p.startswith("/edit/runs") and p.count("/") == 3 and p.endswith("runs"):
        return "edit"
    return None
