"""Local footage cache + manifest with an explicit rights safety gate.

This module is pure stdlib and never touches the network. It tracks small
third-party footage/still assets fetched by ``scripts/fetch_monid_footage.py``
(or supplied by a creator) and decides whether an asset may be used in a
render.

Safety rules:

* Asset paths must resolve inside the allowed roots under the repository
  (``temp/``, ``uploads/``, ``outputs/`` by default). Symlinks are resolved
  before the check, so a link inside ``temp/`` cannot point at ``/etc``.
* Every asset defaults to ``rights_confirmed=False``. YouTube content is
  owned by its creator; a fetched thumbnail/clip is *not* cleared for reuse
  until a human confirms rights.
* :func:`usable_in_render` blocks unconfirmed assets by default. The only
  ways through are ``asset["rights_confirmed"] is True`` (set via
  :func:`confirm_rights`) or an explicit caller opt-in
  (``allow_unconfirmed=True`` or ``RELATIV_FOOTAGE_ALLOW_UNCONFIRMED=1``).
* Attribution and license notes are stored on every asset and never
  stripped by manifest updates.

Manifest JSON is deterministic: keys are sorted and assets are ordered by
``asset_id``, so identical inputs produce identical bytes.
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

DEFAULT_LICENSE_NOTE = "YouTube content — user must confirm rights/ownership before use"
MANIFEST_SCHEMA_VERSION = 1
ALLOWED_ROOT_NAMES: tuple[str, ...] = ("temp", "uploads", "outputs")
ALLOW_UNCONFIRMED_ENV = "RELATIV_FOOTAGE_ALLOW_UNCONFIRMED"

_ASSET_KEYS = (
    "asset_id",
    "attribution",
    "endpoint",
    "extra",
    "fetched_at",
    "kind",
    "license_note",
    "local_path",
    "provider",
    "rights_confirmed",
    "rights_confirmed_at",
    "rights_confirmed_by",
    "sha256",
    "size_bytes",
    "source_url",
    "source_video",
    "t0",
    "t1",
    "title",
)


class FootageLibraryError(ValueError):
    """Base error for invalid footage manifest operations."""


class FootagePathError(FootageLibraryError):
    """Raised when an asset path escapes the allowed storage roots."""


def repo_root() -> Path:
    """Repository root (``.../RelatiVClips``)."""
    return Path(__file__).resolve().parents[2]


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean_path(value: Any) -> str:
    if not isinstance(value, (str, os.PathLike)):
        raise FootagePathError("asset path must be a string or path-like object")
    text = os.fspath(value)
    if not isinstance(text, str) or not text.strip():
        raise FootagePathError("asset path must not be empty")
    if "\x00" in text:
        raise FootagePathError("asset path must not contain NUL bytes")
    return text


def allowed_roots(
    base_dir: str | os.PathLike[str] | None = None,
    extra_roots: Iterable[str | os.PathLike[str]] | None = None,
) -> tuple[Path, ...]:
    """Resolve the allowed storage roots under ``base_dir``.

    Defaults to ``<repo>/temp``, ``<repo>/uploads`` and ``<repo>/outputs``.
    ``extra_roots`` may add explicit absolute (or base-relative) directories
    for special deployments; they are resolved and de-duplicated.
    """
    base = Path(base_dir).resolve() if base_dir is not None else repo_root()
    roots: list[Path] = [(base / name).resolve() for name in ALLOWED_ROOT_NAMES]
    for raw in extra_roots or ():
        extra = Path(raw)
        if not extra.is_absolute():
            extra = base / extra
        roots.append(extra.resolve())
    seen: set[Path] = set()
    unique: list[Path] = []
    for root in roots:
        if root not in seen:
            seen.add(root)
            unique.append(root)
    return tuple(unique)


def _resolve_roots(
    base_dir: str | os.PathLike[str] | None,
    roots: Iterable[str | os.PathLike[str]] | None,
) -> tuple[Path, tuple[Path, ...]]:
    """Resolve ``base_dir`` and the effective allowed roots.

    ``roots`` is an explicit allow-list when provided (resolved as-is, or
    relative to ``base_dir``); otherwise the default repo subdirectories are
    used.
    """
    base = Path(base_dir).resolve() if base_dir is not None else repo_root()
    if roots is None:
        return base, allowed_roots(base)
    resolved: list[Path] = []
    for raw in roots:
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = base / candidate
        resolved.append(candidate.resolve())
    return base, tuple(resolved)


def validate_asset_path(
    local_path: str | os.PathLike[str],
    *,
    base_dir: str | os.PathLike[str] | None = None,
    allowed_roots: Iterable[str | os.PathLike[str]] | None = None,
    must_exist: bool = False,
) -> Path:
    """Return the resolved asset path or raise :class:`FootagePathError`.

    Relative paths resolve against ``base_dir`` (the repo root by default).
    The fully resolved path — after following any symlinks — must sit inside
    one of the allowed roots. ``allowed_roots`` overrides the default
    ``temp/ uploads/ outputs/`` list when passed.
    """
    text = _clean_path(local_path)
    base, roots = _resolve_roots(base_dir, allowed_roots)
    candidate = Path(text)
    if not candidate.is_absolute():
        candidate = base / candidate
    resolved = candidate.resolve(strict=False)
    if resolved == base or resolved in roots:
        raise FootagePathError(f"asset path must be a file inside an allowed root: {text}")
    if not any(resolved.is_relative_to(root) for root in roots):
        roots_label = ", ".join(str(root) for root in roots)
        raise FootagePathError(f"asset path {text!r} escapes allowed roots ({roots_label})")
    # An existing symlink at the final component or in the parent chain is
    # already resolved above; also refuse symlinks whose target exists but
    # resolved outside (covered) or dangling links that would later be
    # redirected.
    if must_exist and not resolved.is_file():
        raise FootagePathError(f"asset file does not exist: {text}")
    return resolved


def make_asset_id(
    source_url: str,
    kind: str = "clip",
    t0: float | None = None,
    t1: float | None = None,
) -> str:
    """Deterministic, stable id for an asset identity (no timestamps)."""
    import hashlib

    def _fmt(value: float | None) -> str:
        if value is None:
            return ""
        return f"{float(value):.3f}"

    payload = "|".join(
        [
            (source_url or "").strip(),
            (kind or "clip").strip().lower(),
            _fmt(t0),
            _fmt(t1),
        ]
    )
    digest = hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]
    return f"ft_{digest}"


def env_allow_unconfirmed(env: Mapping[str, str] | None = None) -> bool:
    """Explicit operator opt-in for unconfirmed footage (off by default)."""
    source = os.environ if env is None else env
    raw = str(source.get(ALLOW_UNCONFIRMED_ENV, "") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _normalise_stored_path(path: Path, base: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return str(path)


def _normalise_asset(asset: Mapping[str, Any]) -> dict[str, Any]:
    """Return a manifest asset with every schema key present."""
    normalised: dict[str, Any] = {key: None for key in _ASSET_KEYS}
    for key in _ASSET_KEYS:
        normalised[key] = copy.deepcopy(asset.get(key))
    normalised["asset_id"] = str(normalised.get("asset_id") or "")
    normalised["attribution"] = str(normalised.get("attribution") or "")
    normalised["endpoint"] = str(normalised.get("endpoint") or "")
    normalised["kind"] = str(normalised.get("kind") or "clip")
    normalised["license_note"] = str(normalised.get("license_note") or DEFAULT_LICENSE_NOTE)
    normalised["local_path"] = str(normalised.get("local_path") or "")
    normalised["provider"] = str(normalised.get("provider") or "")
    normalised["rights_confirmed"] = normalised.get("rights_confirmed") is True
    normalised["rights_confirmed_at"] = (
        str(normalised["rights_confirmed_at"]) if normalised.get("rights_confirmed_at") else None
    )
    normalised["rights_confirmed_by"] = str(normalised.get("rights_confirmed_by") or "")
    normalised["sha256"] = str(normalised.get("sha256") or "")
    normalised["source_url"] = str(normalised.get("source_url") or "")
    normalised["source_video"] = str(normalised.get("source_video") or "")
    normalised["title"] = str(normalised.get("title") or "")
    if normalised.get("extra") is not None and not isinstance(normalised.get("extra"), Mapping):
        normalised["extra"] = {"value": normalised["extra"]}
    return normalised


def empty_manifest() -> dict[str, Any]:
    return {"schema_version": MANIFEST_SCHEMA_VERSION, "assets": []}


def dumps_manifest(manifest: Mapping[str, Any]) -> str:
    """Deterministic JSON text (sorted keys, fixed indentation, trailing NL)."""
    data = {
        "schema_version": int(manifest.get("schema_version") or MANIFEST_SCHEMA_VERSION),
        "assets": sorted(
            (_normalise_asset(item) for item in manifest.get("assets") or []),
            key=lambda item: (item["asset_id"], item["local_path"]),
        ),
    }
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def load_manifest(manifest_path: str | os.PathLike[str], *, missing_ok: bool = True) -> dict[str, Any]:
    """Load a manifest file. Missing files return an empty manifest when allowed."""
    path = Path(manifest_path)
    if not path.is_file():
        if missing_ok:
            return empty_manifest()
        raise FileNotFoundError(str(path))
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise FootageLibraryError(f"manifest is not valid JSON: {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise FootageLibraryError(f"manifest root must be an object: {path}")
    assets = raw.get("assets", [])
    if not isinstance(assets, list):
        raise FootageLibraryError(f"manifest assets must be a list: {path}")
    return {
        "schema_version": int(raw.get("schema_version") or MANIFEST_SCHEMA_VERSION),
        "assets": [_normalise_asset(item) for item in assets if isinstance(item, Mapping)],
    }


def save_manifest(manifest_path: str | os.PathLike[str], manifest: Mapping[str, Any]) -> Path:
    """Atomically write a deterministic manifest."""
    path = Path(manifest_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = dumps_manifest(manifest)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path


def list_assets(manifest_path: str | os.PathLike[str]) -> list[dict[str, Any]]:
    """Return manifest assets ordered deterministically."""
    manifest = load_manifest(manifest_path, missing_ok=True)
    return sorted(manifest["assets"], key=lambda item: (item["asset_id"], item["local_path"]))


def get_asset(
    manifest_or_path: Mapping[str, Any] | str | os.PathLike[str],
    asset_id: str,
) -> dict[str, Any] | None:
    """Look up one asset by id in a loaded manifest or manifest path."""
    if isinstance(manifest_or_path, Mapping):
        assets = manifest_or_path.get("assets") or []
    else:
        assets = list_assets(manifest_or_path)
    for item in assets:
        if isinstance(item, Mapping) and item.get("asset_id") == asset_id:
            return _normalise_asset(item)
    return None


def register_asset(
    manifest_path: str | os.PathLike[str],
    *,
    source_url: str,
    provider: str,
    endpoint: str,
    attribution: str,
    local_path: str | os.PathLike[str],
    t0: float | None = None,
    t1: float | None = None,
    license_note: str | None = None,
    rights_confirmed: bool = False,
    base_dir: str | os.PathLike[str] | None = None,
    allowed_roots: Iterable[str | os.PathLike[str]] | None = None,
    kind: str = "clip",
    asset_id: str | None = None,
    sha256: str = "",
    size_bytes: int | None = None,
    fetched_at: str | None = None,
    updated_at: str | None = None,
    source_video: str | None = None,
    title: str = "",
    extra: Mapping[str, Any] | None = None,
    confirmed_by: str = "",
) -> dict[str, Any]:
    """Validate and upsert one fetched asset into the manifest.

    ``local_path`` must resolve inside the allowed roots (see
    :func:`validate_asset_path`). The stored path is relative to ``base_dir``
    when the file lives inside it, otherwise absolute. Registering the same
    ``asset_id`` replaces the previous row. ``rights_confirmed`` defaults to
    ``False`` and should only be set by a human/API flow that verified
    ownership or a license.
    """
    text = _clean_path(local_path)
    base, roots = _resolve_roots(base_dir, allowed_roots)
    resolved = validate_asset_path(text, base_dir=base, allowed_roots=roots)
    try:
        size = resolved.stat().st_size if resolved.is_file() else None
    except OSError:
        size = None
    if size_bytes is not None:
        size = int(size_bytes)
    normalised_kind = (kind or "clip").strip().lower()
    url = (source_url or "").strip()
    if not url:
        raise FootageLibraryError("source_url is required")
    asset_id = (asset_id or "").strip() or make_asset_id(url, normalised_kind, t0, t1)
    now = _utc_now()
    confirmed = rights_confirmed is True
    asset = _normalise_asset(
        {
            "asset_id": asset_id,
            "attribution": attribution,
            "endpoint": endpoint,
            "extra": dict(extra) if isinstance(extra, Mapping) else extra,
            "fetched_at": fetched_at or now,
            "kind": normalised_kind,
            "license_note": license_note or DEFAULT_LICENSE_NOTE,
            "local_path": _normalise_stored_path(resolved, base),
            "provider": provider,
            "rights_confirmed": confirmed,
            "rights_confirmed_at": now if confirmed else None,
            "rights_confirmed_by": confirmed_by if confirmed else "",
            "sha256": sha256,
            "size_bytes": size,
            "source_url": url,
            "source_video": source_video or url,
            "t0": None if t0 is None else float(t0),
            "t1": None if t1 is None else float(t1),
            "title": title,
        }
    )
    manifest = load_manifest(manifest_path, missing_ok=True)
    assets = [item for item in manifest["assets"] if item.get("asset_id") != asset_id]
    assets.append(asset)
    manifest = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "assets": sorted(assets, key=lambda item: (item["asset_id"], item["local_path"])),
    }
    save_manifest(manifest_path, manifest)
    return asset


def confirm_rights(
    manifest_path: str | os.PathLike[str],
    asset_id: str,
    *,
    confirmed: bool = True,
    confirmed_by: str = "",
    confirmed_at: str | None = None,
) -> dict[str, Any]:
    """Record a human rights confirmation decision on one asset."""
    manifest = load_manifest(manifest_path, missing_ok=False)
    target: dict[str, Any] | None = None
    for item in manifest["assets"]:
        if item.get("asset_id") == asset_id:
            target = item
            break
    if target is None:
        raise FootageLibraryError(f"unknown footage asset: {asset_id}")
    target["rights_confirmed"] = confirmed is True
    target["rights_confirmed_by"] = (confirmed_by or "").strip() if confirmed else ""
    target["rights_confirmed_at"] = (confirmed_at or _utc_now()) if confirmed else None
    manifest["assets"] = sorted(manifest["assets"], key=lambda item: (item["asset_id"], item["local_path"]))
    save_manifest(manifest_path, manifest)
    return _normalise_asset(target)


def usable_in_render(
    asset: Mapping[str, Any] | None,
    allow_unconfirmed: bool = False,
    *,
    env: Mapping[str, str] | None = None,
) -> bool:
    """Rights safety gate for render pipelines.

    Returns ``True`` only when the asset mapping is valid and either:

    * ``asset["rights_confirmed"] is True`` (human confirmed ownership or a
      license), or
    * ``allow_unconfirmed=True`` was passed by an explicit caller decision, or
    * ``RELATIV_FOOTAGE_ALLOW_UNCONFIRMED=1`` is set in the environment.

    Everything else — including missing assets — is blocked.
    """
    if not isinstance(asset, Mapping):
        return False
    if not str(asset.get("local_path") or "").strip():
        return False
    if asset.get("rights_confirmed") is True:
        return True
    if bool(allow_unconfirmed) or env_allow_unconfirmed(env):
        return True
    return False


def filter_usable(
    assets: Sequence[Mapping[str, Any]],
    allow_unconfirmed: bool = False,
    *,
    env: Mapping[str, str] | None = None,
) -> list[Mapping[str, Any]]:
    """Return the subset of assets cleared by :func:`usable_in_render`."""
    return [
        asset
        for asset in assets
        if usable_in_render(asset, allow_unconfirmed=allow_unconfirmed, env=env)
    ]


__all__ = [
    "ALLOWED_ROOT_NAMES",
    "ALLOW_UNCONFIRMED_ENV",
    "DEFAULT_LICENSE_NOTE",
    "FootageLibraryError",
    "FootagePathError",
    "MANIFEST_SCHEMA_VERSION",
    "allowed_roots",
    "confirm_rights",
    "dumps_manifest",
    "empty_manifest",
    "env_allow_unconfirmed",
    "filter_usable",
    "get_asset",
    "list_assets",
    "load_manifest",
    "make_asset_id",
    "register_asset",
    "repo_root",
    "save_manifest",
    "usable_in_render",
    "validate_asset_path",
]
