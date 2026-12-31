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


def _version_fingerprint(tl_dict: Mapping[str, Any], source_map: Mapping[str, Any]) -> str:
    """Bind version hash to BOTH timeline visuals/captions AND selected media/cut source_map."""
    return _fingerprint({"timeline": tl_dict, "source_map": source_map})


def _remap_time(t: float, old_start: float, old_end: float, delta: float) -> float:
    """Piecewise-linear monotonic remap preserving durations outside [old_start, old_end]."""
    if t <= old_start:
        return round(t, 4)
    if t >= old_end:
        return round(t + delta, 4)
    old_dur = max(1e-4, old_end - old_start)
    new_dur = max(0.05, old_dur + delta)
    frac = (t - old_start) / old_dur
    return round(old_start + frac * new_dur, 4)


def _captions_from_words(words: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Build crisp editorial CaptionBeat dicts from real word-level timestamps."""
    clean = [w for w in words if str(w.get("word") or "").strip()]
    if not clean:
        return []
    beats: List[Dict[str, Any]] = []
    chunk: List[Mapping[str, Any]] = []

    def _flush() -> None:
        if not chunk:
            return
        toks = [str(w["word"]).strip() for w in chunk]
        s0 = round(float(chunk[0].get("start", 0.0)), 3)
        s1 = round(max(s0 + 0.12, float(chunk[-1].get("end", s0 + 0.25))), 3)
        if len(toks) == 1:
            lead, hero = "", toks[0]
        else:
            split_k = -2 if len(toks) >= 5 else -1
            lead = " ".join(toks[:split_k])
            hero = " ".join(toks[split_k:])
        beats.append({
            "start": s0,
            "end": s1,
            "lead": lead,
            "hero": hero,
            "hero_size": None,
            "underline_start": None,
            "underline_end": None,
            "underline_color": "accent",
        })
        chunk.clear()

    for w in clean:
        if chunk:
            gap = float(w.get("start", 0.0)) - float(chunk[-1].get("end", 0.0))
            char_len = sum(len(str(x["word"])) + 1 for x in chunk) + len(str(w["word"]))
            if len(chunk) >= 5 or char_len > 28 or gap > 0.45:
                _flush()
        chunk.append(w)
        if str(w["word"]).strip().endswith((".", "?", "!")):
            _flush()
    _flush()
    return beats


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
        sm_copy = deepcopy(dict(source_map))
        self.versions: List[TimelineVersion] = [
            TimelineVersion(
                version_id="v1",
                parent_version_id=None,
                reason=reason,
                changed_scene_ids=tuple(s["id"] for s in tl_dict.get("scenes", [])),
                timeline_dict=tl_dict,
                source_map=sm_copy,
                timeline_hash=_version_fingerprint(tl_dict, sm_copy),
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
        sm_copy = deepcopy(dict(new_source_map if new_source_map is not None else parent.source_map))
        ver = TimelineVersion(
            version_id=vid,
            parent_version_id=parent.version_id,
            reason=reason,
            changed_scene_ids=tuple(changed_scene_ids),
            timeline_dict=clean_dict,
            source_map=sm_copy,
            timeline_hash=_version_fingerprint(clean_dict, sm_copy),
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
        alternate_words: Optional[Sequence[Mapping[str, Any]]] = None,
        reason: str = "restore_alternate_take",
        force: bool = False,
    ) -> TimelineVersion:
        """Swap one span in source_map to a preserved alternate take and realign words, captions, and scenes."""
        sm = self.current_source_map
        spans = sm.get("spans") or []
        target_idx = next((i for i, sp in enumerate(spans) if sp.get("span_id") == span_id), -1)
        if target_idx < 0:
            raise KeyError(f"Unknown span_id: {span_id!r}")

        alt_rec = next(
            (t for t in self.alternate_takes if str(t.get("source_id") or "") == alternate_source_id),
            None,
        )
        alt_path = source_path or self.raw_sources.get(alternate_source_id)
        if not alt_path and alt_rec and alt_rec.get("source_path"):
            alt_path = str(alt_rec["source_path"])
        if not alt_path:
            raise KeyError(f"No preserved raw footage path found for alternate take {alternate_source_id!r}")

        old_sp = deepcopy(spans[target_idx])
        old_cut_start = float(old_sp.get("cut_start", 0.0))
        old_cut_end = float(old_sp.get("cut_end", old_cut_start + max(0.1, float(old_sp["source_end"]) - float(old_sp["source_start"]))))
        old_dur = max(0.1, old_cut_end - old_cut_start)

        tl = deepcopy(self.current_version.timeline_dict)
        overlapping_scenes = [
            sc["id"]
            for sc in tl.get("scenes", [])
            if float(sc["end"]) > old_cut_start + 0.02 and float(sc["start"]) < old_cut_end - 0.02
        ]
        locked_overlap = [sid for sid in overlapping_scenes if sid in self.locked_scene_ids]
        if locked_overlap and not force:
            raise SceneLockedError(
                f"Cannot restore take over locked scene(s): {', '.join(locked_overlap)}. Unlock first."
            )

        resolved_start = float(source_start)
        if source_end is not None:
            resolved_end = float(source_end)
        elif alt_rec and alt_rec.get("source_end") is not None:
            resolved_start = float(alt_rec.get("source_start", source_start))
            resolved_end = float(alt_rec["source_end"])
        else:
            resolved_end = round(resolved_start + old_dur, 4)

        new_dur = max(0.1, resolved_end - resolved_start)
        delta = round(new_dur - old_dur, 4)

        spans[target_idx] = {
            **old_sp,
            "source_id": alternate_source_id,
            "source_path": alt_path,
            "source_start": round(resolved_start, 4),
            "source_end": round(resolved_end, 4),
            "reason": f"Creator restored alternate take {alternate_source_id} (replacing {old_sp.get('source_id')})",
        }

        # Recompute cut_start/cut_end cleanly across all spans
        cursor = 0.0
        for sp in spans:
            dur = max(0.1, float(sp["source_end"]) - float(sp["source_start"]))
            sp["cut_start"] = round(cursor, 4)
            sp["cut_end"] = round(cursor + dur, 4)
            cursor += dur
        new_total_dur = round(cursor, 4)
        sm["cut_duration"] = new_total_dur

        new_cut_start = float(spans[target_idx]["cut_start"])
        new_cut_end = float(spans[target_idx]["cut_end"])

        # Realign source_map words (swap words in replaced span; shift downstream spans by delta)
        raw_alt_words = list(alternate_words) if alternate_words is not None else list((alt_rec or {}).get("words") or [])
        realigned_alt_words: List[Dict[str, Any]] = []
        for w in raw_alt_words:
            ws = float(w.get("source_start", w.get("start", 0.0)))
            we = float(w.get("source_end", w.get("end", ws + 0.1)))
            if we <= resolved_start - 0.05 or ws >= resolved_end + 0.05:
                continue
            cs = round(max(new_cut_start, new_cut_start + (ws - resolved_start)), 4)
            ce = round(min(new_cut_end, max(cs + 0.04, new_cut_start + (we - resolved_start))), 4)
            realigned_alt_words.append({
                "word": str(w.get("word") or ""),
                "start": cs,
                "end": ce,
                "source_id": alternate_source_id,
                "source_start": round(ws, 4),
                "source_end": round(we, 4),
                "span_id": span_id,
            })

        old_words = list(sm.get("words") or [])
        before_span_ids = {sp.get("span_id") for sp in spans[:target_idx]}
        after_span_ids = {sp.get("span_id") for sp in spans[target_idx + 1 :]}
        rebuilt_words: List[Dict[str, Any]] = []
        for w in old_words:
            wsp = w.get("span_id")
            if wsp in before_span_ids or (wsp is None and float(w.get("end", 0.0)) <= old_cut_start + 0.02):
                rebuilt_words.append(dict(w))
        rebuilt_words.extend(realigned_alt_words)
        for w in old_words:
            wsp = w.get("span_id")
            if wsp in after_span_ids or (wsp is None and float(w.get("start", 0.0)) >= old_cut_end - 0.02):
                nw = dict(w)
                nw["start"] = round(max(0.0, float(nw.get("start", 0.0)) + delta), 4)
                nw["end"] = round(max(nw["start"] + 0.04, float(nw.get("end", 0.0)) + delta), 4)
                rebuilt_words.append(nw)
        sm["words"] = rebuilt_words

        # Realign timeline duration, camera_tracks, scenes, and captions monotonically
        tl["duration"] = new_total_dur

        remapped_tracks: List[Dict[str, Any]] = []
        for seg in tl.get("camera_tracks") or []:
            s0 = _remap_time(float(seg["start"]), old_cut_start, old_cut_end, delta)
            s1 = _remap_time(float(seg["end"]), old_cut_start, old_cut_end, delta)
            if s1 > s0 + 0.02:
                remapped_tracks.append({**seg, "start": s0, "end": s1})
        if remapped_tracks:
            remapped_tracks[0]["start"] = 0.0
            remapped_tracks[-1]["end"] = new_total_dur
        tl["camera_tracks"] = remapped_tracks

        remapped_scenes: List[Dict[str, Any]] = []
        for sc in tl.get("scenes") or []:
            s0 = _remap_time(float(sc["start"]), old_cut_start, old_cut_end, delta)
            s1 = _remap_time(float(sc["end"]), old_cut_start, old_cut_end, delta)
            if s1 <= s0 + 0.02:
                continue
            remapped_scenes.append({**sc, "start": s0, "end": s1})
        if remapped_scenes:
            remapped_scenes[0]["start"] = 0.0
            for i in range(1, len(remapped_scenes)):
                remapped_scenes[i]["start"] = remapped_scenes[i - 1]["end"]
            remapped_scenes[-1]["end"] = new_total_dur
        tl["scenes"] = remapped_scenes

        old_caps = list(tl.get("captions") or [])
        before_caps = [dict(c) for c in old_caps if float(c["end"]) <= old_cut_start + 0.02]
        after_caps = []
        for c in old_caps:
            if float(c["start"]) >= old_cut_end - 0.02:
                nc = dict(c)
                nc["start"] = round(max(0.0, float(nc["start"]) + delta), 3)
                nc["end"] = round(max(nc["start"] + 0.08, float(nc["end"]) + delta), 3)
                after_caps.append(nc)
        mid_caps = _captions_from_words(realigned_alt_words)
        if not mid_caps:
            # If caller didn't supply alternate words, proportionally remap overlapping captions
            for c in old_caps:
                if float(c["end"]) > old_cut_start + 0.02 and float(c["start"]) < old_cut_end - 0.02:
                    s0 = _remap_time(float(c["start"]), old_cut_start, old_cut_end, delta)
                    s1 = _remap_time(float(c["end"]), old_cut_start, old_cut_end, delta)
                    if s1 > s0 + 0.05:
                        mid_caps.append({**c, "start": s0, "end": s1})
        tl["captions"] = sorted(before_caps + mid_caps + after_caps, key=lambda c: (float(c["start"]), float(c["end"])))

        tl.setdefault("metadata", {})["restored_takes"] = [
            *(tl.get("metadata", {}).get("restored_takes") or []),
            {
                "span_id": span_id,
                "from": old_sp.get("source_id"),
                "to": alternate_source_id,
                "delta_sec": delta,
            },
        ]
        return self._commit(
            tl,
            reason=f"{reason}:{alternate_source_id}",
            changed_scene_ids=overlapping_scenes,
            new_source_map=sm,
        )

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
