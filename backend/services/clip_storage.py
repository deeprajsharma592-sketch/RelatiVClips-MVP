"""Durable cloud storage for rendered clips and thumbnails.

Supports:
1. Cloudflare R2 (primary, free 10 GB tier) via S3-compatible HTTP API with
   pure Python stdlib HMAC-SHA256 SigV4 signing + httpx (no boto3 required).
   Supports optional ``R2_PUBLIC_URL`` or falls back to S3 SigV4 presigned GET URLs.
2. Supabase Storage (fallback when R2 is not configured) via REST
   ``POST /storage/v1/object/{bucket}/{key}``.
3. Graceful no-op when neither provider is configured so local renders and tests
   never fail.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import socket
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import quote, urlsplit

import httpx

logger = logging.getLogger("relativ.clip_storage")

DEFAULT_PRESIGN_TTL_SECONDS = 3600  # 1 hour: short enough that shared links expire
DEFAULT_R2_MAX_BYTES = 9_200_000_000  # Keep safely under Cloudflare R2's 10 GB/mo free tier
_EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
_UPLOAD_CHUNK_BYTES = 1024 * 1024
_SAFE_KEY_CHARS_RE = re.compile(r"[^A-Za-z0-9._-]")

_VIDEO_CONTENT_TYPES = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".m4v": "video/x-m4v",
    ".webm": "video/webm",
}


def _r2_config() -> Optional[dict[str, str]]:
    endpoint = os.getenv("R2_ENDPOINT", "").strip().rstrip("/")
    account_id = os.getenv("R2_ACCOUNT_ID", "").strip()
    if not endpoint and account_id:
        endpoint = f"https://{account_id}.r2.cloudflarestorage.com"
    bucket = os.getenv("R2_BUCKET", "").strip()
    access_key = os.getenv("R2_ACCESS_KEY_ID", "").strip()
    secret_key = os.getenv("R2_SECRET_ACCESS_KEY", "").strip()
    if not (endpoint and bucket and access_key and secret_key):
        return None
    return {
        "endpoint": endpoint,
        "bucket": bucket,
        "access_key": access_key,
        "secret_key": secret_key,
        "public_url": os.getenv("R2_PUBLIC_URL", "").strip().rstrip("/"),
        "region": (os.getenv("R2_REGION", "auto") or "auto").strip(),
    }


def _supabase_storage_config() -> Optional[dict[str, object]]:
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    bucket = (os.getenv("SUPABASE_STORAGE_BUCKET", "clips") or "clips").strip()
    if not (url and service_key and bucket):
        return None
    is_public = os.getenv("SUPABASE_STORAGE_PUBLIC", "true").strip().lower() not in (
        "0",
        "false",
        "no",
    )
    return {
        "url": url,
        "service_key": service_key,
        "bucket": bucket,
        "is_public": is_public,
    }


def get_storage_backend() -> Optional[str]:
    """Return active storage backend name ('r2', 'supabase', or None)."""
    if _r2_config() is not None:
        return "r2"
    if _supabase_storage_config() is not None:
        return "supabase"
    return None


def is_clip_storage_configured() -> bool:
    """Return True when either Cloudflare R2 or Supabase Storage is configured."""
    return get_storage_backend() is not None


def _sanitize_segment(segment: str) -> str:
    cleaned = _SAFE_KEY_CHARS_RE.sub("_", (segment or "").strip())
    return cleaned.strip("._") or "clip"


def build_storage_key(
    clip_id: str,
    *,
    task_id: Optional[str] = None,
    suffix: str = ".mp4",
) -> str:
    """Build a collision-free object key under ``clips/``."""
    safe_clip = _sanitize_segment(clip_id)
    if task_id:
        safe_task = _sanitize_segment(task_id)
        return f"clips/{safe_task}/{safe_clip}{suffix}"
    return f"clips/{safe_clip}{suffix}"


def _quote_uri_path(path: str) -> str:
    return quote(path, safe="/-_.~")


def _quote_query_val(value: str) -> str:
    return quote(value, safe="-_.~")


def _sigv4_signing_key(secret_key: str, date_stamp: str, region: str, service: str = "s3") -> bytes:
    def _hmac(key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

    k_date = _hmac(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _hmac(k_date, region)
    k_service = _hmac(k_region, service)
    return _hmac(k_service, "aws4_request")


def _r2_object_url(cfg: dict[str, str], key: str) -> tuple[str, str, str]:
    parsed = urlsplit(cfg["endpoint"])
    host = parsed.netloc
    base_path = parsed.path.rstrip("/")
    clean_key = key.lstrip("/")
    canonical_uri = _quote_uri_path(f"{base_path}/{cfg['bucket']}/{clean_key}")
    full_url = f"{parsed.scheme}://{host}{canonical_uri}"
    return full_url, host, canonical_uri


def sign_r2_headers(
    method: str,
    canonical_uri: str,
    host: str,
    payload_hash: str,
    *,
    access_key: str,
    secret_key: str,
    region: str = "auto",
    query: str = "",
    now: Optional[datetime] = None,
) -> dict[str, str]:
    """Compute AWS SigV4 request headers for an S3/R2 HTTP call."""
    utc_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    amz_date = utc_now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = utc_now.strftime("%Y%m%d")
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"

    canonical_headers = (
        f"host:{host}\n"
        f"x-amz-content-sha256:{payload_hash}\n"
        f"x-amz-date:{amz_date}\n"
    )
    signed_headers = "host;x-amz-content-sha256;x-amz-date"
    canonical_request = "\n".join([
        method.upper(),
        canonical_uri,
        query,
        canonical_headers,
        signed_headers,
        payload_hash,
    ])
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256",
        amz_date,
        credential_scope,
        hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
    ])
    signing_key = _sigv4_signing_key(secret_key, date_stamp, region)
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    authorization = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return {
        "Host": host,
        "x-amz-date": amz_date,
        "x-amz-content-sha256": payload_hash,
        "Authorization": authorization,
    }


def presign_r2_get_url(
    key: str,
    *,
    expires_in: int = DEFAULT_PRESIGN_TTL_SECONDS,
    download_filename: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Optional[str]:
    """Generate an S3 SigV4 presigned GET URL for a private R2 object."""
    cfg = _r2_config()
    if cfg is None or not key:
        return None

    ttl = max(60, min(DEFAULT_PRESIGN_TTL_SECONDS, int(expires_in)))
    utc_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    amz_date = utc_now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = utc_now.strftime("%Y%m%d")
    region = cfg["region"]
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"

    base_url, host, canonical_uri = _r2_object_url(cfg, key)

    params: dict[str, str] = {
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": f"{cfg['access_key']}/{credential_scope}",
        "X-Amz-Date": amz_date,
        "X-Amz-Expires": str(ttl),
        "X-Amz-SignedHeaders": "host",
    }
    if download_filename:
        safe_name = download_filename.replace('"', "").replace("\r", "").replace("\n", "").strip()
        if safe_name:
            params["response-content-disposition"] = f'attachment; filename="{safe_name}"'

    canonical_qs = "&".join(
        f"{_quote_query_val(k)}={_quote_query_val(v)}"
        for k, v in sorted(params.items(), key=lambda item: item[0])
    )
    canonical_request = "\n".join([
        "GET",
        canonical_uri,
        canonical_qs,
        f"host:{host}\n",
        "host",
        "UNSIGNED-PAYLOAD",
    ])
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256",
        amz_date,
        credential_scope,
        hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
    ])
    signing_key = _sigv4_signing_key(cfg["secret_key"], date_stamp, region)
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    return f"{base_url}?{canonical_qs}&X-Amz-Signature={signature}"


def _presign_r2_object(
    key: str,
    method: str,
    expires_in: int,
    download_filename: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Optional[str]:
    """Presign a GET or PUT staging URL for a private R2 object (query-string SigV4)."""
    if method not in {"GET", "PUT"}:
        raise ValueError("Unsupported staging method")
    cfg = _r2_config()
    if cfg is None or not key:
        return None

    ttl = max(60, min(DEFAULT_PRESIGN_TTL_SECONDS, int(expires_in)))
    utc_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    amz_date = utc_now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = utc_now.strftime("%Y%m%d")
    region = cfg["region"]
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"

    base_url, host, canonical_uri = _r2_object_url(cfg, key)

    params: dict[str, str] = {
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": f"{cfg['access_key']}/{credential_scope}",
        "X-Amz-Date": amz_date,
        "X-Amz-Expires": str(ttl),
        "X-Amz-SignedHeaders": "host",
    }
    if download_filename:
        safe_name = download_filename.replace('"', "").replace("\r", "").replace("\n", "").strip()
        if safe_name:
            params["response-content-disposition"] = f'attachment; filename="{safe_name}"'

    canonical_qs = "&".join(
        f"{_quote_query_val(k)}={_quote_query_val(v)}"
        for k, v in sorted(params.items(), key=lambda item: item[0])
    )
    canonical_request = "\n".join([
        method,
        canonical_uri,
        canonical_qs,
        f"host:{host}\n",
        "host",
        "UNSIGNED-PAYLOAD",
    ])
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256",
        amz_date,
        credential_scope,
        hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
    ])
    signing_key = _sigv4_signing_key(cfg["secret_key"], date_stamp, region)
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    return f"{base_url}?{canonical_qs}&X-Amz-Signature={signature}"


def _delete_r2_object(
    cfg: dict[str, str],
    key: str,
    *,
    client: Optional[httpx.Client] = None,
) -> bool:
    full_url, host, canonical_uri = _r2_object_url(cfg, key)
    headers = sign_r2_headers(
        "DELETE",
        canonical_uri,
        host,
        hashlib.sha256(b"").hexdigest(),
        access_key=cfg["access_key"],
        secret_key=cfg["secret_key"],
        region=cfg["region"],
    )
    try:
        if client is not None:
            resp = client.delete(full_url, headers=headers)
        else:
            with httpx.Client(timeout=30.0) as owned:
                resp = owned.delete(full_url, headers=headers)
        return 200 <= resp.status_code < 300 or resp.status_code == 404
    except Exception as exc:
        logger.warning("[ClipStorage] R2 delete error for key=%s: %s", key, exc)
        return False


def _sha256_and_size(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with open(path, "rb") as fh:
        while chunk := fh.read(_UPLOAD_CHUNK_BYTES):
            digest.update(chunk)
            total += len(chunk)
    return digest.hexdigest(), total


def _iter_file_chunks(path: Path) -> Iterable[bytes]:
    with open(path, "rb") as fh:
        while chunk := fh.read(_UPLOAD_CHUNK_BYTES):
            yield chunk


def put_worker_file(client, url, headers, path):
    """Replay a slow signed PUT once, never a provider submission or a credit operation."""
    preferred = os.getenv("R2_UPLOAD_PREFERRED_IPV4", "").strip()
    target = httpx.URL(url)
    host = target.host
    if (not preferred or target.scheme != "https" or not host.endswith(".r2.cloudflarestorage.com")
            or path.stat().st_size < 1024 * 1024):
        return client.put(url, headers=headers, content=_iter_file_chunks(path))
    try:
        addresses = list(dict.fromkeys(socket.gethostbyname_ex(host)[2]))
    except OSError:
        addresses = []
    if not addresses:
        return client.put(url, headers=headers, content=_iter_file_chunks(path))
    addresses.sort(key=lambda address: address != preferred)
    for index, address in enumerate(addresses[:2]):
        retryable = index == 0 and len(addresses) > 1
        started = time.monotonic()

        def chunks():
            sent = 0
            for chunk in _iter_file_chunks(path):
                elapsed = time.monotonic() - started
                if retryable and elapsed > 10 and sent < elapsed * 256 * 1024:
                    raise httpx.WriteTimeout("Slow R2 upload")
                yield chunk
                sent += len(chunk)

        try:
            # SigV4 signs the original Host. Keep TLS SNI and certificate
            # validation on that same name even when choosing a DNS answer.
            response = client.put(
                target.copy_with(host=address), headers=headers, content=chunks(),
                extensions={"sni_hostname": host},
                timeout=httpx.Timeout(30, connect=5, write=12) if retryable else 120,
            )
            if not retryable or response.status_code not in (408, 429, 500, 502, 503, 504):
                return response
        except httpx.TransportError:
            if not retryable:
                raise
        logger.warning("Retrying worker upload on another R2 address")


def _r2_max_bytes() -> int:
    raw = os.getenv("R2_MAX_BYTES", "").strip()
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    return DEFAULT_R2_MAX_BYTES


def _r2_bucket_root_url(cfg: dict[str, str]) -> tuple[str, str, str]:
    parsed = urlsplit(cfg["endpoint"])
    host = parsed.netloc
    base_path = parsed.path.rstrip("/")
    canonical_uri = _quote_uri_path(f"{base_path}/{cfg['bucket']}")
    return f"{parsed.scheme}://{host}{canonical_uri}", host, canonical_uri


def _list_r2_objects(
    cfg: dict[str, str],
    *,
    prefix: str = "clips/",
    client: Optional[httpx.Client] = None,
) -> list[dict[str, object]]:
    """List R2 objects under ``prefix`` sorted oldest-first (used for 10 GB cap)."""
    items = []
    token = None
    while True:
        page, next_token = _list_r2_page(cfg, prefix, client, token)
        items.extend(page)
        if not next_token:
            break
        if next_token == token:
            raise RuntimeError("R2 listing did not advance")
        token = next_token
    items.sort(key=lambda item: (str(item["last_modified"]), str(item["key"])))
    return items


def _list_r2_page(cfg, prefix, client, token):
    base_url, host, canonical_uri = _r2_bucket_root_url(cfg)
    params = {"list-type": "2", "prefix": prefix}
    if token:
        params["continuation-token"] = token
    canonical_qs = "&".join(
        f"{_quote_query_val(k)}={_quote_query_val(v)}"
        for k, v in sorted(params.items(), key=lambda item: item[0])
    )
    headers = sign_r2_headers(
        "GET",
        canonical_uri,
        host,
        _EMPTY_SHA256,
        access_key=cfg["access_key"],
        secret_key=cfg["secret_key"],
        region=cfg["region"],
        query=canonical_qs,
    )
    url = f"{base_url}?{canonical_qs}"
    try:
        if client is not None:
            resp = client.get(url, headers=headers)
        else:
            with httpx.Client(timeout=30.0) as owned:
                resp = owned.get(url, headers=headers)
        if not (200 <= resp.status_code < 300):
            raise RuntimeError("R2 listing unavailable")
        root = ET.fromstring(resp.text)
    except (httpx.HTTPError, ET.ParseError):
        raise RuntimeError("R2 listing unavailable") from None

    next_token = root.findtext("{*}NextContinuationToken")
    if root.findtext("{*}IsTruncated") == "true" and not next_token:
        raise RuntimeError("R2 listing incomplete")

    items: list[dict[str, object]] = []
    for elem in root.iter():
        if elem.tag.endswith("Contents"):
            key = ""
            size = 0
            last_mod = ""
            for child in elem:
                if child.tag.endswith("Key") and child.text:
                    key = child.text.strip()
                elif child.tag.endswith("Size") and child.text:
                    try:
                        size = int(child.text.strip())
                    except ValueError:
                        size = 0
                elif child.tag.endswith("LastModified") and child.text:
                    last_mod = child.text.strip()
            if key:
                items.append({"key": key, "size": size, "last_modified": last_mod})
    return items, next_token


def _delete_r2_object(
    cfg: dict[str, str],
    key: str,
    *,
    client: Optional[httpx.Client] = None,
) -> bool:
    full_url, host, canonical_uri = _r2_object_url(cfg, key)
    headers = sign_r2_headers(
        "DELETE",
        canonical_uri,
        host,
        _EMPTY_SHA256,
        access_key=cfg["access_key"],
        secret_key=cfg["secret_key"],
        region=cfg["region"],
    )
    try:
        if client is not None:
            resp = client.delete(full_url, headers=headers)
        else:
            with httpx.Client(timeout=30.0) as owned:
                resp = owned.delete(full_url, headers=headers)
        return 200 <= resp.status_code < 300 or resp.status_code == 404
    except Exception as exc:
        logger.warning("[ClipStorage] R2 delete error for key=%s: %s", key, exc)
        return False


def enforce_r2_storage_budget(
    incoming_bytes: int,
    *,
    cfg: Optional[dict[str, str]] = None,
    client: Optional[httpx.Client] = None,
    max_bytes: Optional[int] = None,
    prune: bool = True,
) -> bool:
    """Keep R2 bucket strictly within the free-tier ceiling by pruning oldest clips."""
    resolved_cfg = cfg or _r2_config()
    if resolved_cfg is None:
        return True
    cap = _r2_max_bytes() if max_bytes is None else max(0, int(max_bytes))
    if cap <= 0 or incoming_bytes > cap:
        logger.warning(
            "[ClipStorage] Skipping R2 upload: incoming %s bytes exceeds cap %s bytes",
            incoming_bytes,
            cap,
        )
        return False

    try:
        objects = _list_r2_objects(resolved_cfg, prefix="clips/", client=client)
    except RuntimeError:
        logger.warning("[ClipStorage] Cannot verify R2 clip budget")
        return False
    total_bytes = sum(int(obj.get("size", 0)) for obj in objects)
    if total_bytes + incoming_bytes <= cap:
        return True
    if not prune:
        return False

    for obj in objects:
        if total_bytes + incoming_bytes <= cap:
            break
        key = str(obj["key"])
        size = int(obj.get("size", 0))
        if _delete_r2_object(resolved_cfg, key, client=client):
            total_bytes = max(0, total_bytes - size)
            logger.info("[ClipStorage] Pruned oldest R2 object %s (%d bytes) to stay within 10GB free tier", key, size)

    return total_bytes + incoming_bytes <= cap


def _upload_to_r2(
    local_path: Path,
    key: str,
    *,
    content_type: str,
    cfg: dict[str, str],
    client: Optional[httpx.Client] = None,
    enforce_budget: Optional[bool] = None,
) -> Optional[str]:
    payload_hash, size = _sha256_and_size(local_path)
    check_budget = (client is None) if enforce_budget is None else enforce_budget
    if check_budget and not enforce_r2_storage_budget(size, cfg=cfg, client=client):
        return None
    full_url, host, canonical_uri = _r2_object_url(cfg, key)
    headers = sign_r2_headers(
        "PUT",
        canonical_uri,
        host,
        payload_hash,
        access_key=cfg["access_key"],
        secret_key=cfg["secret_key"],
        region=cfg["region"],
    )
    headers["Content-Type"] = content_type
    headers["Content-Length"] = str(size)
    headers["Cache-Control"] = "public, max-age=604800"

    try:
        if client is not None:
            resp = client.put(full_url, content=_iter_file_chunks(local_path), headers=headers)
        else:
            with httpx.Client(timeout=120.0) as owned:
                resp = owned.put(full_url, content=_iter_file_chunks(local_path), headers=headers)
        if not (200 <= resp.status_code < 300):
            logger.warning("[ClipStorage] R2 upload failed (%s) for key=%s: %s", resp.status_code, key, resp.text[:200])
            return None
    except Exception as exc:
        logger.warning("[ClipStorage] R2 upload error for key=%s: %s", key, exc)
        return None

    clean_key = key.lstrip("/")
    if cfg["public_url"]:
        return f"{cfg['public_url']}/{clean_key}"
    return presign_r2_get_url(clean_key, expires_in=DEFAULT_PRESIGN_TTL_SECONDS)


def _upload_to_supabase(
    local_path: Path,
    key: str,
    *,
    content_type: str,
    cfg: dict[str, object],
    client: Optional[httpx.Client] = None,
) -> Optional[str]:
    base_url = str(cfg["url"])
    service_key = str(cfg["service_key"])
    bucket = str(cfg["bucket"])
    is_public = bool(cfg["is_public"])

    clean_key = key.lstrip("/")
    encoded_bucket = quote(bucket, safe="")
    encoded_key = _quote_uri_path(clean_key)
    upload_url = f"{base_url}/storage/v1/object/{encoded_bucket}/{encoded_key}"
    size = local_path.stat().st_size

    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": content_type,
        "Content-Length": str(size),
        "x-upsert": "true",
    }

    def _do_upload(http_client: httpx.Client) -> Optional[str]:
        resp = http_client.post(upload_url, content=_iter_file_chunks(local_path), headers=headers)
        if not (200 <= resp.status_code < 300):
            logger.warning(
                "[ClipStorage] Supabase upload failed (%s) for key=%s: %s",
                resp.status_code,
                clean_key,
                resp.text[:200],
            )
            return None

        if is_public:
            return f"{base_url}/storage/v1/object/public/{encoded_bucket}/{encoded_key}"

        sign_url = f"{base_url}/storage/v1/object/sign/{encoded_bucket}/{encoded_key}"
        sign_resp = http_client.post(
            sign_url,
            json={"expiresIn": DEFAULT_PRESIGN_TTL_SECONDS},
            headers={
                "apikey": service_key,
                "Authorization": f"Bearer {service_key}",
                "Content-Type": "application/json",
            },
        )
        if 200 <= sign_resp.status_code < 300:
            signed_path = (sign_resp.json() or {}).get("signedURL")
            if signed_path:
                if str(signed_path).startswith("http"):
                    return str(signed_path)
                suffix = str(signed_path) if str(signed_path).startswith("/") else f"/{signed_path}"
                return f"{base_url}/storage/v1{suffix}"
        return f"{base_url}/storage/v1/object/public/{encoded_bucket}/{encoded_key}"

    try:
        if client is not None:
            return _do_upload(client)
        with httpx.Client(timeout=120.0) as owned:
            return _do_upload(owned)
    except Exception as exc:
        logger.warning("[ClipStorage] Supabase upload error for key=%s: %s", clean_key, exc)
        return None


def upload_file(
    local_path: Path,
    key: str,
    *,
    content_type: str = "application/octet-stream",
    client: Optional[httpx.Client] = None,
) -> Optional[str]:
    """Upload a local file to the configured cloud backend (R2 first, Supabase fallback)."""
    path = Path(local_path)
    if not path.is_file():
        return None

    r2_cfg = _r2_config()
    if r2_cfg is not None:
        return _upload_to_r2(path, key, content_type=content_type, cfg=r2_cfg, client=client)

    sb_cfg = _supabase_storage_config()
    if sb_cfg is not None:
        return _upload_to_supabase(path, key, content_type=content_type, cfg=sb_cfg, client=client)

    return None


def _resolve_local_clip_files(
    clip: dict,
    *,
    outputs_dir: Optional[Path] = None,
) -> tuple[Optional[Path], Optional[Path]]:
    clip_id = str(clip.get("clip_id") or "").strip()
    if outputs_dir is None:
        from ..utils.config import OUTPUTS_DIR

        base_dir = OUTPUTS_DIR
    else:
        base_dir = outputs_dir

    video_path: Optional[Path] = None
    raw_file_path = clip.get("file_path")
    if raw_file_path:
        candidate = Path(str(raw_file_path))
        if candidate.is_file():
            video_path = candidate

    if video_path is None and clip_id:
        for ext in (".mp4", ".mov", ".m4v", ".webm"):
            candidate = base_dir / f"{clip_id}{ext}"
            if candidate.is_file():
                video_path = candidate
                break

    thumb_path: Optional[Path] = None
    if clip_id:
        candidates = []
        if video_path is not None:
            candidates.append(video_path.with_name(f"{clip_id}_thumb.jpg"))
        candidates.append(base_dir / f"{clip_id}_thumb.jpg")
        for candidate in candidates:
            if candidate.is_file():
                thumb_path = candidate
                break

    return video_path, thumb_path


def upload_clip_bundle(
    clip: dict,
    *,
    task_id: Optional[str] = None,
    outputs_dir: Optional[Path] = None,
    client: Optional[httpx.Client] = None,
) -> dict[str, Optional[str]]:
    """Upload a rendered clip's MP4 and companion ``_thumb.jpg`` (if present).

    Always returns a dict with keys ``storage_url``, ``thumb_storage_url``, and
    ``storage_key``. When storage is unconfigured or files are missing, this is
    a safe no-op returning existing or ``None`` values.
    """
    existing_url = clip.get("storage_url") or None
    existing_thumb = clip.get("thumb_storage_url") or None
    existing_key = clip.get("storage_key") or None

    if not is_clip_storage_configured():
        return {
            "storage_url": existing_url,
            "thumb_storage_url": existing_thumb,
            "storage_key": existing_key,
        }

    clip_id = str(clip.get("clip_id") or "").strip()
    if not clip_id:
        return {
            "storage_url": existing_url,
            "thumb_storage_url": existing_thumb,
            "storage_key": existing_key,
        }

    resolved_task_id = str(task_id or clip.get("task_id") or "").strip() or None
    video_path, thumb_path = _resolve_local_clip_files(clip, outputs_dir=outputs_dir)

    storage_url = existing_url
    storage_key = existing_key
    if not (storage_url and storage_key) and video_path is not None:
        ext = video_path.suffix.lower() or ".mp4"
        content_type = _VIDEO_CONTENT_TYPES.get(ext, "video/mp4")
        candidate_key = build_storage_key(clip_id, task_id=resolved_task_id, suffix=ext)
        uploaded = upload_file(video_path, candidate_key, content_type=content_type, client=client)
        if uploaded:
            storage_url = uploaded
            storage_key = candidate_key

    thumb_storage_url = existing_thumb
    if not thumb_storage_url and thumb_path is not None:
        thumb_key = build_storage_key(clip_id, task_id=resolved_task_id, suffix="_thumb.jpg")
        uploaded_thumb = upload_file(thumb_path, thumb_key, content_type="image/jpeg", client=client)
        if uploaded_thumb:
            thumb_storage_url = uploaded_thumb

    return {
        "storage_url": storage_url,
        "thumb_storage_url": thumb_storage_url,
        "storage_key": storage_key,
    }


def _derive_r2_thumb_key(
    storage_key: Optional[str],
    thumb_storage_url: Optional[str],
    cfg: dict[str, str],
) -> Optional[str]:
    if thumb_storage_url:
        parsed_thumb = urlsplit(thumb_storage_url)
        endpoint_base = urlsplit(cfg["endpoint"]).path.rstrip("/")
        bucket_prefix = f"{endpoint_base}/{cfg['bucket']}/"
        if parsed_thumb.path.startswith(bucket_prefix):
            return parsed_thumb.path[len(bucket_prefix):].lstrip("/")
        if cfg["public_url"] and thumb_storage_url.startswith(cfg["public_url"]):
            return thumb_storage_url[len(cfg["public_url"]):].lstrip("/")
    if storage_key:
        if "." in Path(storage_key).name:
            return re.sub(r"\.[^./]+$", "_thumb.jpg", storage_key)
        return f"{storage_key}_thumb.jpg"
    return None


def resolve_clip_urls(
    storage_key: Optional[str],
    storage_url: Optional[str],
    thumb_storage_url: Optional[str],
    *,
    download_filename: Optional[str] = None,
    expires_in: int = DEFAULT_PRESIGN_TTL_SECONDS,
) -> tuple[Optional[str], Optional[str]]:
    """Return playable/downloadable URLs for a clip and its thumbnail.

    When R2 is configured without ``R2_PUBLIC_URL``, generates fresh SigV4
    presigned GET URLs from ``storage_key`` so cached DB records never expire.
    """
    r2_cfg = _r2_config()
    if r2_cfg is not None:
        public_url = r2_cfg["public_url"]
        # Public object URLs cannot carry Content-Disposition. For an explicit
        # download, use a private presigned URL so the browser saves the file
        # instead of opening a new tab (the `download` attribute is ignored
        # for cross-origin responses).
        if public_url and not download_filename:
            resolved_video = (
                f"{public_url}/{storage_key.lstrip('/')}" if storage_key else storage_url
            )
            resolved_thumb = thumb_storage_url
            if resolved_thumb and storage_key and "X-Amz-" in resolved_thumb:
                thumb_key = _derive_r2_thumb_key(storage_key, resolved_thumb, r2_cfg)
                if thumb_key:
                    resolved_thumb = f"{public_url}/{thumb_key}"
            return resolved_video, resolved_thumb

        resolved_video = (
            presign_r2_get_url(
                storage_key,
                expires_in=expires_in,
                download_filename=download_filename,
            )
            if storage_key
            else storage_url
        )
        resolved_thumb = thumb_storage_url
        if thumb_storage_url:
            thumb_key = _derive_r2_thumb_key(storage_key, thumb_storage_url, r2_cfg)
            if thumb_key:
                resolved_thumb = presign_r2_get_url(thumb_key, expires_in=expires_in) or thumb_storage_url
        return resolved_video, resolved_thumb

    return storage_url, thumb_storage_url
