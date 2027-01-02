"""Production Python/FFmpeg streaming compositor for UnifiedTimeline documents.

Streams decoded RGB frames directly from FFmpeg without pre-cropping so every
primitive controls its own safe framing, pipes composited 1080x1920 frames back
to FFmpeg with zero-drift audio copy, exports a 10-frame contact sheet for VLM
critique, and verifies output integrity with ffprobe.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import subprocess
import time
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image

from .primitives import render_scene_frame
from .schema import Scene, UnifiedTimeline, load_timeline_file
from .surfaces import AssetCache, FontBank, clamp01


@dataclass(frozen=True)
class VideoProbe:
    width: int
    height: int
    duration: float
    fps: float
    has_audio: bool
    audio_duration: Optional[float]


@dataclass(frozen=True)
class RenderResult:
    output_path: Path
    contact_sheet_path: Optional[Path]
    frames_written: int
    elapsed_sec: float
    probe: VideoProbe
    av_sync_delta_ms: float
    ok: bool
    issues: Tuple[str, ...]
    font_manifest: Dict[str, Dict[str, str]] = field(default_factory=dict)


def probe_video(path: str | Path) -> VideoProbe:
    """Inspect video/audio streams via ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        str(path),
    ]
    raw = subprocess.check_output(cmd, text=True)
    info = json.loads(raw)
    streams = info.get("streams") or []
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if vstream is None:
        raise RuntimeError(f"No video stream found in {path}")

    width = int(vstream["width"])
    height = int(vstream["height"])
    # Match FFmpeg's automatic display-matrix rotation (e.g., phone portrait clips).
    rotation = 0
    tags = vstream.get("tags") or {}
    if tags.get("rotate") is not None:
        try:
            rotation = int(round(float(tags["rotate"])))
        except (TypeError, ValueError):
            rotation = 0
    if rotation == 0:
        for sd in vstream.get("side_data_list") or []:
            if isinstance(sd, dict) and sd.get("rotation") is not None:
                try:
                    rotation = int(round(float(sd["rotation"])))
                    break
                except (TypeError, ValueError):
                    pass
    if abs(rotation) % 180 == 90:
        width, height = height, width
    rate_str = str(vstream.get("avg_frame_rate") or vstream.get("r_frame_rate") or "30/1")
    num, _, den = rate_str.partition("/")
    fps = float(num) / max(1.0, float(den or 1.0))

    fmt_dur = float((info.get("format") or {}).get("duration") or 0.0)
    v_dur = float(vstream.get("duration") or fmt_dur)
    a_dur = float(astream["duration"]) if (astream and astream.get("duration")) else None
    return VideoProbe(
        width=width,
        height=height,
        duration=v_dur,
        fps=fps,
        has_audio=astream is not None,
        audio_duration=a_dur,
    )


def _find_scene_at(scenes: Sequence[Scene], t: float) -> Optional[Scene]:
    for sc in scenes:
        if sc.start <= t < sc.end:
            return sc
    return None


def _select_contact_frames(tl: UnifiedTimeline, total_frames: int, count: int = 10) -> List[int]:
    """Choose representative frame indices covering every major visual beat."""
    if total_frames <= 1:
        return [0]
    chosen: List[int] = []
    # Prefer the midpoints of explicit non-speaker scenes first
    visual_scenes = [s for s in tl.scenes if s.primitive != "speaker_camera"]
    for sc in visual_scenes:
        mid_t = (sc.start + sc.end) / 2.0
        idx = max(0, min(total_frames - 1, int(round(mid_t * tl.fps))))
        if idx not in chosen:
            chosen.append(idx)
    # Fill remaining slots evenly across the timeline
    for k in range(count):
        if len(chosen) >= count:
            break
        idx = int(round((k + 0.5) * total_frames / count))
        idx = max(0, min(total_frames - 1, idx))
        if all(abs(idx - c) >= max(2, total_frames // 25) for c in chosen):
            chosen.append(idx)
    # Ensure exact count (padded if video is very short)
    step = max(1, total_frames // max(1, count))
    cursor = 0
    while len(chosen) < min(count, total_frames) and cursor < total_frames:
        if cursor not in chosen:
            chosen.append(cursor)
        cursor += step
    return sorted(chosen[:count])


def verify_render(
    output_path: str | Path,
    expected_width: int,
    expected_height: int,
    expected_duration: float,
    expect_audio: bool,
) -> Tuple[VideoProbe, float, Tuple[str, ...]]:
    """Level 1 technical verification: dimensions, duration, audio stream, A/V sync."""
    probe = probe_video(output_path)
    issues: List[str] = []
    if probe.width != expected_width or probe.height != expected_height:
        issues.append(
            f"Resolution mismatch: got {probe.width}x{probe.height}, expected {expected_width}x{expected_height}"
        )
    if abs(probe.duration - expected_duration) > 0.12:
        issues.append(
            f"Duration drift: got {probe.duration:.3f}s, expected {expected_duration:.3f}s"
        )
    if expect_audio and not probe.has_audio:
        issues.append("Expected audio stream is missing")
    av_delta_ms = 0.0
    if probe.has_audio and probe.audio_duration is not None:
        av_delta_ms = abs(probe.duration - probe.audio_duration) * 1000.0
        if av_delta_ms > 65.0:
            issues.append(f"Audio/video duration delta too large: {av_delta_ms:.1f}ms")
    return probe, av_delta_ms, tuple(issues)


def render_unified_timeline(
    timeline: UnifiedTimeline,
    source_video: str | Path,
    output_path: str | Path,
    *,
    asset_base_dir: Optional[Path] = None,
    font_dirs: Sequence[Path] = (),
    contact_sheet_path: Optional[str | Path] = None,
    crf: int = 17,
    preset: str = "veryfast",
    threads: int = 6,
    polish_audio: bool = False,
    enable_bed: bool = False,
    sfx_dir: Optional[str | Path] = None,
) -> RenderResult:
    """Execute a UnifiedTimeline JSON plan against source_video and emit an MP4 + contact sheet."""
    t0 = time.monotonic()
    src_path = Path(source_video).resolve()
    out_path = Path(output_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    encode_target = out_path.with_suffix(".pre_audio.mp4") if polish_audio else out_path
    sheet_path = Path(contact_sheet_path).resolve() if contact_sheet_path else None
    if sheet_path:
        sheet_path.parent.mkdir(parents=True, exist_ok=True)

    src_probe = probe_video(src_path)
    total_frames = max(1, int(round(timeline.duration * timeline.fps)))
    src_w, src_h = src_probe.width, src_probe.height

    fonts = FontBank(extra_dirs=font_dirs)
    assets = AssetCache(
        timeline.assets,
        timeline.art_direction,
        base_dir=asset_base_dir or src_path.parent,
    )

    sorted_scenes = sorted(timeline.scenes, key=lambda s: (s.start, s.end))
    trans_sec = float(timeline.art_direction.pacing.transition_sec)

    # Decode raw source video at target fps without early destructive cropping
    read_cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(src_path),
        "-vf",
        f"fps={timeline.fps}",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "-",
    ]

    write_cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-s",
        f"{timeline.width}x{timeline.height}",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(timeline.fps),
        "-i",
        "-",
    ]
    if src_probe.has_audio:
        write_cmd.extend(["-i", str(src_path), "-map", "0:v", "-map", "1:a", "-c:a", "copy"])
        if src_probe.audio_duration is not None and src_probe.audio_duration > timeline.duration + 0.15:
            write_cmd.extend(["-t", f"{timeline.duration:.3f}"])
    else:
        write_cmd.extend(["-map", "0:v"])

    write_cmd.extend([
        "-c:v",
        "libx264",
        "-threads",
        str(threads),
        "-pix_fmt",
        "yuv420p",
        "-crf",
        str(crf),
        "-preset",
        preset,
        "-movflags",
        "+faststart",
        str(encode_target),
    ])

    reader = subprocess.Popen(read_cmd, stdout=subprocess.PIPE)
    writer = subprocess.Popen(write_cmd, stdin=subprocess.PIPE)
    assert reader.stdout is not None and writer.stdin is not None

    frame_bytes = src_w * src_h * 3
    last_raw: Optional[Image.Image] = None

    sheet_indices = _select_contact_frames(timeline, total_frames, count=10) if sheet_path else []
    sheet_map: Dict[int, int] = {frame_idx: slot for slot, frame_idx in enumerate(sheet_indices)}
    thumb_w, thumb_h = 216, 384
    sheet_img = Image.new("RGB", (thumb_w * 5, thumb_h * 2), (10, 12, 18)) if sheet_path else None

    frames_written = 0
    try:
        for i in range(total_frames):
            t = i / float(timeline.fps)
            buf = reader.stdout.read(frame_bytes)
            if len(buf) == frame_bytes:
                raw_frame = Image.frombytes("RGB", (src_w, src_h), buf)
                last_raw = raw_frame
            elif last_raw is not None:
                raw_frame = last_raw
            else:
                raw_frame = Image.new("RGB", (src_w, src_h), (0, 0, 0))

            cur_scene = _find_scene_at(sorted_scenes, t)
            out_frame = render_scene_frame(raw_frame, timeline, t, cur_scene, fonts, assets)

            # Meaning-driven transitions at scene boundaries (cut | crossfade | dip_dark | dip_paper)
            if t > 0.0 and cur_scene is not None and cur_scene.start > 0.0:
                t_style = str((cur_scene.params or {}).get("transition_in", "crossfade")).strip().lower()
                if t_style == "cut":
                    pass  # Intentional crisp hard cut (0ms dissolve)
                elif t_style in ("dip_dark", "dip_paper"):
                    dip_dur = max(0.16, trans_sec * 1.6)
                    dt_in = t - cur_scene.start
                    if dt_in < dip_dur:
                        prev_t = max(0.0, cur_scene.start - 1.0 / timeline.fps)
                        prev_scene = _find_scene_at(sorted_scenes, prev_t)
                        if prev_scene is None or prev_scene.id != cur_scene.id:
                            dip_hex = (
                                timeline.art_direction.palette.paper
                                if t_style == "dip_paper"
                                else timeline.art_direction.palette.dark
                            )
                            dh = dip_hex.lstrip("#")
                            dip_rgb = (int(dh[0:2], 16), int(dh[2:4], 16), int(dh[4:6], 16))
                            dip_img = Image.new("RGB", out_frame.size, dip_rgb)
                            phase = clamp01(dt_in / dip_dur)
                            if phase < 0.45:
                                prev_frame = render_scene_frame(raw_frame, timeline, prev_t, prev_scene, fonts, assets)
                                out_frame = Image.blend(prev_frame, dip_img, clamp01(phase / 0.45))
                            else:
                                out_frame = Image.blend(dip_img, out_frame, clamp01((phase - 0.45) / 0.55))
                elif trans_sec > 0.0 and (t - cur_scene.start) < trans_sec:
                    prev_t = max(0.0, cur_scene.start - 1.0 / timeline.fps)
                    prev_scene = _find_scene_at(sorted_scenes, prev_t)
                    prev_id = prev_scene.id if prev_scene else None
                    if prev_id != cur_scene.id:
                        alpha = clamp01((t - cur_scene.start) / trans_sec)
                        eval_t = prev_t if prev_scene is not None else t
                        prev_frame = render_scene_frame(raw_frame, timeline, eval_t, prev_scene, fonts, assets)
                        out_frame = Image.blend(prev_frame, out_frame, alpha)
            elif trans_sec > 0.0 and t > 0.0 and cur_scene is None:
                recent = [s for s in sorted_scenes if s.end <= t and (t - s.end) < trans_sec]
                if recent:
                    prev_scene = recent[-1]
                    alpha = clamp01((t - prev_scene.end) / trans_sec)
                    prev_t = max(prev_scene.start, prev_scene.end - 1.0 / timeline.fps)
                    prev_frame = render_scene_frame(raw_frame, timeline, prev_t, prev_scene, fonts, assets)
                    out_frame = Image.blend(prev_frame, out_frame, alpha)

            if sheet_img is not None and i in sheet_map:
                slot = sheet_map[i]
                col, row = slot % 5, slot // 5
                sheet_img.paste(
                    out_frame.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS),
                    (col * thumb_w, row * thumb_h),
                )

            writer.stdin.write(out_frame.tobytes())
            frames_written += 1
    finally:
        reader.stdout.close()
        writer.stdin.close()
        r_rc = reader.wait()
        w_rc = writer.wait()

    if w_rc != 0:
        raise RuntimeError(f"FFmpeg encoder exited with code {w_rc} (reader rc={r_rc})")

    if sheet_img is not None and sheet_path is not None:
        sheet_img.save(sheet_path, quality=94)

    extra_issues: List[str] = []
    if polish_audio:
        from .audio_polish import apply_audio_polish

        try:
            audio_res = apply_audio_polish(
                encode_target,
                out_path,
                timeline,
                sfx_dir=sfx_dir,
                enable_bed=enable_bed,
            )
            if not audio_res.ok:
                extra_issues.extend(audio_res.issues)
        finally:
            if encode_target.exists():
                encode_target.unlink(missing_ok=True)

    out_probe, av_delta_ms, issues = verify_render(
        out_path,
        expected_width=timeline.width,
        expected_height=timeline.height,
        expected_duration=timeline.duration,
        expect_audio=src_probe.has_audio,
    )
    all_issues = tuple(list(issues) + extra_issues)
    elapsed = time.monotonic() - t0
    return RenderResult(
        output_path=out_path,
        contact_sheet_path=sheet_path,
        frames_written=frames_written,
        elapsed_sec=elapsed,
        probe=out_probe,
        av_sync_delta_ms=av_delta_ms,
        ok=(len(all_issues) == 0),
        issues=all_issues,
        font_manifest=fonts.manifest(),
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Render a UnifiedTimeline JSON plan via Python/FFmpeg.")
    parser.add_argument("--timeline", required=True, help="Path to UnifiedTimeline JSON file")
    parser.add_argument("--video", required=True, help="Path to raw input video")
    parser.add_argument("--out", required=True, help="Output MP4 path")
    parser.add_argument("--sheet", default="", help="Optional 10-frame contact sheet JPG path")
    parser.add_argument("--assets-dir", default="", help="Optional base directory for relative asset paths")
    parser.add_argument("--font-dir", action="append", default=[], help="Extra font directory")
    parser.add_argument("--crf", type=int, default=17, help="H.264 CRF quality (default 17)")
    parser.add_argument("--preset", default="veryfast", help="x264 preset")
    parser.add_argument("--threads", type=int, default=6, help="Encoder threads")
    parser.add_argument("--polish-audio", action="store_true", help="Apply dialogue cleanup & scene-synced SFX")
    parser.add_argument("--bed", action="store_true", help="Include subtle background music bed with --polish-audio")
    parser.add_argument("--sfx-dir", default="", help="Optional directory containing edit-whoosh/hit/bed.m4a")
    args = parser.parse_args(argv)

    tl_path = Path(args.timeline).resolve()
    tl = load_timeline_file(tl_path)
    res = render_unified_timeline(
        tl,
        source_video=args.video,
        output_path=args.out,
        asset_base_dir=Path(args.assets_dir).resolve() if args.assets_dir else tl_path.parent,
        font_dirs=[Path(d) for d in args.font_dir],
        contact_sheet_path=args.sheet or None,
        crf=args.crf,
        preset=args.preset,
        threads=args.threads,
        polish_audio=args.polish_audio,
        enable_bed=args.bed,
        sfx_dir=args.sfx_dir or None,
    )
    summary = {
        "ok": res.ok,
        "output": str(res.output_path),
        "sheet": str(res.contact_sheet_path) if res.contact_sheet_path else None,
        "frames": res.frames_written,
        "elapsed_sec": round(res.elapsed_sec, 2),
        "width": res.probe.width,
        "height": res.probe.height,
        "duration": round(res.probe.duration, 3),
        "has_audio": res.probe.has_audio,
        "av_sync_delta_ms": round(res.av_sync_delta_ms, 2),
        "font_manifest": res.font_manifest,
        "issues": list(res.issues),
    }
    print(json.dumps(summary, indent=2))
    return 0 if res.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
