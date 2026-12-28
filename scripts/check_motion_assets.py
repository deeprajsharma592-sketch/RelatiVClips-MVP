#!/usr/bin/env python3
"""Validate RelatiV's hidden server-side Motion Asset Library (stdlib only).

Checks:
  * manifest.json shape ({version, assets:[...]}) and unique, namespaced ids
  * required fields on every asset (source, author, license, attribution,
    allowed_uses, tags, ...)
  * every listed path exists, is non-empty and lives under its kind directory
  * every file under icons/, textures/, ui/ and sfx/ is listed in the manifest
  * non-original licenses point at an existing, non-empty file in licenses/
  * SVG sanity (well-formed, no scripts/external refs; icons are 24x24 currentColor)
  * PNG signature/IHDR dimensions, WAV format/duration/peak (-3 dBFS target)

Usage:
    python3 scripts/check_motion_assets.py
    python3 scripts/check_motion_assets.py --root assets/motion
    python3 scripts/check_motion_assets.py --json

Exits 0 when valid, 1 when any error is found.
"""

from __future__ import annotations

import argparse
import array
import json
import math
import re
import struct
import sys
import wave
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "assets" / "motion"
KINDS = ("icon", "texture", "ui", "sfx")
KIND_DIRS = {"icon": "icons", "texture": "textures", "ui": "ui", "sfx": "sfx"}
ALLOWED_EXT = {
    "icon": {".svg"},
    "texture": {".svg", ".png"},
    "ui": {".svg", ".png"},
    "sfx": {".wav"},
}
REQUIRED_STR_FIELDS = ("id", "kind", "path", "source", "author", "license", "attribution")
REQUIRED_LIST_FIELDS = ("allowed_uses", "tags")
ID_RE = re.compile(r"^(icon|texture|ui|sfx)\.[a-z0-9][a-z0-9_]*$")
ORIGINAL_LICENSES = {"original"}
SVG_NS = "{http://www.w3.org/2000/svg}"
COLOR_ATTR_RE = re.compile(r'\b(fill|stroke|color|stop-color)\s*=\s*"([^"]*)"', re.I)
HARDCODED_COLOR_RE = re.compile(r'(?:#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\()')
EVENT_ATTR_RE = re.compile(r'\son[a-z]+\s*=', re.I)
SFX_MIN_DURATION_S = 0.080
SFX_MAX_DURATION_S = 0.700
SFX_PEAK_TARGET_DB = -3.0
SFX_PEAK_TOLERANCE_DB = 0.6
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def human_size(num_bytes: int) -> str:
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024.0 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{num_bytes} B"


def local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def is_safe_relpath(value: str) -> bool:
    if not value or "\\" in value or value.startswith("/"):
        return False
    p = PurePosixPath(value)
    if p.is_absolute() or any(part in ("..", "") for part in p.parts):
        return False
    return p.as_posix() == value


def parse_xml_svg(text: str, label: str, errors: list[str]) -> ET.Element | None:
    stripped = text.lstrip()
    if stripped.startswith("<?xml"):
        stripped = stripped[stripped.find("?>") + 2 :].lstrip()
    if not stripped.startswith("<svg") and not stripped.startswith("<!--"):
        errors.append(f"{label}: does not look like an SVG document")
        return None
    lowered = text.lower()
    if "<script" in lowered or "javascript:" in lowered:
        errors.append(f"{label}: contains script content")
    if EVENT_ATTR_RE.search(text):
        errors.append(f"{label}: contains inline event handler attribute")
    if re.search(r'href\s*=\s*"https?://', text) or re.search(r"url\(\s*['\"]?https?://", text):
        errors.append(f"{label}: references an external URL")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        errors.append(f"{label}: malformed XML ({exc})")
        return None
    if local_tag(root.tag) != "svg":
        errors.append(f"{label}: root element is <{local_tag(root.tag)}>, expected <svg>")
        return None
    if not root.get("viewBox"):
        errors.append(f"{label}: missing viewBox")
    return root


def validate_icon_svg(text: str, entry: dict, label: str, errors: list[str]) -> None:
    root = parse_xml_svg(text, label, errors)
    if root is None:
        return
    view_box = " ".join(root.get("viewBox", "").split())
    if view_box != "0 0 24 24":
        errors.append(f'{label}: icon viewBox must be "0 0 24 24" (got "{view_box or "missing"}")')
    for attr in ("width", "height"):
        val = root.get(attr)
        if val is not None and val.strip() != "24":
            errors.append(f"{label}: icon {attr} must be 24 when present (got {val!r})")
    if root.get("fill") != "none":
        errors.append(f'{label}: icon root must declare fill="none"')
    if "currentColor" not in text:
        errors.append(f"{label}: icon must use currentColor")
    for name, value in COLOR_ATTR_RE.findall(text):
        if value.strip() not in ("none", "currentColor", "inherit"):
            errors.append(f"{label}: icon uses hardcoded color {name}={value!r}")
    # Hex/rgb colors are never allowed inside an icon, even in style attributes.
    body = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    if HARDCODED_COLOR_RE.search(body):
        errors.append(f"{label}: icon contains a hardcoded color literal")
    shape_tags = {"path", "circle", "ellipse", "rect", "line", "polyline", "polygon"}
    shapes = [el for el in root.iter() if local_tag(el.tag) in shape_tags]
    if not shapes:
        errors.append(f"{label}: icon contains no shapes")


def validate_svg(text: str, entry: dict, label: str, errors: list[str]) -> None:
    root = parse_xml_svg(text, label, errors)
    if root is None:
        return
    for attr in ("width", "height"):
        raw = root.get(attr)
        if raw is None:
            continue
        raw = raw.strip()
        if raw.endswith("px"):
            raw = raw[:-2]
        if re.fullmatch(r"\d+(?:\.\d+)?", raw) and isinstance(entry.get(attr), (int, float)):
            if abs(float(raw) - float(entry[attr])) > 1e-6:
                errors.append(
                    f"{label}: manifest {attr}={entry[attr]} does not match SVG {attr}={raw}"
                )
    shapes = [el for el in root.iter() if local_tag(el.tag) in {"path", "circle", "rect", "line", "polyline", "polygon", "ellipse"}]
    if not shapes:
        errors.append(f"{label}: SVG contains no drawable shapes")


def validate_png(data: bytes, entry: dict, label: str, errors: list[str]) -> tuple[int, int] | None:
    if not data.startswith(PNG_SIGNATURE):
        errors.append(f"{label}: invalid PNG signature")
        return None
    if len(data) < 33:
        errors.append(f"{label}: PNG is truncated")
        return None
    length, chunk_type = struct.unpack(">I4s", data[8:16])
    if chunk_type != b"IHDR" or length != 13:
        errors.append(f"{label}: PNG does not start with a valid IHDR chunk")
        return None
    width, height = struct.unpack(">II", data[16:24])
    if width <= 0 or height <= 0:
        errors.append(f"{label}: PNG has invalid dimensions {width}x{height}")
        return None
    if b"IEND" not in data[-32:]:
        errors.append(f"{label}: PNG is missing an IEND chunk")
    for attr, actual in (("width", width), ("height", height)):
        expected = entry.get(attr)
        if isinstance(expected, (int, float)) and int(expected) != actual:
            errors.append(f"{label}: manifest {attr}={expected} does not match PNG {actual}")
    return width, height


def validate_wav(path: Path, entry: dict, label: str, errors: list[str]) -> tuple[float, float] | None:
    try:
        with wave.open(str(path), "rb") as wav:
            channels = wav.getnchannels()
            sample_width = wav.getsampwidth()
            sample_rate = wav.getframerate()
            frames = wav.getnframes()
            compression = wav.getcomptype()
            raw = wav.readframes(frames)
    except (wave.Error, EOFError, OSError) as exc:
        errors.append(f"{label}: not a readable PCM WAV ({exc})")
        return None
    if compression != "NONE":
        errors.append(f"{label}: WAV must be uncompressed PCM (got {compression})")
    if channels != 1:
        errors.append(f"{label}: WAV must be mono (got {channels} channels)")
    if sample_width != 2:
        errors.append(f"{label}: WAV must be 16-bit (got {sample_width * 8}-bit)")
    if sample_rate not in (44100, 48000):
        errors.append(f"{label}: WAV sample rate must be 44100 or 48000 (got {sample_rate})")
    if frames <= 0 or len(raw) < frames * channels * sample_width:
        errors.append(f"{label}: WAV contains no audio frames")
        return None
    duration = frames / float(sample_rate)
    if not (SFX_MIN_DURATION_S <= duration <= SFX_MAX_DURATION_S):
        errors.append(
            f"{label}: duration {duration * 1000:.1f} ms outside 80-700 ms range"
        )
    samples = array.array("h")
    samples.frombytes(raw[: frames * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    peak = max((abs(v) for v in samples), default=0)
    if peak == 0:
        errors.append(f"{label}: WAV is silent")
        peak_dbfs = -math.inf
    else:
        peak_dbfs = 20.0 * math.log10(peak / 32768.0)
        if not (SFX_PEAK_TARGET_DB - SFX_PEAK_TOLERANCE_DB <= peak_dbfs <= SFX_PEAK_TARGET_DB + SFX_PEAK_TOLERANCE_DB):
            errors.append(
                f"{label}: peak {peak_dbfs:.2f} dBFS is not near {SFX_PEAK_TARGET_DB:.1f} dBFS"
            )
    # Cross-check optional manifest metadata when present.
    expected_ms = entry.get("duration_ms")
    if isinstance(expected_ms, (int, float)) and abs(duration * 1000.0 - expected_ms) > 5.0:
        errors.append(f"{label}: manifest duration_ms={expected_ms} does not match WAV {duration * 1000:.1f}")
    if "sample_rate" in entry and entry["sample_rate"] != sample_rate:
        errors.append(f"{label}: manifest sample_rate={entry['sample_rate']} does not match WAV {sample_rate}")
    if "channels" in entry and entry["channels"] != channels:
        errors.append(f"{label}: manifest channels={entry['channels']} does not match WAV {channels}")
    if "bit_depth" in entry and entry["bit_depth"] != sample_width * 8:
        errors.append(f"{label}: manifest bit_depth={entry['bit_depth']} does not match WAV {sample_width * 8}")
    expected_peak = entry.get("peak_dbfs")
    if isinstance(expected_peak, (int, float)) and peak > 0 and abs(peak_dbfs - expected_peak) > 0.25:
        errors.append(f"{label}: manifest peak_dbfs={expected_peak} does not match WAV {peak_dbfs:.2f}")
    return duration, peak_dbfs


def check_library(root: Path) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    summary = {
        "ok": False,
        "root": str(root),
        "version": None,
        "assets": 0,
        "counts": {},
        "bytes": {},
        "files": 0,
        "license_files": [],
        "errors": errors,
        "warnings": warnings,
        "details": {},
    }

    manifest_path = root / "manifest.json"
    if not root.is_dir():
        errors.append(f"asset root does not exist: {root}")
        return summary
    if not manifest_path.is_file():
        errors.append(f"missing manifest: {manifest_path}")
        return summary
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"manifest.json is not valid JSON: {exc}")
        return summary
    if not isinstance(manifest, dict):
        errors.append("manifest.json root must be an object")
        return summary

    version = manifest.get("version")
    if not isinstance(version, str) or not version.strip():
        errors.append("manifest.version must be a non-empty string")
    else:
        summary["version"] = version.strip()

    assets = manifest.get("assets")
    if not isinstance(assets, list) or not assets:
        errors.append("manifest.assets must be a non-empty array")
        return summary

    # Validate families block (license files referenced at manifest level).
    families = manifest.get("families", {})
    if families is not None and not isinstance(families, dict):
        errors.append("manifest.families must be an object when present")
        families = {}
    referenced_license_files: set[str] = set()
    for fam_name, fam in (families or {}).items():
        if not isinstance(fam, dict):
            errors.append(f"families.{fam_name} must be an object")
            continue
        lf = fam.get("license_file")
        if lf is not None:
            if not isinstance(lf, str) or not is_safe_relpath(lf) or not lf.startswith("licenses/"):
                errors.append(f"families.{fam_name}.license_file must be a relative path under licenses/")
            else:
                referenced_license_files.add(lf)

    ids: dict[str, int] = {}
    paths: dict[str, int] = {}
    listed_paths: set[str] = set()
    kind_counts: Counter[str] = Counter()
    kind_bytes: dict[str, int] = defaultdict(int)
    seen_files_count = 0

    for idx, entry in enumerate(assets):
        loc = f"assets[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{loc}: entry must be an object")
            continue
        asset_id = entry.get("id")
        if isinstance(asset_id, str) and asset_id:
            loc = f"assets[{idx}] ({asset_id})"
            if asset_id in ids:
                errors.append(f"{loc}: duplicate id (first seen at assets[{ids[asset_id]}])")
            else:
                ids[asset_id] = idx
        for field in REQUIRED_STR_FIELDS:
            value = entry.get(field)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{loc}: missing or empty required field '{field}'")
        for field in REQUIRED_LIST_FIELDS:
            value = entry.get(field)
            if not isinstance(value, list) or not value:
                errors.append(f"{loc}: '{field}' must be a non-empty array of strings")
            elif any(not isinstance(item, str) or not item.strip() for item in value):
                errors.append(f"{loc}: '{field}' must contain only non-empty strings")

        kind = entry.get("kind")
        if kind not in KINDS:
            errors.append(f"{loc}: kind must be one of {', '.join(KINDS)} (got {kind!r})")
            continue

        if isinstance(asset_id, str) and asset_id:
            if not ID_RE.match(asset_id):
                errors.append(f"{loc}: id must match '<kind>.<snake_case>' (lowercase letters, digits, underscores)")
            elif not asset_id.startswith(kind + "."):
                errors.append(f"{loc}: id prefix must match kind '{kind}'")
            elif asset_id.split(".", 1)[1] != PurePosixPath(str(entry.get("path", ""))).stem:
                errors.append(f"{loc}: id suffix must match the asset filename stem")

        rel_path = entry.get("path")
        if not isinstance(rel_path, str) or not rel_path.strip():
            continue
        if not is_safe_relpath(rel_path):
            errors.append(f"{loc}: path must be a clean relative POSIX path (got {rel_path!r})")
            continue
        expected_prefix = KIND_DIRS[kind] + "/"
        if not rel_path.startswith(expected_prefix):
            errors.append(f"{loc}: path must live under {expected_prefix} (got {rel_path})")
        if rel_path in paths:
            errors.append(f"{loc}: duplicate path {rel_path} (first seen at assets[{paths[rel_path]}])")
        else:
            paths[rel_path] = idx
        listed_paths.add(rel_path)

        ext = PurePosixPath(rel_path).suffix.lower()
        if ext not in ALLOWED_EXT[kind]:
            errors.append(f"{loc}: extension {ext or '(none)'} not allowed for kind {kind}")

        target = root / rel_path
        try:
            resolved = target.resolve()
            resolved.relative_to(root.resolve())
        except (OSError, ValueError):
            errors.append(f"{loc}: path escapes the asset root: {rel_path}")
            continue
        if not target.is_file():
            errors.append(f"{loc}: file listed in manifest does not exist: {rel_path}")
            continue
        size = target.stat().st_size
        if size <= 0:
            errors.append(f"{loc}: file is empty: {rel_path}")
            continue
        seen_files_count += 1
        kind_counts[kind] += 1
        kind_bytes[kind] += size

        # License checks.
        license_value = entry.get("license")
        if isinstance(license_value, str) and license_value.strip():
            is_original = license_value.strip().lower() in ORIGINAL_LICENSES
            license_file = entry.get("license_file")
            if license_file is not None:
                if not isinstance(license_file, str) or not is_safe_relpath(license_file) or not license_file.startswith("licenses/"):
                    errors.append(f"{loc}: license_file must be a relative path under licenses/ (got {license_file!r})")
                else:
                    referenced_license_files.add(license_file)
                    lic_target = root / license_file
                    try:
                        (root / license_file).resolve().relative_to((root / "licenses").resolve())
                    except (OSError, ValueError):
                        errors.append(f"{loc}: license_file escapes licenses/: {license_file}")
                        lic_target = None
                    if lic_target is not None:
                        if not lic_target.is_file():
                            errors.append(f"{loc}: license file does not exist: {license_file}")
                        elif lic_target.stat().st_size <= 0:
                            errors.append(f"{loc}: license file is empty: {license_file}")
            elif not is_original:
                errors.append(f"{loc}: non-original license '{license_value}' requires a license_file under licenses/")

        # Format-specific checks.
        try:
            if ext == ".svg":
                text = target.read_text(encoding="utf-8")
                if kind == "icon":
                    validate_icon_svg(text, entry, f"{rel_path}", errors)
                else:
                    validate_svg(text, entry, f"{rel_path}", errors)
            elif ext == ".png":
                data = target.read_bytes()
                dims = validate_png(data, entry, rel_path, errors)
                if dims:
                    summary["details"][asset_id if isinstance(asset_id, str) else rel_path] = {
                        "width": dims[0],
                        "height": dims[1],
                        "bytes": size,
                    }
            elif ext == ".wav":
                stats = validate_wav(target, entry, rel_path, errors)
                if stats:
                    summary["details"][asset_id if isinstance(asset_id, str) else rel_path] = {
                        "duration_s": round(stats[0], 4),
                        "peak_dbfs": round(stats[1], 2),
                        "bytes": size,
                    }
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"{loc}: could not read {rel_path} ({exc})")

    # Every file in the asset kind directories must be listed in the manifest.
    disk_files = 0
    for kind in KINDS:
        kind_dir = root / KIND_DIRS[kind]
        if not kind_dir.is_dir():
            errors.append(f"missing asset directory: {KIND_DIRS[kind]}/")
            continue
        for file_path in sorted(kind_dir.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(root).as_posix()
            if any(part.startswith(".") for part in PurePosixPath(rel).parts):
                continue  # ignore .DS_Store etc.
            disk_files += 1
            if rel not in listed_paths:
                errors.append(f"unlisted asset file (not in manifest): {rel}")

    # License directory sanity: referenced files must exist and be inside licenses/.
    license_dir = root / "licenses"
    if referenced_license_files and not license_dir.is_dir():
        errors.append("licenses/ directory is missing but non-original assets reference license files")
    actual_license_files = []
    if license_dir.is_dir():
        actual_license_files = sorted(
            p.relative_to(root).as_posix()
            for p in license_dir.rglob("*")
            if p.is_file() and not p.name.startswith(".") and p.stat().st_size > 0
        )
    if not referenced_license_files:
        has_non_original = any(
            isinstance(a, dict) and isinstance(a.get("license"), str) and a["license"].strip().lower() not in ORIGINAL_LICENSES
            for a in assets
        )
        if has_non_original:
            errors.append("non-original assets exist but no license_file is referenced")
    for lf in sorted(referenced_license_files):
        if not (root / lf).is_file():
            # Already reported per-asset if referenced there; make sure it is always reported.
            if not any(lf in e for e in errors):
                errors.append(f"referenced license file does not exist: {lf}")

    summary.update(
        {
            "ok": not errors,
            "assets": len(assets),
            "counts": {k: kind_counts.get(k, 0) for k in KINDS},
            "bytes": {k: kind_bytes.get(k, 0) for k in KINDS},
            "files": disk_files,
            "license_files": [lf for lf in actual_license_files if lf in referenced_license_files],
            "total_bytes": sum(kind_bytes.values()),
        }
    )
    if len(assets) != seen_files_count:
        errors.append(f"manifest lists {len(assets)} assets but only {seen_files_count} valid files were checked")
        summary["ok"] = False
    return summary


def print_human(summary: dict) -> None:
    print(f"Motion Asset Library: {summary['root']}")
    if summary.get("version"):
        print(f"Manifest version: {summary['version']}")
    counts = summary.get("counts") or {}
    sizes = summary.get("bytes") or {}
    if counts:
        for kind in KINDS:
            print(
                f"  {kind:8s} {counts.get(kind, 0):3d} assets  {human_size(sizes.get(kind, 0))}"
            )
        total_count = sum(counts.values())
        total_size = sum(sizes.values())
        print(f"  {'total':8s} {total_count:3d} assets  {human_size(total_size)}")
    print(
        f"Files on disk in asset dirs: {summary.get('files', 0)} | "
        f"Manifest entries: {summary.get('assets', 0)} | "
        f"License files in use: {len(summary.get('license_files', []))}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="path to the motion asset root (default: assets/motion)")
    parser.add_argument("--json", action="store_true", help="emit a machine-readable JSON summary instead of human output")
    args = parser.parse_args(argv)
    root = args.root if args.root.is_absolute() else (Path.cwd() / args.root)
    summary = check_library(root)

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print_human(summary)
        for warning in summary["warnings"]:
            print(f"WARN: {warning}")
        if summary["errors"]:
            print("", file=sys.stderr)
            for error in summary["errors"]:
                print(f"ERROR: {error}", file=sys.stderr)
            print(f"\nFAILED: {len(summary['errors'])} error(s) in Motion Asset Library", file=sys.stderr)
        else:
            print("OK: Motion Asset Library is valid.")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
