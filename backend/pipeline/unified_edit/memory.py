"""Editable, resettable 3-scope preference memory for RelatiV Edit (Decision #3).

Strictly separates:
  1. `project_only`       — directions for the current video only (never leaks to future videos).
  2. `creator_defaults`   — editable, resettable per-creator defaults (only updated on explicit
                            "remember this" / manual edit, NEVER mutated by one-off corrections).
  3. `content_type_prefs` — editable, resettable overrides scoped to a content type
                            (`educational`, `personal_brand`, `product_showcase`, ...).

Private correction signals are logged ONLY when `consent_private_signals=True`.
Pure Python stdlib so the exact same serialization runs in backend Postgres, local CLI, and tests.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional

MEMORY_SCHEMA_VERSION = "1.0"

VALID_SCOPES = frozenset({"project_only", "creator_defaults", "content_type_prefs"})

EDITABLE_PREF_KEYS = frozenset({
    "art_direction_preset",     # minimal_editorial | high_energy_premium | educational_explainer | warm_documentary
    "style_influence",          # auto | th1 | th2 | th3
    "caption_y",                # float 0.55..0.82
    "caption_scale",            # float 0.85..1.20
    "visual_density",           # restrained | balanced | energetic
    "music_bed",                # bool
    "audio_polish",             # bool
    "sfx_enabled",              # bool
    "default_flip_x",           # bool (for front-camera mirrored creators)
    "fit_mode",                 # cover | fit_width
    "accent_color",             # #RRGGBB override
    "avoid_visual_motifs",      # list[str]
    "custom_notes",             # list[str] of explicit "remember this" creator rules
})


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class CorrectionSignal:
    """One recorded correction; stored privately only if creator consented."""

    timestamp: str
    video_id: str
    scope: str
    key: str
    value: Any
    remembered: bool
    note: str = ""


@dataclass
class CreatorMemory:
    """Editable, resettable memory store for one creator."""

    creator_id: str
    version: str = MEMORY_SCHEMA_VERSION
    consent_private_signals: bool = False
    creator_defaults: Dict[str, Any] = field(default_factory=dict)
    content_type_prefs: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    private_signals: List[CorrectionSignal] = field(default_factory=list)
    updated_at: str = field(default_factory=_utc_now)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "creator_id": self.creator_id,
            "consent_private_signals": self.consent_private_signals,
            "creator_defaults": deepcopy(self.creator_defaults),
            "content_type_prefs": deepcopy(self.content_type_prefs),
            "private_signals": [asdict(s) for s in self.private_signals],
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CreatorMemory":
        sigs = [
            CorrectionSignal(
                timestamp=str(s.get("timestamp") or _utc_now()),
                video_id=str(s.get("video_id") or ""),
                scope=str(s.get("scope") or "project_only"),
                key=str(s.get("key") or ""),
                value=s.get("value"),
                remembered=bool(s.get("remembered", False)),
                note=str(s.get("note") or ""),
            )
            for s in (data.get("private_signals") or [])
            if isinstance(s, Mapping)
        ]
        return cls(
            creator_id=str(data.get("creator_id") or "default"),
            version=str(data.get("version") or MEMORY_SCHEMA_VERSION),
            consent_private_signals=bool(data.get("consent_private_signals", False)),
            creator_defaults=deepcopy(dict(data.get("creator_defaults") or {})),
            content_type_prefs={
                str(k): deepcopy(dict(v))
                for k, v in (data.get("content_type_prefs") or {}).items()
                if isinstance(v, Mapping)
            },
            private_signals=sigs,
            updated_at=str(data.get("updated_at") or _utc_now()),
        )


def _validate_pref_key(key: str) -> None:
    if key not in EDITABLE_PREF_KEYS:
        raise ValueError(f"Unsupported preference key {key!r}; allowed: {sorted(EDITABLE_PREF_KEYS)}")


def set_preference(
    memory: CreatorMemory,
    *,
    scope: str,
    key: str,
    value: Any,
    content_type: Optional[str] = None,
) -> CreatorMemory:
    """Explicitly edit a durable preference in `creator_defaults` or `content_type_prefs`."""
    _validate_pref_key(key)
    if scope == "project_only":
        raise ValueError("project_only directions are ephemeral and must not be persisted into CreatorMemory")
    if scope not in ("creator_defaults", "content_type_prefs"):
        raise ValueError(f"Invalid durable scope: {scope!r}")

    if scope == "creator_defaults":
        memory.creator_defaults[key] = deepcopy(value)
    else:
        ct = (content_type or "").strip().lower()
        if not ct:
            raise ValueError("content_type is required when scope='content_type_prefs'")
        bucket = memory.content_type_prefs.setdefault(ct, {})
        bucket[key] = deepcopy(value)
    memory.updated_at = _utc_now()
    return memory


def delete_preference(
    memory: CreatorMemory,
    *,
    scope: str,
    key: str,
    content_type: Optional[str] = None,
) -> CreatorMemory:
    """Remove a single preference key cleanly."""
    if scope == "creator_defaults":
        memory.creator_defaults.pop(key, None)
    elif scope == "content_type_prefs":
        ct = (content_type or "").strip().lower()
        if ct in memory.content_type_prefs:
            memory.content_type_prefs[ct].pop(key, None)
            if not memory.content_type_prefs[ct]:
                memory.content_type_prefs.pop(ct, None)
    else:
        raise ValueError(f"Invalid durable scope: {scope!r}")
    memory.updated_at = _utc_now()
    return memory


def reset_memory(
    memory: CreatorMemory,
    *,
    scope: str = "all",
    content_type: Optional[str] = None,
    clear_signals: bool = False,
) -> CreatorMemory:
    """Reset one scope (`creator_defaults`, `content_type_prefs`) or `all` durable preferences."""
    if scope == "all":
        memory.creator_defaults.clear()
        memory.content_type_prefs.clear()
        if clear_signals:
            memory.private_signals.clear()
    elif scope == "creator_defaults":
        memory.creator_defaults.clear()
    elif scope == "content_type_prefs":
        if content_type:
            memory.content_type_prefs.pop(content_type.strip().lower(), None)
        else:
            memory.content_type_prefs.clear()
    else:
        raise ValueError(f"Unsupported reset scope: {scope!r}")
    memory.updated_at = _utc_now()
    return memory


def set_private_signal_consent(memory: CreatorMemory, consent: bool, *, purge_on_revoke: bool = True) -> CreatorMemory:
    """Grant or revoke consent for storing private correction signals."""
    memory.consent_private_signals = bool(consent)
    if not memory.consent_private_signals and purge_on_revoke:
        memory.private_signals.clear()
    memory.updated_at = _utc_now()
    return memory


def record_correction(
    memory: CreatorMemory,
    *,
    video_id: str,
    key: str,
    value: Any,
    remember: bool = False,
    target_scope: str = "creator_defaults",
    content_type: Optional[str] = None,
    note: str = "",
) -> Dict[str, Any]:
    """Handle a creator correction: distinguish one-off tweaks from explicit 'remember this' saves.

    - `remember=False`: applies ONLY to the current project (returned in `project_override`);
      NEVER mutates `creator_defaults` or `content_type_prefs`.
    - `remember=True`: persists into `creator_defaults` or `content_type_prefs`.
    - Private signal history is appended ONLY if `memory.consent_private_signals` is True.
    """
    _validate_pref_key(key)
    persisted_scope = "project_only"
    if remember:
        if target_scope not in ("creator_defaults", "content_type_prefs"):
            raise ValueError(f"remember=True requires target_scope in ('creator_defaults', 'content_type_prefs'), got {target_scope!r}")
        if key == "custom_notes" and isinstance(value, str):
            existing = list(
                (memory.content_type_prefs.get((content_type or "").strip().lower(), {}) if target_scope == "content_type_prefs" else memory.creator_defaults)
                .get("custom_notes") or []
            )
            if value.strip() and value.strip() not in existing:
                existing.append(value.strip())
            set_preference(memory, scope=target_scope, key=key, value=existing, content_type=content_type)
        elif key == "avoid_visual_motifs" and isinstance(value, str):
            existing = list(
                (memory.content_type_prefs.get((content_type or "").strip().lower(), {}) if target_scope == "content_type_prefs" else memory.creator_defaults)
                .get("avoid_visual_motifs") or []
            )
            if value.strip() and value.strip() not in existing:
                existing.append(value.strip())
            set_preference(memory, scope=target_scope, key=key, value=existing, content_type=content_type)
        else:
            set_preference(memory, scope=target_scope, key=key, value=value, content_type=content_type)
        persisted_scope = target_scope

    signal_logged = False
    if memory.consent_private_signals:
        memory.private_signals.append(
            CorrectionSignal(
                timestamp=_utc_now(),
                video_id=video_id,
                scope=persisted_scope,
                key=key,
                value=deepcopy(value),
                remembered=bool(remember),
                note=note,
            )
        )
        signal_logged = True
        memory.updated_at = _utc_now()

    return {
        "persisted": bool(remember),
        "scope": persisted_scope,
        "signal_logged": signal_logged,
        "project_override": {key: deepcopy(value)},
    }


def resolve_effective_preferences(
    memory: Optional[CreatorMemory],
    *,
    content_type: Optional[str] = None,
    project_only: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Merge preference layers with strict precedence:
    system baseline < creator_defaults < content_type_prefs[content_type] < project_only.
    """
    resolved: Dict[str, Any] = {
        "art_direction_preset": "minimal_editorial",
        "style_influence": "auto",
        "caption_y": 0.695,
        "caption_scale": 1.0,
        "visual_density": "balanced",
        "music_bed": True,
        "audio_polish": True,
        "sfx_enabled": True,
        "default_flip_x": False,
        "fit_mode": "cover",
        "avoid_visual_motifs": [],
        "custom_notes": [],
    }
    provenance: Dict[str, str] = {k: "system_default" for k in resolved}

    def _merge(layer: Mapping[str, Any], label: str) -> None:
        for k, v in layer.items():
            if k not in EDITABLE_PREF_KEYS or v is None:
                continue
            if k in ("avoid_visual_motifs", "custom_notes") and isinstance(v, list):
                merged = list(resolved.get(k) or [])
                for item in v:
                    s = str(item).strip()
                    if s and s not in merged:
                        merged.append(s)
                resolved[k] = merged
            else:
                resolved[k] = deepcopy(v)
            provenance[k] = label

    if memory is not None:
        _merge(memory.creator_defaults, "creator_defaults")
        ct = (content_type or "").strip().lower()
        if ct and ct in memory.content_type_prefs:
            _merge(memory.content_type_prefs[ct], f"content_type_prefs:{ct}")

    if project_only:
        _merge(project_only, "project_only")

    return {"preferences": resolved, "provenance": provenance}


def format_memory_prompt_block(
    memory: Optional[CreatorMemory],
    *,
    content_type: Optional[str] = None,
    project_only: Optional[Mapping[str, Any]] = None,
) -> str:
    """Compact human-readable preference block injected into Phase 3 planning prompts."""
    bundle = resolve_effective_preferences(memory, content_type=content_type, project_only=project_only)
    prefs = bundle["preferences"]
    prov = bundle["provenance"]
    non_default = [
        f"- {k} = {prefs[k]!r} (from {prov[k]})"
        for k in sorted(prefs)
        if prov.get(k) != "system_default" and prefs[k] not in ([], "", None)
    ]
    if not non_default:
        return "Creator memory: none set (use 'Just edit it' defaults)."
    return "Effective creator preferences (highest priority wins):\n" + "\n".join(non_default)


__all__ = [
    "CorrectionSignal",
    "CreatorMemory",
    "EDITABLE_PREF_KEYS",
    "MEMORY_SCHEMA_VERSION",
    "VALID_SCOPES",
    "delete_preference",
    "format_memory_prompt_block",
    "record_correction",
    "reset_memory",
    "resolve_effective_preferences",
    "set_preference",
    "set_private_signal_consent",
]
