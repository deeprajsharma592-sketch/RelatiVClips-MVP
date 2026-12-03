"""Asset tools: search and register the local asset library.

The library is the manifest at ``data/assets/manifest.json`` (overridable via
``EDIT_ASSETS_DIR``) — the same one the composer installs SFX and popups from.
``search_assets`` is read-only discovery; ``register_asset`` copies a local
file into the library root, appends a manifest row (licence note required to
stay truthful) and never overwrites an existing id. Stock assets are just
pre-registered local files: agents search first, register only what is new.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from composer import media
from composer.assets import ASSET_TYPES, Asset, AssetLibrary, write_manifest

_EXTRA_TYPES = ("video", "image", "music")
REGISTER_TYPES = tuple(sorted(set(ASSET_TYPES) | set(_EXTRA_TYPES)))

_AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac"}
_VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}


def _library() -> AssetLibrary:
    import engine_config

    return AssetLibrary.load(engine_config.settings().assets_dir)


def _assets_dir() -> Path:
    import engine_config

    path = engine_config.settings().assets_dir
    path.mkdir(parents=True, exist_ok=True)
    return path


# --------------------------------------------------------------------------- #
# search_assets
# --------------------------------------------------------------------------- #


def search_assets(
    *,
    query: str = "",
    type: str = "",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Search the registered asset library by free-text query, type and tags.

    ``query`` matches the id and description (case-insensitive substring);
    ``tags`` must all be present on an asset to match.
    """
    library = _library()
    wanted_tags = {str(tag).strip().lower() for tag in (tags or []) if str(tag).strip()}
    needle = str(query or "").strip().lower()
    kind_filter = str(type or "").strip().lower()

    rows: list[dict[str, Any]] = []
    for asset in library:
        if kind_filter and asset.type != kind_filter:
            continue
        if wanted_tags and not wanted_tags.issubset(set(asset.tags)):
            continue
        haystack = f"{asset.id} {asset.description} {' '.join(asset.tags)}".lower()
        if needle and needle not in haystack:
            continue
        rows.append(_row(asset, library.root))

    rows.sort(key=lambda item: item["id"])
    return {"ok": True, "count": len(rows), "assets": rows}


def _row(asset: Asset, root: Path) -> dict[str, Any]:
    file_path = asset.path(root)
    return {
        "id": asset.id,
        "type": asset.type,
        "file": asset.file,
        "tags": list(asset.tags),
        "license": asset.license,
        "description": asset.description,
        "duration_s": asset.duration_s,
        "exists": file_path.is_file(),
        "abs_path": str(file_path),
    }


# --------------------------------------------------------------------------- #
# register_asset
# --------------------------------------------------------------------------- #


def register_asset(
    path: str,
    *,
    asset_id: str,
    type: str,
    tags: list[str] | None = None,
    license: str = "",
    description: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    """Register a local media file in the library: copy it in and add a manifest row.

    The id must be new (pass ``overwrite: true`` to replace an existing row),
    the type must be one of :data:`REGISTER_TYPES`, and a licence note is
    required — the manifest is the provenance record the render pipeline trusts.
    """
    source = Path(str(path)).expanduser()
    if not source.is_file():
        return {"ok": False, "error": f"asset file not found: {source}"}
    asset_id = str(asset_id or "").strip()
    if not asset_id or any(char.isspace() for char in asset_id):
        return {"ok": False, "error": f"asset_id must be a non-empty id without spaces (got {asset_id!r})"}
    kind = str(type or "").strip().lower()
    if kind not in REGISTER_TYPES:
        return {
            "ok": False,
            "error": f"type must be one of {list(REGISTER_TYPES)} (got {kind!r})",
        }
    licence = str(license or "").strip()
    if not licence:
        return {"ok": False, "error": "license is required (e.g. 'CC0', 'owned', 'stock:storyblocks')"}

    library = _library()
    if library.get(asset_id) is not None and not overwrite:
        return {
            "ok": False,
            "error": f"asset id '{asset_id}' is already registered; pass overwrite: true to replace it",
        }

    assets_dir = _assets_dir()
    kind_dir = "sfx" if kind == "sfx" else ("popups" if kind == "popup" else f"{kind}s")
    destination = assets_dir / kind_dir / source.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.resolve() != source.resolve():
        shutil.copy2(source, destination)

    duration_s = _probe_duration(destination, kind)
    clean_tags = [str(tag).strip().lower() for tag in (tags or []) if str(tag).strip()]

    manifest_path = assets_dir / "manifest.json"
    raw_rows = _read_manifest_rows(manifest_path)
    raw_rows = [row for row in raw_rows if row.get("id") != asset_id]
    raw_rows.append(
        {
            "id": asset_id,
            "type": kind,
            "file": destination.relative_to(assets_dir).as_posix(),
            "tags": clean_tags,
            "license": licence,
            "description": str(description or "").strip(),
            "duration_s": round(duration_s, 3) if duration_s else None,
        }
    )
    raw_rows.sort(key=lambda row: str(row.get("id")))
    write_manifest(manifest_path, raw_rows)

    return {
        "ok": True,
        "id": asset_id,
        "type": kind,
        "file": destination.relative_to(assets_dir).as_posix(),
        "abs_path": str(destination.resolve()),
        "duration_s": round(duration_s, 3) if duration_s else None,
        "manifest": str(manifest_path),
    }


def _read_manifest_rows(manifest_path: Path) -> list[dict[str, Any]]:
    """Raw manifest rows (keeps optional fields like ``duration_s`` and notes)."""
    import json

    if not manifest_path.is_file():
        return []
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    rows = data.get("assets") if isinstance(data, dict) else None
    return [dict(row) for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _probe_duration(file_path: Path, kind: str) -> float:
    if kind not in {"sfx", "music", "video"} and file_path.suffix.lower() not in _AUDIO_SUFFIXES | _VIDEO_SUFFIXES:
        return 0.0
    try:
        return round(media.duration_s(file_path), 3)
    except media.MediaError:
        return 0.0
