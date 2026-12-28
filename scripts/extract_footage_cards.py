#!/usr/bin/env python3
"""Extract deterministic source-footage cards and mini clips for Nightfall scenes.

Uses only the Python standard library plus ffmpeg/ffprobe. For a source video it
probes the duration, picks deterministic timestamps (evenly spaced, or
scene-aware), extracts vertical still frames (JPEG by default, or WebP when the
ffmpeg build has libwebp) and optionally short muted MP4 clips (default 1.5 s,
540x960), then writes a local manifest.json with relative paths only. The source
video is never copied or modified.

Outputs are for local previews/drafts: write them outside the repository or
under a git-ignored directory such as temp/ or outputs/. Never commit user
footage.

Examples:
    python3 scripts/extract_footage_cards.py \\
        --source /path/to/source.mp4 --out temp/footage-cards/demo --count 8

    python3 scripts/extract_footage_cards.py \\
        --source /path/to/source.mp4 --out /tmp/relativ-cards/demo \\
        --count 8 --scene-aware --no-clips

    python3 scripts/extract_footage_cards.py \\
        --source /path/to/source.mp4 --out temp/footage-cards/demo \\
        --count 6 --fit contain --clip-duration 1.4
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SIZE_RE = re.compile(r"^([1-9][0-9]*)x([1-9][0-9]*)$")
IGNORED_TOP_DIRS = {"temp", "outputs", "cache", "logs"}
IGNORED_DATA_SUBDIRS = ("renders",)
DEFAULT_CARD_SIZE = "1080x1920"
DEFAULT_CLIP_SIZE = "540x960"
DEFAULT_CLIP_DURATION = 1.5
CLIP_DURATION_MIN = 1.2
CLIP_DURATION_MAX = 1.8
BASE_PAD_COLOR = "0x070B1A"  # Nightfall canvas navy


class ToolError(RuntimeError):
    """Fatal, user-facing extraction error."""


def which_or_fail(binary: str) -> str:
    path = shutil.which(binary)
    if not path:
        raise ToolError(f"required binary '{binary}' not found on PATH")
    return path


def parse_size(value: str, label: str) -> tuple[int, int]:
    match = SIZE_RE.match(value)
    if not match:
        raise ToolError(f"{label} must be WIDTHxHEIGHT, e.g. 1080x1920 (got {value!r})")
    width, height = int(match.group(1)), int(match.group(2))
    if width % 2 or height % 2:
        raise ToolError(f"{label} dimensions must be even for video encoding (got {width}x{height})")
    if width < 64 or height < 64 or width > 4096 or height > 4096:
        raise ToolError(f"{label} dimensions out of range 64..4096 (got {width}x{height})")
    return width, height


def is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def check_output_location(out_dir: Path, allow_inside_repo: bool) -> None:
    """Refuse to drop user footage at arbitrary tracked paths inside the repo."""
    if not is_within(out_dir, REPO_ROOT):
        return
    rel = out_dir.resolve().relative_to(REPO_ROOT.resolve())
    parts = rel.parts
    ignored = False
    if parts and parts[0] in IGNORED_TOP_DIRS:
        ignored = True
    elif len(parts) >= 2 and parts[0] == "data" and parts[1] in IGNORED_DATA_SUBDIRS:
        ignored = True
    if ignored:
        return
    if allow_inside_repo:
        return
    raise ToolError(
        "refusing to write extracted user footage inside the repository at "
        f"{rel if parts else '<repo root>'}; choose a directory outside the repo or under "
        "temp/, outputs/, cache/, logs/ or data/renders/ (all git-ignored). "
        "Pass --allow-inside-repo to override."
    )


def run(cmd: list[str], what: str) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        tail = "\n".join(detail[-8:]) if detail else f"exit code {proc.returncode}"
        raise ToolError(f"{what} failed:\n{tail}")
    return proc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_fps(raw: str | None) -> float | None:
    if not raw:
        return None
    if "/" in raw:
        num_s, den_s = raw.split("/", 1)
        try:
            num, den = float(num_s), float(den_s)
        except ValueError:
            return None
        if den == 0:
            return None
        return round(num / den, 3)
    try:
        return round(float(raw), 3)
    except ValueError:
        return None


def probe_source(ffprobe: str, source: Path) -> dict:
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,duration,r_frame_rate,avg_frame_rate:format=duration,size",
        "-of",
        "json",
        str(source),
    ]
    proc = run(cmd, "ffprobe")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ToolError(f"ffprobe returned invalid JSON: {exc}") from exc
    streams = data.get("streams") or []
    if not streams:
        raise ToolError(f"no video stream found in {source}")
    stream = streams[0]
    fmt = data.get("format") or {}
    duration = None
    for candidate in (stream.get("duration"), fmt.get("duration")):
        try:
            value = float(candidate)
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and value > 0:
            duration = value
            break
    if duration is None:
        raise ToolError(f"could not determine video duration for {source}")
    width = stream.get("width")
    height = stream.get("height")
    if not isinstance(width, int) or not isinstance(height, int):
        raise ToolError(f"could not determine video dimensions for {source}")
    fps = parse_fps(stream.get("avg_frame_rate")) or parse_fps(stream.get("r_frame_rate"))
    size_bytes = source.stat().st_size
    try:
        size_bytes = int(fmt.get("size", size_bytes))
    except (TypeError, ValueError):
        pass
    return {
        "duration": duration,
        "width": width,
        "height": height,
        "fps": fps,
        "size_bytes": size_bytes,
    }


def even_timestamps(duration: float, count: int) -> list[float]:
    end_guard = max(0.0, duration - 0.05)
    stamps = []
    for k in range(count):
        t = duration * (k + 0.5) / count
        stamps.append(round(min(max(t, 0.0), end_guard), 3))
    return stamps


def detect_scene_times(ffmpeg: str, source: Path, threshold: float) -> list[float]:
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-nostats",
        "-nostdin",
        "-i",
        str(source),
        "-an",
        "-sn",
        "-dn",
        "-vf",
        f"select='gt(scene,{threshold:.3f})',showinfo",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        # Scene detection is best-effort; caller falls back to even spacing.
        return []
    times = sorted(
        {
            round(float(match), 3)
            for match in re.findall(r"pts_time:([0-9]+(?:\.[0-9]+)?)", proc.stderr)
        }
    )
    return times


def scene_aware_timestamps(ffmpeg: str, source: Path, duration: float, count: int, threshold: float) -> tuple[list[float], list[float]]:
    margin = min(0.05, duration * 0.02)
    raw_scenes = detect_scene_times(ffmpeg, source, threshold)
    scenes = [t for t in raw_scenes if margin <= t <= duration - margin]
    if len(scenes) >= count:
        if count == 1:
            chosen = [scenes[len(scenes) // 2]]
        else:
            chosen = []
            for i in range(count):
                idx = round(i * (len(scenes) - 1) / (count - 1))
                chosen.append(scenes[idx])
            chosen = sorted(set(chosen))
        # Extremely unlikely rounding collision: top up from even spacing.
        if len(chosen) < count:
            for t in even_timestamps(duration, count):
                if t not in chosen:
                    chosen.append(t)
                if len(chosen) == count:
                    break
        chosen = sorted(round(t, 3) for t in chosen[:count])
        return chosen, raw_scenes

    # Fewer cuts than cards: keep discovered cuts, fill by farthest-point sampling
    # over a deterministic evenly spaced candidate pool.
    selected = sorted(set(scenes))
    pool_size = max(count * 6, 24)
    pool = even_timestamps(duration, pool_size)
    while len(selected) < count:
        best_t = None
        best_dist = -1.0
        for candidate in pool:
            if candidate in selected:
                continue
            dist = min((abs(candidate - s) for s in selected), default=float("inf"))
            if dist > best_dist + 1e-9:
                best_dist = dist
                best_t = candidate
        if best_t is None:
            break
        selected.append(best_t)
        selected.sort()
    chosen = sorted(round(t, 3) for t in selected[:count])
    return chosen, raw_scenes


def scale_filter(width: int, height: int, fit: str) -> str:
    if fit == "cover":
        return (
            f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={width}:{height},setsar=1"
        )
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={BASE_PAD_COLOR},setsar=1"
    )


def encode_frame(
    ffmpeg: str,
    source: Path,
    timestamp: float,
    out_path: Path,
    width: int,
    height: int,
    fit: str,
    fmt: str,
    webp_quality: int,
    jpg_quality: int,
) -> None:
    vf = scale_filter(width, height, fit)
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-ss",
        f"{timestamp:.3f}",
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-frames:v",
        "1",
        "-vf",
        vf,
        "-map_metadata",
        "-1",
        "-fflags",
        "+bitexact",
    ]
    if fmt == "webp":
        cmd += ["-c:v", "libwebp", "-quality", str(webp_quality), "-compression_level", "4"]
    else:
        cmd += ["-c:v", "mjpeg", "-q:v", str(jpg_quality)]
    cmd += ["-f", "image2", str(out_path)]
    run(cmd, f"frame extraction at {timestamp:.3f}s")
    if not out_path.is_file() or out_path.stat().st_size <= 0:
        raise ToolError(f"ffmpeg did not produce frame: {out_path}")


def encode_clip(
    ffmpeg: str,
    source: Path,
    start: float,
    duration_total: float,
    clip_duration: float,
    out_path: Path,
    width: int,
    height: int,
    fps: int,
    fit: str,
    crf: int,
) -> None:
    remaining = max(0.0, duration_total - start)
    pad = max(0.0, clip_duration - remaining)
    vf = scale_filter(width, height, fit)
    if pad > 0.001:
        vf += f",tpad=stop_mode=clone:stop_duration={pad:.3f}"
    vf += f",fps={fps}"
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-ss",
        f"{start:.3f}",
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-dn",
        "-t",
        f"{clip_duration:.3f}",
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-map_metadata",
        "-1",
        "-fflags",
        "+bitexact",
        "-flags:v",
        "+bitexact",
        str(out_path),
    ]
    run(cmd, f"clip extraction at {start:.3f}s")
    if not out_path.is_file() or out_path.stat().st_size <= 0:
        raise ToolError(f"ffmpeg did not produce clip: {out_path}")


def check_encoders(ffmpeg: str, fmt: str, clips: bool) -> None:
    proc = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True)
    text = proc.stdout + "\n" + proc.stderr
    needed = []
    if fmt == "webp":
        needed.append("libwebp")
    if clips:
        needed.append("libx264")
    for encoder in needed:
        if not re.search(rf"^\s*V\S*\s+{re.escape(encoder)}\b", text, re.M):
            hint = " Re-run with --format jpg or install an ffmpeg build with libwebp." if encoder == "libwebp" else ""
            raise ToolError(
                f"ffmpeg build does not include the '{encoder}' encoder required for this run.{hint}"
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deterministically extract source-footage cards and muted mini clips.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Write outputs outside the repository or under temp/ or outputs/ (git-ignored).\n"
            "The source video is read-only and never copied into the repository."
        ),
    )
    parser.add_argument("--source", required=True, type=Path, help="source video file (read-only)")
    parser.add_argument("--out", required=True, type=Path, help="output directory (created if missing)")
    parser.add_argument("--count", type=int, default=8, help="number of cards/clips to extract (default: 8, 1-48)")
    parser.add_argument(
        "--scene-aware",
        action="store_true",
        help="pick scene-cut timestamps instead of evenly spaced ones; fills gaps with farthest-point sampling",
    )
    parser.add_argument("--scene-threshold", type=float, default=0.30, help="scene change threshold 0-1 (default: 0.30)")
    parser.add_argument(
        "--format",
        choices=("jpg", "webp"),
        default="jpg",
        help="still image format (default: jpg; webp needs an ffmpeg build with libwebp)",
    )
    parser.add_argument("--card-size", default=DEFAULT_CARD_SIZE, help=f"still frame WxH (default: {DEFAULT_CARD_SIZE})")
    parser.add_argument("--fit", choices=("cover", "contain"), default="cover", help="crop/fill (cover) or letterbox on navy (contain); default: cover")
    parser.add_argument("--no-clips", dest="clips", action="store_false", help="skip mini MP4 clips and only extract stills")
    parser.add_argument(
        "--clip-duration",
        type=float,
        default=DEFAULT_CLIP_DURATION,
        help=f"mini clip length in seconds, {CLIP_DURATION_MIN}-{CLIP_DURATION_MAX} (default: {DEFAULT_CLIP_DURATION})",
    )
    parser.add_argument("--clip-size", default=DEFAULT_CLIP_SIZE, help=f"mini clip WxH (default: {DEFAULT_CLIP_SIZE})")
    parser.add_argument("--fps", type=int, default=30, help="mini clip frame rate (default: 30)")
    parser.add_argument("--crf", type=int, default=23, help="x264 CRF for mini clips (default: 23)")
    parser.add_argument("--webp-quality", type=int, default=86, help="WebP quality 1-100 (default: 86)")
    parser.add_argument("--jpg-quality", type=int, default=2, help="MJPEG -q:v 2 (best) to 31 (worst); default: 2")
    parser.add_argument("--force", action="store_true", help="allow writing into a non-empty output directory")
    parser.add_argument(
        "--allow-inside-repo",
        action="store_true",
        help="override the safety check that blocks tracked paths inside the repository",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run_extraction(args, parser)
    except ToolError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("error: interrupted", file=sys.stderr)
        return 130


def run_extraction(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    source: Path = args.source.expanduser()
    out_dir: Path = args.out.expanduser()
    if not source.is_file():
        raise ToolError(f"source video does not exist or is not a file: {source}")
    if not (1 <= args.count <= 48):
        raise ToolError("--count must be between 1 and 48")
    if not (0.0 < args.scene_threshold < 1.0):
        raise ToolError("--scene-threshold must be between 0 and 1")
    if not (CLIP_DURATION_MIN <= args.clip_duration <= CLIP_DURATION_MAX):
        raise ToolError(
            f"--clip-duration must be between {CLIP_DURATION_MIN:.1f} and {CLIP_DURATION_MAX:.1f} seconds"
        )
    if args.fps < 12 or args.fps > 60:
        raise ToolError("--fps must be between 12 and 60")
    if not (1 <= args.webp_quality <= 100):
        raise ToolError("--webp-quality must be between 1 and 100")
    if not (1 <= args.jpg_quality <= 31):
        raise ToolError("--jpg-quality must be between 1 and 31 (lower is better)")
    if not (0 <= args.crf <= 51):
        raise ToolError("--crf must be between 0 and 51")
    card_w, card_h = parse_size(args.card_size, "--card-size")
    clip_w, clip_h = parse_size(args.clip_size, "--clip-size")

    if out_dir.exists() and not out_dir.is_dir():
        raise ToolError(f"--out exists and is not a directory: {out_dir}")
    check_output_location(out_dir, args.allow_inside_repo)
    if out_dir.is_dir() and any(out_dir.iterdir()) and not args.force:
        raise ToolError(
            f"output directory is not empty: {out_dir} (use --force to overwrite generated cards/clips/manifest)"
        )

    ffmpeg = which_or_fail("ffmpeg")
    ffprobe = which_or_fail("ffprobe")
    check_encoders(ffmpeg, args.format, args.clips)

    info = probe_source(ffprobe, source)
    duration = info["duration"]
    if args.scene_aware:
        timestamps, raw_scenes = scene_aware_timestamps(
            ffmpeg, source, duration, args.count, args.scene_threshold
        )
    else:
        raw_scenes = []
        timestamps = even_timestamps(duration, args.count)

    cards_dir = out_dir / "cards"
    clips_dir = out_dir / "clips"
    cards_dir.mkdir(parents=True, exist_ok=True)
    if args.clips:
        clips_dir.mkdir(parents=True, exist_ok=True)
    digits = max(2, len(str(args.count)))
    ext = args.format
    cards = []
    clips = []

    for index, timestamp in enumerate(timestamps, start=1):
        stem = f"card_{index:0{digits}d}"
        rel_path = f"cards/{stem}.{ext}"
        out_path = out_dir / rel_path
        encode_frame(
            ffmpeg,
            source,
            timestamp,
            out_path,
            card_w,
            card_h,
            args.fit,
            ext,
            args.webp_quality,
            args.jpg_quality,
        )
        cards.append(
            {
                "id": stem,
                "path": rel_path,
                "timestamp_s": round(timestamp, 3),
                "width": card_w,
                "height": card_h,
                "format": ext,
                "bytes": out_path.stat().st_size,
            }
        )

        if args.clips:
            if duration <= args.clip_duration:
                start = 0.0
            else:
                start = min(max(0.0, timestamp - args.clip_duration / 2.0), duration - args.clip_duration)
            start = round(max(0.0, start), 3)
            clip_stem = f"clip_{index:0{digits}d}"
            clip_rel = f"clips/{clip_stem}.mp4"
            clip_path = out_dir / clip_rel
            encode_clip(
                ffmpeg,
                source,
                start,
                duration,
                args.clip_duration,
                clip_path,
                clip_w,
                clip_h,
                args.fps,
                args.fit,
                args.crf,
            )
            clips.append(
                {
                    "id": clip_stem,
                    "path": clip_rel,
                    "timestamp_s": round(timestamp, 3),
                    "start_s": start,
                    "duration_s": round(args.clip_duration, 3),
                    "width": clip_w,
                    "height": clip_h,
                    "fps": args.fps,
                    "muted": True,
                    "bytes": clip_path.stat().st_size,
                }
            )

    manifest = {
        "schema": "relativ.footage_cards.v1",
        "source": {
            "name": source.name,
            "sha256": sha256_file(source),
            "size_bytes": info["size_bytes"],
            "duration_s": round(duration, 3),
            "width": info["width"],
            "height": info["height"],
            "fps": info["fps"],
        },
        "options": {
            "count": args.count,
            "selection": "scene_aware" if args.scene_aware else "even",
            "scene_threshold": args.scene_threshold if args.scene_aware else None,
            "format": ext,
            "card_size": [card_w, card_h],
            "fit": args.fit,
            "clips": bool(args.clips),
            "clip_duration_s": round(args.clip_duration, 3) if args.clips else None,
            "clip_size": [clip_w, clip_h] if args.clips else None,
            "fps": args.fps if args.clips else None,
            "crf": args.crf if args.clips else None,
        },
        "scene_candidates_s": [round(t, 3) for t in raw_scenes],
        "timestamps_s": [round(t, 3) for t in timestamps],
        "cards": cards,
        "clips": clips,
        "usage_note": "Local preview/draft outputs. Paths are relative to this manifest. Do not commit extracted user footage.",
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    total_bytes = sum(p.stat().st_size for p in out_dir.rglob("*") if p.is_file())
    print(f"source: {source.name} ({info['width']}x{info['height']}, {duration:.2f}s)")
    print(f"selection: {'scene-aware' if args.scene_aware else 'even'} -> {len(cards)} cards, {len(clips)} clips")
    print(f"timestamps_s: {', '.join(f'{t:.2f}' for t in timestamps)}")
    print(f"out: {out_dir} ({total_bytes / 1024:.1f} KB including manifest)")
    print(f"manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
