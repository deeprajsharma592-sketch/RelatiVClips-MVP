"""3-Tier Shared Visual Director + Metaphor Ideation engine for RelatiV Edit.

Pure Python standard library (+ optional Pillow when installed) so the module
runs identically in minimal LOQ environments and full production backends
without extra runtime dependencies.

Pipeline per visual beat:
  1. Metaphor Ideation: convert abstract concepts into 3-5 clean visual
     search keywords without leaking raw customer transcripts.
  2. Tier 1 Stock Providers: parallel SSRF-safe search across commercial-safe
     sources (Wikimedia Commons, Openverse, plus Pexels/Unsplash/Pixabay when
     their API keys are configured).
  3. Tier 2 Risk & Framing Gate: strict license whitelist, rights-managed
     agency domain blocklist, magic-byte & dimension/aspect verification, and
     optional VLM watermark/quality/focal-point judge (Ollama or OpenRouter).
  4. Tier 3 AI Image Generation Fallback: art-direction-locked prompts via
     OpenRouter (compatible with backend/pipeline/faceless/images.py) or an
     injectable generator; degrades cleanly to keep_speaker when unavailable.
"""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
import hashlib
import html
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Protocol, Sequence, Tuple
import urllib.error
import urllib.parse
import urllib.request

from backend.pipeline.unified_edit.schema import ART_DIRECTION_PRESETS, ArtDirectionLock

try:
    from PIL import Image as _PILImage  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - minimal environments without Pillow
    _PILImage = None

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SCHEMA_VERSION = "1.0"
USER_AGENT = "RelatiV-VisualDirector/1.0 (https://relativclips.com)"
HTTP_TIMEOUT_SEC = 8.0
MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_REDIRECTS = 3

MIN_LONG_EDGE = 700
MIN_SHORT_EDGE = 480
MAX_ASPECT_RATIO = 3.5
MIN_VLM_SCORE = 6.0

DEFAULT_AI_MODEL = "black-forest-labs/flux.2-klein-4b"
FALLBACK_AI_MODEL = "black-forest-labs/flux.1-schnell"
DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_VLM_MODEL = "qwen3-vl:4b"
DEFAULT_OPENROUTER_VLM_MODEL = "qwen/qwen2.5-vl-72b-instruct"

_AI_SIZES: Dict[str, str] = {
    "portrait": "768x1344",
    "landscape": "1344x768",
    "square": "1024x1024",
    "any": "768x1344",
}

VALID_VISUAL_ROLES = frozenset({"real_world", "metaphor", "editorial_cutout", "product"})
VALID_ORIENTATIONS = frozenset({"portrait", "landscape", "square", "any"})
VALID_STATUSES = frozenset({"sourced_stock", "sourced_ai", "keep_speaker"})

_ALLOWED_MIMES: Dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
_SKIP_EXTENSIONS = (".svg", ".pdf", ".ogg", ".ogv", ".webm", ".tif", ".tiff", ".djvu", ".gif")

# Rights-managed agencies & watermarked stock portals — hard-blocked everywhere.
BLOCKED_AGENCY_DOMAINS: Tuple[str, ...] = (
    "gettyimages",
    "shutterstock",
    "alamy",
    "istockphoto",
    "stock.adobe",
    "dreamstime",
    "123rf",
    "depositphotos",
    "apimages",
    "reuters",
    "corbis",
    "wireimage",
    "vecteezy",
    "freepik",
)

# Commercial-safe normalized license whitelist.
_ALLOWED_LICENSES = frozenset({
    "cc0",
    "cc0 1.0",
    "cc0 1.0 universal",
    "public domain",
    "public domain mark",
    "pdm",
    "pdm 1.0",
    "pd",
    "pd us",
    "pd old",
    "pd self",
    "pexels license",
    "pexels",
    "unsplash license",
    "unsplash",
    "pixabay license",
    "pixabay",
    "cc by",
    "cc by 1.0",
    "cc by 2.0",
    "cc by 2.5",
    "cc by 3.0",
    "cc by 4.0",
    "cc by sa",
    "cc by sa 1.0",
    "cc by sa 2.0",
    "cc by sa 2.5",
    "cc by sa 3.0",
    "cc by sa 4.0",
})

_DENY_LICENSE_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?:^|[^a-z])nc(?:$|[^a-z])", re.IGNORECASE), "non_commercial_license"),
    (re.compile(r"non[\s_-]?commercial", re.IGNORECASE), "non_commercial_license"),
    (re.compile(r"(?:^|[^a-z])nd(?:$|[^a-z])", re.IGNORECASE), "no_derivatives_license"),
    (re.compile(r"no[\s_-]?derivatives?|noderivs?", re.IGNORECASE), "no_derivatives_license"),
    (re.compile(r"\beditorial\b", re.IGNORECASE), "editorial_only_license"),
    (re.compile(r"all\s+rights\s+reserved", re.IGNORECASE), "all_rights_reserved"),
    (re.compile(r"\bfair\s+use\b", re.IGNORECASE), "fair_use_not_allowed"),
    (re.compile(r"\bcopyrighted\b|©", re.IGNORECASE), "copyrighted_license"),
    (re.compile(r"rights[\s_-]?managed", re.IGNORECASE), "rights_managed_license"),
    (re.compile(r"permission\s+required|\brestricted\b", re.IGNORECASE), "restricted_license"),
    (re.compile(r"\bunknown\b|\bunspecified\b", re.IGNORECASE), "unknown_license"),
)

_WATERMARK_TITLE_RE = re.compile(
    r"\b(?:watermark(?:ed)?|getty|shutterstock|alamy|istock(?:photo)?|dreamstime|123rf|"
    r"depositphotos|vecteezy|freepik|corbis|wireimage|comp\s+image|sample\s+only)\b",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VisualBeatIntent:
    beat_id: str
    spoken_text: str
    concept: str
    visual_role: str = "real_world"
    art_direction_preset: str = "minimal_editorial"
    preferred_orientation: str = "portrait"
    allow_ai_fallback: bool = True
    avoid_terms: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        role = str(self.visual_role or "real_world").strip().lower()
        if role not in VALID_VISUAL_ROLES:
            raise ValueError(f"Unsupported visual_role: {self.visual_role!r}")
        orient = str(self.preferred_orientation or "portrait").strip().lower()
        if orient not in VALID_ORIENTATIONS:
            raise ValueError(f"Unsupported preferred_orientation: {self.preferred_orientation!r}")
        object.__setattr__(self, "visual_role", role)
        object.__setattr__(self, "preferred_orientation", orient)
        object.__setattr__(self, "avoid_terms", tuple(str(t).strip() for t in (self.avoid_terms or ()) if str(t).strip()))

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "VisualBeatIntent":
        raw_avoid = data.get("avoid_terms") or ()
        if isinstance(raw_avoid, str):
            avoid: Tuple[str, ...] = (raw_avoid,)
        else:
            avoid = tuple(str(x) for x in raw_avoid)
        return cls(
            beat_id=str(data["beat_id"]).strip(),
            spoken_text=str(data.get("spoken_text", "")),
            concept=str(data.get("concept", "")),
            visual_role=str(data.get("visual_role", "real_world")),
            art_direction_preset=str(data.get("art_direction_preset", "minimal_editorial")),
            preferred_orientation=str(data.get("preferred_orientation", "portrait")),
            allow_ai_fallback=bool(data.get("allow_ai_fallback", True)),
            avoid_terms=avoid,
        )


@dataclass(frozen=True)
class AssetCandidate:
    url: str
    preview_url: str
    provider: str
    license_name: str
    license_url: str
    attribution: str
    width: int
    height: int
    title: str
    source_page_url: str
    tags: Tuple[str, ...] = ()


@dataclass(frozen=True)
class RiskCheckResult:
    passed: bool
    license_ok: bool
    domain_ok: bool
    resolution_ok: bool
    vlm_ok: bool
    vlm_score: float
    focal_xy: Tuple[float, float] = (0.5, 0.5)
    risk_flags: Tuple[str, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class SourcedAsset:
    beat_id: str
    status: str = "keep_speaker"
    asset_ref_dict: Optional[Dict[str, Any]] = None
    local_path: str = ""
    provider: str = ""
    license_name: str = ""
    source_url: str = ""
    attribution: str = ""
    queries_tried: Tuple[str, ...] = ()
    metaphors_considered: Tuple[str, ...] = ()
    rejected_candidates: Tuple[Dict[str, Any], ...] = ()
    focal_xy: Tuple[float, float] = (0.5, 0.5)
    sha256: str = ""
    elapsed_sec: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class StockProvider(Protocol):
    name: str

    def search(
        self,
        query: str,
        *,
        orientation: str = "portrait",
        limit: int = 8,
    ) -> List[AssetCandidate]: ...


# ---------------------------------------------------------------------------
# Pure-Stdlib Networking, SSRF Guard, Magic Bytes & Image Dimensions
# ---------------------------------------------------------------------------


def _is_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        return _is_public_ip(ip_obj.ipv4_mapped)
    return not (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_public_https_url(url: str) -> str:
    """Allow only public HTTPS URLs on port 443 (prevents SSRF)."""
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if parsed.scheme.lower() != "https":
        raise ValueError("remote URL must use https")
    if parsed.username or parsed.password:
        raise ValueError("remote URL must not embed credentials")
    if parsed.port not in (None, 443):
        raise ValueError("remote URL must use standard HTTPS port")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("remote URL missing host")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("remote URL host is disallowed")

    try:
        ip_literal = ipaddress.ip_address(host)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if not _is_public_ip(ip_literal):
            raise ValueError("remote URL resolves to non-public IP")
    else:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not infos:
            raise ValueError("remote URL host did not resolve")
        for info in infos:
            addr = info[4][0]
            if not _is_public_ip(ipaddress.ip_address(addr)):
                raise ValueError("remote URL resolves to non-public IP")
    return parsed.geturl()


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())


def _is_blocked_agency_url(url: str) -> Optional[str]:
    raw = str(url or "").strip().lower()
    if not raw:
        return None
    parsed = urllib.parse.urlparse(raw)
    host = (parsed.hostname or "").lower()
    for agency in BLOCKED_AGENCY_DOMAINS:
        if agency in host:
            return agency
    # Catch proxy/CDN URLs that embed the agency domain directly in path.
    path = parsed.path.lower()
    for agency in BLOCKED_AGENCY_DOMAINS:
        if re.search(rf"(?:^|[^a-z0-9]){re.escape(agency)}(?:$|[^a-z0-9])", path):
            return agency
    return None


def _http_get_bytes(
    url: str,
    *,
    headers: Optional[Mapping[str, str]] = None,
    timeout: float = HTTP_TIMEOUT_SEC,
    max_bytes: int = MAX_IMAGE_BYTES,
    check_agency_blocklist: bool = False,
) -> Tuple[bytes, str]:
    """Fetch a public HTTPS URL with per-hop SSRF validation and bounded size."""
    current = validate_public_https_url(url)
    if check_agency_blocklist and _is_blocked_agency_url(current):
        raise ValueError("URL belongs to blocked rights-managed agency")

    base_headers = {"User-Agent": USER_AGENT}
    if headers:
        base_headers.update(headers)

    for _ in range(MAX_REDIRECTS + 1):
        req = urllib.request.Request(current, headers=base_headers, method="GET")
        try:
            with _NO_REDIRECT_OPENER.open(req, timeout=timeout) as resp:
                status = int(getattr(resp, "status", resp.getcode()))
                if status in (301, 302, 303, 307, 308):
                    location = resp.headers.get("Location") or ""
                    if not location:
                        raise RuntimeError("redirect missing Location header")
                    next_url = urllib.parse.urljoin(current, location)
                    current = validate_public_https_url(next_url)
                    if check_agency_blocklist and _is_blocked_agency_url(current):
                        raise ValueError("redirect target belongs to blocked agency")
                    continue
                if status >= 400:
                    raise RuntimeError(f"HTTP {status}")
                chunks: List[bytes] = []
                total = 0
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"response exceeds {max_bytes} byte limit")
                    chunks.append(chunk)
                return b"".join(chunks), current
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                location = exc.headers.get("Location") if exc.headers else ""
                if not location:
                    raise RuntimeError("redirect missing Location header") from exc
                next_url = urllib.parse.urljoin(current, location)
                current = validate_public_https_url(next_url)
                if check_agency_blocklist and _is_blocked_agency_url(current):
                    raise ValueError("redirect target belongs to blocked agency") from exc
                continue
            raise RuntimeError(f"HTTP {exc.code}") from exc
    raise RuntimeError("too many redirects")


def _http_get_json(
    url: str,
    *,
    headers: Optional[Mapping[str, str]] = None,
    timeout: float = HTTP_TIMEOUT_SEC,
) -> Any:
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    raw, _ = _http_get_bytes(url, headers=req_headers, timeout=timeout, max_bytes=MAX_JSON_BYTES)
    return json.loads(raw.decode("utf-8"))


def _http_post_json(
    url: str,
    payload: Mapping[str, Any],
    *,
    headers: Optional[Mapping[str, str]] = None,
    timeout: float = 30.0,
    allow_private: bool = False,
) -> Any:
    """POST JSON using stdlib urllib. Public HTTPS enforced unless allow_private=True."""
    if allow_private:
        parsed = urllib.parse.urlparse(str(url or "").strip())
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
            raise ValueError("invalid endpoint URL")
        target = parsed.geturl()
    else:
        target = validate_public_https_url(url)

    body = json.dumps(payload).encode("utf-8")
    req_headers = {
        "User-Agent": USER_AGENT,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(target, data=body, headers=req_headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirectHandler())
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(MAX_JSON_BYTES)
            return json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read(512).decode("utf-8", errors="replace")
        except Exception:
            pass
        raise RuntimeError(f"HTTP {exc.code}: {err_body[:180]}") from exc


def detect_image_mime(raw: bytes) -> Optional[str]:
    """Detect real image MIME type strictly from file magic bytes."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _parse_png_size(raw: bytes) -> Optional[Tuple[int, int]]:
    if len(raw) >= 24 and raw[12:16] == b"IHDR":
        w, h = struct.unpack(">II", raw[16:24])
        if w > 0 and h > 0:
            return (int(w), int(h))
    return None


def _parse_jpeg_size(raw: bytes) -> Optional[Tuple[int, int]]:
    n = len(raw)
    pos = 2
    sof_markers = frozenset({
        0xC0, 0xC1, 0xC2, 0xC3,
        0xC5, 0xC6, 0xC7,
        0xC9, 0xCA, 0xCB,
        0xCD, 0xCE, 0xCF,
    })
    standalone = frozenset({0xD8, 0xD9, 0x01, 0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7})
    while pos < n:
        if raw[pos] != 0xFF:
            pos += 1
            continue
        while pos < n and raw[pos] == 0xFF:
            pos += 1
        if pos >= n:
            break
        marker = raw[pos]
        pos += 1
        if marker in standalone:
            continue
        if marker == 0xDA:  # Start of Scan
            break
        if pos + 2 > n:
            break
        seg_len = struct.unpack(">H", raw[pos : pos + 2])[0]
        if seg_len < 2 or pos + seg_len > n:
            break
        if marker in sof_markers and seg_len >= 7:
            h, w = struct.unpack(">HH", raw[pos + 3 : pos + 7])
            if w > 0 and h > 0:
                return (int(w), int(h))
        pos += seg_len
    return None


def _parse_webp_size(raw: bytes) -> Optional[Tuple[int, int]]:
    if len(raw) < 25:
        return None
    chunk = raw[12:16]
    if chunk == b"VP8X" and len(raw) >= 30:
        w = int.from_bytes(raw[24:27], "little") + 1
        h = int.from_bytes(raw[27:30], "little") + 1
        return (w, h) if w > 0 and h > 0 else None
    if chunk == b"VP8L" and len(raw) >= 25 and raw[20] == 0x2F:
        bits = struct.unpack("<I", raw[21:25])[0]
        w = (bits & 0x3FFF) + 1
        h = ((bits >> 14) & 0x3FFF) + 1
        return (w, h) if w > 0 and h > 0 else None
    if chunk == b"VP8 " and len(raw) >= 30 and raw[23:26] == b"\x9d\x01\x2a":
        w = struct.unpack("<H", raw[26:28])[0] & 0x3FFF
        h = struct.unpack("<H", raw[28:30])[0] & 0x3FFF
        return (w, h) if w > 0 and h > 0 else None
    return None


def inspect_image_bytes(raw: bytes) -> Tuple[Optional[str], Optional[Tuple[int, int]]]:
    """Return (mime_type, (width, height)) without requiring Pillow."""
    mime = detect_image_mime(raw)
    if not mime:
        return (None, None)
    size: Optional[Tuple[int, int]] = None
    if _PILImage is not None:
        try:
            import io

            with _PILImage.open(io.BytesIO(raw)) as im:
                size = (int(im.size[0]), int(im.size[1]))
        except Exception:
            size = None
    if size is None:
        if mime == "image/png":
            size = _parse_png_size(raw)
        elif mime == "image/jpeg":
            size = _parse_jpeg_size(raw)
        elif mime == "image/webp":
            size = _parse_webp_size(raw)
    return (mime, size)


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        tmp.write_bytes(data)
        os.replace(tmp, target)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _strip_html(text: Any) -> str:
    raw = html.unescape(str(text or ""))
    cleaned = re.sub(r"<[^>]+>", " ", raw)
    return " ".join(cleaned.split()).strip()


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_slug(text: str, fallback: str = "beat") -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(text or "")).strip("_")
    return slug[:64] if slug else fallback


def _normalize_url_key(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    return urllib.parse.urlunparse((
        parsed.scheme.lower(),
        parsed.netloc.lower(),
        parsed.path,
        parsed.params,
        parsed.query,
        "",
    ))


def _clamp01(value: Any, default: float = 0.5) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def _has_alpha_channel(raw: bytes, mime: str) -> bool:
    if mime == "image/png" and len(raw) >= 26 and raw[12:16] == b"IHDR":
        # PNG color types 4 (gray+alpha) and 6 (RGBA) carry alpha.
        if raw[25] in (4, 6):
            return True
    if _PILImage is not None:
        try:
            import io

            with _PILImage.open(io.BytesIO(raw)) as im:
                return im.mode in ("RGBA", "LA", "PA")
        except Exception:
            pass
    return False


# ---------------------------------------------------------------------------
# Step 1 — Metaphor Ideation & Privacy-Safe Query Planning
# ---------------------------------------------------------------------------

_CONCEPT_METAPHORS: Tuple[Tuple[Tuple[str, ...], Tuple[str, ...]], ...] = (
    (
        ("delay", "delays", "delaying", "procrastinat", "put off", "postpone", "waiting", "wait too long", "later"),
        ("sand hourglass", "closing elevator door", "departing train platform"),
    ),
    (
        ("invisib", "nobody sees", "no one sees", "unseen", "unnoticed", "hidden", "ignored", "ghost town", "obscure"),
        ("empty closed storefront", "misty glass window", "dark theater stage"),
    ),
    (
        ("grow", "growth", "compound", "compounding", "momentum", "snowball", "scale", "scaling", "progress"),
        ("sprouting seedling soil", "ascending stone staircase", "concentric tree rings"),
    ),
    (
        ("focus", "distract", "distraction", "noise", "clarity", "attention", "overwhelm", "scatter"),
        ("single spotlight stage", "blurred city crowd", "brass compass needle"),
    ),
    (
        ("coffee", "espresso", "roast", "roasted", "barista", "pour over", "pourover", "latte", "cafe", "bean"),
        ("freshly roasted coffee beans", "morning pour over steam", "ceramic espresso cup"),
    ),
    (
        ("energy", "charge", "charged", "boost", "awake", "wake up", "caffeine", "power", "electric", "ignite"),
        ("espresso pour dark crema", "golden sunrise light rays", "morning steam sunlight"),
    ),
    (
        ("distribut", "audience", "reach", "network", "spread", "deliver", "shipping", "launch", "channel"),
        ("courier parcel handoff", "connected transit network", "lighthouse beam night"),
    ),
    (
        ("money", "revenue", "profit", "wealth", "pricing", "price", "income", "cash", "sales", "budget"),
        ("brass balance scale", "stacked vintage coins", "handwritten ledger desk"),
    ),
    (
        ("burnout", "exhaust", "fatigue", "stress", "pressure", "overwork", "heavy", "weight"),
        ("dim desk lamp night", "heavy iron anchor", "cracked dry earth"),
    ),
    (
        ("mistake", "fail", "failure", "setback", "broken", "wrong", "restart", "pivot", "regret"),
        ("shattered ceramic cup", "forked forest trail", "weathered stone crack"),
    ),
    (
        ("trust", "honest", "reputation", "loyalty", "partner", "promise", "credibil"),
        ("open wooden doorway", "calm stone bridge", "two hands warm light"),
    ),
    (
        ("idea", "creat", "insight", "vision", "invent", "spark", "brainstorm", "concept"),
        ("pencil sketchbook desk", "sunlight glass prism", "vintage lightbulb filament"),
    ),
    (
        ("time", "deadline", "urgent", "urgency", "fleeting", "opportunity", "clock", "window"),
        ("analog pocket watch", "turning calendar page", "sunset horizon silhouette"),
    ),
    (
        ("compet", "moat", "stand out", "standout", "crowded", "unique", "commodity", "different"),
        ("single red umbrella", "solitary mountain peak", "chess king spotlight"),
    ),
    (
        ("system", "process", "habit", "routine", "consisten", "disciplin", "workflow", "framework"),
        ("clockwork brass gears", "tidy workbench tools", "railroad tracks perspective"),
    ),
    (
        ("story", "memory", "emotion", "vulnerable", "personal", "silence", "quiet", "alone", "lonely"),
        ("raindrops glass twilight", "empty park bench", "handwritten paper letter"),
    ),
    (
        ("build", "craft", "design", "polish", "quality", "detail", "maker", "artisan"),
        ("artisan hands workshop", "carpenter wood plane", "blueprint drafting table"),
    ),
)

_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "because", "been", "being", "but", "by",
    "can", "could", "did", "do", "does", "done", "each", "even", "ever", "every", "for",
    "from", "get", "getting", "give", "go", "going", "got", "great", "had", "has", "have",
    "he", "her", "here", "hers", "him", "his", "how", "i", "if", "in", "into", "is", "it",
    "its", "just", "keep", "know", "like", "ll", "look", "lot", "made", "make", "many",
    "may", "maybe", "me", "more", "most", "much", "must", "my", "need", "never", "new",
    "no", "not", "now", "of", "on", "one", "only", "or", "other", "our", "out", "over",
    "own", "people", "person", "really", "right", "said", "same", "say", "see", "sees",
    "she", "should", "so", "some", "someone", "something", "still", "stuff", "such", "take",
    "tell", "than", "that", "the", "their", "them", "then", "there", "these", "they",
    "thing", "things", "think", "this", "those", "though", "through", "to", "too", "try",
    "up", "us", "use", "ve", "very", "want", "was", "way", "we", "well", "were", "what",
    "when", "where", "which", "while", "who", "why", "will", "with", "won", "would", "you",
    "your", "yours", "yourself", "about", "after", "again", "all", "almost", "also",
    "always", "am", "another", "any", "anything", "around", "back", "before", "better",
    "big", "both", "come", "comes", "day", "dont", "don", "actually", "literally",
    "basically", "simply", "kind", "sort", "start", "started", "stop",
})


def _sanitize_visual_query(raw: str, avoid_tokens: set[str], max_words: int = 5) -> str:
    """Keep strictly 1-5 clean visual keywords; never leak raw transcript sentences."""
    cleaned = re.sub(r"[^a-zA-Z0-9\s-]", " ", str(raw or "").lower())
    tokens = [t.strip("-") for t in cleaned.split()]
    kept: List[str] = []
    seen: set[str] = set()
    for tok in tokens:
        if len(tok) < 2 or tok in seen:
            continue
        if tok in _STOPWORDS and len(tokens) > 2:
            continue
        if tok in avoid_tokens:
            return ""
        seen.add(tok)
        kept.append(tok)
        if len(kept) >= max_words:
            break
    return " ".join(kept)


def _contains_avoid_term(text: str, avoid_lower: Sequence[str]) -> bool:
    hay = str(text or "").lower()
    for term in avoid_lower:
        if not term:
            continue
        if re.search(rf"(?:^|[^a-z0-9]){re.escape(term)}(?:$|[^a-z0-9])", hay):
            return True
    return False


def _extract_concrete_keywords(text: str, avoid_tokens: set[str], max_tokens: int = 4) -> List[str]:
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", str(text or "").lower())
    out: List[str] = []
    seen: set[str] = set()
    for tok in cleaned.split():
        if len(tok) < 3 or tok in _STOPWORDS or tok in avoid_tokens or tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
        if len(out) >= max_tokens:
            break
    return out


def plan_visual_queries(
    intent: VisualBeatIntent,
    query_fn: Optional[Callable[[VisualBeatIntent], Any]] = None,
) -> Tuple[List[str], List[str]]:
    """Return (metaphors, search_queries) for a visual beat.

    Always generalizes queries to 3-5 clean visual keywords so private raw
    transcripts are never sent verbatim to external stock APIs.
    """
    avoid_lower = [t.lower().strip() for t in intent.avoid_terms if t.strip()]
    avoid_tokens = {tok for phrase in avoid_lower for tok in re.findall(r"[a-z0-9]+", phrase)}

    # Optional injected planner (e.g., Phase 3 Claude Creative Director)
    if query_fn is not None:
        try:
            raw_res = query_fn(intent)
            raw_metaphors: Iterable[Any] = ()
            raw_queries: Iterable[Any] = ()
            if isinstance(raw_res, Mapping):
                raw_metaphors = raw_res.get("metaphors") or ()
                raw_queries = raw_res.get("queries") or raw_res.get("search_queries") or ()
            elif isinstance(raw_res, tuple) and len(raw_res) == 2:
                raw_metaphors, raw_queries = raw_res
            elif isinstance(raw_res, (list, tuple)):
                raw_queries = raw_res

            metaphors = _dedupe_clean(raw_metaphors, avoid_lower, avoid_tokens, max_items=6)
            queries = _dedupe_clean(raw_queries, avoid_lower, avoid_tokens, max_items=6)
            if queries:
                return (metaphors, queries)
        except Exception as exc:
            logger.warning(
                "query_fn failed for beat=%s (%s: %s); falling back to deterministic planner",
                intent.beat_id,
                type(exc).__name__,
                str(exc)[:160],
            )

    concept_hay = f"{intent.concept} {intent.spoken_text}".lower()
    metaphors: List[str] = []
    queries: List[str] = []

    # 1. Match curated concept-to-metaphor clusters.
    matched_clusters: List[Tuple[int, Tuple[str, ...]]] = []
    for triggers, ideas in _CONCEPT_METAPHORS:
        hits = 0
        for trig in triggers:
            if trig in concept_hay:
                # Favor hits in the explicit concept field over incidental spoken words.
                hits += 2 if trig in intent.concept.lower() else 1
        if hits > 0:
            matched_clusters.append((hits, ideas))
    matched_clusters.sort(key=lambda item: item[0], reverse=True)

    for _, ideas in matched_clusters[:2]:
        for idea in ideas:
            if _contains_avoid_term(idea, avoid_lower):
                continue
            sanitized = _sanitize_visual_query(idea, avoid_tokens, max_words=5)
            if sanitized and sanitized not in metaphors:
                metaphors.append(sanitized)

    # 2. Extract concrete visual keywords from concept first, then spoken_text.
    concept_kw = _extract_concrete_keywords(intent.concept, avoid_tokens, max_tokens=4)
    spoken_kw = _extract_concrete_keywords(intent.spoken_text, avoid_tokens, max_tokens=3)

    if intent.visual_role in ("real_world", "product") and concept_kw:
        base_q = " ".join(concept_kw[:4])
        if not _contains_avoid_term(base_q, avoid_lower):
            queries.append(base_q)
        if len(concept_kw) == 1 and spoken_kw:
            pair = [concept_kw[0]] + [k for k in spoken_kw if k != concept_kw[0]][:2]
            pair_q = " ".join(pair)
            if not _contains_avoid_term(pair_q, avoid_lower) and pair_q not in queries:
                queries.append(pair_q)

    # Add metaphor queries (prioritized for metaphor & editorial_cutout roles).
    for m in metaphors:
        if m not in queries:
            queries.append(m)

    # For editorial cutouts, append an engraving/etching query variant for public-domain art.
    if intent.visual_role == "editorial_cutout":
        anchor = (metaphors[0] if metaphors else " ".join(concept_kw[:3])).strip()
        if anchor:
            etch_words = anchor.split()[:3] + ["engraving"]
            etch_q = _sanitize_visual_query(" ".join(etch_words), avoid_tokens, max_words=5)
            if etch_q and not _contains_avoid_term(etch_q, avoid_lower):
                queries.insert(0, etch_q)

    # Fallback concrete keyword extraction when no metaphor cluster matched.
    if not queries:
        merged_kw = list(dict.fromkeys(concept_kw + spoken_kw))[:4]
        if merged_kw:
            fb_q = _sanitize_visual_query(" ".join(merged_kw), avoid_tokens, max_words=4)
            if fb_q and not _contains_avoid_term(fb_q, avoid_lower):
                queries.append(fb_q)
            if len(merged_kw) >= 2:
                short_q = _sanitize_visual_query(" ".join(merged_kw[:2]), avoid_tokens, max_words=4)
                if short_q and short_q not in queries and not _contains_avoid_term(short_q, avoid_lower):
                    queries.append(short_q)

    # Keep metaphors populated for audit visibility even on concrete concepts.
    if not metaphors and queries:
        metaphors = list(queries[:2])

    return (metaphors[:5], queries[:5])


def _dedupe_clean(
    items: Iterable[Any],
    avoid_lower: Sequence[str],
    avoid_tokens: set[str],
    *,
    max_items: int = 6,
) -> List[str]:
    out: List[str] = []
    for item in items:
        raw = str(item or "").strip()
        if not raw or _contains_avoid_term(raw, avoid_lower):
            continue
        cleaned = _sanitize_visual_query(raw, avoid_tokens, max_words=5)
        if cleaned and cleaned not in out:
            out.append(cleaned)
        if len(out) >= max_items:
            break
    return out


# ---------------------------------------------------------------------------
# Step 2 — Tier 1 Commercial-Safe Stock Providers
# ---------------------------------------------------------------------------


class WikimediaCommonsProvider:
    """No-API-key Wikimedia Commons search over File: namespace (images only)."""

    name = "wikimedia"
    endpoint = "https://commons.wikimedia.org/w/api.php"

    def __init__(self, *, timeout: float = HTTP_TIMEOUT_SEC) -> None:
        self.timeout = float(timeout)

    def is_available(self) -> bool:
        return True

    def search(
        self,
        query: str,
        *,
        orientation: str = "portrait",
        limit: int = 8,
    ) -> List[AssetCandidate]:
        del orientation  # Commons API does not filter orientation natively.
        params = {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrnamespace": "6",
            "gsrsearch": str(query or "").strip(),
            "gsrlimit": str(max(1, min(int(limit), 15))),
            "prop": "imageinfo",
            "iiprop": "url|size|extmetadata|mime",
            "iiurlwidth": "1280",
        }
        url = f"{self.endpoint}?{urllib.parse.urlencode(params)}"
        try:
            data = _http_get_json(url, timeout=self.timeout)
        except Exception as exc:
            logger.warning("Wikimedia search failed for %r: %s", query, str(exc)[:140])
            return []

        pages = ((data or {}).get("query") or {}).get("pages") or {}
        if not isinstance(pages, Mapping):
            return []

        results: List[AssetCandidate] = []
        for page in pages.values():
            if not isinstance(page, Mapping):
                continue
            ii_list = page.get("imageinfo") or []
            if not ii_list or not isinstance(ii_list[0], Mapping):
                continue
            info = ii_list[0]
            mime = str(info.get("mime") or "").lower().strip()
            if mime not in _ALLOWED_MIMES:
                continue

            full_url = str(info.get("url") or "").strip()
            thumb_url = str(info.get("thumburl") or "").strip()
            chosen_url = thumb_url or full_url
            if not chosen_url or chosen_url.lower().split("?")[0].endswith(_SKIP_EXTENSIONS):
                continue
            if thumb_url:
                w = _safe_int(info.get("thumbwidth") or info.get("width"))
                h = _safe_int(info.get("thumbheight") or info.get("height"))
            else:
                w = _safe_int(info.get("width"))
                h = _safe_int(info.get("height"))

            extmeta = info.get("extmetadata") or {}
            license_name = _strip_html((extmeta.get("LicenseShortName") or {}).get("value", ""))
            license_url = str((extmeta.get("LicenseUrl") or {}).get("value", "") or "").strip()
            artist = _strip_html((extmeta.get("Artist") or {}).get("value", ""))
            credit = _strip_html((extmeta.get("Credit") or {}).get("value", ""))
            attribution = artist or credit or "Wikimedia Commons"
            title = str(page.get("title") or "").removeprefix("File:").strip()
            source_page = str(info.get("descriptionurl") or "").strip()
            results.append(AssetCandidate(
                url=chosen_url,
                preview_url=thumb_url or chosen_url,
                provider=self.name,
                license_name=license_name,
                license_url=license_url,
                attribution=attribution[:240],
                width=w,
                height=h,
                title=title[:240],
                source_page_url=source_page,
                tags=(),
            ))
        return results


def _normalize_openverse_license(code: str, version: str) -> str:
    c = str(code or "").strip().lower()
    v = str(version or "").strip()
    if not c:
        return ""
    if c == "cc0":
        return "CC0"
    if c == "pdm":
        return "PDM"
    if c == "by":
        return f"CC BY {v}".strip()
    if c == "by-sa":
        return f"CC BY-SA {v}".strip()
    if c == "by-nc":
        return f"CC BY-NC {v}".strip()
    if c == "by-nd":
        return f"CC BY-ND {v}".strip()
    if c == "by-nc-sa":
        return f"CC BY-NC-SA {v}".strip()
    if c == "by-nc-nd":
        return f"CC BY-NC-ND {v}".strip()
    return f"{code} {v}".strip()


class OpenverseProvider:
    """No-API-key Openverse search restricted to commercial + modification licenses."""

    name = "openverse"
    endpoint = "https://api.openverse.org/v1/images/"

    def __init__(self, *, timeout: float = HTTP_TIMEOUT_SEC) -> None:
        self.timeout = float(timeout)

    def is_available(self) -> bool:
        return True

    def search(
        self,
        query: str,
        *,
        orientation: str = "portrait",
        limit: int = 8,
    ) -> List[AssetCandidate]:
        params: Dict[str, str] = {
            "q": str(query or "").strip(),
            "license_type": "commercial,modification",
            "page_size": str(max(1, min(int(limit), 10))),
        }
        aspect_map = {"portrait": "tall", "landscape": "wide", "square": "square"}
        if orientation in aspect_map:
            params["aspect_ratio"] = aspect_map[orientation]
        url = f"{self.endpoint}?{urllib.parse.urlencode(params)}"
        try:
            data = _http_get_json(url, timeout=self.timeout)
        except Exception as exc:
            # 429 rate-limits and transient upstream errors degrade gracefully.
            logger.warning("Openverse search failed for %r: %s", query, str(exc)[:140])
            return []

        items = (data or {}).get("results") or []
        results: List[AssetCandidate] = []
        for item in items:
            if not isinstance(item, Mapping):
                continue
            img_url = str(item.get("url") or "").strip()
            if not img_url or img_url.lower().split("?")[0].endswith(_SKIP_EXTENSIONS):
                continue
            license_name = _normalize_openverse_license(
                str(item.get("license") or ""),
                str(item.get("license_version") or ""),
            )
            creator = str(item.get("creator") or item.get("source") or "Openverse").strip()
            raw_tags = item.get("tags") or []
            tags = tuple(
                str(t.get("name") if isinstance(t, Mapping) else t).strip()
                for t in raw_tags
                if str(t.get("name") if isinstance(t, Mapping) else t).strip()
            )[:12]
            results.append(AssetCandidate(
                url=img_url,
                preview_url=str(item.get("thumbnail") or img_url).strip(),
                provider=self.name,
                license_name=license_name,
                license_url=str(item.get("license_url") or "").strip(),
                attribution=str(item.get("attribution") or creator)[:240],
                width=_safe_int(item.get("width")),
                height=_safe_int(item.get("height")),
                title=str(item.get("title") or "").strip()[:240],
                source_page_url=str(item.get("foreign_landing_url") or "").strip(),
                tags=tags,
            ))
        return results


class PexelsProvider:
    """Pexels photo search (active when PEXELS_API_KEY is configured)."""

    name = "pexels"
    endpoint = "https://api.pexels.com/v1/search"

    def __init__(self, api_key: Optional[str] = None, *, timeout: float = HTTP_TIMEOUT_SEC) -> None:
        self._api_key = (api_key if api_key is not None else os.getenv("PEXELS_API_KEY", "")).strip()
        self.timeout = float(timeout)

    def is_available(self) -> bool:
        return bool(self._api_key)

    def search(
        self,
        query: str,
        *,
        orientation: str = "portrait",
        limit: int = 8,
    ) -> List[AssetCandidate]:
        if not self.is_available():
            return []
        params: Dict[str, str] = {
            "query": str(query or "").strip(),
            "per_page": str(max(1, min(int(limit), 15))),
        }
        if orientation in ("portrait", "landscape", "square"):
            params["orientation"] = orientation
        url = f"{self.endpoint}?{urllib.parse.urlencode(params)}"
        try:
            data = _http_get_json(url, headers={"Authorization": self._api_key}, timeout=self.timeout)
        except Exception as exc:
            logger.warning("Pexels search failed for %r: %s", query, str(exc)[:140])
            return []

        photos = (data or {}).get("photos") or []
        results: List[AssetCandidate] = []
        for photo in photos:
            if not isinstance(photo, Mapping):
                continue
            src = photo.get("src") or {}
            img_url = str(src.get("large2x") or src.get("large") or src.get("original") or "").strip()
            if not img_url:
                continue
            photographer = str(photo.get("photographer") or "Pexels").strip()
            results.append(AssetCandidate(
                url=img_url,
                preview_url=str(src.get("medium") or img_url).strip(),
                provider=self.name,
                license_name="Pexels License",
                license_url="https://www.pexels.com/license/",
                attribution=f"{photographer} via Pexels",
                width=_safe_int(photo.get("width")),
                height=_safe_int(photo.get("height")),
                title=str(photo.get("alt") or "").strip()[:240],
                source_page_url=str(photo.get("url") or "").strip(),
                tags=(),
            ))
        return results


class UnsplashProvider:
    """Unsplash photo search (active when UNSPLASH_ACCESS_KEY is configured)."""

    name = "unsplash"
    endpoint = "https://api.unsplash.com/search/photos"

    def __init__(self, access_key: Optional[str] = None, *, timeout: float = HTTP_TIMEOUT_SEC) -> None:
        self._access_key = (
            access_key if access_key is not None else os.getenv("UNSPLASH_ACCESS_KEY", "")
        ).strip()
        self.timeout = float(timeout)

    def is_available(self) -> bool:
        return bool(self._access_key)

    def search(
        self,
        query: str,
        *,
        orientation: str = "portrait",
        limit: int = 8,
    ) -> List[AssetCandidate]:
        if not self.is_available():
            return []
        params: Dict[str, str] = {
            "query": str(query or "").strip(),
            "per_page": str(max(1, min(int(limit), 15))),
        }
        orient_map = {"portrait": "portrait", "landscape": "landscape", "square": "squarish"}
        if orientation in orient_map:
            params["orientation"] = orient_map[orientation]
        url = f"{self.endpoint}?{urllib.parse.urlencode(params)}"
        headers = {
            "Authorization": f"Client-ID {self._access_key}",
            "Accept-Version": "v1",
        }
        try:
            data = _http_get_json(url, headers=headers, timeout=self.timeout)
        except Exception as exc:
            logger.warning("Unsplash search failed for %r: %s", query, str(exc)[:140])
            return []

        items = (data or {}).get("results") or []
        results: List[AssetCandidate] = []
        for item in items:
            if not isinstance(item, Mapping):
                continue
            urls = item.get("urls") or {}
            img_url = str(urls.get("regular") or urls.get("full") or "").strip()
            if not img_url:
                continue
            user = item.get("user") or {}
            author = str(user.get("name") or user.get("username") or "Unsplash").strip()
            links = item.get("links") or {}
            raw_tags = item.get("tags") or []
            tags = tuple(
                str(t.get("title") if isinstance(t, Mapping) else t).strip()
                for t in raw_tags
                if str(t.get("title") if isinstance(t, Mapping) else t).strip()
            )[:12]
            results.append(AssetCandidate(
                url=img_url,
                preview_url=str(urls.get("small") or img_url).strip(),
                provider=self.name,
                license_name="Unsplash License",
                license_url="https://unsplash.com/license",
                attribution=f"{author} via Unsplash",
                width=_safe_int(item.get("width")),
                height=_safe_int(item.get("height")),
                title=str(item.get("alt_description") or item.get("description") or "").strip()[:240],
                source_page_url=str(links.get("html") or "").strip(),
                tags=tags,
            ))
        return results


class PixabayProvider:
    """Pixabay photo search (active when PIXABAY_API_KEY is configured)."""

    name = "pixabay"
    endpoint = "https://pixabay.com/api/"

    def __init__(self, api_key: Optional[str] = None, *, timeout: float = HTTP_TIMEOUT_SEC) -> None:
        self._api_key = (api_key if api_key is not None else os.getenv("PIXABAY_API_KEY", "")).strip()
        self.timeout = float(timeout)

    def is_available(self) -> bool:
        return bool(self._api_key)

    def search(
        self,
        query: str,
        *,
        orientation: str = "portrait",
        limit: int = 8,
    ) -> List[AssetCandidate]:
        if not self.is_available():
            return []
        params: Dict[str, str] = {
            "key": self._api_key,
            "q": str(query or "").strip(),
            "image_type": "photo",
            "safesearch": "true",
            "per_page": str(max(3, min(int(limit), 20))),
        }
        if orientation == "portrait":
            params["orientation"] = "vertical"
        elif orientation == "landscape":
            params["orientation"] = "horizontal"
        url = f"{self.endpoint}?{urllib.parse.urlencode(params)}"
        try:
            data = _http_get_json(url, timeout=self.timeout)
        except Exception as exc:
            err = str(exc).replace(self._api_key, "[redacted]")
            logger.warning("Pixabay search failed for %r: %s", query, err[:140])
            return []

        hits = (data or {}).get("hits") or []
        results: List[AssetCandidate] = []
        for hit in hits:
            if not isinstance(hit, Mapping):
                continue
            img_url = str(hit.get("largeImageURL") or hit.get("fullHDURL") or "").strip()
            if not img_url:
                continue
            user = str(hit.get("user") or "Pixabay").strip()
            tags_str = str(hit.get("tags") or "")
            tags = tuple(t.strip() for t in tags_str.split(",") if t.strip())[:12]
            results.append(AssetCandidate(
                url=img_url,
                preview_url=str(hit.get("webformatURL") or img_url).strip(),
                provider=self.name,
                license_name="Pixabay License",
                license_url="https://pixabay.com/service/license-summary/",
                attribution=f"{user} via Pixabay",
                width=_safe_int(hit.get("imageWidth")),
                height=_safe_int(hit.get("imageHeight")),
                title=tags_str[:240],
                source_page_url=str(hit.get("pageURL") or "").strip(),
                tags=tags,
            ))
        return results


def default_stock_providers() -> List[StockProvider]:
    """Return all currently active commercial-safe stock providers."""
    candidates: List[Any] = [
        PexelsProvider(),
        UnsplashProvider(),
        PixabayProvider(),
        WikimediaCommonsProvider(),
        OpenverseProvider(),
    ]
    return [p for p in candidates if not hasattr(p, "is_available") or p.is_available()]


def search_tier1_candidates(
    queries: Sequence[str],
    providers: Optional[Sequence[StockProvider]] = None,
    max_per_provider: int = 5,
    *,
    orientation: str = "portrait",
    max_workers: int = 6,
) -> List[AssetCandidate]:
    """Run Tier 1 stock providers in parallel, deduplicate URLs, and interleave."""
    clean_queries = [str(q).strip() for q in queries if str(q).strip()]
    if not clean_queries:
        return []

    active_providers = [
        p for p in (providers if providers is not None else default_stock_providers())
        if not hasattr(p, "is_available") or p.is_available()
    ]
    if not active_providers:
        return []

    per_provider_limit = max(1, int(max_per_provider))
    per_provider_buckets: Dict[str, List[AssetCandidate]] = {p.name: [] for p in active_providers}
    provider_order = [p.name for p in active_providers]

    # Run at most the first 2 queries per provider in parallel to keep latency bounded.
    tasks: List[Tuple[StockProvider, str]] = [
        (provider, q)
        for q in clean_queries[:2]
        for provider in active_providers
    ]

    def _run_one(item: Tuple[StockProvider, str]) -> Tuple[str, List[AssetCandidate]]:
        provider, q = item
        try:
            found = provider.search(q, orientation=orientation, limit=max(8, per_provider_limit))
            return (provider.name, list(found or ()))
        except Exception as exc:
            logger.warning("Stock provider %s errored on %r: %s", provider.name, q, str(exc)[:140])
            return (provider.name, [])

    workers = max(1, min(int(max_workers), len(tasks)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_run_one, t) for t in tasks]
        for fut in as_completed(futures):
            pname, items = fut.result()
            per_provider_buckets.setdefault(pname, []).extend(items)

    # Deduplicate by normalized URL and interleave providers round-robin.
    deduped_by_provider: Dict[str, List[AssetCandidate]] = {}
    seen_urls: set[str] = set()
    for pname in provider_order:
        bucket: List[AssetCandidate] = []
        for cand in per_provider_buckets.get(pname, []):
            key = _normalize_url_key(cand.url)
            if not key or key in seen_urls:
                continue
            seen_urls.add(key)
            bucket.append(cand)
            if len(bucket) >= per_provider_limit:
                break
        deduped_by_provider[pname] = bucket

    interleaved: List[AssetCandidate] = []
    for idx in range(per_provider_limit):
        for pname in provider_order:
            bucket = deduped_by_provider.get(pname, [])
            if idx < len(bucket):
                interleaved.append(bucket[idx])
    return interleaved


# ---------------------------------------------------------------------------
# Step 3 — Tier 2 Pre-Insert Copyright, Watermark & Framing Risk Gate
# ---------------------------------------------------------------------------


def _check_license_commercial_safe(license_name: str) -> Tuple[bool, Optional[str]]:
    raw = str(license_name or "").strip()
    if not raw:
        return (False, "license_empty")
    for pat, flag in _DENY_LICENSE_PATTERNS:
        if pat.search(raw):
            return (False, flag)
    norm = re.sub(r"[-_/,]+", " ", raw.lower())
    norm = " ".join(norm.split())
    if norm in _ALLOWED_LICENSES:
        return (True, None)
    return (False, "license_not_whitelisted")


def _check_dimensions(width: int, height: int) -> Tuple[bool, Tuple[str, ...]]:
    flags: List[str] = []
    if width <= 0 or height <= 0:
        return (False, ("missing_dimensions",))
    long_edge = max(width, height)
    short_edge = min(width, height)
    if long_edge < MIN_LONG_EDGE or short_edge < MIN_SHORT_EDGE:
        flags.append("low_resolution")
    if (long_edge / max(1, short_edge)) > MAX_ASPECT_RATIO:
        flags.append("extreme_aspect_ratio")
    return (not flags, tuple(flags))


def evaluate_candidate_risk(
    candidate: AssetCandidate,
    intent: VisualBeatIntent,
    local_image_path: str | Path | None = None,
    vlm_judge_fn: Optional[Callable[[Path, VisualBeatIntent, AssetCandidate], Mapping[str, Any]]] = None,
) -> RiskCheckResult:
    """Strictly vet a stock candidate before it can ever enter a timeline."""
    flags: List[str] = []
    reasons: List[str] = []

    # 1. Commercial-safe license whitelist
    license_ok, lic_flag = _check_license_commercial_safe(candidate.license_name)
    if not license_ok and lic_flag:
        flags.append(lic_flag)
        reasons.append(f"license rejected ({candidate.license_name!r})")

    # 2. Rights-managed agency blocklist + HTTPS scheme + watermark title hints
    domain_ok = True
    for label, raw_url in (
        ("url", candidate.url),
        ("preview_url", candidate.preview_url),
        ("source_page_url", candidate.source_page_url),
    ):
        if not raw_url:
            continue
        parsed = urllib.parse.urlparse(raw_url)
        if label == "url" and parsed.scheme.lower() != "https":
            domain_ok = False
            flags.append("insecure_url")
            reasons.append("candidate URL must use HTTPS")
        blocked = _is_blocked_agency_url(raw_url)
        if blocked:
            domain_ok = False
            flags.append(f"blocked_agency:{blocked}")
            reasons.append(f"blocked rights-managed agency ({blocked})")

    meta_text = " ".join([candidate.title, candidate.attribution, " ".join(candidate.tags)])
    if _WATERMARK_TITLE_RE.search(meta_text):
        domain_ok = False
        flags.append("watermark_metadata_hint")
        reasons.append("metadata references watermarked/agency source")

    # 3. Technical resolution, magic bytes, file size & aspect ratio
    resolution_ok = True
    if local_image_path is not None:
        p = Path(local_image_path)
        if not p.is_file():
            resolution_ok = False
            flags.append("file_missing")
            reasons.append("downloaded candidate file missing")
        else:
            fsize = p.stat().st_size
            if fsize <= 0:
                resolution_ok = False
                flags.append("file_empty")
                reasons.append("downloaded candidate file is empty")
            elif fsize > MAX_IMAGE_BYTES:
                resolution_ok = False
                flags.append("file_too_large")
                reasons.append("downloaded candidate exceeds 12 MB limit")
            else:
                raw = p.read_bytes()
                mime, real_size = inspect_image_bytes(raw)
                if not mime:
                    resolution_ok = False
                    flags.append("bad_magic_bytes")
                    reasons.append("invalid or unsupported image magic bytes")
                elif real_size is None:
                    resolution_ok = False
                    flags.append("unreadable_dimensions")
                    reasons.append("could not parse real image dimensions")
                else:
                    dim_ok, dim_flags = _check_dimensions(real_size[0], real_size[1])
                    if not dim_ok:
                        resolution_ok = False
                        flags.extend(dim_flags)
                        reasons.append(f"image size {real_size[0]}x{real_size[1]} failed constraints")
    else:
        dim_ok, dim_flags = _check_dimensions(candidate.width, candidate.height)
        if not dim_ok:
            resolution_ok = False
            flags.extend(dim_flags)
            reasons.append(f"declared size {candidate.width}x{candidate.height} failed constraints")

    # 4. Optional VLM quality / watermark / framing judge
    vlm_ok = True
    vlm_score = 0.0
    focal_xy: Tuple[float, float] = (0.5, 0.5)
    if vlm_judge_fn is not None and local_image_path is not None and license_ok and domain_ok and resolution_ok:
        try:
            verdict = vlm_judge_fn(Path(local_image_path), intent, candidate)
            if not isinstance(verdict, Mapping):
                raise ValueError("VLM judge returned non-mapping result")
            vlm_score = max(0.0, min(10.0, float(verdict.get("score", 0.0))))
            watermarked = bool(verdict.get("watermarked", False))
            explicit_pass = verdict.get("passed")
            raw_focal = verdict.get("focal_xy")
            if isinstance(raw_focal, (list, tuple)) and len(raw_focal) == 2:
                focal_xy = (_clamp01(raw_focal[0]), _clamp01(raw_focal[1]))
            if watermarked:
                vlm_ok = False
                flags.append("vlm_watermarked")
                reasons.append("VLM detected watermark or agency overlay")
            if vlm_score < MIN_VLM_SCORE:
                vlm_ok = False
                flags.append("vlm_low_score")
                reasons.append(f"VLM score {vlm_score:.1f} below {MIN_VLM_SCORE:.1f}")
            if explicit_pass is False:
                vlm_ok = False
                flags.append("vlm_rejected")
                if verdict.get("reason"):
                    reasons.append(str(verdict["reason"])[:180])
        except Exception as exc:
            vlm_ok = False
            flags.append("vlm_error")
            reasons.append(f"VLM judge failed: {str(exc)[:140]}")

    passed = license_ok and domain_ok and resolution_ok and vlm_ok
    return RiskCheckResult(
        passed=passed,
        license_ok=license_ok,
        domain_ok=domain_ok,
        resolution_ok=resolution_ok,
        vlm_ok=vlm_ok,
        vlm_score=vlm_score,
        focal_xy=focal_xy,
        risk_flags=tuple(dict.fromkeys(flags)),
        reason="; ".join(reasons) if reasons else "passed",
    )


def _extract_json_object(text: str) -> Dict[str, Any]:
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
    if match:
        parsed = json.loads(match.group(0))
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("VLM response did not contain a valid JSON object")


def _vlm_prompt(intent: VisualBeatIntent, candidate: AssetCandidate) -> str:
    return (
        "You are a strict commercial video editor & copyright risk checker. "
        "Inspect this candidate image for a vertical 9:16 video beat.\n"
        f"Beat concept: {intent.concept[:180]}\n"
        f"Visual role: {intent.visual_role}\n"
        f"Title metadata: {candidate.title[:160]}\n"
        "Respond with ONLY valid JSON matching:\n"
        '{"score": 0-10, "watermarked": true|false, "relevance": 0-10, '
        '"vertical_fit": 0-10, "caption_clearance": 0-10, '
        '"focal_xy": [0.0-1.0, 0.0-1.0], "passed": true|false, "reason": "short reason"}\n'
        "Set watermarked=true if you see ANY watermark, stock text, photographer stamp, "
        "agency logo, or tiled pattern. Score < 6 if cluttered, blurry, off-topic, or awkward in 9:16."
    )


_OLLAMA_VLM_LOCK = threading.Lock()


def _prepare_vlm_image_bytes(image_path: Path, max_dim: int = 448) -> Tuple[bytes, str]:
    """Read and optionally downscale an image for fast VLM inspection (cuts vision tokens ~8x)."""
    raw = Path(image_path).read_bytes()
    mime = detect_image_mime(raw)
    if not mime:
        raise ValueError("invalid image bytes for VLM judge")
    if _PILImage is not None:
        try:
            import io

            with _PILImage.open(io.BytesIO(raw)) as im:
                if max(im.size) > max_dim:
                    rgb = im.convert("RGB")
                    rgb.thumbnail((max_dim, max_dim), _PILImage.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    rgb.save(buf, format="JPEG", quality=82)
                    return (buf.getvalue(), "image/jpeg")
        except Exception:
            pass
    return (raw, mime)


def make_ollama_vlm_judge(
    *,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    timeout: float = 45.0,
) -> Callable[[Path, VisualBeatIntent, AssetCandidate], Dict[str, Any]]:
    """Build a local LOQ Ollama (e.g. Qwen3-VL) judge callable using pure stdlib."""
    resolved_base = (base_url or os.getenv("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_BASE_URL).strip().rstrip("/")
    resolved_model = (model or os.getenv("OLLAMA_VLM_MODEL") or DEFAULT_OLLAMA_VLM_MODEL).strip()
    endpoint = f"{resolved_base}/api/chat"

    def _judge(image_path: Path, intent: VisualBeatIntent, candidate: AssetCandidate) -> Dict[str, Any]:
        img_bytes, _mime = _prepare_vlm_image_bytes(Path(image_path), max_dim=320)
        b64 = base64.b64encode(img_bytes).decode("ascii")
        payload = {
            "model": resolved_model,
            "stream": False,
            "think": False,
            "format": "json",
            "options": {"temperature": 0.0, "num_predict": 1200},
            "messages": [
                {
                    "role": "user",
                    "content": _vlm_prompt(intent, candidate) + "\nKeep reasoning minimal; output JSON immediately.",
                    "images": [b64],
                }
            ],
        }
        # Serialize local single-GPU Ollama inference across parallel beat workers.
        with _OLLAMA_VLM_LOCK:
            resp = _http_post_json(endpoint, payload, timeout=timeout, allow_private=True)
        content = ((resp or {}).get("message") or {}).get("content", "")
        return _extract_json_object(str(content))

    return _judge


def make_openrouter_vlm_judge(
    *,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    timeout: float = 25.0,
) -> Callable[[Path, VisualBeatIntent, AssetCandidate], Dict[str, Any]]:
    """Build an OpenRouter vision judge callable using pure stdlib."""
    resolved_key = (api_key if api_key is not None else os.getenv("OPENROUTER_API_KEY", "")).strip()
    resolved_base = (base_url or os.getenv("OPENROUTER_BASE_URL") or DEFAULT_OPENROUTER_BASE_URL).strip().rstrip("/")
    if resolved_base.endswith(("/api/v1", "/v1")):
        endpoint = f"{resolved_base}/chat/completions"
    else:
        endpoint = f"{resolved_base}/api/v1/chat/completions"
    resolved_model = (model or os.getenv("OPENROUTER_VLM_MODEL") or DEFAULT_OPENROUTER_VLM_MODEL).strip()

    def _judge(image_path: Path, intent: VisualBeatIntent, candidate: AssetCandidate) -> Dict[str, Any]:
        if not resolved_key:
            raise RuntimeError("OPENROUTER_API_KEY is not configured")
        img_bytes, mime = _prepare_vlm_image_bytes(Path(image_path), max_dim=640)
        data_url = f"data:{mime};base64,{base64.b64encode(img_bytes).decode('ascii')}"
        payload = {
            "model": resolved_model,
            "temperature": 0.0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": _vlm_prompt(intent, candidate)},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
        }
        resp = _http_post_json(
            endpoint,
            payload,
            headers={"Authorization": f"Bearer {resolved_key}"},
            timeout=timeout,
            allow_private=False,
        )
        choices = (resp or {}).get("choices") or []
        content = ((choices[0] if choices else {}).get("message") or {}).get("content", "")
        return _extract_json_object(str(content))

    return _judge


# ---------------------------------------------------------------------------
# Step 4 — Tier 3 AI Image Generation Fallback (Art-Direction Locked)
# ---------------------------------------------------------------------------

_PRESET_MOODS: Dict[str, str] = {
    "minimal_editorial": "refined minimal editorial photography, quiet directional studio light, crisp composition",
    "high_energy_premium": "dramatic high-contrast editorial still, sharp rim lighting, bold modern luxury framing",
    "educational_explainer": "clear bright editorial still, clean daylight separation, uncluttered modern composition",
    "warm_documentary": "intimate warm documentary photograph, natural window light, subtle organic film character",
}


def build_art_locked_prompt(
    intent: VisualBeatIntent,
    art_direction: Optional[ArtDirectionLock] = None,
    metaphors: Sequence[str] = (),
) -> str:
    """Build an AI generation prompt locked to the reel's ArtDirectionLock."""
    art = art_direction or ART_DIRECTION_PRESETS.get(
        intent.art_direction_preset, ART_DIRECTION_PRESETS["minimal_editorial"]
    )
    pal = art.palette

    # Prefer a clean metaphor or concept phrase; never echo long raw transcripts.
    raw_subject = (
        metaphors[0]
        if (intent.visual_role in ("metaphor", "editorial_cutout") and metaphors)
        else (intent.concept or (metaphors[0] if metaphors else ""))
    )
    subject = " ".join(re.sub(r"[\r\n\t]+", " ", str(raw_subject or "")).split()).strip()[:160]
    if not subject:
        subject = "minimal symbolic editorial object"

    avoid_clause = ""
    if intent.avoid_terms:
        clean_avoid = ", ".join(str(t).strip() for t in intent.avoid_terms if str(t).strip())
        if clean_avoid:
            avoid_clause = f" Avoid: {clean_avoid}."

    if intent.visual_role == "editorial_cutout":
        return (
            f"Clean monochrome vintage engraving etching illustration of {subject}, "
            f"fine crosshatched dark ink lines ({pal.ink}) on a pure solid flat white background (#FFFFFF), "
            "single centered isolated subject with generous pure white margins on all four sides, "
            "crisp high-contrast ink silhouette suitable for background removal cutout, "
            "no shadow, no border, no frame, no background texture, no paper grain, "
            f"no text, no watermark, no logos.{avoid_clause}"
        )

    mood = _PRESET_MOODS.get(art.preset, _PRESET_MOODS["minimal_editorial"])
    return (
        f"{mood}. Subject: {subject}. "
        f"Color harmony anchored to primary {pal.primary}, warm paper {pal.paper}, "
        f"dark shadow {pal.dark}, subtle accent {pal.accent}. "
        "Vertical 9:16 full-bleed composition with clean negative space in the lower third "
        "for typography clearance, sharp subject focus, shallow depth of field, "
        f"no text, no captions, no watermark, no logos, no collage borders.{avoid_clause}"
    )


def _openrouter_images_endpoint(base_url: Optional[str]) -> str:
    raw = (base_url or os.getenv("OPENROUTER_BASE_URL") or DEFAULT_OPENROUTER_BASE_URL).strip().rstrip("/")
    if raw.endswith(("/api/v1", "/v1")):
        return f"{raw}/images"
    return f"{raw}/api/v1/images"


def _decode_b64_image(raw_b64: str) -> bytes:
    cleaned = str(raw_b64 or "").strip()
    if cleaned.startswith("data:") and "," in cleaned:
        cleaned = cleaned.split(",", 1)[1].strip()
    max_b64 = ((MAX_IMAGE_BYTES + 2) // 3) * 4
    if len(cleaned) > max_b64:
        raise ValueError("encoded AI image exceeds 12 MB limit")
    return base64.b64decode(cleaned, validate=False)


def _extract_ai_bytes(raw_result: Any) -> Tuple[Optional[bytes], str, str]:
    """Normalize injectable generator output into (bytes, provider, model)."""
    provider = "openrouter"
    model = DEFAULT_AI_MODEL
    if isinstance(raw_result, (bytes, bytearray)):
        return (bytes(raw_result), provider, model)
    if isinstance(raw_result, (Path, str)):
        p = Path(raw_result)
        if p.is_file():
            return (p.read_bytes(), provider, model)
        return (None, provider, model)
    if isinstance(raw_result, Mapping):
        provider = str(raw_result.get("provider") or provider)
        model = str(raw_result.get("model") or model)
        if raw_result.get("bytes") is not None:
            return (bytes(raw_result["bytes"]), provider, model)
        if raw_result.get("b64_json"):
            return (_decode_b64_image(str(raw_result["b64_json"])), provider, model)
        if raw_result.get("path"):
            p = Path(str(raw_result["path"]))
            if p.is_file():
                return (p.read_bytes(), provider, model)
        if raw_result.get("url"):
            data, _ = _http_get_bytes(str(raw_result["url"]), timeout=30.0, max_bytes=MAX_IMAGE_BYTES)
            return (data, provider, model)
    return (None, provider, model)


def generate_tier3_ai_asset(
    intent: VisualBeatIntent,
    out_path: str | Path,
    *,
    art_direction: Optional[ArtDirectionLock] = None,
    metaphors: Sequence[str] = (),
    image_gen_fn: Optional[Callable[[str, VisualBeatIntent], Any]] = None,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    timeout: float = 45.0,
) -> Optional[Dict[str, Any]]:
    """Generate a cohesive Tier 3 AI asset, or return None on unavailability/error."""
    if not intent.allow_ai_fallback:
        return None

    prompt = build_art_locked_prompt(intent, art_direction=art_direction, metaphors=metaphors)
    resolved_model = (model or DEFAULT_AI_MODEL).strip()
    size = "1024x1024" if intent.visual_role == "editorial_cutout" else _AI_SIZES.get(
        intent.preferred_orientation, "768x1344"
    )

    try:
        if image_gen_fn is not None:
            raw_res = image_gen_fn(prompt, intent)
            img_bytes, provider, used_model = _extract_ai_bytes(raw_res)
            if used_model == DEFAULT_AI_MODEL and model:
                used_model = resolved_model
        else:
            if os.getenv("RELATIV_EDIT_OFFLINE", "").strip().lower() in {"1", "true", "yes", "on"}:
                return None
            resolved_key = (
                api_key if api_key is not None else os.getenv("OPENROUTER_API_KEY", "")
            ).strip()
            if not resolved_key:
                return None
            endpoint = _openrouter_images_endpoint(base_url)
            payload = {
                "model": resolved_model,
                "prompt": prompt,
                "size": size,
                "n": 1,
            }
            resp = _http_post_json(
                endpoint,
                payload,
                headers={"Authorization": f"Bearer {resolved_key}"},
                timeout=timeout,
                allow_private=False,
            )
            items = (resp or {}).get("data") or []
            if not items or not isinstance(items[0], Mapping):
                raise RuntimeError("OpenRouter returned empty image data")
            item = items[0]
            if item.get("b64_json"):
                img_bytes = _decode_b64_image(str(item["b64_json"]))
            elif item.get("url"):
                img_bytes, _ = _http_get_bytes(str(item["url"]), timeout=30.0, max_bytes=MAX_IMAGE_BYTES)
            else:
                raise RuntimeError("OpenRouter image entry missing b64_json and url")
            provider = "openrouter"
            used_model = resolved_model

        if not img_bytes or len(img_bytes) > MAX_IMAGE_BYTES:
            logger.warning("Tier 3 AI image rejected (empty or oversized) for beat=%s", intent.beat_id)
            return None

        mime, dims = inspect_image_bytes(img_bytes)
        if not mime:
            logger.warning("Tier 3 AI image rejected (invalid magic bytes) for beat=%s", intent.beat_id)
            return None
        if dims is not None:
            dim_ok, dim_flags = _check_dimensions(dims[0], dims[1])
            if not dim_ok:
                logger.warning(
                    "Tier 3 AI image rejected (%s: %s) for beat=%s",
                    dims,
                    ",".join(dim_flags),
                    intent.beat_id,
                )
                return None

        ext = _ALLOWED_MIMES[mime]
        target = Path(out_path)
        if target.suffix.lower() not in _ALLOWED_MIMES.values():
            target = target.with_suffix(ext)
        elif target.suffix.lower() != ext:
            target = target.with_suffix(ext)

        _atomic_write_bytes(target, img_bytes)
        return {
            "path": target,
            "provider": provider,
            "model": used_model,
            "prompt": prompt,
            "mime": mime,
            "sha256": _sha256_bytes(img_bytes),
            "width": dims[0] if dims else 0,
            "height": dims[1] if dims else 0,
        }
    except Exception as exc:
        logger.warning(
            "Tier 3 AI generation failed for beat=%s (%s: %s)",
            intent.beat_id,
            type(exc).__name__,
            str(exc)[:180],
        )
        return None


# ---------------------------------------------------------------------------
# Step 5 — Parallel Beat Orchestrator & Manifest Writer
# ---------------------------------------------------------------------------


def _build_asset_ref_dict(
    *,
    asset_id: str,
    rel_path: str,
    kind: str,
    cutout_mode: str,
    provider: str,
    source_url: str,
    license_name: str,
    attribution: str,
) -> Dict[str, Any]:
    """Build a dict conforming 100% to unified_edit.schema.AssetRef."""
    return {
        "asset_id": str(asset_id),
        "path": str(rel_path),
        "kind": str(kind),
        "cutout_mode": str(cutout_mode),
        "crop_box": None,
        "provider": str(provider),
        "source_url": str(source_url),
        "license": str(license_name),
        "attribution": str(attribution),
    }


def _download_candidate_to_file(candidate: AssetCandidate, dest_path: Path) -> Path:
    data, _final_url = _http_get_bytes(
        candidate.url,
        timeout=HTTP_TIMEOUT_SEC,
        max_bytes=MAX_IMAGE_BYTES,
        check_agency_blocklist=True,
    )
    _atomic_write_bytes(dest_path, data)
    return dest_path


def _rejection_record(candidate: AssetCandidate, risk: RiskCheckResult, stage: str) -> Dict[str, Any]:
    return {
        "stage": stage,
        "url": candidate.url,
        "provider": candidate.provider,
        "license_name": candidate.license_name,
        "risk_flags": list(risk.risk_flags),
        "vlm_score": risk.vlm_score,
        "reason": risk.reason,
    }


def _source_single_beat(
    intent: VisualBeatIntent,
    out_dir: Path,
    tmp_dir: Path,
    *,
    providers: Optional[Sequence[StockProvider]],
    max_per_provider: int,
    max_downloads_per_beat: int,
    query_fn: Optional[Callable[[VisualBeatIntent], Any]],
    vlm_judge_fn: Optional[Callable[[Path, VisualBeatIntent, AssetCandidate], Mapping[str, Any]]],
    image_gen_fn: Optional[Callable[[str, VisualBeatIntent], Any]],
    download_fn: Callable[[AssetCandidate, Path], Path],
    openrouter_api_key: Optional[str],
    ai_model: Optional[str],
    claimed_urls: set[str],
    claim_lock: threading.Lock,
    file_stem: str,
) -> SourcedAsset:
    t0 = time.monotonic()
    metaphors, queries = plan_visual_queries(intent, query_fn=query_fn)
    rejected: List[Dict[str, Any]] = []

    candidates = search_tier1_candidates(
        queries,
        providers=providers,
        max_per_provider=max_per_provider,
        orientation=intent.preferred_orientation,
    )

    # Pre-screen metadata before touching the network for image bytes.
    preapproved: List[AssetCandidate] = []
    for cand in candidates:
        meta_risk = evaluate_candidate_risk(cand, intent, local_image_path=None, vlm_judge_fn=None)
        if not meta_risk.passed:
            rejected.append(_rejection_record(cand, meta_risk, "metadata"))
            continue
        preapproved.append(cand)

    # Download and deeply inspect up to max_downloads_per_beat candidates.
    attempts = 0
    for cand in preapproved:
        if attempts >= max_downloads_per_beat:
            break
        url_key = _normalize_url_key(cand.url)
        with claim_lock:
            if url_key in claimed_urls:
                continue
        attempts += 1
        tmp_path = tmp_dir / f"{file_stem}_cand_{attempts}_{threading.get_ident()}.bin"
        try:
            downloaded = Path(download_fn(cand, tmp_path))
        except Exception as exc:
            tmp_path.unlink(missing_ok=True)
            rejected.append({
                "stage": "download",
                "url": cand.url,
                "provider": cand.provider,
                "license_name": cand.license_name,
                "risk_flags": ["download_error"],
                "vlm_score": 0.0,
                "reason": str(exc)[:180],
            })
            continue

        try:
            risk = evaluate_candidate_risk(
                cand,
                intent,
                local_image_path=downloaded,
                vlm_judge_fn=vlm_judge_fn,
            )
            if not risk.passed:
                downloaded.unlink(missing_ok=True)
                rejected.append(_rejection_record(cand, risk, "media_gate"))
                continue

            with claim_lock:
                if url_key in claimed_urls:
                    downloaded.unlink(missing_ok=True)
                    rejected.append({
                        "stage": "dedupe",
                        "url": cand.url,
                        "provider": cand.provider,
                        "license_name": cand.license_name,
                        "risk_flags": ["duplicate_across_beats"],
                        "vlm_score": risk.vlm_score,
                        "reason": "already selected by another beat",
                    })
                    continue
                claimed_urls.add(url_key)

            raw = downloaded.read_bytes()
            mime = detect_image_mime(raw) or "image/jpeg"
            ext = _ALLOWED_MIMES[mime]
            dest_path = (out_dir / f"{file_stem}{ext}").resolve()
            if dest_path.parent != out_dir.resolve():
                raise ValueError("unsafe output path")
            shutil.move(str(downloaded), str(dest_path))

            if intent.visual_role == "editorial_cutout":
                kind = "etching"
                cutout_mode = "rgba" if _has_alpha_channel(raw, mime) else "edge_flood_etching"
            else:
                kind = "photo"
                cutout_mode = "none"

            rel_name = dest_path.name
            asset_ref = _build_asset_ref_dict(
                asset_id=intent.beat_id,
                rel_path=rel_name,
                kind=kind,
                cutout_mode=cutout_mode,
                provider=cand.provider,
                source_url=cand.source_page_url or cand.url,
                license_name=cand.license_name,
                attribution=cand.attribution,
            )
            return SourcedAsset(
                beat_id=intent.beat_id,
                status="sourced_stock",
                asset_ref_dict=asset_ref,
                local_path=str(dest_path),
                provider=cand.provider,
                license_name=cand.license_name,
                source_url=cand.source_page_url or cand.url,
                attribution=cand.attribution,
                queries_tried=tuple(queries),
                metaphors_considered=tuple(metaphors),
                rejected_candidates=tuple(rejected),
                focal_xy=risk.focal_xy,
                sha256=_sha256_bytes(raw),
                elapsed_sec=round(time.monotonic() - t0, 4),
            )
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    # Tier 3 — Art-direction-locked AI fallback
    if intent.allow_ai_fallback:
        ai_res = generate_tier3_ai_asset(
            intent,
            out_dir / f"{file_stem}.png",
            metaphors=metaphors,
            image_gen_fn=image_gen_fn,
            api_key=openrouter_api_key,
            model=ai_model,
        )
        if ai_res is not None:
            dest_path = Path(ai_res["path"]).resolve()
            if intent.visual_role == "editorial_cutout":
                kind = "etching"
                cutout_mode = "edge_flood_etching"
            else:
                kind = "photo"
                cutout_mode = "none"
            provider = str(ai_res["provider"])
            used_model = str(ai_res["model"])
            attribution = f"AI generated ({provider}:{used_model})"
            asset_ref = _build_asset_ref_dict(
                asset_id=intent.beat_id,
                rel_path=dest_path.name,
                kind=kind,
                cutout_mode=cutout_mode,
                provider=provider,
                source_url="",
                license_name="generated",
                attribution=attribution,
            )
            return SourcedAsset(
                beat_id=intent.beat_id,
                status="sourced_ai",
                asset_ref_dict=asset_ref,
                local_path=str(dest_path),
                provider=provider,
                license_name="generated",
                source_url="",
                attribution=attribution,
                queries_tried=tuple(queries),
                metaphors_considered=tuple(metaphors),
                rejected_candidates=tuple(rejected),
                focal_xy=(0.5, 0.5),
                sha256=str(ai_res["sha256"]),
                elapsed_sec=round(time.monotonic() - t0, 4),
            )

    # Safe degradation: keep speaker camera rather than inserting risky/low-quality visuals.
    return SourcedAsset(
        beat_id=intent.beat_id,
        status="keep_speaker",
        asset_ref_dict=None,
        local_path="",
        provider="",
        license_name="",
        source_url="",
        attribution="",
        queries_tried=tuple(queries),
        metaphors_considered=tuple(metaphors),
        rejected_candidates=tuple(rejected),
        focal_xy=(0.5, 0.5),
        sha256="",
        elapsed_sec=round(time.monotonic() - t0, 4),
    )


def source_visuals_for_beats(
    intents: Sequence[VisualBeatIntent | Mapping[str, Any]],
    out_dir: str | Path,
    *,
    max_inserts: int = 5,
    max_workers: int = 4,
    max_per_provider: int = 5,
    max_downloads_per_beat: int = 4,
    providers: Optional[Sequence[StockProvider]] = None,
    query_fn: Optional[Callable[[VisualBeatIntent], Any]] = None,
    vlm_judge_fn: Optional[Callable[[Path, VisualBeatIntent, AssetCandidate], Mapping[str, Any]]] = None,
    image_gen_fn: Optional[Callable[[str, VisualBeatIntent], Any]] = None,
    download_fn: Optional[Callable[[AssetCandidate, Path], Path]] = None,
    openrouter_api_key: Optional[str] = None,
    ai_model: Optional[str] = None,
) -> Dict[str, Any]:
    """Source visuals for multiple beats in parallel and write visual_manifest.json."""
    t_start = time.monotonic()
    out_path = Path(out_dir).resolve()
    out_path.mkdir(parents=True, exist_ok=True)
    tmp_dir = out_path / ".tmp_candidates"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    normalized: List[VisualBeatIntent] = [
        it if isinstance(it, VisualBeatIntent) else VisualBeatIntent.from_dict(it)
        for it in intents
    ]

    # Disambiguate file stems safely even if two beat_ids sanitize to the same slug.
    stems: List[str] = []
    used_stems: set[str] = set()
    for idx, it in enumerate(normalized):
        base = _safe_slug(it.beat_id, f"beat_{idx + 1}")
        stem = base
        suffix = 2
        while stem in used_stems:
            stem = f"{base}_{suffix}"
            suffix += 1
        used_stems.add(stem)
        stems.append(stem)

    cap = max(0, int(max_inserts))
    active_indices = list(range(min(cap, len(normalized))))
    capped_indices = list(range(min(cap, len(normalized)), len(normalized)))

    downloader = download_fn or _download_candidate_to_file
    claimed_urls: set[str] = set()
    claim_lock = threading.Lock()
    results_by_idx: Dict[int, SourcedAsset] = {}

    for idx in capped_indices:
        it = normalized[idx]
        results_by_idx[idx] = SourcedAsset(
            beat_id=it.beat_id,
            status="keep_speaker",
            rejected_candidates=({"stage": "cap", "reason": f"max_inserts={cap} exceeded"},),
            elapsed_sec=0.0,
        )

    if active_indices:
        workers = max(1, min(int(max_workers), len(active_indices)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            future_map = {
                pool.submit(
                    _source_single_beat,
                    normalized[idx],
                    out_path,
                    tmp_dir,
                    providers=providers,
                    max_per_provider=max_per_provider,
                    max_downloads_per_beat=max_downloads_per_beat,
                    query_fn=query_fn,
                    vlm_judge_fn=vlm_judge_fn,
                    image_gen_fn=image_gen_fn,
                    download_fn=downloader,
                    openrouter_api_key=openrouter_api_key,
                    ai_model=ai_model,
                    claimed_urls=claimed_urls,
                    claim_lock=claim_lock,
                    file_stem=stems[idx],
                ): idx
                for idx in active_indices
            }
            for fut in as_completed(future_map):
                idx = future_map[fut]
                results_by_idx[idx] = fut.result()

    # Clean up temporary candidate directory completely.
    shutil.rmtree(tmp_dir, ignore_errors=True)

    ordered = [results_by_idx[i] for i in range(len(normalized))]
    manifest: Dict[str, Any] = {
        "version": SCHEMA_VERSION,
        "out_dir": str(out_path),
        "max_inserts": cap,
        "summary": {
            "total_beats": len(ordered),
            "sourced_stock": sum(1 for r in ordered if r.status == "sourced_stock"),
            "sourced_ai": sum(1 for r in ordered if r.status == "sourced_ai"),
            "keep_speaker": sum(1 for r in ordered if r.status == "keep_speaker"),
            "elapsed_sec": round(time.monotonic() - t_start, 4),
        },
        "assets": {
            r.beat_id: r.asset_ref_dict
            for r in ordered
            if r.asset_ref_dict is not None
        },
        "results": [r.to_dict() for r in ordered],
    }

    manifest_path = out_path / "visual_manifest.json"
    _atomic_write_bytes(manifest_path, json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8"))
    return manifest


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m backend.pipeline.visual_director",
        description="Source commercial-safe stock or art-locked AI visuals for timeline beats.",
    )
    parser.add_argument("--beats", required=True, help="Path to beats JSON file (list or {beats: [...]})")
    parser.add_argument("--out-dir", required=True, help="Directory to store winning assets and visual_manifest.json")
    parser.add_argument("--max-inserts", type=int, default=5, help="Maximum visual inserts to source")
    parser.add_argument("--max-workers", type=int, default=4, help="Parallel worker count")
    parser.add_argument(
        "--vlm-backend",
        choices=("none", "ollama", "openrouter"),
        default="none",
        help="Optional VLM watermark/quality judge backend",
    )
    parser.add_argument("--no-ai-fallback", action="store_true", help="Disable Tier 3 AI generation fallback")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_cli_parser()
    args = parser.parse_args(argv)

    raw_data = json.loads(Path(args.beats).read_text(encoding="utf-8"))
    raw_beats = raw_data.get("beats", []) if isinstance(raw_data, Mapping) else raw_data
    if not isinstance(raw_beats, list):
        raise SystemExit("Invalid beats file: expected a JSON array or object with 'beats' array.")

    intents: List[VisualBeatIntent] = []
    for entry in raw_beats:
        it = VisualBeatIntent.from_dict(entry)
        if args.no_ai_fallback:
            it = VisualBeatIntent(
                beat_id=it.beat_id,
                spoken_text=it.spoken_text,
                concept=it.concept,
                visual_role=it.visual_role,
                art_direction_preset=it.art_direction_preset,
                preferred_orientation=it.preferred_orientation,
                allow_ai_fallback=False,
                avoid_terms=it.avoid_terms,
            )
        intents.append(it)

    vlm_judge = None
    if args.vlm_backend == "ollama":
        vlm_judge = make_ollama_vlm_judge()
    elif args.vlm_backend == "openrouter":
        vlm_judge = make_openrouter_vlm_judge()

    manifest = source_visuals_for_beats(
        intents,
        args.out_dir,
        max_inserts=args.max_inserts,
        max_workers=args.max_workers,
        vlm_judge_fn=vlm_judge,
    )
    print(json.dumps(manifest["summary"], indent=2))
    return 0


__all__ = [
    "BLOCKED_AGENCY_DOMAINS",
    "DEFAULT_AI_MODEL",
    "FALLBACK_AI_MODEL",
    "MAX_ASPECT_RATIO",
    "MAX_IMAGE_BYTES",
    "MIN_LONG_EDGE",
    "MIN_SHORT_EDGE",
    "MIN_VLM_SCORE",
    "USER_AGENT",
    "AssetCandidate",
    "OpenverseProvider",
    "PexelsProvider",
    "PixabayProvider",
    "RiskCheckResult",
    "SourcedAsset",
    "StockProvider",
    "UnsplashProvider",
    "VisualBeatIntent",
    "WikimediaCommonsProvider",
    "build_art_locked_prompt",
    "default_stock_providers",
    "detect_image_mime",
    "evaluate_candidate_risk",
    "generate_tier3_ai_asset",
    "inspect_image_bytes",
    "main",
    "make_ollama_vlm_judge",
    "make_openrouter_vlm_judge",
    "plan_visual_queries",
    "search_tier1_candidates",
    "source_visuals_for_beats",
    "validate_public_https_url",
]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
