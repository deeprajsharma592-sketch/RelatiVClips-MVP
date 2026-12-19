"""
S1 Normalize — Pure function of (clip_path, workdir, config) -> norm.json (spec-0.1).
Normalizes to constant frame rate, 8-bit yuv420p, upright orientation, even dimensions,
and extracts mono 16 kHz WAV for VAD.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config import get_binary_paths


def probe_media(file_path: str | Path) -> Dict[str, Any]:
    """Run ffprobe to extract stream and format metadata as JSON."""
    bins = get_binary_paths()
    cmd = [
        bins["ffprobe"],
        "-v", "error",
        "-show_streams",
        "-show_entries", "format=duration,size,bit_rate,tags",
        "-of", "json",
        str(file_path),
    ]

    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {file_path}: {res.stderr}")

    return json.loads(res.stdout)


def ensure_even_dimensions(width: int, height: int) -> Tuple[int, int]:
    """Ensure width and height are even integers (U13 requirement)."""
    even_w = int(width) if int(width) % 2 == 0 else int(width) - 1
    even_h = int(height) if int(height) % 2 == 0 else int(height) - 1
    return max(2, even_w), max(2, even_h)


def rebase_timestamps(
    items: List[Dict[str, Any]],
    clip_start_s: float,
    clip_duration_s: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """
    Rebase timestamped dictionaries (e.g. words.json, impact.json)
    to clip start time 0.0 (U12 requirement).
    """
    rebased: List[Dict[str, Any]] = []
    for item in items:
        new_item = dict(item)
        if "start" in item and "end" in item:
            s = float(item["start"]) - clip_start_s
            e = float(item["end"]) - clip_start_s
            if clip_duration_s is not None and (e <= 0.0 or s >= clip_duration_s):
                continue
            new_item["start"] = max(0.0, round(s, 4))
            new_item["end"] = max(0.0, round(e, 4))
            rebased.append(new_item)
        elif "t" in item:
            t = float(item["t"]) - clip_start_s
            if clip_duration_s is not None and (t < 0.0 or t > clip_duration_s):
                continue
            new_item["t"] = max(0.0, round(t, 4))
            rebased.append(new_item)
        else:
            rebased.append(new_item)

    return rebased


def extract_rotation(video_stream: Dict[str, Any]) -> int:
    """Extract display rotation degrees from stream tags or side data."""
    tags = video_stream.get("tags") or {}
    rotate_str = tags.get("rotate") or tags.get("ROTATION")
    if rotate_str:
        try:
            return int(float(rotate_str)) % 360
        except ValueError:
            pass

    side_data_list = video_stream.get("side_data_list") or []
    for sd in side_data_list:
        if "rotation" in sd:
            try:
                return int(float(sd["rotation"])) % 360
            except ValueError:
                pass

    return 0


def _can_copy_video(path: Path, video: Dict[str, Any], fps: float, ffprobe: str) -> bool:
    """Confirm the actual presentation cadence before bypassing a lossy encode."""
    try:
        count = int(video["nb_frames"])
        if not (
            video["codec_name"] == "h264" and video["pix_fmt"] == "yuv420p"
            and video.get("field_order") in (None, "unknown", "progressive")
            and video.get("sample_aspect_ratio") in ("1:1", None)
            and video["width"] % 2 == video["height"] % 2 == 0
            and extract_rotation(video) == 0 and float(video["start_time"]) == 0
            and 1 < count <= 18000 and abs(float(video["duration"]) * fps - count) < .01
        ):
            return False
        # Average FPS alone also matches variable-rate sources. Packet PTS may
        # arrive out of order for B frames, so compare in presentation order.
        result = subprocess.run([
            ffprobe, "-v", "error", "-select_streams", "v:0",
            "-show_entries", "packet=pts_time", "-of", "csv=p=0", str(path),
        ], capture_output=True, text=True, timeout=15, check=True)
        pts = sorted(float(line.split(",")[0]) for line in result.stdout.splitlines())
        return len(pts) == count and all(abs(t * fps - i) < .01 for i, t in enumerate(pts))
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        return False


def normalize_media(
    clip_path: str | Path,
    workdir: str | Path,
    config: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Normalize video to constant frame rate, even dimensions, 8-bit yuv420p, upright frames.
    Extracts 16 kHz mono WAV.
    Writes norm.json to workdir.
    """
    clip_path = Path(clip_path).resolve()
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)

    if not clip_path.exists():
        raise FileNotFoundError(f"Clip not found: {clip_path}")

    probe = probe_media(clip_path)
    streams = probe.get("streams", [])

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video_stream:
        raise ValueError(f"Input {clip_path} rejected: no video stream found.")

    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    has_audio = audio_stream is not None

    orig_w = int(video_stream.get("width", 0))
    orig_h = int(video_stream.get("height", 0))
    rotation = extract_rotation(video_stream)

    # Determine input FPS — preserve exact rational rate (e.g. 30000/1001)
    # instead of rounding 29.97 -> 30.0, which causes progressive A/V drift.
    r_fps = video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate") or "30/1"
    if r_fps in ("0/0", "0", ""):
        r_fps = video_stream.get("r_frame_rate") or "30/1"
    try:
        num, den = map(float, r_fps.split("/"))
        raw_fps = num / den if den != 0 else 30.0
    except Exception:
        raw_fps = 30.0
        r_fps = "30/1"

    norm_cfg = config.get("normalize", {})
    min_fps = float(norm_cfg.get("target_fps_min", 24))
    max_fps = float(norm_cfg.get("target_fps_max", 60))
    default_fps = float(norm_cfg.get("default_fps", 30))

    if raw_fps <= 0 or not (1 <= raw_fps <= 240):
        target_fps = default_fps
        target_fps_str = str(int(default_fps))
    elif raw_fps < min_fps:
        target_fps = min_fps
        target_fps_str = str(int(min_fps))
    elif raw_fps > max_fps:
        target_fps = max_fps
        target_fps_str = str(int(max_fps))
    else:
        target_fps = raw_fps
        target_fps_str = r_fps if "/" in str(r_fps) else f"{raw_fps:.6f}"

    norm_video_path = workdir / "norm.mp4"
    audio_wav_path = workdir / "audio_16k.wav"

    bins = get_binary_paths()

    # 1. Convert video to constant frame rate, even dims, 8-bit yuv420p
    # FFmpeg auto-rotates by default unless -noautorotate is passed.
    vf_filters = [
        "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "format=yuv420p",
    ]

    preset = os.getenv("FRAMING_FFMPEG_PRESET", os.getenv("FFMPEG_PRESET", "veryfast")).strip() or "veryfast"
    from framing import s9_render
    encoder_args = list(s9_render._get_h264_encoder_args(bins["ffmpeg"], crf=18, preset=preset))
    software_args = ["-c:v", "libx264", "-preset", preset, "-crf", "18", "-pix_fmt", "yuv420p"]
    base_cmd = [
        bins["ffmpeg"], "-y",
        "-i", str(clip_path),
        "-vf", ",".join(vf_filters),
        "-r", target_fps_str,
        "-fps_mode", "cfr",
    ]
    tail_args: list[str] = []

    if has_audio:
        tail_args.extend(["-af", "aresample=async=1:first_pts=0", "-c:a", "aac", "-b:a", "160k", "-ar", "48000"])
    else:
        tail_args.extend(["-an"])

    tail_args.extend(["-movflags", "+faststart", str(norm_video_path)])

    ffmpeg_cmd = [*base_cmd, *encoder_args, *tail_args]
    copied_video = False
    if raw_fps == target_fps and _can_copy_video(clip_path, video_stream, target_fps, bins["ffprobe"]):
        copy_cmd = [bins["ffmpeg"], "-y", "-i", str(clip_path), "-map", "0:v:0",
                    "-map", "0:a:0?", "-c:v", "copy", *tail_args]
        try:
            res_norm = subprocess.run(copy_cmd, capture_output=True, text=True, timeout=60)
            copied_video = res_norm.returncode == 0
        except subprocess.TimeoutExpired:
            pass  # Fall back to regular normalization below.
    if not copied_video:
        res_norm = subprocess.run(ffmpeg_cmd, capture_output=True, text=True, timeout=360)
    if res_norm.returncode and "Unrecognized option 'fps_mode'" in res_norm.stderr:
        # Ubuntu 22.04 GPU VMs ship FFmpeg 4.4.
        ffmpeg_cmd[ffmpeg_cmd.index("-fps_mode")] = "-vsync"
        res_norm = subprocess.run(ffmpeg_cmd, capture_output=True, text=True, timeout=360)
    if res_norm.returncode and encoder_args != software_args:
        s9_render._BEST_H264_ENCODER = "libx264"
        sw_cmd = [*base_cmd, *software_args, *tail_args]
        if "-vsync" in ffmpeg_cmd and "-fps_mode" in sw_cmd:
            sw_cmd[sw_cmd.index("-fps_mode")] = "-vsync"
        res_norm = subprocess.run(sw_cmd, capture_output=True, text=True, timeout=360)
    if res_norm.returncode != 0:
        raise RuntimeError(f"FFmpeg normalization failed: {res_norm.stderr}")

    # 2. Extract 16 kHz mono WAV for VAD
    if has_audio:
        wav_cmd = [
            bins["ffmpeg"], "-y",
            "-i", str(norm_video_path),
            "-vn",
            "-ac", "1",
            "-ar", "16000",
            "-c:a", "pcm_s16le",
            str(audio_wav_path),
        ]
        res_wav = subprocess.run(wav_cmd, capture_output=True, text=True, timeout=60)
        if res_wav.returncode != 0:
            audio_wav_path = None
    else:
        audio_wav_path = None

    # Probe normalized file for ground truth dimensions & frame count
    norm_probe = probe_media(norm_video_path)
    norm_v_stream = next(s for s in norm_probe.get("streams", []) if s.get("codec_type") == "video")
    norm_w = int(norm_v_stream.get("width"))
    norm_h = int(norm_v_stream.get("height"))
    duration_s = float(norm_probe.get("format", {}).get("duration", 0.0))

    is_portrait = norm_h > norm_w

    norm_artifact = {
        "clip_path": str(clip_path),
        "normalized_video_path": str(norm_video_path),
        "video_stream_copied": copied_video,
        "audio_wav_path": str(audio_wav_path) if audio_wav_path else None,
        "width": norm_w,
        "height": norm_h,
        "fps": target_fps,
        "fps_str": target_fps_str,
        "duration_s": duration_s,
        "has_audio": has_audio,
        "is_portrait": is_portrait,
        "original_metadata": {
            "width": orig_w,
            "height": orig_h,
            "rotation": rotation,
            "raw_fps": raw_fps,
        },
        "config_hash": config.get("_meta", {}).get("config_hash", ""),
        "versions": config.get("_meta", {}).get("versions", {}),
    }

    norm_json_path = workdir / "norm.json"
    with open(norm_json_path, "w", encoding="utf-8") as f:
        json.dump(norm_artifact, f, indent=2)

    return norm_artifact
