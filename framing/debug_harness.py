"""Debug harness for RelatiV vision + layout (Agent 1).

For every test clip it produces, under ``--out-dir``:

- ``<id>.framed.mp4``   the real product output (1080x1920),
- ``<id>.debug.mp4``    the source frames annotated with every detection, track
                        id, the planned crop window and the layout type,
- ``<id>.timeline.json`` one record per frame (detections, track ids, crop
                        window in px + normalised units, layout type,
                        containment flags),
- ``<id>.edit.json``    the §0.1 edit document that preview + render both read,
- ``<id>.report.json``  acceptance numbers (containment %, dwell, flips,
                        keyframe reconstruction error).

Usage::

    python -m framing.debug_harness --clip data/test_clips/two_face.mp4 --out-dir temp/debug
    python -m framing.debug_harness --manifest data/test_clips/manifest.json --out-dir temp/debug
    python -m framing.debug_harness --manifest ... --no-render   # timeline only

Nothing here writes media into git: outputs default to ``temp/debug`` which is
gitignored.
"""

from __future__ import annotations

import argparse
import bisect
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import cv2

from .config import get_binary_paths, load_config
from .debug_overlay import draw_timeline_overlay
from .run import run_pipeline


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _panel_map(plan_frame: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
    """track_id -> {crop_px, face_box, contains_face} for one plan frame."""
    out: Dict[int, Dict[str, Any]] = {}
    state = plan_frame.get("state")
    if state in {"SINGLE", "CONTEXT_STACK"}:
        # plan_frames stores [x1, y1, x2, y2]; the timeline uses [x, y, w, h].
        x1, y1, x2, y2 = (float(v) for v in (plan_frame.get("crop") or [0, 0, 0, 0]))
        crop = [x1, y1, x2 - x1, y2 - y1]
        tid = plan_frame.get("track_id")
        if tid is not None:
            out[int(tid)] = {
                "crop_px": crop,
                "face_box": (plan_frame.get("faces") or [None])[0],
                "contains_face": plan_frame.get("contains_face", True),
                "is_panel": True,
            }
    elif state == "STACK":
        for panel in plan_frame.get("panels") or []:
            tid = panel.get("track_id")
            if tid is None:
                continue
            c = panel.get("crop") or {}
            crop = [c.get("x1", 0), c.get("y1", 0), c.get("w", 0), c.get("h", 0)] if isinstance(c, dict) else list(c)
            out[int(tid)] = {
                "crop_px": crop,
                "face_box": panel.get("face_box"),
                "contains_face": not bool(panel.get("is_unsafe", False)),
                "is_panel": True,
            }
    return out


def _detections_at(tracks: Sequence[Dict[str, Any]], t: float, tol: float,
                   panel_ids: Dict[int, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """All detections within ``tol`` of t (dedup per track), panel tracks first."""
    dets: List[Dict[str, Any]] = []
    for trk in tracks:
        best = None
        for s in trk.get("samples", []):
            if abs(s["t"] - t) <= tol:
                if best is None or abs(s["t"] - t) < abs(best["t"] - t):
                    best = s
        if best is None:
            continue
        tid = int(trk["track_id"])
        dets.append({
            "track_id": tid,
            "identity_id": trk.get("identity_id"),
            "box": best["box"],
            "score": best.get("score", 0.0),
            "bridge": best.get("bridge", False),
            "is_panel": tid in panel_ids,
        })
    dets.sort(key=lambda d: (not d["is_panel"], d["track_id"]))
    return dets


def _normalised_crop(crop_px: Sequence[float], src_w: int, src_h: int) -> List[float]:
    x, y, w, h = (float(v) for v in crop_px[:4])
    return [round(x / src_w, 5), round(y / src_h, 5), round(w / src_w, 5), round(h / src_h, 5)]


def _interp_keyframes(keyframes: Sequence[Dict[str, float]], t: float) -> Optional[List[float]]:
    if not keyframes:
        return None
    if t <= keyframes[0]["t"]:
        k = keyframes[0]
        return [k["x"], k["y"], k["w"], k["h"]]
    if t >= keyframes[-1]["t"]:
        k = keyframes[-1]
        return [k["x"], k["y"], k["w"], k["h"]]
    for i in range(1, len(keyframes)):
        a, b = keyframes[i - 1], keyframes[i]
        if a["t"] <= t <= b["t"]:
            span = max(1e-9, b["t"] - a["t"])
            f = (t - a["t"]) / span
            return [a[k] + (b[k] - a[k]) * f for k in ("x", "y", "w", "h")]
    return None


def _segment_for(edit_doc: Dict[str, Any], t: float) -> Optional[Dict[str, Any]]:
    """Same lookup the renderer uses: the last segment that starts at or before t."""
    segs = edit_doc.get("layout_segments") or []
    if not segs:
        return None
    starts = [float(s["t0"]) for s in segs]
    idx = max(0, min(len(segs) - 1, bisect.bisect_right(starts, t + 1e-6) - 1))
    return segs[idx]


def build_timeline(
    plan: Dict[str, Any],
    tracks: Sequence[Dict[str, Any]],
    edit_doc: Dict[str, Any],
    src_w: int,
    src_h: int,
    fps: float,
    detect_fps: float,
) -> Dict[str, Any]:
    """Frame-by-frame debug timeline (core evidence artefact)."""
    tol = 0.5 / max(1.0, detect_fps) + 1e-3
    records: List[Dict[str, Any]] = []
    keyframe_errors: List[float] = []
    for pf in plan.get("frames", []):
        # frame index -> exact time: the JSON t is rounded and must not be used
        # for segment/keyframe lookup at a segment boundary.
        t = int(pf.get("frame_idx", 0)) / max(1e-9, fps)
        panels = _panel_map(pf)
        dets = _detections_at(tracks, t, tol, panels)
        crops = []
        for tid, info in panels.items():
            crop = info["crop_px"]
            crops.append({
                "track_id": tid,
                "crop_px": [round(float(v), 3) for v in crop],
                "crop_norm": _normalised_crop(crop, src_w, src_h),
                "contains_face": bool(info.get("contains_face", True)),
                "face_box": info.get("face_box"),
                "is_panel": True,
            })
        seg = _segment_for(edit_doc, t)
        records.append({
            "frame": int(pf.get("frame_idx", 0)),
            "t": round(t, 6),
            "layout_type": pf.get("layout_type"),
            "state": pf.get("state"),
            "contains_face": bool(pf.get("contains_face", True)),
            "contains_face_margin": bool(pf.get("contains_face_margin", True)),
            "face_valid": bool(pf.get("face_valid", True)),
            "face_present": bool(pf.get("face_present", bool(pf.get("faces")))),
            "crops": crops,
            "detections": dets,
            "segment": {
                "t0": seg["t0"] if seg else None,
                "t1": seg["t1"] if seg else None,
                "type": seg["type"] if seg else None,
                "reason": (seg or {}).get("reason"),
            },
        })

        # Validate that edit.json keyframes reconstruct the planned crop.
        if seg and crops:
            for entry, crop in zip(seg.get("crops") or [], crops):
                got = _interp_keyframes(entry.get("keyframes") or [], t)
                if got is None:
                    continue
                want = crop["crop_norm"]
                err_px = max(
                    abs(got[0] - want[0]) * src_w,
                    abs(got[1] - want[1]) * src_h,
                    abs(got[2] - want[2]) * src_w,
                    abs(got[3] - want[3]) * src_h,
                )
                keyframe_errors.append(err_px)

    return {
        "records": records,
        "keyframe_max_error_px": round(max(keyframe_errors, default=0.0), 3),
        "keyframe_samples": len(keyframe_errors),
    }


def summarise(timeline: Dict[str, Any], plan: Dict[str, Any], qa: Dict[str, Any]) -> Dict[str, Any]:
    records = timeline["records"]
    cropped = [r for r in records if r["layout_type"] in {"single_face", "stack_2", "facecam_stack"}]
    audited = [r for r in cropped if r.get("face_present", True)]
    contained = [r for r in audited if r["contains_face"]]
    violations = [r for r in audited if not r["contains_face"]]
    source_cut = [r for r in audited if not r["face_valid"]]

    run_lengths: List[Dict[str, Any]] = []
    prev = None
    for r in records:
        if prev is None or r["layout_type"] != prev["layout_type"]:
            run_lengths.append({"t0": r["t"], "t1": r["t"], "type": r["layout_type"]})
        else:
            run_lengths[-1]["t1"] = r["t"]
        prev = r

    internal = run_lengths[:-1]
    return {
        "frames": len(records),
        "cropped_frames": len(cropped),
        "audited_frames": len(audited),
        "audit_coverage_pct": round(100.0 * len(audited) / max(1, len(cropped)), 2),
        "face_partly_outside_source_frames": len(source_cut),
        "face_inside_crop_pct": round(100.0 * len(contained) / max(1, len(audited)), 3),
        "containment_violations": len(violations),
        "violation_times": [round(v["t"], 3) for v in violations[:20]],
        "layout_runs": len(run_lengths),
        "min_internal_run_s": round(min([r["t1"] - r["t0"] for r in internal], default=0.0), 3),
        "run_lengths": [
            {"t0": round(r["t0"], 3), "t1": round(r["t1"], 3), "type": r["type"],
             "dur": round(r["t1"] - r["t0"], 3)}
            for r in run_lengths
        ],
        "keyframe_max_error_px": timeline["keyframe_max_error_px"],
        "qa": {
            "status": qa.get("status"),
            "face_inside_crop_pct": qa.get("face_inside_crop_pct"),
            "fallback_pct": qa.get("fallback_pct"),
            "min_layout_segment_s": qa.get("min_layout_segment_s"),
            "unexplained_layout_flips": qa.get("unexplained_layout_flips"),
            "switches_per_minute": qa.get("switches_per_minute"),
        },
    }


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------
def _open_writer(path: Path, fps: float, w: int, h: int):
    bins = get_binary_paths()
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        bins["ffmpeg"], "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", f"{fps:.6f}",
        "-i", "-", "-c:v", "libx264", "-crf", "20", "-preset", "veryfast",
        "-pix_fmt", "yuv420p", str(path),
    ]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE), bins["ffmpeg"]


def render_debug_video(
    norm_video: Path,
    records: Sequence[Dict[str, Any]],
    out_path: Path,
    fps: float,
    detect_fps: float,
    max_width: int = 960,
) -> Path:
    """Annotated source video: detections + ids + crop window + layout type."""
    cap = cv2.VideoCapture(str(norm_video))
    if not cap.isOpened():
        raise RuntimeError(f"cannot open {norm_video}")
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    scale = min(1.0, max_width / float(src_w))
    out_w = int(round(src_w * scale / 2.0)) * 2
    out_h = int(round(src_h * scale / 2.0)) * 2
    proc, ffmpeg_bin = _open_writer(out_path, fps, out_w, out_h)
    try:
        for rec in records:
            ok, frame = cap.read()
            if not ok:
                break
            annotated = draw_timeline_overlay(frame, rec, rec.get("detections") or [])
            if (out_w, out_h) != (src_w, src_h):
                annotated = cv2.resize(annotated, (out_w, out_h), interpolation=cv2.INTER_AREA)
            proc.stdin.write(annotated.tobytes())
    finally:
        cap.release()
        if proc.stdin:
            proc.stdin.close()
        proc.wait(timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"debug video encode failed for {out_path}")
    return out_path


def render_framed_debug_video(
    framed_video: Path,
    out_path: Path,
) -> Optional[Path]:
    """Small downsized copy of the real product output for eyeballing."""
    if not framed_video.exists():
        return None
    bins = get_binary_paths()
    cmd = [
        bins["ffmpeg"], "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(framed_video), "-vf", "scale=540:-2", "-c:v", "libx264",
        "-crf", "23", "-preset", "veryfast", "-an", str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    return out_path if res.returncode == 0 else None


# ---------------------------------------------------------------------------
# main entry points
# ---------------------------------------------------------------------------
def process_clip(
    clip_path: Path,
    out_dir: Path,
    clip_id: Optional[str] = None,
    config_path: Optional[str] = None,
    render: bool = True,
) -> Dict[str, Any]:
    """Run the pipeline + harness for one clip and return the report."""
    clip_path = Path(clip_path).resolve()
    clip_id = clip_id or clip_path.stem
    workdir = out_dir / clip_id / "work"
    workdir.mkdir(parents=True, exist_ok=True)
    config = load_config(config_path)
    fps_norm = float((config.get("output") or {}).get("fps") or 30.0)

    framed_path = out_dir / clip_id / f"{clip_id}.framed.mp4"
    # The product output stays clean; annotation lives in <id>.debug.mp4 so the
    # framed mp4 is exactly what a user would download.
    run_pipeline(
        clip_path=clip_path,
        output_path=framed_path,
        workdir=workdir,
        config_path=config_path,
        debug_overlay=False,
    )

    plan = json.loads((workdir / "plan.json").read_text())
    tracks = json.loads((workdir / "tracks.json").read_text()).get("tracks", [])
    edit_doc = json.loads((workdir / "edit.json").read_text())
    qa = json.loads((workdir / "qa.json").read_text())
    norm = json.loads((workdir / "norm.json").read_text())

    fps = float(norm.get("fps") or fps_norm)
    detect_fps = float((config.get("faces") or {}).get("detect_fps", 8.0))
    timeline = build_timeline(plan, tracks, edit_doc, int(norm["width"]), int(norm["height"]), fps, detect_fps)

    timeline_path = out_dir / clip_id / f"{clip_id}.timeline.json"
    timeline_path.write_text(json.dumps({
        "clip_id": clip_id,
        "source": str(clip_path),
        "fps": fps,
        "size": [int(norm["width"]), int(norm["height"])],
        "records": timeline["records"],
        "keyframe_max_error_px": timeline["keyframe_max_error_px"],
    }, indent=1))

    # copy the edit document next to the evidence
    (out_dir / clip_id / f"{clip_id}.edit.json").write_text(json.dumps(edit_doc, indent=2))

    debug_video = None
    if render:
        norm_video = Path(norm["normalized_video_path"])
        debug_video = render_debug_video(
            norm_video, timeline["records"],
            out_dir / clip_id / f"{clip_id}.debug.mp4", fps, detect_fps,
        )
        render_framed_debug_video(framed_path, out_dir / clip_id / f"{clip_id}.framed_small.mp4")

    report = summarise(timeline, plan, qa)
    report.update({
        "clip_id": clip_id,
        "source": str(clip_path),
        "evidence": {
            "debug_mp4": str(debug_video) if debug_video else None,
            "framed_mp4": str(framed_path) if render else None,
            "timeline_json": str(timeline_path),
            "edit_json": str(out_dir / clip_id / f"{clip_id}.edit.json"),
            "plan_json": str(workdir / "plan.json"),
            "qa_json": str(workdir / "qa.json"),
        },
    })
    (out_dir / clip_id / f"{clip_id}.report.json").write_text(json.dumps(report, indent=2))
    return report


def process_manifest(
    manifest_path: Path,
    out_dir: Path,
    config_path: Optional[str] = None,
    render: bool = True,
    only: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    manifest = json.loads(Path(manifest_path).read_text())
    clips = manifest.get("clips", [])
    if only:
        wanted = set(only)
        clips = [c for c in clips if c.get("id") in wanted]
    results = []
    for clip in clips:
        clip_path = Path(clip["path"])
        if not clip_path.is_absolute():
            clip_path = (Path(manifest_path).resolve().parents[2] / clip_path)
        if not clip_path.exists():
            results.append({"clip_id": clip.get("id"), "error": f"missing media {clip_path}"})
            continue
        print(f"[harness] {clip.get('id')} <- {clip_path}", file=sys.stderr)
        try:
            results.append(process_clip(clip_path, out_dir, clip.get("id"), config_path, render))
        except Exception as exc:  # keep going: one bad clip must not stop the batch
            import traceback
            traceback.print_exc()
            results.append({"clip_id": clip.get("id"), "error": str(exc)})
    summary = {"manifest": str(manifest_path), "clips": results}
    (Path(out_dir) / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="RelatiV vision/layout debug harness")
    parser.add_argument("--clip", action="append", default=None, help="clip path (repeatable)")
    parser.add_argument("--manifest", default=None, help="manifest JSON with clips[]")
    parser.add_argument("--out-dir", default="temp/debug", help="evidence output directory")
    parser.add_argument("--config", default=None, help="framing config.yaml")
    parser.add_argument("--only", default=None, help="comma separated manifest ids")
    parser.add_argument("--no-render", action="store_true", help="skip the annotated debug mp4 (JSON evidence only)")
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir)
    only = [x for x in (args.only.split(",") if args.only else []) if x]
    if args.manifest:
        summary = process_manifest(Path(args.manifest), out_dir, args.config,
                                   render=not args.no_render, only=only or None)
    else:
        clips = args.clip or []
        if not clips:
            parser.error("provide --clip or --manifest")
        summary = {"clips": [process_clip(Path(c), out_dir, None, args.config,
                                          render=not args.no_render) for c in clips]}
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
