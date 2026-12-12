"""Authenticated bridge to the loopback residential YouTube downloader.

The downloader itself listens on 127.0.0.1:8765 and requires
``X-RelatiV-Proxy-Token``. This router is the only public surface: the Azure
candidate calls ``https://api.relativclips.com/residential/...`` with the same
token, and the token is never sent to a browser.

The public API hostname already terminates at the homelab backend through the
existing Cloudflare tunnel; port 8765 is never exposed.
"""

from __future__ import annotations

import os
import re
import secrets
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

router = APIRouter(prefix="/residential", tags=["Residential downloader"])

RESIDENTIAL_BASE = os.environ.get("RESIDENTIAL_BASE_URL", "http://127.0.0.1:8765").rstrip("/")
TOKEN_FILE = Path(__file__).resolve().parents[2] / ".residential_token"
_HEADER_ALIAS = "X-RelatiV-Proxy-Token"
_YOUTUBE_URL_RE = re.compile(
    r"^https?://((www|m|music)\.)?(youtube\.com|youtu\.be)/", re.IGNORECASE
)

# Health is quick; a download may take several minutes while yt-dlp runs.
_TIMEOUT = httpx.Timeout(connect=10.0, read=900.0, write=60.0, pool=10.0)


def _load_token() -> str:
    env_token = os.environ.get("RESIDENTIAL_DOWNLOAD_TOKEN", "").strip()
    if env_token:
        return env_token
    try:
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _require_token(
    x_relativ_proxy_token: Optional[str] = Header(default=None, alias=_HEADER_ALIAS),
) -> str:
    expected = _load_token()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="Residential downloader token is not configured",
        )
    if not x_relativ_proxy_token or not secrets.compare_digest(
        x_relativ_proxy_token, expected
    ):
        raise HTTPException(status_code=401, detail="Unauthorized")
    return expected


async def _upstream_error(response: httpx.Response) -> JSONResponse:
    body = (await response.aread()).decode("utf-8", errors="replace")
    try:
        payload = response.json()
    except Exception:
        payload = {"detail": body[:500] or "Residential downloader error"}
    return JSONResponse(status_code=response.status_code, content=payload)


@router.get("/health")
async def residential_health(token: str = Depends(_require_token)):
    """Proxy the loopback downloader's health, requiring the shared token."""
    headers = {"X-RelatiV-Proxy-Token": token, "User-Agent": "RelatiV/2.0"}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{RESIDENTIAL_BASE}/health", headers=headers)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Residential downloader unavailable: {type(exc).__name__}",
        ) from exc
    if response.status_code != 200:
        return await _upstream_error(response)
    return response.json()


@router.get("/download")
async def residential_download(
    request: Request,
    token: str = Depends(_require_token),
):
    """Stream a YouTube download from the loopback downloader.

    Query params (url, start, end, format_spec) are passed through unchanged.
    Only YouTube URLs are accepted so this cannot be used as a generic proxy.
    """
    params = dict(request.query_params)
    url = (params.get("url") or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="url is required")
    if not _YOUTUBE_URL_RE.match(url):
        raise HTTPException(status_code=400, detail="Only YouTube URLs are allowed")

    upstream_url = f"{RESIDENTIAL_BASE}/download?{urlencode(params)}"
    headers = {"X-RelatiV-Proxy-Token": token, "User-Agent": "RelatiV/2.0"}
    client = httpx.AsyncClient(timeout=_TIMEOUT)
    try:
        upstream = await client.send(
            client.build_request("GET", upstream_url, headers=headers),
            stream=True,
        )
    except httpx.HTTPError as exc:
        await client.aclose()
        raise HTTPException(
            status_code=503,
            detail=f"Residential downloader unavailable: {type(exc).__name__}",
        ) from exc

    if upstream.status_code != 200:
        error = await _upstream_error(upstream)
        await upstream.aclose()
        await client.aclose()
        return error

    async def body():
        try:
            async for chunk in upstream.aiter_raw():
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    response_headers = {
        "Content-Type": upstream.headers.get("content-type", "video/mp4"),
        "Content-Disposition": upstream.headers.get(
            "content-disposition", 'attachment; filename="video.mp4"'
        ),
        "Cache-Control": "no-store",
    }
    content_length = upstream.headers.get("content-length")
    if content_length:
        response_headers["Content-Length"] = content_length
    return StreamingResponse(
        body(),
        status_code=200,
        headers=response_headers,
        media_type=response_headers["Content-Type"],
    )
