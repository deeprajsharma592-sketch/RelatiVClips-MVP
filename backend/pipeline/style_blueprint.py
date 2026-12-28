"""STYLE_BLUEPRINT: explicit creator style memory and accessibility presets.

A blueprint is the creator's *explicit* style contract for future edits:

* the approved Look tokens (palette, typography, motion, grade, ...);
* graphic density (0..1) for Pass 2 direction;
* explicit accepted/rejected catalog graphic decisions;
* the ``reduced_motion`` Look behaviour (shorter entrances, no camera punches);
* an independent ``mute_decorative_sfx`` switch.

It is deliberately separate from the inferred ``edit_taste_rules`` table. A
single rejected cue or a one-off correction in one clip must never become a
durable creator preference. ``record_decision(..., explicit=False)`` is a
no-op on the blueprint, and ``blueprint_from_document`` reads only the
explicitly saved blueprint key — never ``edit_taste_rules`` or ad-hoc run
rejections.

All helpers are pure except ``load_blueprint`` / ``save_blueprint`` which
read/write one JSON file. Documents are never mutated in place.
"""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Literal, Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_TYPE = "STYLE_BLUEPRINT"
SCHEMA_VERSION = "1.0.0"
STYLE_BLUEPRINT_KEY = "style_blueprint"
LOOK_PRESETS: tuple[str, ...] = ("original", "quiet", "illustrated", "reduced_motion")

REDUCED_MOTION_PRESET = "reduced_motion"
REDUCED_MOTION_ENTRANCE_SCALE = 0.5
MIN_GRAPHICS_IN_MS = 80
MIN_GRAPHICS_OUT_MS = 60
MIN_CAPTION_IN_DUR = 0.06
MIN_TEXT_BEHIND_IN_DUR = 0.08
MIN_TEXT_BEHIND_EXIT_DUR = 0.06

#: Style-override keys that carry a one-off run decision, never blueprint state.
ONE_OFF_OVERRIDE_KEYS: tuple[str, ...] = ("one_off_rejections",)
#: Inferred rule storage stays outside STYLE_BLUEPRINT.
INFERRED_TASTE_KEYS: tuple[str, ...] = ("edit_taste_rules", "taste_rules")

_GRAPHIC_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class StyleBlueprintError(ValueError):
    """Raised when a blueprint file or payload cannot be read or validated."""


class StyleBlueprint(BaseModel):
    """Strict schema for a creator's explicitly saved style blueprint."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    schema_type: Literal["STYLE_BLUEPRINT"] = SCHEMA_TYPE
    version: str = Field(default=SCHEMA_VERSION, min_length=1, max_length=32)
    look: dict[str, Any] = Field(
        default_factory=dict,
        description="Explicit creator Look tokens merged into meta.style_overrides.",
    )
    look_preset: Literal["original", "quiet", "illustrated", "reduced_motion"] = "original"
    density: float = Field(default=1.0, ge=0.0, le=1.0)
    accepted_graphics: list[str] = Field(default_factory=list, max_length=64)
    rejected_graphics: list[str] = Field(default_factory=list, max_length=64)
    reduced_motion: bool = False
    mute_decorative_sfx: bool = False

    @field_validator("density", mode="before")
    @classmethod
    def _density_not_bool(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("density must be a number between 0 and 1")
        return value

    @field_validator("accepted_graphics", "rejected_graphics")
    @classmethod
    def _clean_graphic_ids(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in values:
            item = str(raw).strip()
            if not item:
                continue
            if not _GRAPHIC_ID_RE.match(item):
                raise ValueError(f"invalid graphic spec id {item!r}")
            if item not in seen:
                seen.add(item)
                cleaned.append(item)
        return sorted(cleaned)

    @model_validator(mode="after")
    def _sync_preset_and_decisions(self) -> "StyleBlueprint":
        overlap = sorted(set(self.accepted_graphics) & set(self.rejected_graphics))
        if overlap:
            raise ValueError(
                "a graphic cannot be both accepted and rejected: " + ", ".join(overlap)
            )
        if self.look_preset == REDUCED_MOTION_PRESET and not self.reduced_motion:
            # Bypass validate_assignment to avoid re-entering the validator.
            object.__setattr__(self, "reduced_motion", True)
        return self

    @property
    def is_reduced_motion(self) -> bool:
        return bool(self.reduced_motion or self.look_preset == REDUCED_MOTION_PRESET)

    def to_json(self) -> str:
        return json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


# --------------------------------------------------------------------------- #
# Coercion / load / save
# --------------------------------------------------------------------------- #


def coerce_blueprint(value: "StyleBlueprint | Mapping[str, Any] | str") -> StyleBlueprint:
    """Return a fresh validated blueprint from a model, mapping or JSON text."""
    if isinstance(value, StyleBlueprint):
        return value.model_copy(deep=True)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise StyleBlueprintError(f"blueprint is not valid JSON: {exc}") from exc
        if not isinstance(parsed, Mapping):
            raise StyleBlueprintError("blueprint JSON must be an object")
        value = parsed
    if isinstance(value, Mapping):
        return StyleBlueprint.model_validate(dict(value))
    raise TypeError("blueprint must be a StyleBlueprint, mapping or JSON string")


def _default_root() -> Path:
    try:
        from ..utils.config import TEMP_DIR

        root = Path(TEMP_DIR) / "style_blueprints"
    except Exception:  # pragma: no cover - config import fallback
        root = Path.home() / ".relativ" / "style_blueprints"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _creator_path(creator_id: str, root: Path | str | None = None) -> Path:
    cleaned = str(creator_id or "").strip()
    if not cleaned:
        raise StyleBlueprintError("creator_id is required")
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", cleaned)[:120]
    directory = Path(root) if root is not None else _default_root()
    return directory / f"{safe}.style_blueprint.json"


def load_blueprint(
    path: str | Path | None = None,
    *,
    creator_id: str | None = None,
    root: str | Path | None = None,
    default: StyleBlueprint | Mapping[str, Any] | None = None,
) -> StyleBlueprint:
    """Load a saved blueprint. A missing file returns ``default`` (or empty)."""
    target = Path(path) if path is not None else _creator_path(str(creator_id or ""), root)
    if not target.is_file():
        return coerce_blueprint(default) if default is not None else StyleBlueprint()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StyleBlueprintError(f"cannot read style blueprint {target}: {exc}") from exc
    return coerce_blueprint(raw)


def save_blueprint(
    blueprint: "StyleBlueprint | Mapping[str, Any]",
    *,
    path: str | Path | None = None,
    creator_id: str | None = None,
    root: str | Path | None = None,
) -> Path:
    """Write one validated blueprint to JSON atomically and return the path."""
    data = coerce_blueprint(blueprint)
    target = Path(path) if path is not None else _creator_path(str(creator_id or ""), root)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data.model_dump(mode="json"), indent=2, sort_keys=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload + "\n")
        os.replace(temp_name, target)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
    return target


# --------------------------------------------------------------------------- #
# Explicit decisions / merge
# --------------------------------------------------------------------------- #


def record_decision(
    blueprint: "StyleBlueprint | Mapping[str, Any]",
    spec_id: str,
    *,
    accept: bool,
    explicit: bool = True,
) -> StyleBlueprint:
    """Record an *explicit* creator graphic decision on a copy of the blueprint.

    A one-off rejection (``explicit=False``) returns an unchanged copy: a
    single rejected graphic in one clip must never become durable blueprint
    state. Use :func:`merge_blueprints` for explicit updates.
    """
    base = coerce_blueprint(blueprint)
    if explicit is not True:
        return base
    cleaned = str(spec_id or "").strip()
    if not cleaned or not _GRAPHIC_ID_RE.match(cleaned):
        raise StyleBlueprintError(f"invalid graphic spec id {spec_id!r}")
    accepted = list(base.accepted_graphics)
    rejected = list(base.rejected_graphics)
    if accept:
        if cleaned in rejected:
            rejected.remove(cleaned)
        if cleaned not in accepted:
            accepted.append(cleaned)
    else:
        if cleaned in accepted:
            accepted.remove(cleaned)
        if cleaned not in rejected:
            rejected.append(cleaned)
    return coerce_blueprint(
        {
            **base.model_dump(mode="json"),
            "accepted_graphics": sorted(accepted),
            "rejected_graphics": sorted(rejected),
        }
    )


def _deep_merge(base: Mapping[str, Any], update: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = copy.deepcopy(dict(base))
    for key, value in update.items():
        if isinstance(value, Mapping) and isinstance(out.get(key), Mapping):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def merge_blueprints(
    base: "StyleBlueprint | Mapping[str, Any]",
    update: "StyleBlueprint | Mapping[str, Any]",
) -> StyleBlueprint:
    """Merge an explicit update into a blueprint without touching inferred rules.

    Mapping updates may be partial (only the keys present are applied). Look
    tokens deep-merge. Graphic decisions are latest-wins: an explicit accept
    removes the spec from rejected and vice versa. One-off rejection keys and
    inferred taste-rule keys are ignored.
    """
    current = coerce_blueprint(base).model_dump(mode="json")
    if isinstance(update, StyleBlueprint):
        patch = update.model_dump(mode="json")
    elif isinstance(update, Mapping):
        patch = dict(update)
    else:
        raise TypeError("update must be a StyleBlueprint or mapping")

    for ignored in (*ONE_OFF_OVERRIDE_KEYS, *INFERRED_TASTE_KEYS):
        patch.pop(ignored, None)
    if "schema_type" in patch and patch["schema_type"] != SCHEMA_TYPE:
        raise StyleBlueprintError("merge update must be a STYLE_BLUEPRINT")

    for key in ("version", "look_preset", "density", "reduced_motion", "mute_decorative_sfx"):
        if key in patch and patch[key] is not None:
            current[key] = patch[key]

    if isinstance(patch.get("look"), Mapping):
        existing_look = current.get("look") if isinstance(current.get("look"), Mapping) else {}
        current["look"] = _deep_merge(existing_look, patch["look"])

    accepted = list(current.get("accepted_graphics") or [])
    rejected = list(current.get("rejected_graphics") or [])
    for spec_id in patch.get("accepted_graphics") or []:
        item = str(spec_id).strip()
        if not item:
            continue
        if item in rejected:
            rejected.remove(item)
        if item not in accepted:
            accepted.append(item)
    for spec_id in patch.get("rejected_graphics") or []:
        item = str(spec_id).strip()
        if not item:
            continue
        if item in accepted:
            accepted.remove(item)
        if item not in rejected:
            rejected.append(item)
    current["accepted_graphics"] = sorted(accepted)
    current["rejected_graphics"] = sorted(rejected)
    return StyleBlueprint.model_validate(current)


# --------------------------------------------------------------------------- #
# Document integration
# --------------------------------------------------------------------------- #


def blueprint_from_document(document: Mapping[str, Any] | Any) -> StyleBlueprint:
    """Return only the explicitly saved blueprint from a document.

    ``edit_taste_rules`` and per-run rejection lists are intentionally ignored:
    inferred preferences stay in their own store.
    """
    if hasattr(document, "model_dump"):
        document = document.model_dump(mode="json")
    if not isinstance(document, Mapping):
        return StyleBlueprint()
    meta = document.get("meta") if isinstance(document.get("meta"), Mapping) else {}
    overrides = meta.get("style_overrides") if isinstance(meta.get("style_overrides"), Mapping) else {}
    for container in (overrides, meta, document):
        if isinstance(container, Mapping) and STYLE_BLUEPRINT_KEY in container:
            raw = container[STYLE_BLUEPRINT_KEY]
            if isinstance(raw, Mapping):
                return coerce_blueprint(raw)
    return StyleBlueprint()


def _coerce_document(document: Any) -> tuple[dict[str, Any], type | None]:
    if isinstance(document, BaseModel):
        return document.model_dump(mode="python"), type(document)
    if isinstance(document, Mapping):
        return copy.deepcopy(dict(document)), None
    raise TypeError("document must be an edit document mapping or Pydantic model")


def _scale(value: Any, factor: float, *, minimum: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return max(minimum, round(float(value) * factor, 4))


def _shorten_motion(motion: Mapping[str, Any] | None) -> dict[str, Any]:
    out = dict(motion or {})
    if "in_ms" in out:
        scaled = _scale(out["in_ms"], REDUCED_MOTION_ENTRANCE_SCALE, minimum=MIN_GRAPHICS_IN_MS)
        if scaled is not None:
            out["in_ms"] = int(round(scaled))
    if "out_ms" in out:
        scaled = _scale(out["out_ms"], REDUCED_MOTION_ENTRANCE_SCALE, minimum=MIN_GRAPHICS_OUT_MS)
        if scaled is not None:
            out["out_ms"] = int(round(scaled))
    if "stagger_ms" in out:
        scaled = _scale(out["stagger_ms"], REDUCED_MOTION_ENTRANCE_SCALE, minimum=0.0)
        if scaled is not None:
            out["stagger_ms"] = int(round(scaled))
    return out


def _apply_reduced_motion(payload: dict[str, Any], overrides: dict[str, Any]) -> None:
    """Strip camera punches and shorten entrances in-place on a copied payload."""
    existing_motion = overrides.get("motion") if isinstance(overrides.get("motion"), Mapping) else {}
    already_reduced = existing_motion.get("reduced") is True
    overrides["motion"] = _deep_merge(
        existing_motion,
        {
            "reduced": True,
            "entrance_scale": REDUCED_MOTION_ENTRANCE_SCALE,
            "camera_punches": False,
        },
    )
    overrides["entrance_scale"] = REDUCED_MOTION_ENTRANCE_SCALE
    zoom = overrides.get("zoom") if isinstance(overrides.get("zoom"), Mapping) else {}
    overrides["zoom"] = {**zoom, "enabled": False}
    if already_reduced:
        # Applying the same Look twice must not keep halving durations.
        fx = payload.get("fx")
        if isinstance(fx, list):
            payload["fx"] = [
                item
                for item in fx
                if not (isinstance(item, Mapping) and str(item.get("type")) == "punch_zoom")
            ]
        return

    anim = overrides.get("anim") if isinstance(overrides.get("anim"), Mapping) else {}
    if "in_dur" in anim:
        scaled = _scale(anim["in_dur"], REDUCED_MOTION_ENTRANCE_SCALE, minimum=MIN_CAPTION_IN_DUR)
        if scaled is not None:
            anim = {**anim, "in_dur": scaled}
    if "stagger" in anim:
        scaled = _scale(anim["stagger"], REDUCED_MOTION_ENTRANCE_SCALE, minimum=0.0)
        if scaled is not None:
            anim = {**anim, "stagger": scaled}
    if anim:
        overrides["anim"] = anim

    text_behind = (
        overrides.get("text_behind") if isinstance(overrides.get("text_behind"), Mapping) else {}
    )
    if "in_dur" in text_behind:
        scaled = _scale(
            text_behind["in_dur"], REDUCED_MOTION_ENTRANCE_SCALE, minimum=MIN_TEXT_BEHIND_IN_DUR
        )
        if scaled is not None:
            text_behind = {**text_behind, "in_dur": scaled}
    if "exit_dur" in text_behind:
        scaled = _scale(
            text_behind["exit_dur"],
            REDUCED_MOTION_ENTRANCE_SCALE,
            minimum=MIN_TEXT_BEHIND_EXIT_DUR,
        )
        if scaled is not None:
            text_behind = {**text_behind, "exit_dur": scaled}
    if text_behind:
        overrides["text_behind"] = text_behind

    layout = overrides.get("layout") if isinstance(overrides.get("layout"), Mapping) else {}
    if "fade_dur" in layout:
        scaled = _scale(layout["fade_dur"], REDUCED_MOTION_ENTRANCE_SCALE, minimum=0.0)
        if scaled is not None:
            layout = {**layout, "fade_dur": scaled}
    if layout:
        overrides["layout"] = layout

    # Camera punches are removed from both V1 fx and any V2-alias field.
    fx = payload.get("fx")
    if isinstance(fx, list):
        payload["fx"] = [
            item
            for item in fx
            if not (isinstance(item, Mapping) and str(item.get("type")) == "punch_zoom")
        ]

    # Shorten catalog cue entrances and transitions.
    graphics = overrides.get("graphics")
    if isinstance(graphics, list):
        shortened: list[Any] = []
        for item in graphics:
            if isinstance(item, Mapping):
                cue = copy.deepcopy(dict(item))
                if isinstance(cue.get("motion"), Mapping):
                    cue["motion"] = _shorten_motion(cue["motion"])
                shortened.append(cue)
            else:
                shortened.append(item)
        overrides["graphics"] = shortened

    fps = payload.get("fps") if isinstance(payload.get("fps"), (int, float)) else 30
    min_transition = 1.0 / max(1.0, float(fps or 30))
    transitions = payload.get("transitions")
    if isinstance(transitions, list):
        for item in transitions:
            if isinstance(item, Mapping) and item.get("type") != "cut":
                dur = _scale(item.get("dur"), REDUCED_MOTION_ENTRANCE_SCALE, minimum=min_transition)
                if dur is not None:
                    item["dur"] = dur


def _mute_decorative_sfx(payload: dict[str, Any], overrides: dict[str, Any]) -> None:
    overrides["mute_decorative_sfx"] = True
    # V1 sfx are decorative audio stings; drop them from the render plan.
    if isinstance(payload.get("sfx"), list):
        payload["sfx"] = []
    # V2 audio cues: mute sfx only, keep music beds and voiceover.
    audio_cues = payload.get("audio_cues")
    if isinstance(audio_cues, list):
        payload["audio_cues"] = [
            item
            for item in audio_cues
            if not (isinstance(item, Mapping) and str(item.get("kind") or "") == "sfx")
        ]


def apply_blueprint(
    document: Mapping[str, Any] | Any,
    blueprint: "StyleBlueprint | Mapping[str, Any]",
    *,
    one_off_rejections: Sequence[str] = (),
) -> dict[str, Any] | Any:
    """Apply an explicit blueprint to a copy of an edit document.

    Explicit Look tokens merge into ``meta.style_overrides``; density is set as
    ``graphics_density`` for Pass 2; rejected catalog graphics are removed from
    ``meta.style_overrides.graphics``; reduced motion strips punch zooms and
    shortens entrances; ``mute_decorative_sfx`` drops decorative SFX cues.

    ``one_off_rejections`` are applied only to this returned document and are
    never written into the embedded blueprint, so a single rejected cue cannot
    leak into the creator's saved style.
    """
    bp = coerce_blueprint(blueprint)
    payload, model_cls = _coerce_document(document)
    meta = payload.get("meta")
    if not isinstance(meta, dict):
        meta = {}
        payload["meta"] = meta
    overrides = meta.get("style_overrides")
    if not isinstance(overrides, Mapping):
        overrides = {}
    overrides = copy.deepcopy(dict(overrides))

    if bp.look:
        overrides = _deep_merge(overrides, bp.look)
    overrides["graphics_density"] = float(bp.density)
    overrides["reduced_motion"] = bp.is_reduced_motion
    overrides["mute_decorative_sfx"] = bool(bp.mute_decorative_sfx)
    overrides["look_preset"] = bp.look_preset

    if bp.is_reduced_motion:
        _apply_reduced_motion(payload, overrides)
    if bp.mute_decorative_sfx:
        _mute_decorative_sfx(payload, overrides)

    rejected = set(bp.rejected_graphics) | {
        str(item).strip() for item in one_off_rejections if str(item).strip()
    }
    if rejected and isinstance(overrides.get("graphics"), list):
        overrides["graphics"] = [
            item
            for item in overrides["graphics"]
            if not (isinstance(item, Mapping) and str(item.get("spec_id") or "") in rejected)
        ]

    # Store only the explicit blueprint in the document; one-off run choices
    # stay outside it.
    overrides[STYLE_BLUEPRINT_KEY] = bp.model_dump(mode="json")
    meta["style_overrides"] = overrides

    if model_cls is not None:
        return model_cls.model_validate(payload)
    return payload


def direction_constraints(
    blueprint: "StyleBlueprint | Mapping[str, Any]",
    *,
    overlay_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Fixed Pass 2 constraints derived from the explicit blueprint.

    Pass 2 receives the density, allowed overlay ids (explicitly rejected
    graphics removed) and accessibility flags. Inferred ``edit_taste_rules``
    are never folded in here.
    """
    bp = coerce_blueprint(blueprint)
    if overlay_ids is None:
        try:
            from .graphic_direction import allowed_overlay_ids

            ids = list(allowed_overlay_ids())
        except Exception:  # pragma: no cover - minimal import environments
            ids = []
    else:
        ids = [str(item) for item in overlay_ids]
    rejected = set(bp.rejected_graphics)
    allowed = sorted(spec_id for spec_id in ids if spec_id not in rejected)
    return {
        "density": float(bp.density),
        "allowed_specs": allowed,
        "accepted_graphics": list(bp.accepted_graphics),
        "rejected_graphics": list(bp.rejected_graphics),
        "look_preset": bp.look_preset,
        "reduced_motion": bp.is_reduced_motion,
        "mute_decorative_sfx": bool(bp.mute_decorative_sfx),
        "look": copy.deepcopy(bp.look),
    }


__all__ = [
    "INFERRED_TASTE_KEYS",
    "LOOK_PRESETS",
    "MIN_CAPTION_IN_DUR",
    "MIN_GRAPHICS_IN_MS",
    "MIN_GRAPHICS_OUT_MS",
    "MIN_TEXT_BEHIND_EXIT_DUR",
    "MIN_TEXT_BEHIND_IN_DUR",
    "ONE_OFF_OVERRIDE_KEYS",
    "REDUCED_MOTION_ENTRANCE_SCALE",
    "REDUCED_MOTION_PRESET",
    "SCHEMA_TYPE",
    "SCHEMA_VERSION",
    "STYLE_BLUEPRINT_KEY",
    "StyleBlueprint",
    "StyleBlueprintError",
    "apply_blueprint",
    "blueprint_from_document",
    "coerce_blueprint",
    "direction_constraints",
    "load_blueprint",
    "merge_blueprints",
    "record_decision",
    "save_blueprint",
]
