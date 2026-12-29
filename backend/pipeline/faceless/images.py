"""Pure-2D keyframe generator for RelatiV Faceless stories.

Generates 9:16 stylized stills (FLUX.2 Klein 4B / FLUX.1 Schnell / optional
Gemini 2.5 Flash Image) with optional LOQ local primary generation and automatic
failover to OpenRouter, visual-bible consistency, SHA-256 disk caching,
magic-byte + size validation, SSRF-safe URL fetching, and graceful fallbacks.
"""

from __future__ import annotations

import base64
import errno
import hashlib
import ipaddress
import json
import logging
import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence
from urllib.parse import urljoin, urlparse

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX platforms
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

DEFAULT_IMAGE_MODEL = "black-forest-labs/flux.2-klein-4b"
BUDGET_IMAGE_MODEL = "black-forest-labs/flux.1-schnell"
GEMINI_IMAGE_MODEL = "google/gemini-2.5-flash-image"
DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
LOQ_DEFAULT_TIMEOUT_S = 25.0
DEFAULT_LOQ_LOCK_PATH = Path.home() / ".relativ-spare-gpu.lock"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
_MAX_IMAGE_B64_CHARS = ((MAX_IMAGE_BYTES + 2) // 3) * 4
_LOQ_THREAD_LOCK = threading.Lock()

ALLOWED_IMAGE_MODELS: dict[str, dict[str, Any]] = {
    DEFAULT_IMAGE_MODEL: {
        "tier": "standard",
        "label": "FLUX.2 Klein 4B",
        "cost_per_image_usd": 0.0145,
        "default_size": "768x1344",
    },
    BUDGET_IMAGE_MODEL: {
        "tier": "budget",
        "label": "FLUX.1 Schnell",
        "cost_per_image_usd": 0.003,
        "default_size": "768x1344",
    },
    GEMINI_IMAGE_MODEL: {
        "tier": "premium",
        "label": "Gemini 2.5 Flash Image",
        "cost_per_image_usd": 0.039,
        "default_size": "768x1344",
    },
}

_ASPECT_SIZES: dict[str, str] = {
    "9:16": "768x1344",
    "4:5": "768x960",
    "16:9": "1344x768",
    "1:1": "1024x1024",
}

_MIME_TO_EXT: dict[str, str] = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}


@dataclass(frozen=True)
class GeneratedFrame:
    frame_id: str
    model: str
    prompt_hash: str
    mime_type: str
    data_url: str
    path: str | None
    cost_usd: float
    cached: bool
    fallback: bool
    reason: str = ""
    provider: str = "openrouter"

    def as_dict(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "model": self.model,
            "prompt_hash": self.prompt_hash,
            "mime_type": self.mime_type,
            "data_url": self.data_url,
            "path": self.path,
            "cost_usd": self.cost_usd,
            "cached": self.cached,
            "fallback": self.fallback,
            "reason": self.reason,
            "provider": self.provider,
        }


def _env_offline() -> bool:
    return os.getenv("RELATIV_EDIT_OFFLINE", "").strip().lower() in {"1", "true", "yes", "on"}


def _bible_get(bible: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        val = bible.get(key)
        if val is not None and val != "":
            return val
    return None


def build_full_prompt(prompt: str, visual_bible: Mapping[str, Any] | None = None) -> str:
    """Combine a shot prompt with locked Visual Bible rules for frame coherence."""
    shot = " ".join(str(prompt or "").split()).strip()
    if not visual_bible:
        return shot[:2000]

    parts: list[str] = []
    style_name = _bible_get(visual_bible, "style_name", "styleName")
    art_direction = _bible_get(visual_bible, "art_direction", "artDirection")
    palette = _bible_get(visual_bible, "palette")
    lighting = _bible_get(visual_bible, "lighting")
    character_anchor = _bible_get(visual_bible, "character_anchor", "characterAnchor")
    lens = _bible_get(visual_bible, "lens")
    negative_rules = _bible_get(visual_bible, "negative_rules", "negativeRules")

    if style_name:
        parts.append(f"Style: {style_name}.")
    if art_direction:
        parts.append(str(art_direction).strip().rstrip(".") + ".")
    if shot:
        parts.append(f"Scene: {shot.rstrip('.')}.")
    if character_anchor:
        parts.append(f"Character continuity: {str(character_anchor).strip().rstrip('.')}.")
    if lighting:
        parts.append(f"Lighting: {str(lighting).strip().rstrip('.')}.")
    if isinstance(palette, Mapping) and palette:
        swatches = ", ".join(f"{k} {v}" for k, v in palette.items() if isinstance(v, str) and v.strip())
        if swatches:
            parts.append(f"Color palette: {swatches}.")
    if lens:
        parts.append(f"Framing: {str(lens).strip().rstrip('.')}.")
    parts.append("Vertical 9:16 composition, crisp 2D illustration, no watermarks, no embedded captions.")
    if negative_rules:
        parts.append(f"Avoid: {str(negative_rules).strip().rstrip('.')}.")

    return " ".join(" ".join(parts).split())[:2000]


def prompt_cache_key(model: str, full_prompt: str, aspect_ratio: str = "9:16") -> str:
    """Return a deterministic SHA-256 hex key for a model/prompt/aspect tuple."""
    canonical = json.dumps(
        {
            "model": str(model).strip(),
            "aspect_ratio": str(aspect_ratio).strip(),
            "prompt": " ".join(str(full_prompt).split()),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _detect_image_mime(raw: bytes) -> str | None:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _is_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return not (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _validate_remote_image_url(url: str) -> str:
    """Allow only public HTTPS URLs (blocks SSRF to private/local endpoints)."""
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme.lower() != "https":
        raise ValueError("remote image URL must use https")
    if parsed.username or parsed.password:
        raise ValueError("remote image URL must not embed credentials")
    if parsed.port not in (None, 443):
        raise ValueError("remote image URL must use standard HTTPS port")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("remote image URL missing host")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("remote image URL host is disallowed")

    try:
        ip_literal = ipaddress.ip_address(host)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if not _is_public_ip(ip_literal):
            raise ValueError("remote image URL resolves to non-public IP")
    else:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not infos:
            raise ValueError("remote image URL host did not resolve")
        for info in infos:
            addr = info[4][0]
            ip_obj = ipaddress.ip_address(addr)
            if not _is_public_ip(ip_obj):
                raise ValueError("remote image URL resolves to non-public IP")

    return parsed.geturl()


def _download_validated_image(url: str, timeout: float = 30.0) -> bytes:
    """Download an HTTPS image with SSRF checks on redirects and an 8 MB cap."""
    import httpx

    current_url = _validate_remote_image_url(url)
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        for _ in range(3):
            with client.stream("GET", current_url) as resp:
                if resp.status_code in {301, 302, 303, 307, 308}:
                    location = resp.headers.get("location") or ""
                    if not location:
                        raise RuntimeError("image redirect missing Location header")
                    current_url = _validate_remote_image_url(location)
                    continue
                if resp.status_code >= 400:
                    raise RuntimeError(f"image download HTTP {resp.status_code}")
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    total += len(chunk)
                    if total > MAX_IMAGE_BYTES:
                        raise ValueError("downloaded image exceeds 8 MB limit")
                    chunks.append(chunk)
                return b"".join(chunks)
    raise RuntimeError("too many image redirects")


def _images_endpoint(base_url: str | None) -> str:
    raw = (base_url or os.getenv("OPENROUTER_BASE_URL") or DEFAULT_OPENROUTER_BASE_URL).strip().rstrip("/")
    if raw.endswith("/api/v1"):
        return f"{raw}/images"
    if raw.endswith("/v1"):
        return f"{raw}/images"
    return f"{raw}/api/v1/images"


def _resolve_loq_lock_path() -> Path:
    raw = os.getenv("LOQ_IMAGE_LOCK_PATH", "").strip()
    return Path(raw) if raw else DEFAULT_LOQ_LOCK_PATH


def _resolve_loq_timeout(loq_timeout: float | None) -> float:
    if loq_timeout is not None:
        val = float(loq_timeout)
        return val if val > 0 else LOQ_DEFAULT_TIMEOUT_S
    raw = os.getenv("LOQ_IMAGE_TIMEOUT_S", "").strip()
    if raw:
        try:
            val = float(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return LOQ_DEFAULT_TIMEOUT_S


class _GpuBusy(TimeoutError):
    """Local contention should never silently trigger a paid request."""


@contextmanager
def _acquire_loq_lock(timeout_s: float) -> Iterator[None]:
    """Serialize LOQ GPU image requests across threads and processes."""
    wait_budget = max(0.0, min(float(timeout_s), 15.0))
    deadline = time.monotonic() + wait_budget

    if wait_budget == 0.0:
        acquired_thread = _LOQ_THREAD_LOCK.acquire(blocking=False)
    else:
        acquired_thread = _LOQ_THREAD_LOCK.acquire(timeout=wait_budget)
    if not acquired_thread:
        raise _GpuBusy("loq_gpu_busy")

    fd: int | None = None
    flocked = False
    try:
        lock_path = _resolve_loq_lock_path()
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
        if fcntl is not None:
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    flocked = True
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES):
                        raise
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise _GpuBusy("loq_gpu_busy") from exc
                    time.sleep(min(0.05, remaining))
        yield
    finally:
        if flocked and fd is not None and fcntl is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        _LOQ_THREAD_LOCK.release()


def _url_origin(url: str) -> tuple[str, str, int]:
    parsed = urlparse(str(url or "").strip())
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ValueError("LOQ URL must use http or https")
    if parsed.username or parsed.password:
        raise ValueError("LOQ URL must not embed credentials")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("LOQ URL missing host")
    port = parsed.port if parsed.port is not None else (443 if scheme == "https" else 80)
    return (scheme, host, port)


def _validate_loq_base_url(base_url: str) -> str:
    """Validate operator-configured LOQ base URL (allows http/https, Tailscale/LAN/localhost)."""
    raw = str(base_url or "").strip()
    if not raw:
        raise ValueError("LOQ base URL is empty")
    parsed = urlparse(raw)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ValueError("LOQ base URL must use http or https")
    if parsed.username or parsed.password:
        raise ValueError("LOQ base URL must not embed credentials")
    host = (parsed.hostname or "").strip()
    if not host:
        raise ValueError("LOQ base URL missing host")
    _ = parsed.port  # raises ValueError on invalid port
    return parsed.geturl().rstrip("/")


def _loq_images_endpoint(base_url: str) -> str:
    validated = _validate_loq_base_url(base_url)
    path = urlparse(validated).path.rstrip("/")
    if path.endswith("/images") or path.endswith("/generate"):
        return validated
    if path.endswith("/api/v1") or path.endswith("/v1"):
        return f"{validated}/images"
    return f"{validated}/v1/images"


def _validate_loq_image_url(url: str, loq_base_url: str) -> tuple[str, bool]:
    """Validate a URL returned by LOQ: allow same LOQ origin OR validated public HTTPS URL.

    Returns ``(validated_url, is_loq_origin)``.
    """
    raw = str(url or "").strip()
    loq_origin = _url_origin(loq_base_url)
    try:
        candidate_origin = _url_origin(raw)
    except ValueError:
        candidate_origin = None

    if candidate_origin is not None and candidate_origin == loq_origin:
        return (urlparse(raw).geturl(), True)
    return (_validate_remote_image_url(raw), False)


def _download_loq_image(
    url: str,
    loq_base_url: str,
    *,
    loq_token: str = "",
    timeout: float = LOQ_DEFAULT_TIMEOUT_S,
) -> bytes:
    """Download an image URL returned by LOQ with origin/SSRF checks and an 8 MB cap."""
    import httpx

    current_url, is_loq_origin = _validate_loq_image_url(url, loq_base_url)
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        for _ in range(3):
            req_headers = {"Authorization": f"Bearer {loq_token}"} if (is_loq_origin and loq_token) else {}
            with client.stream("GET", current_url, headers=req_headers) as resp:
                if resp.status_code in {301, 302, 303, 307, 308}:
                    location = resp.headers.get("location") or ""
                    if not location:
                        raise RuntimeError("LOQ image redirect missing Location header")
                    resolved_next = urljoin(current_url, location)
                    current_url, is_loq_origin = _validate_loq_image_url(resolved_next, loq_base_url)
                    continue
                if resp.status_code >= 400:
                    raise RuntimeError(f"LOQ image download HTTP {resp.status_code}")
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    total += len(chunk)
                    if total > MAX_IMAGE_BYTES:
                        raise ValueError("downloaded image exceeds 8 MB limit")
                    chunks.append(chunk)
                return b"".join(chunks)
    raise RuntimeError("too many image redirects")


def _extract_loq_image_bytes_from_mapping(
    body: Mapping[str, Any],
    loq_base_url: str,
    *,
    loq_token: str = "",
    timeout: float = LOQ_DEFAULT_TIMEOUT_S,
) -> bytes:
    items = body.get("data")
    if isinstance(items, list) and items and isinstance(items[0], Mapping):
        item = items[0]
        for b64_key in ("b64_json", "image_base64", "image"):
            val = item.get(b64_key)
            if isinstance(val, str) and val.strip():
                cleaned = val.strip()
                if b64_key == "image" and cleaned.lower().startswith(("http://", "https://")):
                    return _download_loq_image(cleaned, loq_base_url, loq_token=loq_token, timeout=min(timeout, 30.0))
                return _decode_b64_image(cleaned)
        url_val = item.get("url")
        if isinstance(url_val, str) and url_val.strip():
            return _download_loq_image(url_val.strip(), loq_base_url, loq_token=loq_token, timeout=min(timeout, 30.0))

    for b64_key in ("image_base64", "b64_json", "image"):
        val = body.get(b64_key)
        if isinstance(val, str) and val.strip():
            cleaned = val.strip()
            if b64_key == "image" and cleaned.lower().startswith(("http://", "https://")):
                return _download_loq_image(cleaned, loq_base_url, loq_token=loq_token, timeout=min(timeout, 30.0))
            return _decode_b64_image(cleaned)

    url_val = body.get("url")
    if isinstance(url_val, str) and url_val.strip():
        return _download_loq_image(url_val.strip(), loq_base_url, loq_token=loq_token, timeout=min(timeout, 30.0))

    raise RuntimeError("LOQ image response missing image payload")


def _parse_loq_response(
    resp: Any,
    loq_base_url: str,
    *,
    loq_token: str = "",
    timeout: float = LOQ_DEFAULT_TIMEOUT_S,
) -> bytes:
    if isinstance(resp, (bytes, bytearray)):
        return bytes(resp)
    if isinstance(resp, Mapping):
        return _extract_loq_image_bytes_from_mapping(resp, loq_base_url, loq_token=loq_token, timeout=timeout)

    status_code = int(getattr(resp, "status_code", 200))
    if status_code >= 400:
        snippet = str(getattr(resp, "text", "") or "")[:180]
        raise RuntimeError(f"LOQ images HTTP {status_code}: {snippet}")

    raw_content = getattr(resp, "content", None)
    if isinstance(raw_content, (bytes, bytearray)) and _detect_image_mime(bytes(raw_content)):
        return bytes(raw_content)

    body = resp.json()
    if not isinstance(body, Mapping):
        raise RuntimeError("LOQ images returned non-object payload")
    return _extract_loq_image_bytes_from_mapping(body, loq_base_url, loq_token=loq_token, timeout=timeout)


def _is_flux_model(model: str) -> bool:
    return model.startswith("black-forest-labs/flux")


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, target)


def _read_cached_frame(
    frame_id: str,
    model: str,
    prompt_hash: str,
    cache_dir: Path,
) -> GeneratedFrame | None:
    meta_path = cache_dir / f"{prompt_hash}.json"
    if not meta_path.is_file():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if not isinstance(meta, Mapping) or meta.get("prompt_hash") != prompt_hash:
            return None
        file_name = str(meta.get("file_name") or "").strip()
        if not file_name or "/" in file_name or "\\" in file_name or file_name.startswith("."):
            return None
        img_path = (cache_dir / file_name).resolve()
        if img_path.parent != cache_dir.resolve() or not img_path.is_file():
            return None
        raw = img_path.read_bytes()
        if not raw or len(raw) > MAX_IMAGE_BYTES:
            return None
        mime = _detect_image_mime(raw)
        if not mime:
            return None
        data_url = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
        cost = float(meta.get("cost_usd", ALLOWED_IMAGE_MODELS[model]["cost_per_image_usd"]))
        raw_provider = meta.get("provider")
        provider = (
            str(raw_provider).strip()
            if isinstance(raw_provider, str) and raw_provider.strip()
            else "openrouter"
        )
        return GeneratedFrame(
            frame_id=frame_id,
            model=str(meta.get("model") or model),
            prompt_hash=prompt_hash,
            mime_type=mime,
            data_url=data_url,
            path=str(img_path),
            cost_usd=round(max(0.0, cost), 6),
            cached=True,
            fallback=False,
            reason="",
            provider=provider,
        )
    except Exception:
        return None


def _write_cached_frame(
    cache_dir: Path,
    prompt_hash: str,
    model: str,
    mime: str,
    image_bytes: bytes,
    cost_usd: float,
    *,
    provider: str = "openrouter",
) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    ext = _MIME_TO_EXT[mime]
    file_name = f"{prompt_hash}{ext}"
    img_path = cache_dir / file_name
    _atomic_write_bytes(img_path, image_bytes)
    meta = {
        "model": model,
        "prompt_hash": prompt_hash,
        "mime_type": mime,
        "file_name": file_name,
        "cost_usd": round(max(0.0, cost_usd), 6),
        "bytes": len(image_bytes),
        "provider": provider,
    }
    _atomic_write_bytes(cache_dir / f"{prompt_hash}.json", json.dumps(meta, sort_keys=True).encode("utf-8"))
    return img_path


def _default_http_post(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> Any:
    import httpx

    with httpx.Client(timeout=timeout) as client:
        return client.post(url, headers=headers, json=payload)


def _extract_cost(body: Mapping[str, Any], model: str) -> float:
    usage = body.get("usage")
    if isinstance(usage, Mapping):
        raw_cost = usage.get("cost")
        if isinstance(raw_cost, (int, float)) and raw_cost >= 0:
            return round(float(raw_cost), 6)
    return float(ALLOWED_IMAGE_MODELS[model]["cost_per_image_usd"])


def _decode_b64_image(raw_b64: str) -> bytes:
    cleaned = str(raw_b64 or "").strip()
    if cleaned.startswith("data:") and "," in cleaned:
        cleaned = cleaned.split(",", 1)[1].strip()
    if len(cleaned) > _MAX_IMAGE_B64_CHARS:
        raise ValueError("encoded image exceeds 8 MB limit")
    return base64.b64decode(cleaned, validate=False)


def _classify_fallback_reason(exc: Exception) -> str:
    if isinstance(exc, ValueError):
        return "invalid_url" if "remote image url" in str(exc).lower() else "invalid_image"
    return "upstream_error"


def _fallback_frame(
    frame_id: str,
    model: str,
    prompt_hash: str,
    reason: str,
    *,
    provider: str = "fallback",
) -> GeneratedFrame:
    return GeneratedFrame(
        frame_id=frame_id,
        model=model,
        prompt_hash=prompt_hash,
        mime_type="",
        data_url="",
        path=None,
        cost_usd=0.0,
        cached=False,
        fallback=True,
        reason=reason[:240],
        provider=provider,
    )


def generate_keyframe(
    frame_id: str,
    prompt: str,
    *,
    visual_bible: Mapping[str, Any] | None = None,
    model: str = DEFAULT_IMAGE_MODEL,
    aspect_ratio: str = "9:16",
    cache_dir: Path | None = None,
    force_refresh: bool = False,
    api_key: str | None = None,
    base_url: str | None = None,
    http_post: Callable[..., Any] | None = None,
    timeout: float = 60.0,
    loq_base_url: str | None = None,
    loq_token: str | None = None,
    loq_timeout: float | None = None,
    loq_http_post: Callable[..., Any] | None = None,
) -> GeneratedFrame:
    """Generate one 2D keyframe image via optional LOQ primary with OpenRouter failover."""
    resolved_model = (model or DEFAULT_IMAGE_MODEL).strip()
    if resolved_model not in ALLOWED_IMAGE_MODELS:
        raise ValueError(f"Unsupported image model: {resolved_model!r}")

    aspect = aspect_ratio if aspect_ratio in _ASPECT_SIZES else "9:16"
    size = _ASPECT_SIZES[aspect]
    full_prompt = build_full_prompt(prompt, visual_bible)
    prompt_hash = prompt_cache_key(resolved_model, full_prompt, aspect)
    cache_path = Path(cache_dir) if cache_dir is not None else None

    if cache_path is not None and not force_refresh:
        cached = _read_cached_frame(frame_id, resolved_model, prompt_hash, cache_path)
        if cached is not None:
            return cached

    if not full_prompt:
        if http_post is None and loq_http_post is None and _env_offline():
            return _fallback_frame(frame_id, resolved_model, prompt_hash, "offline")
        return _fallback_frame(frame_id, resolved_model, prompt_hash, "empty_prompt")

    resolved_loq_base_url = (
        loq_base_url if loq_base_url is not None else os.getenv("LOQ_IMAGE_BASE_URL") or ""
    ).strip()
    if (
        resolved_loq_base_url
        and _is_flux_model(resolved_model)
        and (loq_http_post is not None or not _env_offline())
    ):
        resolved_loq_token = (
            loq_token if loq_token is not None else os.getenv("LOQ_IMAGE_TOKEN") or ""
        ).strip()
        resolved_loq_timeout = _resolve_loq_timeout(loq_timeout)
        loq_poster = loq_http_post or _default_http_post
        try:
            loq_url = _loq_images_endpoint(resolved_loq_base_url)
            loq_headers = {
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {resolved_loq_token}"} if resolved_loq_token else {}),
            }
            loq_payload = {
                "model": resolved_model,
                "prompt": full_prompt,
                "size": size,
                "aspect_ratio": aspect,
                "n": 1,
            }
            with _acquire_loq_lock(resolved_loq_timeout):
                loq_resp = loq_poster(loq_url, loq_headers, loq_payload, resolved_loq_timeout)
                loq_bytes = _parse_loq_response(
                    loq_resp,
                    resolved_loq_base_url,
                    loq_token=resolved_loq_token,
                    timeout=resolved_loq_timeout,
                )
                if not loq_bytes:
                    raise ValueError("generated image payload is empty")
                if len(loq_bytes) > MAX_IMAGE_BYTES:
                    raise ValueError("generated image exceeds 8 MB limit")
                loq_mime = _detect_image_mime(loq_bytes)
                if not loq_mime:
                    raise ValueError("unsupported or invalid image magic bytes")

            saved_path: str | None = None
            if cache_path is not None:
                saved_path = str(
                    _write_cached_frame(
                        cache_path,
                        prompt_hash,
                        resolved_model,
                        loq_mime,
                        loq_bytes,
                        0.0,
                        provider="loq",
                    )
                )

            data_url = f"data:{loq_mime};base64,{base64.b64encode(loq_bytes).decode('ascii')}"
            return GeneratedFrame(
                frame_id=frame_id,
                model=resolved_model,
                prompt_hash=prompt_hash,
                mime_type=loq_mime,
                data_url=data_url,
                path=saved_path,
                cost_usd=0.0,
                cached=False,
                fallback=False,
                reason="",
                provider="loq",
            )
        except _GpuBusy:
            return _fallback_frame(frame_id, resolved_model, prompt_hash, "loq_gpu_busy")
        except Exception as exc:
            err_msg = str(exc)
            if resolved_loq_token:
                err_msg = err_msg.replace(resolved_loq_token, "[redacted]")
            logger.warning(
                "LOQ image generation failed for frame=%s model=%s (%s: %s); failing over to OpenRouter",
                frame_id,
                resolved_model,
                type(exc).__name__,
                err_msg[:200],
            )

    if http_post is None and _env_offline():
        return _fallback_frame(frame_id, resolved_model, prompt_hash, "offline")

    resolved_key = (api_key if api_key is not None else os.getenv("OPENROUTER_API_KEY") or "").strip()
    if not resolved_key and http_post is None:
        return _fallback_frame(frame_id, resolved_model, prompt_hash, "missing_api_key")

    url = _images_endpoint(base_url)
    headers = {
        "Content-Type": "application/json",
        **({"Authorization": f"Bearer {resolved_key}"} if resolved_key else {}),
    }
    payload = {
        "model": resolved_model,
        "prompt": full_prompt,
        "size": size,
        "n": 1,
    }

    poster = http_post or _default_http_post
    try:
        resp = poster(url, headers, payload, timeout)
        if isinstance(resp, Mapping):
            body = resp
        else:
            status_code = int(getattr(resp, "status_code", 200))
            if status_code >= 400:
                snippet = str(getattr(resp, "text", "") or "")[:180]
                raise RuntimeError(f"OpenRouter images HTTP {status_code}: {snippet}")
            body = resp.json()
        if not isinstance(body, Mapping):
            raise RuntimeError("OpenRouter images returned non-object payload")

        items = body.get("data")
        if not isinstance(items, list) or not items or not isinstance(items[0], Mapping):
            raise RuntimeError("OpenRouter images returned empty data list")

        item = items[0]
        if item.get("b64_json"):
            image_bytes = _decode_b64_image(str(item["b64_json"]))
        elif item.get("url"):
            image_bytes = _download_validated_image(str(item["url"]), timeout=min(timeout, 30.0))
        else:
            raise RuntimeError("OpenRouter image entry missing b64_json and url")

        if not image_bytes:
            raise ValueError("generated image payload is empty")
        if len(image_bytes) > MAX_IMAGE_BYTES:
            raise ValueError("generated image exceeds 8 MB limit")

        mime = _detect_image_mime(image_bytes)
        if not mime:
            raise ValueError("unsupported or invalid image magic bytes")

        cost_usd = _extract_cost(body, resolved_model)
        saved_path = None
        if cache_path is not None:
            saved_path = str(
                _write_cached_frame(
                    cache_path,
                    prompt_hash,
                    resolved_model,
                    mime,
                    image_bytes,
                    cost_usd,
                    provider="openrouter",
                )
            )

        data_url = f"data:{mime};base64,{base64.b64encode(image_bytes).decode('ascii')}"
        return GeneratedFrame(
            frame_id=frame_id,
            model=resolved_model,
            prompt_hash=prompt_hash,
            mime_type=mime,
            data_url=data_url,
            path=saved_path,
            cost_usd=cost_usd,
            cached=False,
            fallback=False,
            reason="",
            provider="openrouter",
        )
    except Exception as exc:
        return _fallback_frame(frame_id, resolved_model, prompt_hash, _classify_fallback_reason(exc))


def generate_keyframes(
    keyframes: Sequence[Mapping[str, Any]],
    *,
    visual_bible: Mapping[str, Any] | None = None,
    model: str = DEFAULT_IMAGE_MODEL,
    aspect_ratio: str = "9:16",
    cache_dir: Path | None = None,
    force_refresh: bool = False,
    max_workers: int = 3,
    api_key: str | None = None,
    base_url: str | None = None,
    http_post: Callable[..., Any] | None = None,
    loq_base_url: str | None = None,
    loq_token: str | None = None,
    loq_timeout: float | None = None,
    loq_http_post: Callable[..., Any] | None = None,
) -> list[GeneratedFrame]:
    """Generate multiple keyframes concurrently while preserving input order."""
    resolved_model = (model or DEFAULT_IMAGE_MODEL).strip()
    if resolved_model not in ALLOWED_IMAGE_MODELS:
        raise ValueError(f"Unsupported image model: {resolved_model!r}")

    items = list(keyframes)
    if not items:
        return []

    workers = max(1, min(6, int(max_workers), len(items)))

    # A single local GPU serializes inference. Do not let frames in one
    # storyboard exhaust each other's lock timeout.
    local_url = loq_base_url if loq_base_url is not None else os.getenv("LOQ_IMAGE_BASE_URL", "")
    if local_url.strip() and _is_flux_model(resolved_model):
        workers = 1

    def _run_one(idx_item: tuple[int, Mapping[str, Any]]) -> GeneratedFrame:
        idx, kf = idx_item
        frame_id = str(kf.get("id") or kf.get("frame_id") or f"k{idx + 1}").strip()
        prompt = str(kf.get("prompt") or "")
        return generate_keyframe(
            frame_id,
            prompt,
            visual_bible=visual_bible,
            model=resolved_model,
            aspect_ratio=aspect_ratio,
            cache_dir=cache_dir,
            force_refresh=force_refresh,
            api_key=api_key,
            base_url=base_url,
            http_post=http_post,
            loq_base_url=loq_base_url,
            loq_token=loq_token,
            loq_timeout=loq_timeout,
            loq_http_post=loq_http_post,
        )

    if workers == 1:
        return [_run_one((idx, kf)) for idx, kf in enumerate(items)]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_run_one, enumerate(items)))


__all__ = [
    "ALLOWED_IMAGE_MODELS",
    "BUDGET_IMAGE_MODEL",
    "DEFAULT_IMAGE_MODEL",
    "GEMINI_IMAGE_MODEL",
    "LOQ_DEFAULT_TIMEOUT_S",
    "MAX_IMAGE_BYTES",
    "GeneratedFrame",
    "build_full_prompt",
    "generate_keyframe",
    "generate_keyframes",
    "prompt_cache_key",
]
