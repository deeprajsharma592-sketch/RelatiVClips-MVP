"""
RelatiV Dynamic Framing: Stage S6 - Layout Planner.

``generate_layout_artifact`` is the product entry point and delegates to
:mod:`framing.layout_engine` (shot-level state machine with a 1.5 s dwell and
real co-occurring-identity counting).

``plan_layout`` is the legacy per-shot planner kept for backwards compatibility
with older tests/callers. It is **not** used by ``run_pipeline`` any more: it
keys STACK off panel labels (P1/P2) rather than co-occurring identities and has
no global dwell enforcement. Do not add features here.

Outputs layout.json to workdir.
"""

from pathlib import Path
from typing import List, Dict, Any, Optional
import json

from .config import compute_config_hash, get_library_versions


def snap_time_to_words(t_cut: float, words: List[Dict[str, Any]], lead_s: float = 0.0) -> float:
    """
    If t_cut falls inside a word [w['start'], w['end']], snaps to word boundary.
    Prefers snapping to word start (w['start']) so cuts occur in the breath before the word.
    """
    if not words:
        return t_cut

    for w in words:
        w_s = float(w.get("start", 0.0))
        w_e = float(w.get("end", 0.0))
        # Check if cut lands strictly inside the word with a small margin
        if (w_s + 0.04) < t_cut < (w_e - 0.04):
            # Mid-word cut! Snap to word start
            return max(0.0, w_s - 0.02)

    return t_cut


def plan_layout(
    turns: List[Dict[str, Any]],
    shots: List[Dict[str, Any]],
    stable_tracks: List[str],
    words: Optional[List[Dict[str, Any]]] = None,
    config: Optional[Dict[str, Any]] = None,
    tracks: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Pure logic layout planner.
    States: SINGLE(track), STACK(P1, P2), FIT_BLUR.
    """
    if words is None:
        words = []
    if config is None:
        config = {}

    # Deduplicate stable_tracks preserving order
    unique_tracks = []
    for trk in stable_tracks:
        if trk and trk not in unique_tracks:
            unique_tracks.append(trk)
    stable_tracks = unique_tracks

    layout_cfg = config.get("layout", {})
    min_hold_s = float(layout_cfg.get("min_hold_s", 2.0))
    single_enter_hold_s = float(layout_cfg.get("single_enter_hold_s", 3.0))
    switch_lead_s = float(layout_cfg.get("switch_lead_s", 0.12))
    snap_to_word = bool(layout_cfg.get("snap_to_word_boundary", True))
    unknown_hold_s = float(config.get("speaker", {}).get("unknown_hold_s", 1.5))

    layout_segments: List[Dict[str, Any]] = []

    # If exactly 1 stable face/speaker: whole video is SINGLE(stable_tracks[0])
    if len(stable_tracks) == 1:
        solo_track = stable_tracks[0]
        for shot in shots:
            shot_start = float(shot.get("start_s", shot.get("t_start", 0.0)))
            shot_end = float(shot.get("end_s", shot.get("t_end", 0.0)))
            if shot_end > shot_start:
                layout_segments.append({
                    "t_start": round(shot_start, 4),
                    "t_end": round(shot_end, 4),
                    "state": "SINGLE",
                    "track": solo_track,
                    "tracks": [solo_track]
                })
        return layout_segments

    # Process shot by shot (layout strictly resets at shot boundaries)
    for shot in shots:
        shot_start = float(shot.get("start_s", shot.get("t_start", 0.0)))
        shot_end = float(shot.get("end_s", shot.get("t_end", 0.0)))
        shot_dur = shot_end - shot_start

        if shot_dur <= 0:
            continue

        # Check which faces are present in this specific shot
        shot_faces = []
        shot_identities = set()
        if tracks:
            for trk in tracks:
                ts = float(trk.get("start_s", 0.0))
                te = float(trk.get("end_s", 0.0))
                lbl = trk.get("panel_label")
                ident = trk.get("identity_id")
                if te > shot_start and ts < shot_end and lbl:
                    if lbl not in shot_faces:
                        shot_faces.append(lbl)
                    if ident is not None:
                        shot_identities.add(ident)

        # If tracks were provided and shot has only 1 face or only 1 distinct identity: never STACK, always SINGLE
        if tracks is not None and (len(shot_faces) == 1 or (shot_identities and len(shot_identities) <= 1)):
            solo_lbl = shot_faces[0] if shot_faces else (stable_tracks[0] if stable_tracks else "P1")
            layout_segments.append({
                "t_start": round(shot_start, 4),
                "t_end": round(shot_end, 4),
                "state": "SINGLE",
                "track": solo_lbl,
                "tracks": [solo_lbl]
            })
            continue

        if tracks is not None and len(shot_faces) == 0:
            layout_segments.append({
                "t_start": round(shot_start, 4),
                "t_end": round(shot_end, 4),
                "state": "FIT_BLUR",
                "tracks": []
            })
            continue

        n_faces = len(stable_tracks)
        if n_faces == 0:
            layout_segments.append({
                "t_start": round(shot_start, 4),
                "t_end": round(shot_end, 4),
                "state": "FIT_BLUR",
                "tracks": []
            })
            continue

        if n_faces == 1:
            layout_segments.append({
                "t_start": round(shot_start, 4),
                "t_end": round(shot_end, 4),
                "state": "SINGLE",
                "track": stable_tracks[0],
                "tracks": [stable_tracks[0]]
            })
            continue

        # Two-face dynamic rules (P1 on top, P2 on bottom)
        # Filter turns falling within this shot
        shot_turns = []
        for t in turns:
            ts = float(t.get("t_start", t.get("start_s", 0.0)))
            te = float(t.get("t_end", t.get("end_s", 0.0)))
            if te > shot_start and ts < shot_end:
                shot_turns.append(dict(t, t_start=max(shot_start, ts), t_end=min(shot_end, te)))

        p1_label = stable_tracks[0]
        p2_label = stable_tracks[1]

        # Initial state at shot start is STACK(P1, P2)
        raw_events: List[Dict[str, Any]] = []
        current_state = "STACK"
        current_track: Optional[str] = None
        last_switch_t = shot_start

        # Build timeline of candidate switch events
        # We track how long a speaker holds continuous non-backchannel floor
        for turn_idx, turn in enumerate(shot_turns):
            spk = turn.get("speaker")
            is_bc = bool(turn.get("is_backchannel", False))
            t_s = float(turn["t_start"])
            t_e = float(turn["t_end"])

            # Rule: Backchannels do not trigger layout changes
            if is_bc:
                continue

            # Rule: Unknown gap < unknown_hold_s holds previous state
            if spk in ["unknown", "silence"]:
                dur = t_e - t_s
                if dur <= unknown_hold_s:
                    continue
                else:
                    # Extended unknown drops to STACK
                    raw_events.append({"t": t_s, "to_state": "STACK", "to_track": None})
                continue

            if spk in [p1_label, p2_label]:
                # If currently in STACK: check if this speaker holds floor for >= single_enter_hold_s
                dur = t_e - t_s
                if dur >= single_enter_hold_s:
                    # Switch to SINGLE(spk) at t_s + single_enter_hold_s with switch_lead_s
                    trigger_t = max(shot_start + min_hold_s, t_s + single_enter_hold_s - switch_lead_s)
                    raw_events.append({"t": trigger_t, "to_state": "SINGLE", "to_track": spk})

                # If in SINGLE(other) or speaker switch: lead with STACK before the new turn
                lead_trigger = max(shot_start, t_s - switch_lead_s)
                raw_events.append({"t": lead_trigger, "to_state": "STACK", "to_track": None, "for_speaker": spk})

        # Sort raw events by time
        raw_events.sort(key=lambda e: e["t"])

        # Execute state machine enforcing min_hold_s
        timeline: List[Dict[str, Any]] = []
        curr_state = "STACK"
        curr_track: Optional[str] = None
        curr_start = shot_start

        for ev in raw_events:
            ev_t = ev["t"]
            to_st = ev["to_state"]
            to_tr = ev.get("to_track")

            if ev_t <= curr_start:
                continue
            if ev_t >= shot_end:
                break

            # If redundant transition, skip
            if to_st == curr_state and to_tr == curr_track:
                continue

            # Check if this STACK trigger was for switching away from same speaker
            if to_st == "STACK" and ev.get("for_speaker") and curr_state == "SINGLE":
                if ev.get("for_speaker") == curr_track:
                    continue

            # Snap to word boundary if enabled
            if snap_to_word:
                cut_t = snap_time_to_words(ev_t, words)
            else:
                cut_t = ev_t

            # Enforce min_hold_s
            if (cut_t - curr_start) < min_hold_s:
                cut_t = curr_start + min_hold_s

            # Never trigger a cut if remaining time in shot is less than min_hold_s
            if (shot_end - cut_t) < min_hold_s:
                continue

            # Add segment
            timeline.append({
                "t_start": round(curr_start, 4),
                "t_end": round(cut_t, 4),
                "state": curr_state,
                "track": curr_track,
                "tracks": [curr_track] if curr_track else [p1_label, p2_label]
            })

            curr_start = cut_t
            curr_state = to_st
            curr_track = to_tr

        # Final segment to shot end
        timeline.append({
            "t_start": round(curr_start, 4),
            "t_end": round(shot_end, 4),
            "state": curr_state,
            "track": curr_track,
            "tracks": [curr_track] if curr_track else [p1_label, p2_label]
        })

        # Merge any adjacent identical segments
        merged: List[Dict[str, Any]] = []
        for seg in timeline:
            if not merged:
                merged.append(seg)
                continue
            prev = merged[-1]
            if prev["state"] == seg["state"] and prev.get("track") == seg.get("track"):
                prev["t_end"] = seg["t_end"]
            else:
                merged.append(seg)

        # Enforce min_hold_s post-pass (except at shot boundaries)
        # If any internal segment is shorter than min_hold_s, absorb it into previous
        cleaned: List[Dict[str, Any]] = []
        for seg in merged:
            dur = seg["t_end"] - seg["t_start"]
            if dur < min_hold_s and cleaned and seg["t_end"] < shot_end - 1e-3:
                # Absorb into previous segment
                cleaned[-1]["t_end"] = seg["t_end"]
            else:
                cleaned.append(seg)

        layout_segments.extend(cleaned)

    return layout_segments


def generate_layout_artifact(
    turns: List[Dict[str, Any]],
    shots: List[Dict[str, Any]],
    tracks: List[Dict[str, Any]],
    words: List[Dict[str, Any]],
    workdir: Path,
    config: Dict[str, Any],
    src_w: int | None = None,
    src_h: int | None = None,
    fps: float | None = None,
    speech_frames: List[Dict[str, Any]] | None = None,
    scene_position: str = "top",
) -> List[Dict[str, Any]]:
    """Plan layout segments and write ``layout.json``.

    Product path: delegated to :mod:`framing.layout_engine`, which decides per
    shot with hysteresis, counts real co-occurring identities (never duplicate
    panels) and plans contained crop keyframes.

    The returned list keeps the legacy shape
    ``{t_start, t_end, state, track, tracks}`` (+ ``layout_type``/``reason``/
    ``shot_id``) so s10_qa, backend/main.py and the renderer are unaffected.
    """
    from .layout_engine import build_edit_segments

    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    if src_w is None or src_h is None:
        # vision.write_tracks stores the real source size in tracks.json meta.
        meta = {}
        try:
            with open(workdir / "tracks.json", "r", encoding="utf-8") as f:
                meta = (json.load(f).get("_meta") or {})
        except (OSError, json.JSONDecodeError):
            meta = {}
        src_w = int(src_w or meta.get("source_width") or 1920)
        src_h = int(src_h or meta.get("source_height") or 1080)
    if fps is None:
        fps = 30.0

    result = build_edit_segments(
        tracks=tracks,
        shots=shots,
        src_w=int(src_w),
        src_h=int(src_h),
        fps=float(fps),
        config=config,
        speech_frames=speech_frames or [],
        scene_position=scene_position,
    )

    output_payload = {
        "_meta": {
            "config_hash": compute_config_hash(config),
            "versions": get_library_versions(),
            "planner": "layout_engine",
            "diagnostics": result.get("diagnostics", {}),
        },
        "layout_segments": result.get("legacy", []),
    }
    with open(workdir / "layout.json", "w", encoding="utf-8") as f:
        json.dump(output_payload, f, indent=2)

    return result.get("legacy", [])
