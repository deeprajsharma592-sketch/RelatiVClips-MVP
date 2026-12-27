"""Graphics catalog parity for submit-time validation — stdlib only.

The closed graphics catalog is authored **once**, in the renderer
(`remotion-renderer/src/graphics/`), and snapshotted to
`frontend-next/src/lib/edit-graphics/catalog.json` by
`remotion-renderer/scripts/catalog-json.mjs`. This module is the Python side of
that contract:

- load the snapshot and refuse a malformed one (`load_catalog`);
- resolve a `spec_id` to its class and spec, with a hard error that names the
  valid ids when it does not exist (`resolve_spec`);
- answer "may this graphic be used for this shot?" (`validate_graphic_choice`)
  so a mouth-box violation or a backdrop with no matte fails at **submit** time,
  not after the GPU has burned minutes.

Charter: `docs/EDIT-PIVOT.md` §3.1 (layer law) and §4.1 (hard gates).

The two classes are not interchangeable:

| Class    | Where it renders             | Needs matte | Mouth-box rule          |
|----------|------------------------------|-------------|-------------------------|
| backdrop | above source, below cutout   | yes         | exempt (matte restores) |
| overlay  | above person, below captions | no          | hard fail               |

Geometry is normalised to the canvas, origin top-left, exactly like
`CanvasRect` in `remotion-renderer/src/graphics/types.ts`. Every rect helper
here mirrors the TypeScript one it names; when the TS formula changes, this file
changes in the same commit.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

__all__ = [
    "BACKDROP_KIND",
    "CLASS_KINDS",
    "CatalogSnapshotInvalid",
    "GraphicsCatalogError",
    "ID_PATTERN",
    "MOUTH_BOX_RATIO",
    "OVERLAY_KIND",
    "SCHEMA_VERSION",
    "SNAPSHOT_PATH",
    "UnknownGraphic",
    "catalog_entries",
    "inflate_rect",
    "load_catalog",
    "matte_covering",
    "mouth_box_for_face",
    "placement_box",
    "rect_contains",
    "rects_overlap",
    "resolve_spec",
    "spec_class",
    "spec_ids",
    "validate_graphic_choice",
    "validate_snapshot",
]

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

SCHEMA_VERSION = 1

OVERLAY_KIND = "overlay"
BACKDROP_KIND = "backdrop"
CLASS_KINDS = (OVERLAY_KIND, BACKDROP_KIND)

#: Same id grammar as `SceneNode.id` in `schemas/edit.py` and the TS catalog.
ID_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")

#: Where the mouth sits inside a tracked face, mirroring `resolve.ts`.
MOUTH_BOX_RATIO = {"x0": 0.27, "y0": 0.60, "x1": 0.73, "y1": 0.84}

EPS = 1e-6

#: The snapshot the renderer writes. `parents[2]` is the repository root.
SNAPSHOT_PATH = (
    Path(__file__).resolve().parents[2]
    / "frontend-next"
    / "src"
    / "lib"
    / "edit-graphics"
    / "catalog.json"
)

Rect = tuple[float, float, float, float]


class GraphicsCatalogError(RuntimeError):
    """Base class for catalog problems raised at submit time."""


class CatalogSnapshotInvalid(GraphicsCatalogError):
    """The JSON snapshot is missing, unreadable, or contradicts the contract."""


class UnknownGraphic(GraphicsCatalogError):
    """A `spec_id` is not in the closed catalog. The message lists valid ids."""


# --------------------------------------------------------------------------- #
# Geometry (mirrors resolve.ts)
# --------------------------------------------------------------------------- #


def _as_rect(value: Any, name: str) -> Rect:
    """Coerce a mapping or 4-sequence into `(x, y, w, h)` normalised to 0..1.

    Raises `ValueError` on anything that is not four finite numbers, so callers
    can turn a bad detector output into a rejection instead of a traceback.
    """
    if isinstance(value, Mapping):
        try:
            raw = (value["x"], value["y"], value["w"], value["h"])
        except KeyError as exc:  # pragma: no cover - message only
            raise ValueError(f"{name} is missing {exc.args[0]!r}") from exc
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        if len(value) != 4:
            raise ValueError(f"{name} must have exactly four numbers")
        raw = tuple(value)  # type: ignore[assignment]
    else:
        raise ValueError(f"{name} must be a mapping or a 4-sequence")

    numbers: list[float] = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError(f"{name} must contain numbers")
        number = float(item)
        if not math.isfinite(number):
            raise ValueError(f"{name} must contain finite numbers")
        numbers.append(number)

    x, y, w, h = numbers
    if w < 0 or h < 0:
        raise ValueError(f"{name} must have a non-negative width and height")
    return (x, y, w, h)


def rects_overlap(a: Rect, b: Rect) -> bool:
    """True when two boxes share interior area (touching edges do not count)."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return (
        ax < bx + bw - EPS
        and bx < ax + aw - EPS
        and ay < by + bh - EPS
        and by < ay + ah - EPS
    )


def rect_contains(outer: Rect, inner: Rect) -> bool:
    """True when `inner` sits inside `outer` (shared edges allowed)."""
    ox, oy, ow, oh = outer
    ix, iy, iw, ih = inner
    return (
        ix >= ox - EPS
        and iy >= oy - EPS
        and ix + iw <= ox + ow + EPS
        and iy + ih <= oy + oh + EPS
    )


def inflate_rect(rect: Rect, by: float) -> Rect:
    """Grow a box by an absolute amount on every side."""
    x, y, w, h = rect
    return (x - by, y - by, w + by * 2, h + by * 2)


def mouth_box_for_face(face_box: Rect) -> Rect:
    """Derive the mouth box from a face box, exactly as `resolve.ts` does."""
    x, y, w, h = face_box
    ratio = MOUTH_BOX_RATIO
    return (
        x + w * ratio["x0"],
        y + h * ratio["y0"],
        w * (ratio["x1"] - ratio["x0"]),
        h * (ratio["y1"] - ratio["y0"]),
    )


def placement_box(placement: Mapping[str, Any], anchor: str, safe_area: Rect) -> Rect:
    """The box an overlay would draw at `anchor` (mirrors `placementBox`)."""
    sx, sy, sw, sh = safe_area
    inset = (float(placement["edgeInsetPct"]) / 100.0) * sh
    height = (float(placement["heightPct"]) / 100.0) * sh
    width = min((float(placement["maxWidthPct"]) / 100.0) * sw, sw)

    align = placement["align"]
    if align == "left":
        x = sx
    elif align == "right":
        x = sx + sw - width
    else:
        x = sx + (sw - width) / 2.0

    if anchor == "top":
        y = sy + inset
    elif anchor == "bottom":
        y = sy + sh - inset - height
    else:
        y = sy + (sh - height) / 2.0

    return (x, y, width, height)


# --------------------------------------------------------------------------- #
# Snapshot loading
# --------------------------------------------------------------------------- #


def validate_snapshot(data: Any) -> list[str]:
    """Every problem with a snapshot payload; empty means it is usable."""
    if not isinstance(data, dict):
        return ["snapshot is not an object"]

    issues: list[str] = []
    if data.get("schema") != SCHEMA_VERSION:
        issues.append(f"schema must be {SCHEMA_VERSION}")

    classes = data.get("classes")
    if not isinstance(classes, dict):
        return issues + ["classes must be an object"]

    missing = [kind for kind in CLASS_KINDS if kind not in classes]
    extra = [kind for kind in classes if kind not in CLASS_KINDS]
    if missing:
        issues.append(f"classes is missing {', '.join(missing)}")
    if extra:
        issues.append(f"classes has unknown kinds: {', '.join(sorted(extra))}")

    all_ids: list[str] = []
    for kind in CLASS_KINDS:
        block = classes.get(kind)
        if not isinstance(block, dict):
            issues.append(f"classes.{kind} must be an object")
            continue

        ids = block.get("ids")
        specs = block.get("specs")
        count = block.get("count")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            issues.append(f"classes.{kind}.ids must be a list of strings")
            continue
        if not isinstance(specs, dict):
            issues.append(f"classes.{kind}.specs must be an object")
            continue
        if count != len(ids):
            issues.append(f"classes.{kind}.count must equal len(ids)")
        if list(ids) != sorted(ids):
            issues.append(f"classes.{kind}.ids must be sorted")
        if len(set(ids)) != len(ids):
            issues.append(f"classes.{kind}.ids must be unique")

        for spec_id in ids:
            all_ids.append(spec_id)
            if not ID_PATTERN.match(spec_id):
                issues.append(f"classes.{kind}: id {spec_id!r} breaks the id grammar")
            spec = specs.get(spec_id)
            if not isinstance(spec, dict):
                issues.append(f"classes.{kind}: {spec_id} has no spec")
                continue
            if spec.get("id") != spec_id:
                issues.append(f"classes.{kind}: {spec_id} spec.id does not match")
            if spec.get("kind") != kind:
                issues.append(f"classes.{kind}: {spec_id} spec.kind is not {kind!r}")
            if kind == BACKDROP_KIND and spec.get("requiresMatte") is not True:
                issues.append(
                    f"classes.backdrop: {spec_id} must declare requiresMatte: true"
                )
            if kind == OVERLAY_KIND:
                if not isinstance(spec.get("placement"), dict):
                    issues.append(f"classes.overlay: {spec_id} has no placement")

    declared = data.get("ids")
    if not isinstance(declared, list):
        issues.append("ids must be a list")
    elif declared != sorted(all_ids):
        issues.append("ids must list every spec id, sorted")

    duplicates = sorted({i for i in all_ids if all_ids.count(i) > 1})
    for spec_id in duplicates:
        issues.append(f"{spec_id} appears in more than one class")

    return issues


def load_catalog(path: str | Path | None = None) -> dict[str, Any]:
    """Load and validate the snapshot. Raises `CatalogSnapshotInvalid`."""
    source = Path(path) if path is not None else SNAPSHOT_PATH
    try:
        raw = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise CatalogSnapshotInvalid(f"cannot read graphics catalog snapshot: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CatalogSnapshotInvalid(
            f"graphics catalog snapshot is not valid JSON: {exc}"
        ) from exc

    issues = validate_snapshot(data)
    if issues:
        listed = "\n  ".join(issues)
        raise CatalogSnapshotInvalid(
            f"graphics catalog snapshot failed validation ({len(issues)} issue(s)):\n  {listed}"
        )
    return data


def catalog_entries(snapshot: Mapping[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """`spec_id -> {"kind": ..., "spec": ...}` for both classes."""
    data = snapshot if snapshot is not None else load_catalog()
    entries: dict[str, dict[str, Any]] = {}
    classes = data["classes"]
    for kind in CLASS_KINDS:
        for spec_id, spec in classes[kind]["specs"].items():
            entries[spec_id] = {"kind": kind, "spec": spec}
    return entries


def spec_ids(snapshot: Mapping[str, Any] | None = None) -> list[str]:
    """Every valid id, sorted."""
    data = snapshot if snapshot is not None else load_catalog()
    return list(data["ids"])


def resolve_spec(
    spec_id: str, snapshot: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Resolve one id to its class and spec.

    An unknown id is a hard error: the message names the valid ids, because a
    picker bug is worth failing loudly at submit time.
    """
    data = snapshot if snapshot is not None else load_catalog()
    entries = catalog_entries(data)
    entry = entries.get(spec_id)
    if entry is None:
        valid = ", ".join(data["ids"])
        raise UnknownGraphic(
            f"unknown graphic spec_id {spec_id!r}; valid ids: {valid}"
        )
    return entry


def spec_class(spec_id: str, snapshot: Mapping[str, Any] | None = None) -> str:
    """`"overlay"` or `"backdrop"` for a valid id."""
    return resolve_spec(spec_id, snapshot)["kind"]


# --------------------------------------------------------------------------- #
# Submit-time choice
# --------------------------------------------------------------------------- #


def _matte_value(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, Mapping):
        return item.get(key, default)
    return getattr(item, key, default)


def _matte_entries(source: Any) -> Sequence[Any]:
    """Return raw matte ranges from a document, model, mapping or sequence."""
    if isinstance(source, Mapping):
        raw = source.get("matte_ranges")
    elif isinstance(source, (list, tuple)):
        raw = source
    else:
        raw = getattr(source, "matte_ranges", None)
    return raw if isinstance(raw, (list, tuple)) else ()


def _finite_seconds(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def matte_covering(doc: Any, t0: Any, t1: Any) -> bool:
    """Does an accepted, enabled matte cover the whole span ``[t0, t1]``?

    Mirrors the contract in docs/EDIT-PIVOT.md §3.3. A range counts only when
    ``enabled`` is literally true and ``qc.accepted`` is literally true; a
    boolean-ish string or number cannot approve a matte. Ranges may be
    contiguous: their union must cover every instant of ``[t0, t1]`` with no
    gap. Fail closed on malformed inputs. ``doc`` can be an edit document
    mapping, a model with ``matte_ranges``, or a raw range sequence.
    """
    start_span = _finite_seconds(t0)
    end_span = _finite_seconds(t1)
    if start_span is None or end_span is None or end_span <= start_span + EPS:
        return False
    intervals: list[tuple[float, float]] = []
    for item in _matte_entries(doc):
        if _matte_value(item, "enabled", True) is not True:
            continue
        qc = _matte_value(item, "qc", None)
        if qc is None or _matte_value(qc, "accepted", False) is not True:
            continue
        m0 = _finite_seconds(_matte_value(item, "t0", None))
        m1 = _finite_seconds(_matte_value(item, "t1", None))
        if m0 is None or m1 is None or m1 <= m0:
            continue
        clipped_0 = max(start_span, m0)
        clipped_1 = min(end_span, m1)
        if clipped_1 <= clipped_0 + EPS:
            continue
        intervals.append((clipped_0, clipped_1))
    if not intervals:
        return False
    intervals.sort()
    cursor = start_span
    for start, end in intervals:
        if start > cursor + EPS:
            return False
        if end > cursor:
            cursor = end
        if cursor >= end_span - EPS:
            return True
    return cursor >= end_span - EPS


def validate_graphic_choice(
    spec_id: str,
    kind: str,
    face_box: Any,
    safe_area: Any,
    mouth_box: Any,
    *,
    matte_accepted: bool | None = None,
    doc: Any = None,
    matte_ranges: Any = None,
    t0: Any = None,
    t1: Any = None,
) -> tuple[bool, str | None]:
    """May `spec_id` be used for this shot? `(ok, reason)`.

    `kind` is the caller's claim about the class; it must match the catalog, so a
    caller cannot relabel a backdrop to dodge the matte gate or an overlay to
    dodge the mouth-box gate.

    Boxes are normalised canvas rects: mappings with `x/y/w/h`, or `(x, y, w, h)`.

    Backdrops cover a whole span and require an accepted, enabled matte for
    every instant of it. Pass `doc` (or `matte_ranges`) with the shot's `t0`
    and `t1` to run the whole-span gate; a partial or gapped range is refused
    with `matte_required`.

    `matte_accepted` is the legacy proxy used by existing callers when no
    document/range list is supplied. It defaults to `None`, which infers the
    answer from `face_box` — a tracked face box is only ever passed when a
    matte for it was accepted. Pass `False` explicitly when a shot has a face
    but its matte range was disabled; the backdrop is then refused.
    """
    # Unknown ids raise (never silently return false): an invalid id is a bug in
    # the picker, not a property of this shot.
    entry = resolve_spec(spec_id)

    if kind not in CLASS_KINDS:
        return (False, "unknown_kind")
    if entry["kind"] != kind:
        return (False, "kind_mismatch")

    try:
        area = _as_rect(safe_area, "safe_area")
    except ValueError:
        return (False, "invalid_safe_area")
    if area[2] <= EPS or area[3] <= EPS:
        return (False, "degenerate_safe_area")

    try:
        face = _as_rect(face_box, "face_box") if face_box is not None else None
        mouth = _as_rect(mouth_box, "mouth_box") if mouth_box is not None else None
    except ValueError:
        return (False, "invalid_face_box" if face_box is not None else "invalid_mouth_box")

    spec = entry["spec"]

    if kind == BACKDROP_KIND:
        # §3.1: a backdrop requires an accepted matte range. No matte, no plate.
        # §3.3: when the document/ranges are supplied, the accepted matte must
        # cover the whole [t0, t1] span; no proxy can waive a gap.
        if doc is not None or matte_ranges is not None:
            source = matte_ranges if matte_ranges is not None else doc
            if matte_accepted is False or not matte_covering(source, t0, t1):
                return (False, "matte_required")
        else:
            matte = face is not None if matte_accepted is None else matte_accepted
            if not matte:
                return (False, "matte_required")
        return _validate_backdrop(spec, face, area)

    return _validate_overlay(spec, face, area, mouth)


def _validate_overlay(
    spec: Mapping[str, Any],
    face: Rect | None,
    area: Rect,
    mouth: Rect | None,
) -> tuple[bool, str | None]:
    """Mirror of `validatePlacement`: probe the anchor, then the alternates."""
    placement = spec["placement"]
    if mouth is None and face is not None:
        mouth = mouth_box_for_face(face)

    clearance = float(placement["faceClearancePct"]) / 100.0
    padded = inflate_rect(mouth, clearance) if mouth is not None else None

    anchors = [placement["anchor"], *placement.get("alternates", [])]
    first_reason: str | None = None

    for anchor in anchors:
        box = placement_box(placement, anchor, area)
        reason: str | None = None
        if not rect_contains(area, box):
            reason = "outside_safe_area"
        elif padded is not None and rects_overlap(padded, box):
            reason = "overlaps_mouth_box"

        if reason is None:
            return (True, None)
        if first_reason is None:
            first_reason = reason

    return (False, first_reason or "outside_safe_area")


def _validate_backdrop(
    spec: Mapping[str, Any],
    face: Rect | None,
    area: Rect,
) -> tuple[bool, str | None]:
    """Backdrops ignore the mouth box; copy must clear the tracked face instead.

    The mouth-box exemption is deliberate (§3.1): the cutout restores the face,
    so a plate under the mouth is invisible. What *is* visible is the plate's
    copy, which is authored in negative space and can still be hit by a real
    framing — that is the check that survives here. Edge contrast against the
    matte boundary is a frame-time measurement (`checkEdgeContrast` in
    `backdrops.ts`), not a submit-time one.
    """
    if spec.get("requiresMatte") is not True:  # defensive; the loader checks it
        return (False, "matte_required")

    for zone in spec.get("copyZones", []):
        try:
            rect = _as_rect(zone["rect"], f"copyZones.{zone['id']}")
        except ValueError:
            return (False, "invalid_copy_zone")
        if not rect_contains(area, rect):
            return (False, "copy_outside_safe_area")
        if face is not None and rects_overlap(face, rect):
            return (False, "copy_overlaps_face")

    return (True, None)
