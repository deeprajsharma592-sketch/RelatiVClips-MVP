"""Measure every edit stage on real clips (docs/TIMING.md source).

Run::

    WHISPER_MODEL=base .venv_edit/bin/python -m backend.pipeline.profile_stages \
        --out temp/agent3_profile/timings.json

It times, per clip: source hash, audio extract, transcription cold/warm, S1
normalize, S2 shot detection, S3 face detection/tracking, a deterministic layout
plan from those tracks, captions, fx, proxy generation, the full cheap-stage
pipeline cold/warm (content-hash cache), and one final ffmpeg encode. Framing
stages are imported from ``framing/`` read-only; this file never edits them.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from .edit_cache import EditCache, source_sha256
from .edit_stages import (
    ClipWindow,
    Providers,
    default_captions_provider,
    default_fx_provider,
    ensure_proxy,
    run_edit_stages,
)
from .events import EventBus

REPO = Path(__file__).resolve().parents[2]

DEFAULT_CLIPS = [
    ("seg_41s", REPO / "cache/segments/2593ed911adb21d8.mp4"),
    ("seg_29s", REPO / "cache/segments/2ca0a03c9758a750.mp4"),
    ("seg_36s", REPO / "cache/segments/33cea9870e9b3b92.mp4"),
    ("seg_17s", REPO / "cache/segments/4eb4561a77eb17bb.mp4"),
    ("seg_22s", REPO / "cache/segments/59dd0c9adb4b2143.mp4"),
    ("fixture_5s", REPO / "data/fixtures/sample_5s.mp4"),
]


def _time(fn: Callable[[], Any]) -> tuple[Any, float, str]:
    started = time.perf_counter()
    try:
        return fn(), time.perf_counter() - started, ""
    except Exception as error:
        return None, time.perf_counter() - started, f"{type(error).__name__}: {error}"


def _ffmpeg() -> str:
    return os.environ.get("FFMPEG_PATH") or shutil.which("ffmpeg") or "ffmpeg"


def _audio_extract(clip: Path, destination: Path, duration: float) -> None:
    command = [
        _ffmpeg(), "-y", "-hide_banner", "-loglevel", "error",
        "-t", f"{duration:.3f}", "-i", str(clip),
        "-vn", "-ac", "1", "-ar", "16000", str(destination),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or "")[-400:])


def _probe_duration(path: Path) -> float:
    command = [
        os.environ.get("FFPROBE_PATH") or shutil.which("ffprobe") or "ffprobe",
        "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    return float((result.stdout or "0").strip() or 0)


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _layout_from_tracks(
    tracks: list[dict[str, Any]], width: int, height: int, duration: float
) -> dict[str, Any]:
    """A deterministic measurement planner; Agent 1 owns the product planner."""
    usable = [track for track in tracks if track.get("samples")]
    if not usable or width <= 0 or height <= 0:
        return {
            "layout_segments": [
                {"t0": 0.0, "t1": duration, "type": "blur_fit", "crops": []}
            ],
            "provenance": "profile_fallback_blur_fit",
        }

    usable.sort(key=lambda track: track.get("start_s", 0.0))
    chosen = usable[:2]
    aspect = (9.0 / 16.0) * (height / width)  # normalised width / height
    crops = []
    unsafe = False
    for track in chosen:
        boxes = []
        for sample in track.get("samples", []):
            x, y, w, h = (float(v) for v in sample["box"][:4])
            boxes.append((x / width, y / height, w / width, h / height))
        if not boxes:
            unsafe = True
            break
        cx = statistics.median(_clamp(box[0] + box[2] / 2) for box in boxes)
        cy = statistics.median(_clamp(box[1] + box[3] / 2) for box in boxes)
        face_w = statistics.median(box[2] for box in boxes)
        face_h = statistics.median(box[3] for box in boxes)
        target_h = min(1.0, max(face_h * 1.45, 0.12))
        target_w = target_h * aspect
        if face_w > target_w or face_h > target_h:
            unsafe = True
            break
        x0 = _clamp(cx - target_w / 2, 0.0, 1.0 - target_w)
        y0 = _clamp(cy - target_h / 2, 0.0, 1.0 - target_h)
        crops.append(
            {
                "track_id": int(track.get("track_id") or len(crops) + 1),
                "keyframes": [
                    {"t": 0.0, "x": round(x0, 4), "y": round(y0, 4), "w": round(target_w, 4), "h": round(target_h, 4)},
                    {"t": round(duration, 4), "x": round(x0, 4), "y": round(y0, 4), "w": round(target_w, 4), "h": round(target_h, 4)},
                ],
            }
        )

    if unsafe or not crops:
        return {
            "layout_segments": [
                {"t0": 0.0, "t1": duration, "type": "blur_fit", "crops": []}
            ],
            "provenance": "profile_unsafe_crop_blur_fit",
        }
    layout_type = "single_face" if len(crops) == 1 else "stack_2"
    return {
        "layout_segments": [
            {"t0": 0.0, "t1": duration, "type": layout_type, "crops": crops}
        ],
        "provenance": "profile_median_crop",
    }


def _framing_stages(clip: Path, workdir: Path) -> dict[str, Any]:
    from framing.config import load_config
    from framing.s1_normalize import normalize_media
    from framing.s2_shots import detect_shots
    from framing.s3_faces import detect_and_track_faces

    config = load_config(None)
    workdir.mkdir(parents=True, exist_ok=True)
    stages: dict[str, Any] = {}

    norm, seconds, error = _time(lambda: normalize_media(str(clip), workdir, config))
    stages["normalize"] = {"seconds": seconds, "error": error}
    if error or norm is None:
        return stages

    shots, seconds, error = _time(
        lambda: detect_shots(norm["normalized_video_path"], workdir, config)
    )
    stages["scene_detect"] = {"seconds": seconds, "error": error, "shots": len(shots or [])}

    tracks, seconds, error = _time(
        lambda: detect_and_track_faces(norm["normalized_video_path"], shots or [], workdir, config)
    )
    stages["face_detect_track"] = {
        "seconds": seconds,
        "error": error,
        "tracks": len(tracks or []),
    }
    layout, seconds, error = _time(
        lambda: _layout_from_tracks(
            tracks or [],
            int(norm.get("width") or 0),
            int(norm.get("height") or 0),
            float(norm.get("duration_s") or 0),
        )
    )
    stages["layout_plan"] = {"seconds": seconds, "error": error}
    stages["_layout"] = layout
    stages["_norm"] = norm
    stages["_tracks"] = tracks
    return stages


def _proxy_decode_benchmark(path: Path) -> float:
    command = [
        _ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", str(path),
        "-f", "null", "-",
    ]
    started = time.perf_counter()
    subprocess.run(command, capture_output=True, text=True)
    return time.perf_counter() - started


def profile_clip(
    clip_id: str,
    clip_path: Path,
    *,
    workdir: Path,
    cache: EditCache,
    render_benchmark: bool = True,
) -> dict[str, Any]:
    row: dict[str, Any] = {"clip_id": clip_id, "path": str(clip_path)}
    if not clip_path.is_file():
        row["error"] = "missing clip"
        return row
    duration = _probe_duration(clip_path)
    row["duration_s"] = round(duration, 3)
    row["size_mb"] = round(clip_path.stat().st_size / (1024 * 1024), 3)

    digest, seconds, error = _time(lambda: source_sha256(clip_path))
    row["hash"] = {"seconds": seconds, "sha256": digest, "error": error}

    clip_dir = workdir / clip_id
    clip_dir.mkdir(parents=True, exist_ok=True)
    audio = clip_dir / "audio.wav"
    _, seconds, error = _time(lambda: _audio_extract(clip_path, audio, duration))
    row["audio_extract"] = {"seconds": seconds, "error": error}

    transcript = None
    if audio.is_file():
        from .transcription import transcribe_audio

        transcript, seconds, error = _time(
            lambda: transcribe_audio(str(audio), task_id=f"prof_{clip_id}")
        )
        row["transcribe_cold"] = {
            "seconds": seconds,
            "error": error,
            "segments": len((transcript or {}).get("segments") or []),
            "words": sum(
                len(segment.get("words") or [])
                for segment in (transcript or {}).get("segments") or []
            ),
            "vad_fallback": (transcript or {}).get("vad_fallback"),
        }
        _, seconds, error = _time(lambda: transcribe_audio(str(audio), task_id=f"prof_{clip_id}"))
        row["transcribe_warm"] = {"seconds": seconds, "error": error}

    framing = _framing_stages(clip_path, clip_dir / "framing")
    row["framing"] = {key: value for key, value in framing.items() if not key.startswith("_")}
    layout = framing.get("_layout")
    norm = framing.get("_norm") or {}
    tracks = framing.get("_tracks") or []
    # The framing pipeline normalizes to a constant cadence; its layout timeline
    # is the normalized video's timeline. Use the same source/duration for the
    # edit document so boundaries agree (this was the seg_41s mismatch).
    pipeline_source = str(norm.get("normalized_video_path") or clip_path)
    pipeline_duration = float(norm.get("duration_s") or duration)
    row["pipeline_source"] = pipeline_source
    row["pipeline_duration_s"] = round(pipeline_duration, 4)

    if transcript is not None:
        captions, seconds, error = _time(
            lambda: default_captions_provider(
                ClipWindow(clip_id, pipeline_source, 0.0, pipeline_duration),
                transcript,
                "hormozi",
            )
        )
        row["captions_plan"] = {
            "seconds": seconds,
            "error": error,
            "groups": len(captions or []),
        }
        document_base = {
            "clip_id": clip_id,
            "duration": pipeline_duration,
            "layout_segments": (layout or {}).get("layout_segments", []),
        }
        _, seconds, error = _time(
            lambda: default_fx_provider(
                ClipWindow(clip_id, pipeline_source, 0.0, pipeline_duration),
                document_base,
                captions or [],
                "hormozi",
            )
        )
        row["fx_plan"] = {"seconds": seconds, "error": error}

    proxy, seconds, error = _time(
        lambda: ensure_proxy(
            ClipWindow(clip_id, str(clip_path), 0.0, duration), cache, target_height=540
        )
    )
    row["proxy_cold"] = {"seconds": seconds, "error": error, "path": proxy}
    if proxy:
        row["proxy_mb"] = round(Path(proxy).stat().st_size / (1024 * 1024), 3)
        _, seconds, error = _time(lambda: _proxy_decode_benchmark(Path(proxy)))
        row["proxy_decode"] = {"seconds": seconds, "error": error}
    _, seconds, error = _time(lambda: _proxy_decode_benchmark(clip_path))
    row["source_decode"] = {"seconds": seconds, "error": error}

    # Full cheap-stage pipeline cold then warm (content-hash cache).
    if transcript is not None and layout is not None:
        providers = Providers(
            transcript=lambda clip, progress: transcript,
            layout=lambda clip, transcript, progress: layout,
        )
        clip_window = ClipWindow(clip_id, pipeline_source, 0.0, pipeline_duration)
        cold, seconds, error = _time(
            lambda: run_edit_stages(
                clip_window,
                run_id=f"prof_cold_{clip_id}",
                cache=cache,
                bus=EventBus(),
                providers=providers,
            )
        )
        row["pipeline_cold"] = {
            "seconds": seconds,
            "error": error,
            "ok": bool(cold and cold.ok),
            "errors": list(cold.errors if cold else []),
            "stage_timings": {item.stage: round(item.seconds, 4) for item in (cold.timings if cold else [])},
        }
        warm, seconds, error = _time(
            lambda: run_edit_stages(
                clip_window,
                run_id=f"prof_warm_{clip_id}",
                cache=cache,
                bus=EventBus(),
                providers=providers,
            )
        )
        row["pipeline_warm"] = {
            "seconds": seconds,
            "error": error,
            "ok": bool(warm and warm.ok),
            "errors": list(warm.errors if warm else []),
            "stage_timings": {item.stage: round(item.seconds, 4) for item in (warm.timings if warm else [])},
            "cached": {item.stage: item.cached for item in (warm.timings if warm else [])},
        }

    def _seconds(path: str, field: str = "seconds") -> float:
        node: Any = row
        for part in path.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        return float(node.get(field) or 0.0) if isinstance(node, dict) else 0.0

    if "pipeline_cold" in row and row["pipeline_cold"].get("ok"):
        # Cold end-to-end = every heavy stage + the cheap pipeline (which owns
        # layout/captions/fx policy, normalized proxy and edit.json).
        cold_total = (
            _seconds("audio_extract")
            + _seconds("transcribe_cold")
            + _seconds("framing.normalize")
            + _seconds("framing.scene_detect")
            + _seconds("framing.face_detect_track")
            + _seconds("framing.layout_plan")
            + _seconds("pipeline_cold")
        )
        warm_total = _seconds("pipeline_warm")
        row["end_to_end"] = {
            "cold_s": round(cold_total, 4),
            "warm_s": round(warm_total, 4),
            "speedup": round(cold_total / warm_total, 1) if warm_total > 0 else None,
        }

    if render_benchmark:
        from .edit_render import _fallback_ffmpeg

        window = min(5.0, max(1.0, duration))
        output = clip_dir / "render_5s.mp4"
        _, seconds, error = _time(
            lambda: _fallback_ffmpeg(str(clip_path), 0.0, window, output)
        )
        row["render_5s"] = {
            "seconds": seconds,
            "error": error,
            "output_mb": round(output.stat().st_size / (1024 * 1024), 3) if output.is_file() else 0,
        }
        output.unlink(missing_ok=True)

    row["cache"] = cache.stats()
    return row


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    paths = [
        ("hash", "seconds"),
        ("audio_extract", "seconds"),
        ("transcribe_cold", "seconds"),
        ("transcribe_warm", "seconds"),
        ("framing.normalize", "seconds"),
        ("framing.scene_detect", "seconds"),
        ("framing.face_detect_track", "seconds"),
        ("framing.layout_plan", "seconds"),
        ("captions_plan", "seconds"),
        ("fx_plan", "seconds"),
        ("proxy_cold", "seconds"),
        ("source_decode", "seconds"),
        ("proxy_decode", "seconds"),
        ("render_5s", "seconds"),
        ("pipeline_cold", "seconds"),
        ("pipeline_warm", "seconds"),
        ("end_to_end_cold", "cold_s"),
        ("end_to_end_warm", "warm_s"),
    ]
    summary: dict[str, Any] = {}
    for name, field in paths:
        values = []
        for row in rows:
            node: Any = row
            parts = ["end_to_end"] if name.startswith("end_to_end.") else name.split(".")
            if name.startswith("end_to_end_"):
                parts = ["end_to_end"]
            for part in parts:
                node = node.get(part) if isinstance(node, dict) else None
            if isinstance(node, dict) and isinstance(node.get(field), (int, float)):
                values.append(float(node[field]))
        if values:
            summary[name] = {
                "n": len(values),
                "mean_s": round(statistics.mean(values), 4),
                "median_s": round(statistics.median(values), 4),
                "max_s": round(max(values), 4),
                "total_s": round(sum(values), 4),
            }
    ranked = sorted(
        (
            (name, data["mean_s"])
            for name, data in summary.items()
            if name
            not in {
                "pipeline_cold",
                "pipeline_warm",
                "end_to_end",
                "end_to_end_cold",
                "end_to_end_warm",
            }
        ),
        key=lambda item: item[1],
        reverse=True,
    )
    return {"stages": summary, "top_by_mean": ranked}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(REPO / "temp" / "agent3_profile" / "timings.json"))
    parser.add_argument("--cache-dir", default=str(REPO / "temp" / "agent3_profile" / "cache"))
    parser.add_argument("--no-render", action="store_true", help="skip the 5s encode benchmark")
    parser.add_argument("--clips", default="", help="comma-separated id=path overrides")
    args = parser.parse_args()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("EDIT_CACHE_DIR", str(out.parent / "transcript_cache"))
    workdir = out.parent / "work"
    workdir.mkdir(parents=True, exist_ok=True)
    cache = EditCache(args.cache_dir)

    clips = list(DEFAULT_CLIPS)
    if args.clips:
        clips = []
        for item in args.clips.split(","):
            clip_id, _, path = item.partition("=")
            clips.append((clip_id.strip(), Path(path.strip())))

    started = time.perf_counter()
    rows = []
    for clip_id, path in clips:
        print(f"[profile] {clip_id}: {path}")
        row = profile_clip(
            clip_id,
            path,
            workdir=workdir,
            cache=cache,
            render_benchmark=not args.no_render,
        )
        rows.append(row)
        print(
            f"  cold={row.get('pipeline_cold', {}).get('seconds')} "
            f"warm={row.get('pipeline_warm', {}).get('seconds')} "
            f"render={row.get('render_5s', {}).get('seconds')}"
        )

    payload = {
        "generated_at": time.time(),
        "command": "WHISPER_MODEL=base .venv_edit/bin/python -m backend.pipeline.profile_stages",
        "python": sys.version.split()[0],
        "whisper_model": os.environ.get("WHISPER_MODEL", "turbo"),
        "wall_seconds": round(time.perf_counter() - started, 3),
        "clips": rows,
        "summary": aggregate(rows),
        "cache": cache.stats(),
    }
    out.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"[profile] wrote {out} in {payload['wall_seconds']}s")
    print("[profile] top stages by mean seconds:")
    for name, mean in payload["summary"]["top_by_mean"][:8]:
        print(f"  {name:32s} {mean:8.3f}s")


if __name__ == "__main__":
    main()
