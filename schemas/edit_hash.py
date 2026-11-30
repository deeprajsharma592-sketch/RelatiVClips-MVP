"""Content hashing helpers shared by the edit contract and the stage cache."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

_CHUNK = 1024 * 1024


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_json(value: Any) -> str:
    """Hash a JSON value deterministically (sorted keys, tight separators)."""
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )
    return sha256_text(encoded)


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            block = handle.read(_CHUNK)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def normalise_params(params: Mapping[str, Any] | None) -> dict[str, Any]:
    """Drop None values and round floats so equivalent params hash together."""
    if not params:
        return {}
    cleaned: dict[str, Any] = {}
    for key in sorted(params):
        value = params[key]
        if value is None:
            continue
        if isinstance(value, float):
            cleaned[key] = round(value, 6)
        elif isinstance(value, Mapping):
            cleaned[key] = normalise_params(value)
        elif isinstance(value, (list, tuple)):
            cleaned[key] = [
                round(item, 6) if isinstance(item, float) else item for item in value
            ]
        else:
            cleaned[key] = value
    return cleaned


__all__ = [
    "normalise_params",
    "sha256_bytes",
    "sha256_file",
    "sha256_json",
    "sha256_text",
]
