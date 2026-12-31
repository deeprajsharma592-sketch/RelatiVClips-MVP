"""Reversible AI decisions, immutable timeline versions, scene locks & take restore (Decision #4).

Guarantees:
  - Original raw footage paths, rejected alternate takes, and lossless `source_map` stay intact.
  - Every edit/revision creates a new immutable `TimelineVersion` with parent link & diff list.
  - Creators can lock scenes, replace one visual, patch one scene, restore a specific rejected
    take, and undo/redo without altering unrelated decisions.
  - Unchanged assets and narration are reused verbatim.
  - Final export runs ONLY on an explicit request targeting an approved version snapshot.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Set

from .schema import AssetRef, UnifiedTimeline, timeline_from_dict, timeline_to_dict


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fingerprint(obj: Any) -> str:
    blob = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:12]


@dataclass(frozen=True)
class TimelineVersion:
    version_id: str
    parent_version_id: Optional[str]
    reason: str
    changed_scene_ids: tuple[str, ...]
    timeline_dict: Dict[str, Any]
    source_map: Dict[str, Any]
    timeline_hash: str
    created_at: str = field(default_factory=_utc_now)


class SceneLockedError(ValueError):
    """Raised when a revision tries to mutate a creator-locked scene."""


class ApprovalRequiredError(RuntimeError):
    """Raised if final export is attempted without explicit creator approval."""


class EditSessionState:
    """Versioned, reversible session state for a talking-head edit."""

    def __init__(
        self,
        *,
        session_id: str,
        initial_timeline: UnifiedTimeline | Mapping[str, Any],
        source_map: Mapping[str, Any],
        raw_sources: Optional[Mapping[str, str]] = None,
        alternate_takes: Optional[Sequence[Mapping[str, Any]]] = None,
        reason: str = "initial_plan",
    ) -> None:
        tl = (
            initial_timeline
            if isinstance(initial_timeline, UnifiedTimeline)
            else timeline_from_dict(initial_timeline)
        )
        tl_dict = timeline_to_dict(tl)
        self.session_id = session_id
        self.raw_sources: Dict[str, str] = dict(raw_sources or {})
        self.alternate_takes: List[Dict[str, Any]] = [deepcopy(dict(t)) for t in (alternate_takes or [])]
        self.locked_scene_ids: Set[str] = set()
        self.approved_version_id: Optional[str] = None
        self.versions: List[TimelineVersion] = [
            TimelineVersion(
                version_id="v1",
                parent_version_id=None,
                reason=reason,
                changed_scene_ids=tuple(s["id"] for s in tl_dict.get("scenes", [])),
                timeline_dict=tl_dict,
                source_map=deepcopy(dict(source_map)),
                timeline_hash=_fingerprint(tl_dict),
            )
        ]
        self.current_index: int = 0

    @property
    def current_version(self) -> TimelineVersion:
        return self.versions[self.current_index]

    @property
    def current_timeline(self) -> UnifiedTimeline:
        return timeline_from_dict(self.current_version.timeline_dict)

    @property
    def current_source_map(self) -> Dict[str, Any]:
        return deepcopy(self.current_version.source_map)

    def _commit(
        self,
        new_tl_dict: Dict[str, Any],
        *,
        reason: str,
        changed_scene_ids: Sequence[str],
        new_source_map: Optional[Mapping[str, Any]] = None,
    ) -> TimelineVersion:
        # Validate strictly before committing
        validated = timeline_from_dict(new_tl_dict)
        clean_dict = timeline_to_dict(validated)
        # Truncate redo tail if branching after an undo
        if self.current_index < len(self.versions) - 1:
            self.versions = self.versions[: self.current_index + 1]
        parent = self.current_version
        vid = f"v{len(self.versions) + 1}"
        ver = TimelineVersion(
            version_id=vid,
            parent_version_id=parent.version_id,
            reason=reason,
            changed_scene_ids=tuple(changed_scene_ids),
            timeline_dict=clean_dict,
            source_map=deepcopy(dict(new_source_map if new_source_map is not None else parent.source_map)),
            timeline_hash=_fingerprint(clean_dict),
        )
        self.versions.append(ver)
        self.current_index = len(self.versions) - 1
        # Any mutation invalidates prior export approval until explicitly re-approved
        self.approved_version_id = None
        return ver

    def lock_scene(self, scene_id: str) -> None:
        if not any(s["id"] == scene_id for s in self.current_version.timeline_dict.get("scenes", [])):
            raise KeyError(f"Unknown scene_id: {scene_id!r}")
        self.locked_scene_ids.add(scene_id)

    def unlock_scene(self, scene_id: str) -> None:
        self.locked_scene_ids.discard(scene_id)

    def replace_scene_visual(
        self,
        scene_id: str,
        new_asset: AssetRef,
        *,
        reason: str = "replace_visual",
        force: bool = False,
    ) -> TimelineVersion:
        """Replace ONE scene's visual asset while keeping all other scenes & assets untouched."""
        if scene_id in self.locked_scene_ids and not force:
            raise SceneLockedError(f"Scene {scene_id!r} is locked; unlock before replacing visual")
        tl = deepcopy(self.current_version.timeline_dict)
        tl.setdefault("assets", {})[new_asset.asset_id] = asdict(new_asset)
        found = False
        for sc in tl.get("scenes", []):
            if sc["id"] == scene_id:
                found = True
                params = sc.setdefault("params", {})
                if sc["primitive"] == "concept_diagram":
                    params["cutout_asset_id"] = new_asset.asset_id
                else:
                    params["asset_id"] = new_asset.asset_id
                break
        if not found:
            raise KeyError(f"Unknown scene_id: {scene_id!r}")
        return self._commit(tl, reason=reason, changed_scene_ids=[scene_id])

    def patch_scene(
        self,
        scene_id: str,
        *,
        primitive: Optional[str] = None,
        params_patch: Optional[Mapping[str, Any]] = None,
        reason: str = "patch_scene",
        force: bool = False,
    ) -> TimelineVersion:
        """Update one scene's primitive/params without modifying any other scene."""
        if scene_id in self.locked_scene_ids and not force:
            raise SceneLockedError(f"Scene {scene_id!r} is locked; unlock before editing")
        tl = deepcopy(self.current_version.timeline_dict)
        found = False
        for sc in tl.get("scenes", []):
            if sc["id"] == scene_id:
                found = True
                if primitive is not None:
                    sc["primitive"] = primitive
                if params_patch:
                    sc.setdefault("params", {}).update(deepcopy(dict(params_patch)))
                break
        if not found:
            raise KeyError(f"Unknown scene_id: {scene_id!r}")
        return self._commit(tl, reason=reason, changed_scene_ids=[scene_id])

    def apply_scene_revision(
        self,
        revised_scenes: Sequence[Mapping[str, Any]],
        *,
        new_assets: Optional[Mapping[str, AssetRef | Mapping[str, Any]]] = None,
        reason: str = "chat_revision",
    ) -> TimelineVersion:
        """Merge a partial scene revision into the timeline, refusing locked scenes and preserving all others."""
        tl = deepcopy(self.current_version.timeline_dict)
        if new_assets:
            assets_map = tl.setdefault("assets", {})
            for aid, ref in new_assets.items():
                assets_map[aid] = asdict(ref) if isinstance(ref, AssetRef) else deepcopy(dict(ref))

        by_id = {sc["id"]: idx for idx, sc in enumerate(tl.get("scenes", []))}
        changed: List[str] = []
        for incoming in revised_scenes:
            sid = str(incoming.get("id") or "")
            if sid not in by_id:
                raise KeyError(f"Revision references unknown scene_id: {sid!r}")
            if sid in self.locked_scene_ids:
                raise SceneLockedError(f"Scene {sid!r} is locked and cannot be modified by revision")
            old_sc = tl["scenes"][by_id[sid]]
            merged = {
                "id": sid,
                "primitive": str(incoming.get("primitive", old_sc["primitive"])),
                "start": float(incoming.get("start", old_sc["start"])),
                "end": float(incoming.get("end", old_sc["end"])),
                "params": deepcopy(dict(incoming.get("params", old_sc.get("params", {})))),
            }
            if merged != old_sc:
                tl["scenes"][by_id[sid]] = merged
                changed.append(sid)

        if not changed:
            return self.current_version
        return self._commit(tl, reason=reason, changed_scene_ids=changed)

    def restore_alternate_take(
        self,
        span_id: str,
        alternate_source_id: str,
        *,
        source_path: Optional[str] = None,
        source_start: float = 0.0,
        source_end: Optional[float] = None,
        reason: str = "restore_alternate_take",
    ) -> TimelineVersion:
        """Swap one span in source_map to a preserved alternate take without altering unrelated scenes."""
        sm = self.current_source_map
        spans = sm.get("spans") or []
        target_idx = next((i for i, sp in enumerate(spans) if sp.get("span_id") == span_id), -1)
        if target_idx < 0:
            raise KeyError(f"Unknown span_id: {span_id!r}")

        alt_path = source_path or self.raw_sources.get(alternate_source_id)
        if not alt_path:
            # Check alternate_takes records
            alt_rec = next((t for t in self.alternate_takes if t.get("source_id") == alternate_source_id), None)
            if alt_rec and alt_rec.get("source_path"):
                alt_path = str(alt_rec["source_path"])
        if not alt_path:
            raise KeyError(f"No preserved raw footage path found for alternate take {alternate_source_id!r}")

        old_sp = spans[target_idx]
        old_dur = max(0.1, float(old_sp["source_end"]) - float(old_sp["source_start"]))
        new_end = float(source_end) if source_end is not None else round(source_start + old_dur, 4)
        new_dur = max(0.1, new_end - source_start)

        spans[target_idx] = {
            **old_sp,
            "source_id": alternate_source_id,
            "source_path": alt_path,
            "source_start": round(source_start, 4),
            "source_end": round(new_end, 4),
            "reason": f"Creator restored alternate take {alternate_source_id} (replacing {old_sp.get('source_id')})",
        }
        # Recompute cut_start/cut_end cleanly across spans
        cursor = 0.0
        for sp in spans:
            dur = max(0.1, float(sp["source_end"]) - float(sp["source_start"]))
            sp["cut_start"] = round(cursor, 4)
            sp["cut_end"] = round(cursor + dur, 4)
            cursor += dur
        sm["cut_duration"] = round(cursor, 4)

        tl = deepcopy(self.current_version.timeline_dict)
        old_tl_dur = float(tl.get("duration") or cursor)
        tl["duration"] = round(max(old_tl_dur, cursor), 4)
        tl.setdefault("metadata", {})["restored_takes"] = [
            *(tl.get("metadata", {}).get("restored_takes") or []),
            {"span_id": span_id, "from": old_sp.get("source_id"), "to": alternate_source_id},
        ]
        # Identify scenes overlapping the restored span so caller knows which scenes may need timing refresh
        affected = [
            sc["id"]
            for sc in tl.get("scenes", [])
            if float(sc["end"]) > float(old_sp["cut_start"]) and float(sc["start"]) < float(old_sp["cut_end"])
        ]
        return self._commit(tl, reason=f"{reason}:{alternate_source_id}", changed_scene_ids=affected, new_source_map=sm)

    def undo(self) -> TimelineVersion:
        if self.current_index == 0:
            return self.current_version
        self.current_index -= 1
        self.approved_version_id = None
        return self.current_version

    def redo(self) -> TimelineVersion:
        if self.current_index >= len(self.versions) - 1:
            return self.current_version
        self.current_index += 1
        self.approved_version_id = None
        return self.current_version

    def approve_current(self) -> str:
        """Explicitly mark the current previewed version as approved for final export."""
        self.approved_version_id = self.current_version.version_id
        return self.approved_version_id

    def export_approved(
        self,
        render_fn: Callable[[UnifiedTimeline], Any],
        *,
        explicit_export_requested: bool,
    ) -> Dict[str, Any]:
        """Guard ensuring final render executes ONLY on explicit request against the exact approved version."""
        if not explicit_export_requested:
            raise ApprovalRequiredError("Final export requires explicit_export_requested=True")
        if self.approved_version_id != self.current_version.version_id:
            raise ApprovalRequiredError(
                f"Current version {self.current_version.version_id!r} is not explicitly approved "
                f"(approved={self.approved_version_id!r})"
            )
        tl = self.current_timeline
        result = render_fn(tl)
        return {
            "exported_version_id": self.current_version.version_id,
            "timeline_hash": self.current_version.timeline_hash,
            "render": result,
        }

    def history_summary(self) -> List[Dict[str, Any]]:
        return [
            {
                "version_id": v.version_id,
                "parent_version_id": v.parent_version_id,
                "reason": v.reason,
                "changed_scene_ids": list(v.changed_scene_ids),
                "timeline_hash": v.timeline_hash,
                "active": idx == self.current_index,
                "approved": v.version_id == self.approved_version_id,
            }
            for idx, v in enumerate(self.versions)
        ]


__all__ = [
    "ApprovalRequiredError",
    "EditSessionState",
    "SceneLockedError",
    "TimelineVersion",
]
