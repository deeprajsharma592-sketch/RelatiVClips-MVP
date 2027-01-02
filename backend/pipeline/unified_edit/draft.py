"""Low-res 480p draft renderer & localized single-beat FFmpeg pickup splice engine.

Structured in two cleanly separable layers:
  - Layer 1 (Draft): 480p vertical/horizontal layout-exact draft rendering via the
    actual Unified Edit renderer (`render_scene_frame` / `render_unified_timeline`),
    closed-GOP encoding for future safe segment reuse, and atomic verified metadata.
  - Layer 2 (Segment Reuse): Targeted single-beat pickup rendering that compares the
    actual cached timeline & asset fingerprints, validates trusted approved sources
    and locked-version invariants, splices untouched prefix/suffix segments safely
    (closed-GOP stream copy first, frame-exact filter_complex splice second), muxes
    exact source audio (or full dialogue/SFX polish), verifies frame count/sync, and
    seamlessly falls back to a full render on ANY mismatch or failure.

Pure stdlib + Pillow + existing unified_edit modules + local ffmpeg/ffprobe subprocesses.
Zero external network or LLM calls.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
import hashlib
import hmac
import json
import logging
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from PIL import Image

from .compositor import VideoProbe, _find_scene_at, _select_contact_frames, probe_video, render_unified_timeline, verify_render
from .primitives import render_scene_frame
from .revisions import SceneLockedError
from .schema import Scene, UnifiedTimeline, timeline_from_dict, timeline_to_dict
from .surfaces import AssetCache, FontBank, clamp01

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants & Exceptions
# ---------------------------------------------------------------------------

CACHE_FORMAT_VERSION = "1"
RENDERER_ID = "unified_draft_v1"
META_SUFFIX = ".render_meta.json"

DEFAULT_DRAFT_SHORT_SIDE = 480
DEFAULT_DRAFT_CRF = 28
DEFAULT_DRAFT_PRESET = "ultrafast"
DEFAULT_EXPORT_CRF = 17
DEFAULT_EXPORT_PRESET = "veryfast"
DEFAULT_MAX_DIRTY_RATIO = 0.70


class UntrustedSourceError(ValueError):
    """Raised when a source video or asset fails path, existence, or integrity checks."""


class VersionMismatchError(RuntimeError):
    """Raised when explicit version_id or timeline_hash does not match the active target."""


class LockedArtifactError(RuntimeError):
    """Raised when an operation attempts to overwrite a base or locked artifact."""


# ---------------------------------------------------------------------------
# Section A: Common Safety, Hashing, Probing, Audio & Frame-Range Rendering
# ---------------------------------------------------------------------------


def _resolve_binary(name: str, env_var: str) -> str:
    override = os.getenv(env_var, "").strip()
    if override:
        return override
    return shutil.which(name) or name


def metadata_path_for(video_path: str | Path) -> Path:
    """Return the sidecar render-metadata path for a rendered MP4."""
    p = Path(video_path).resolve()
    return p.with_name(f"{p.name}{META_SUFFIX}")


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _stable_json_hash(obj: Any, *, length: int = 16) -> str:
    blob = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:length]


def canonical_timeline_hash(timeline: UnifiedTimeline) -> str:
    return _stable_json_hash(timeline_to_dict(timeline), length=16)


def compute_source_map_hash(source_map: Optional[Mapping[str, Any]]) -> str:
    """Match EditSession/router span hash formula when source_map is supplied."""
    if not source_map:
        return "none"
    spans = source_map.get("spans") or []
    payload = [
        {
            "span_id": sp.get("span_id"),
            "source_id": sp.get("source_id"),
            "source_start": round(float(sp.get("source_start", 0.0)), 4),
            "source_end": round(float(sp.get("source_end", 0.0)), 4),
        }
        for sp in spans
    ]
    return _stable_json_hash(payload, length=12)


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        mode="w",
        encoding="utf-8",
        delete=False,
    ) as tmp:
        json.dump(payload, tmp, indent=2, sort_keys=True, ensure_ascii=False)
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, path)
    return path


def _safe_temp_mp4(target_path: Path, tag: str) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(
        dir=target_path.parent,
        prefix=f".{target_path.stem}.{tag}.",
        suffix=".mp4",
    )
    os.close(fd)
    return Path(name)


def validate_trusted_source(
    source_video: str | Path,
    *,
    allowed_roots: Optional[Sequence[str | Path]] = None,
    expected_sha256: Optional[str] = None,
) -> Path:
    """Strictly verify source_video is a local regular file inside allowed_roots with optional SHA-256."""
    raw = str(source_video or "").strip()
    if not raw or "://" in raw:
        raise UntrustedSourceError(f"Only local trusted source files are allowed: {raw!r}")
    p = Path(raw)
    if not p.exists():
        raise UntrustedSourceError(f"Source video does not exist: {raw!r}")
    resolved = p.resolve(strict=True)
    if not resolved.is_file():
        raise UntrustedSourceError(f"Source video is not a regular file: {resolved}")
    if allowed_roots is not None:
        roots = [Path(r).resolve() for r in allowed_roots if str(r).strip()]
        if not roots or not any(resolved.is_relative_to(r) for r in roots):
            raise UntrustedSourceError(f"Source video outside trusted roots: {resolved}")
    if resolved.stat().st_size <= 0:
        raise UntrustedSourceError(f"Source video is empty: {resolved}")
    if expected_sha256:
        actual = file_sha256(resolved)
        if not hmac.compare_digest(actual.lower(), expected_sha256.strip().lower()):
            raise UntrustedSourceError(
                f"Source video SHA-256 mismatch: expected {expected_sha256[:12]}, got {actual[:12]}"
            )
    return resolved


def _scene_assets(params):
    for key in ("asset_id", "cutout_asset_id", "pip_asset_id", "mask_asset_id", "visual_asset_id"):
        if params.get(key):
            yield str(params[key])
    steps = params.get("screen_steps")
    if isinstance(steps, list):
        for step in steps:
            aid = step.get("asset_id") if isinstance(step, dict) else step
            if isinstance(aid, str) and aid.strip():
                yield aid.strip()


def validate_timeline_assets(
    timeline: UnifiedTimeline,
    *,
    asset_base_dir: Path,
    allowed_asset_roots: Optional[Sequence[str | Path]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Validate referenced local asset files and return SHA-256 fingerprints per asset_id."""
    referenced: Set[str] = set()
    for sc in timeline.scenes:
        referenced.update(_scene_assets(sc.params))

    roots = (
        [Path(r).resolve() for r in allowed_asset_roots if str(r).strip()]
        if allowed_asset_roots is not None
        else None
    )
    fingerprints: Dict[str, Dict[str, Any]] = {}
    for aid in sorted(referenced):
        ref = timeline.assets.get(aid)
        if ref is None:
            raise UntrustedSourceError(f"Timeline references unknown asset_id: {aid!r}")
        raw = str(ref.path or "").strip()
        if not raw or "://" in raw:
            raise UntrustedSourceError(f"Remote or empty asset path rejected for {aid!r}: {raw!r}")
        cand = Path(raw)
        if not cand.is_file():
            cand = asset_base_dir / raw
        if not cand.exists():
            raise UntrustedSourceError(f"Asset file missing for {aid!r}: {raw!r}")
        resolved = cand.resolve(strict=True)
        if not resolved.is_file():
            raise UntrustedSourceError(f"Asset path is not a regular file for {aid!r}: {resolved}")
        if roots is not None and (not roots or not any(resolved.is_relative_to(r) for r in roots)):
            raise UntrustedSourceError(f"Asset {aid!r} outside trusted asset roots: {resolved}")
        st = resolved.stat()
        fingerprints[aid] = {
            "path": str(resolved),
            "sha256": file_sha256(resolved),
            "size": int(st.st_size),
            "cutout_mode": ref.cutout_mode,
            "crop_box": list(ref.crop_box) if ref.crop_box is not None else None,
        }
    return fingerprints


def _default_gop_frames(fps: int) -> int:
    """Use short 0.5s GOPs (max 15 frames) for crisp keyframe-aligned beat pickups."""
    return max(1, min(int(fps), 15))


def _build_profile(
    *,
    mode: str,
    width: int,
    height: int,
    fps: int,
    crf: int,
    preset: str,
    gop_frames: int,
    closed_gop: bool,
    polish_audio: bool,
    enable_bed: bool,
    draft_short_side: Optional[int],
) -> Dict[str, Any]:
    return {
        "mode": mode,
        "width": int(width),
        "height": int(height),
        "fps": int(fps),
        "codec": "libx264",
        "pix_fmt": "yuv420p",
        "profile": "high" if closed_gop else "default",
        "crf": int(crf),
        "preset": str(preset),
        "gop_frames": int(gop_frames),
        "closed_gop": bool(closed_gop),
        "timescale": int(fps) * 1024 if closed_gop else 0,
        "polish_audio": bool(polish_audio),
        "enable_bed": bool(enable_bed),
        "draft_short_side": int(draft_short_side) if draft_short_side is not None else None,
    }


def _video_encode_args(
    *,
    width: int,
    height: int,
    fps: int,
    crf: int,
    preset: str,
    threads: int,
    gop_frames: int,
    closed_gop: bool,
) -> List[str]:
    args = [
        "-c:v", "libx264",
        "-threads", str(max(1, int(threads))),
        "-pix_fmt", "yuv420p",
        "-crf", str(int(crf)),
        "-preset", str(preset),
        "-fps_mode", "cfr",
        "-r", str(int(fps)),
    ]
    if closed_gop:
        args.extend([
            "-profile:v", "high",
            "-bf", "0",
            "-g", str(int(gop_frames)),
            "-keyint_min", str(int(gop_frames)),
            "-sc_threshold", "0",
            "-x264-params", "open-gop=0:scenecut=0:repeat-headers=1",
            "-video_track_timescale", str(int(fps) * 1024),
        ])
    return args


def probe_stream_details(path: str | Path) -> Dict[str, Any]:
    """Inspect detailed video/audio stream properties via ffprobe."""
    ffprobe = _resolve_binary("ffprobe", "FFPROBE_PATH")
    cmd = [
        ffprobe, "-v", "error", "-print_format", "json",
        "-show_streams", "-show_format", str(path),
    ]
    raw = subprocess.check_output(cmd, text=True, timeout=30)
    info = json.loads(raw)
    streams = info.get("streams") or []
    vs = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if vs is None:
        raise RuntimeError(f"No video stream found in {path}")

    width = int(vs["width"])
    height = int(vs["height"])
    rotation = 0
    tags = vs.get("tags") or {}
    if tags.get("rotate") is not None:
        try:
            rotation = int(round(float(tags["rotate"])))
        except (TypeError, ValueError):
            rotation = 0
    if rotation == 0:
        for sd in vs.get("side_data_list") or []:
            if isinstance(sd, dict) and sd.get("rotation") is not None:
                try:
                    rotation = int(round(float(sd["rotation"])))
                    break
                except (TypeError, ValueError):
                    pass
    if abs(rotation) % 180 == 90:
        width, height = height, width

    rate_str = str(vs.get("avg_frame_rate") or vs.get("r_frame_rate") or "30/1")
    num, _, den = rate_str.partition("/")
    fps = float(num) / max(1.0, float(den or 1.0))

    fmt_dur = float((info.get("format") or {}).get("duration") or 0.0)
    v_dur = float(vs.get("duration") or fmt_dur)
    a_dur = float(astream["duration"]) if (astream and astream.get("duration")) else None
    a_start = float(astream.get("start_time") or 0.0) if astream else 0.0
    v_start = float(vs.get("start_time") or 0.0)
    return {
        "codec_name": str(vs.get("codec_name") or ""),
        "profile": str(vs.get("profile") or ""),
        "pix_fmt": str(vs.get("pix_fmt") or ""),
        "width": width,
        "height": height,
        "fps": fps,
        "r_frame_rate": str(vs.get("r_frame_rate") or ""),
        "time_base": str(vs.get("time_base") or ""),
        "sample_aspect_ratio": str(vs.get("sample_aspect_ratio") or "1:1"),
        "color_space": str(vs.get("color_space") or ""),
        "duration": v_dur,
        "video_start_time": v_start,
        "has_audio": astream is not None,
        "audio_duration": a_dur,
        "audio_start_time": a_start,
        "audio_codec_name": str(astream.get("codec_name") or "") if astream else "",
        "nb_frames": int(vs["nb_frames"]) if str(vs.get("nb_frames") or "").isdigit() else None,
    }


def count_video_frames(path: str | Path) -> int:
    """Exact decoded/packet frame count via ffprobe."""
    ffprobe = _resolve_binary("ffprobe", "FFPROBE_PATH")
    out = subprocess.check_output(
        [
            ffprobe, "-v", "error", "-select_streams", "v:0",
            "-count_packets", "-show_entries", "stream=nb_read_packets",
            "-of", "csv=p=0", str(path),
        ],
        text=True,
        timeout=30,
    ).strip()
    if out.isdigit():
        return int(out)
    out2 = subprocess.check_output(
        [
            ffprobe, "-v", "error", "-select_streams", "v:0",
            "-count_frames", "-show_entries", "stream=nb_read_frames",
            "-of", "csv=p=0", str(path),
        ],
        text=True,
        timeout=60,
    ).strip()
    return int(out2) if out2.isdigit() else 0


def list_keyframe_indices(path: str | Path, fps: int) -> List[int]:
    """Return sorted 0-based frame indices of verified keyframe packets."""
    ffprobe = _resolve_binary("ffprobe", "FFPROBE_PATH")
    raw = subprocess.check_output(
        [
            ffprobe, "-v", "error", "-select_streams", "v:0",
            "-show_entries", "packet=pts_time,flags",
            "-of", "csv=p=0", str(path),
        ],
        text=True,
        timeout=30,
    )
    keyframes: List[int] = []
    idx = 0
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(",")
        flags = parts[1] if len(parts) > 1 else ""
        pts_time = parts[0]
        if "K" in flags:
            if pts_time and pts_time != "N/A":
                try:
                    k_idx = int(round(float(pts_time) * fps))
                    if k_idx not in keyframes:
                        keyframes.append(k_idx)
                except ValueError:
                    keyframes.append(idx)
            else:
                keyframes.append(idx)
        idx += 1
    return sorted(keyframes)


def load_render_metadata(video_path: str | Path) -> Optional[Dict[str, Any]]:
    meta_path = metadata_path_for(video_path)
    if not meta_path.is_file():
        return None
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def write_render_metadata(video_path: str | Path, meta: Mapping[str, Any]) -> Path:
    return _atomic_write_json(metadata_path_for(video_path), meta)


def _check_output_not_locked(
    out_path: Path,
    *,
    target_timeline_hash: str,
    target_source_map_hash: str,
    target_profile: Mapping[str, Any],
) -> None:
    """Refuse to overwrite an existing locked artifact belonging to a different version/profile."""
    if not out_path.exists():
        return
    existing = load_render_metadata(out_path)
    if not existing or not existing.get("locked_version"):
        return
    same_target = (
        existing.get("timeline_hash") == target_timeline_hash
        and existing.get("source_map_hash") == target_source_map_hash
        and existing.get("profile") == dict(target_profile)
    )
    if not same_target:
        raise LockedArtifactError(
            f"Refusing to overwrite locked artifact {out_path.name} "
            f"(locked version={existing.get('version_id')!r}, hash={str(existing.get('timeline_hash') or '')[:12]})"
        )


def _check_expected_version(
    *,
    version_id: str,
    timeline_hash: str,
    expected_version_id: Optional[str],
    expected_timeline_hash: Optional[str],
) -> None:
    if expected_version_id is not None and version_id != expected_version_id:
        raise VersionMismatchError(
            f"Version mismatch: expected {expected_version_id!r}, got {version_id!r}"
        )
    if expected_timeline_hash is not None and timeline_hash != expected_timeline_hash:
        raise VersionMismatchError(
            f"Timeline hash mismatch: expected {expected_timeline_hash!r}, got {timeline_hash!r}"
        )


def _verify_cached_artifact_integrity(
    video_path: Path,
    meta: Mapping[str, Any],
) -> Optional[str]:
    """Return failure reason string if video or sidecar fails integrity checks, else None."""
    if str(meta.get("cache_format_version") or "") != CACHE_FORMAT_VERSION:
        return "cache_format_mismatch"
    if not video_path.is_file() or video_path.stat().st_size <= 0:
        return "missing_base_render"
    expected_size = meta.get("output_size")
    if expected_size is not None and int(video_path.stat().st_size) != int(expected_size):
        return "base_output_size_mismatch"
    expected_sha = str(meta.get("output_sha256") or "")
    if not expected_sha:
        return "missing_base_output_hash"
    if not hmac.compare_digest(file_sha256(video_path).lower(), expected_sha.lower()):
        return "base_output_hash_mismatch"
    return None


def _compose_frame_with_transition(
    raw_frame: Image.Image,
    timeline: UnifiedTimeline,
    sorted_scenes: Sequence[Scene],
    t: float,
    fonts: FontBank,
    assets: AssetCache,
) -> Image.Image:
    """Exact replica of compositor.py frame + transition logic using render_scene_frame."""
    trans_sec = float(timeline.art_direction.pacing.transition_sec)
    cur_scene = _find_scene_at(sorted_scenes, t)
    out_frame = render_scene_frame(raw_frame, timeline, t, cur_scene, fonts, assets)

    if t > 0.0 and cur_scene is not None and cur_scene.start > 0.0:
        t_style = str((cur_scene.params or {}).get("transition_in", "crossfade")).strip().lower()
        if t_style == "cut":
            pass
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
    return out_frame


def _read_last_source_frame(src_path: Path, src_w: int, src_h: int, fps: int) -> Optional[Image.Image]:
    """Decode the very last available frame from src_path as fallback when source ends early."""
    ffmpeg = _resolve_binary("ffmpeg", "FFMPEG_PATH")
    cmd = [
        ffmpeg, "-nostdin", "-v", "error",
        "-sseof", "-1", "-i", str(src_path),
        "-vf", f"fps={fps}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ]
    try:
        raw = subprocess.check_output(cmd, timeout=30)
    except Exception:
        return None
    frame_bytes = src_w * src_h * 3
    if frame_bytes <= 0 or len(raw) < frame_bytes:
        return None
    n = len(raw) // frame_bytes
    tail = raw[(n - 1) * frame_bytes : n * frame_bytes]
    return Image.frombytes("RGB", (src_w, src_h), tail)


def _render_frame_range_to_video(
    timeline: UnifiedTimeline,
    source_video: Path,
    video_only_out: Path,
    *,
    start_frame: int,
    end_frame: int,
    out_w: int,
    out_h: int,
    asset_base_dir: Path,
    font_dirs: Sequence[Path],
    crf: int,
    preset: str,
    threads: int,
    gop_frames: int,
    closed_gop: bool,
    contact_sheet_path: Optional[Path] = None,
) -> Tuple[int, Dict[str, Dict[str, str]]]:
    """Render exact half-open frame range [start_frame, end_frame) using the actual unified renderer."""
    ffmpeg = _resolve_binary("ffmpeg", "FFMPEG_PATH")
    src_probe = probe_video(source_video)
    src_w, src_h = src_probe.width, src_probe.height
    total_frames = max(1, int(round(timeline.duration * timeline.fps)))
    s_f = max(0, int(start_frame))
    e_f = max(s_f + 1, min(total_frames, int(end_frame)))

    fonts = FontBank(extra_dirs=font_dirs)
    typ = timeline.art_direction.typography
    for name in (typ.sans_font, typ.serif_italic_font, typ.display_font):
        fonts.resolve(name)
    assets = AssetCache(timeline.assets, timeline.art_direction, base_dir=asset_base_dir)
    sorted_scenes = sorted(timeline.scenes, key=lambda s: (s.start, s.end))

    if s_f == 0 and e_f == total_frames:
        vf = f"fps={timeline.fps}"
    else:
        vf = f"fps={timeline.fps},trim=start_frame={s_f}:end_frame={e_f},setpts=PTS-STARTPTS"

    read_cmd = [
        ffmpeg, "-nostdin", "-v", "error",
        "-i", str(source_video),
        "-vf", vf,
        "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ]
    write_cmd = [
        ffmpeg, "-nostdin", "-v", "error", "-y",
        "-f", "rawvideo", "-s", f"{out_w}x{out_h}", "-pix_fmt", "rgb24",
        "-r", str(timeline.fps), "-i", "-",
        "-an",
        *_video_encode_args(
            width=out_w,
            height=out_h,
            fps=timeline.fps,
            crf=crf,
            preset=preset,
            threads=threads,
            gop_frames=gop_frames,
            closed_gop=closed_gop,
        ),
        "-movflags", "+faststart",
        str(video_only_out),
    ]

    reader = subprocess.Popen(read_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    writer = subprocess.Popen(write_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert reader.stdout is not None and writer.stdin is not None

    frame_bytes = src_w * src_h * 3
    last_raw: Optional[Image.Image] = None
    needs_resize = (out_w != timeline.width or out_h != timeline.height)

    sheet_indices = _select_contact_frames(timeline, total_frames, count=10) if contact_sheet_path else []
    sheet_map = {frame_idx: slot for slot, frame_idx in enumerate(sheet_indices)}
    thumb_w, thumb_h = 216, 384
    sheet_img = Image.new("RGB", (thumb_w * 5, thumb_h * 2), (10, 12, 18)) if contact_sheet_path else None

    frames_written = 0
    write_error: Optional[BaseException] = None
    try:
        for i in range(s_f, e_f):
            t = i / float(timeline.fps)
            buf = reader.stdout.read(frame_bytes)
            if len(buf) == frame_bytes:
                raw_frame = Image.frombytes("RGB", (src_w, src_h), buf)
                last_raw = raw_frame
            elif last_raw is not None:
                raw_frame = last_raw
            else:
                tail = _read_last_source_frame(source_video, src_w, src_h, timeline.fps)
                raw_frame = tail if tail is not None else Image.new("RGB", (src_w, src_h), (0, 0, 0))
                last_raw = raw_frame

            out_frame = _compose_frame_with_transition(raw_frame, timeline, sorted_scenes, t, fonts, assets)
            if sheet_img is not None and i in sheet_map:
                slot = sheet_map[i]
                col, row = slot % 5, slot // 5
                sheet_img.paste(
                    out_frame.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS),
                    (col * thumb_w, row * thumb_h),
                )
            if needs_resize:
                out_frame = out_frame.resize((out_w, out_h), Image.Resampling.BILINEAR)
            writer.stdin.write(out_frame.tobytes())
            frames_written += 1
    except BaseException as exc:
        write_error = exc
        raise
    finally:
        if reader.stdout:
            reader.stdout.close()
        if writer.stdin:
            try:
                writer.stdin.close()
            except BrokenPipeError:
                pass
        r_err = reader.stderr.read().decode("utf-8", "replace") if reader.stderr else ""
        w_err = writer.stderr.read().decode("utf-8", "replace") if writer.stderr else ""
        r_rc = reader.wait()
        w_rc = writer.wait()
        if write_error is None and (w_rc != 0 or r_rc != 0):
            raise RuntimeError(f"FFmpeg range render failed (reader rc={r_rc} {r_err.strip()!r}, writer rc={w_rc} {w_err.strip()!r})")

    if sheet_img is not None and contact_sheet_path is not None:
        contact_sheet_path.parent.mkdir(parents=True, exist_ok=True)
        sheet_img.save(contact_sheet_path, quality=94)

    return frames_written, fonts.manifest()


def _mux_video_with_source_audio(
    video_only_path: Path,
    source_video: Path,
    out_path: Path,
    timeline: UnifiedTimeline,
    *,
    polish_audio: bool = False,
    enable_bed: bool = False,
    sfx_dir: Optional[str | Path] = None,
) -> Tuple[bool, Tuple[str, ...]]:
    """Mux exact video stream with untouched source audio (or apply full dialogue/SFX polish)."""
    ffmpeg = _resolve_binary("ffmpeg", "FFMPEG_PATH")
    src_details = probe_stream_details(source_video)
    total_frames = max(1, int(round(timeline.duration * timeline.fps)))
    exact_dur = total_frames / float(timeline.fps)
    has_src_audio = bool(src_details["has_audio"])

    encode_target = _safe_temp_mp4(out_path, "pre_audio") if polish_audio else out_path
    try:
        cmd: List[str] = [ffmpeg, "-nostdin", "-v", "error", "-y", "-i", str(video_only_path)]
        if has_src_audio:
            cmd.extend(["-i", str(source_video)])
            a_start = float(src_details.get("audio_start_time") or 0.0)
            a_dur = src_details.get("audio_duration")
            can_copy_audio = (
                abs(a_start) <= 0.005
                and a_dur is not None
                and abs(float(a_dur) - exact_dur) <= 0.05
            )
            if can_copy_audio:
                cmd.extend(["-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "copy"])
            else:
                # Re-anchor on container clock and lock exact duration so zero drift or early-speech shift occurs
                af = (
                    f"[1:a]aresample=48000:first_pts=0,aformat=channel_layouts=stereo,"
                    f"apad=whole_dur={exact_dur:.6f},atrim=0:{exact_dur:.6f},asetpts=PTS-STARTPTS[aout]"
                )
                cmd.extend([
                    "-filter_complex", af,
                    "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                ])
        else:
            cmd.extend(["-map", "0:v", "-c:v", "copy"])
        cmd.extend(["-movflags", "+faststart", str(encode_target)])
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not encode_target.is_file() or encode_target.stat().st_size == 0:
            raise RuntimeError(f"FFmpeg audio mux failed (rc={proc.returncode}): {proc.stderr.strip()}")

        extra_issues: Tuple[str, ...] = ()
        expect_audio = has_src_audio
        if polish_audio:
            from .audio_polish import apply_audio_polish

            audio_res = apply_audio_polish(
                encode_target,
                out_path,
                timeline,
                sfx_dir=sfx_dir,
                enable_bed=enable_bed,
            )
            extra_issues = tuple(audio_res.issues)
            expect_audio = bool(audio_res.has_audio)
            if not audio_res.ok:
                raise RuntimeError(f"Audio polish verification failed: {extra_issues}")
        return expect_audio, extra_issues
    finally:
        if polish_audio and encode_target.exists():
            encode_target.unlink(missing_ok=True)


def _current_font_manifest(timeline: UnifiedTimeline, font_dirs: Sequence[Path]) -> Dict[str, Dict[str, str]]:
    fonts = FontBank(extra_dirs=font_dirs)
    typ = timeline.art_direction.typography
    for name in (typ.sans_font, typ.serif_italic_font, typ.display_font):
        fonts.resolve(name)
    return fonts.manifest()


def _verify_rendered_output(
    out_path: Path,
    *,
    expected_width: int,
    expected_height: int,
    expected_duration: float,
    expected_frames: int,
    expect_audio: bool,
) -> Tuple[VideoProbe, float, Tuple[str, ...]]:
    probe, av_delta_ms, issues_t = verify_render(
        out_path,
        expected_width=expected_width,
        expected_height=expected_height,
        expected_duration=expected_duration,
        expect_audio=expect_audio,
    )
    issues = list(issues_t)
    actual_frames = count_video_frames(out_path)
    if actual_frames != expected_frames:
        issues.append(f"Frame count mismatch: got {actual_frames}, expected {expected_frames}")
    return probe, av_delta_ms, tuple(issues)


# ---------------------------------------------------------------------------
# Section B (Layer 1 — Separable): Low-Res 480p Draft Renderer
# ---------------------------------------------------------------------------


def compute_draft_dimensions(
    width: int,
    height: int,
    *,
    short_side: int = DEFAULT_DRAFT_SHORT_SIDE,
) -> Tuple[int, int]:
    """Compute aspect-preserving even draft dimensions without upscaling."""
    w = int(width)
    h = int(height)
    ss = int(short_side)
    if w <= 0 or h <= 0:
        raise ValueError(f"Invalid dimensions: {w}x{h}")
    if ss <= 0:
        raise ValueError(f"short_side must be > 0, got {ss}")
    current_short = min(w, h)
    if current_short <= ss:
        return (max(2, (w // 2) * 2), max(2, (h // 2) * 2))
    scale = ss / float(current_short)
    dw = max(2, int(round((w * scale) / 2.0)) * 2)
    dh = max(2, int(round((h * scale) / 2.0)) * 2)
    return (dw, dh)


@dataclass(frozen=True)
class DraftRenderResult:
    output_path: Path
    metadata_path: Path
    contact_sheet_path: Optional[Path]
    strategy: str  # full_draft | full_export | cache_hit | pickup_gop_copy | pickup_filter_splice | full_fallback
    fallback_reason: Optional[str]
    version_id: str
    timeline_hash: str
    source_map_hash: str
    width: int
    height: int
    fps: int
    frames_written: int
    frames_rendered: int
    frames_reused: int
    elapsed_sec: float
    probe: VideoProbe
    av_sync_delta_ms: float
    ok: bool
    issues: Tuple[str, ...]
    font_manifest: Dict[str, Dict[str, str]] = field(default_factory=dict)
    locked_version: bool = False
    dirty_scene_id: Optional[str] = None
    dirty_frame_range: Optional[Tuple[int, int]] = None
    splice_frame_range: Optional[Tuple[int, int]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "output_path": str(self.output_path),
            "metadata_path": str(self.metadata_path),
            "contact_sheet_path": str(self.contact_sheet_path) if self.contact_sheet_path else None,
            "strategy": self.strategy,
            "fallback_reason": self.fallback_reason,
            "version_id": self.version_id,
            "timeline_hash": self.timeline_hash,
            "source_map_hash": self.source_map_hash,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "frames_written": self.frames_written,
            "frames_rendered": self.frames_rendered,
            "frames_reused": self.frames_reused,
            "elapsed_sec": round(self.elapsed_sec, 3),
            "probe": asdict(self.probe),
            "av_sync_delta_ms": round(self.av_sync_delta_ms, 2),
            "ok": self.ok,
            "issues": list(self.issues),
            "font_manifest": self.font_manifest,
            "locked_version": self.locked_version,
            "dirty_scene_id": self.dirty_scene_id,
            "dirty_frame_range": list(self.dirty_frame_range) if self.dirty_frame_range else None,
            "splice_frame_range": list(self.splice_frame_range) if self.splice_frame_range else None,
        }


def _render_full_internal(
    timeline: UnifiedTimeline,
    source_video: Path,
    output_path: Path,
    *,
    version_id: str,
    timeline_hash: str,
    source_map_hash: str,
    source_sha256: str,
    asset_fingerprints: Dict[str, Dict[str, Any]],
    asset_base_dir: Path,
    font_dirs: Sequence[Path],
    out_w: int,
    out_h: int,
    mode: str,
    draft_short_side: Optional[int],
    crf: int,
    preset: str,
    threads: int,
    gop_frames: int,
    closed_gop: bool,
    polish_audio: bool,
    enable_bed: bool,
    sfx_dir: Optional[str | Path],
    contact_sheet_path: Optional[Path],
    locked_version: bool,
    strategy: str,
    fallback_reason: Optional[str] = None,
    use_unmodified_compositor: bool = False,
) -> DraftRenderResult:
    t0 = time.monotonic()
    total_frames = max(1, int(round(timeline.duration * timeline.fps)))
    exact_dur = total_frames / float(timeline.fps)
    profile = _build_profile(
        mode=mode,
        width=out_w,
        height=out_h,
        fps=timeline.fps,
        crf=crf,
        preset=preset,
        gop_frames=gop_frames,
        closed_gop=closed_gop,
        polish_audio=polish_audio,
        enable_bed=enable_bed,
        draft_short_side=draft_short_side,
    )
    _check_output_not_locked(
        output_path,
        target_timeline_hash=timeline_hash,
        target_source_map_hash=source_map_hash,
        target_profile=profile,
    )

    tmp_final = _safe_temp_mp4(output_path, "final")
    tmp_video = _safe_temp_mp4(output_path, "vonly")
    try:
        if use_unmodified_compositor and out_w == timeline.width and out_h == timeline.height and not closed_gop:
            comp_res = render_unified_timeline(
                timeline,
                source_video=source_video,
                output_path=tmp_final,
                asset_base_dir=asset_base_dir,
                font_dirs=font_dirs,
                contact_sheet_path=contact_sheet_path,
                crf=crf,
                preset=preset,
                threads=threads,
                polish_audio=polish_audio,
                enable_bed=enable_bed,
                sfx_dir=sfx_dir,
            )
            font_manifest = comp_res.font_manifest
            frames_written = comp_res.frames_written
            expect_audio = comp_res.probe.has_audio
            extra_issues = comp_res.issues
        else:
            frames_written, font_manifest = _render_frame_range_to_video(
                timeline,
                source_video,
                tmp_video,
                start_frame=0,
                end_frame=total_frames,
                out_w=out_w,
                out_h=out_h,
                asset_base_dir=asset_base_dir,
                font_dirs=font_dirs,
                crf=crf,
                preset=preset,
                threads=threads,
                gop_frames=gop_frames,
                closed_gop=closed_gop,
                contact_sheet_path=contact_sheet_path,
            )
            expect_audio, extra_issues = _mux_video_with_source_audio(
                tmp_video,
                source_video,
                tmp_final,
                timeline,
                polish_audio=polish_audio,
                enable_bed=enable_bed,
                sfx_dir=sfx_dir,
            )

        probe, av_delta_ms, verify_issues = _verify_rendered_output(
            tmp_final,
            expected_width=out_w,
            expected_height=out_h,
            expected_duration=exact_dur,
            expected_frames=total_frames,
            expect_audio=expect_audio,
        )
        all_issues = tuple(dict.fromkeys([*verify_issues, *extra_issues]))
        ok = len(all_issues) == 0
        if not ok:
            raise RuntimeError(f"Rendered output failed technical verification: {all_issues}")

        os.replace(tmp_final, output_path)
        meta = {
            "cache_format_version": CACHE_FORMAT_VERSION,
            "renderer_id": RENDERER_ID,
            "version_id": version_id,
            "timeline_hash": timeline_hash,
            "source_map_hash": source_map_hash,
            "source_sha256": source_sha256,
            "output_sha256": file_sha256(output_path),
            "output_size": int(output_path.stat().st_size),
            "profile": profile,
            "font_manifest": font_manifest,
            "asset_fingerprints": asset_fingerprints,
            "timeline_dict": timeline_to_dict(timeline),
            "strategy": strategy,
            "fallback_reason": fallback_reason,
            "locked_version": bool(locked_version),
            "frames_written": frames_written,
            "frames_rendered": frames_written,
            "frames_reused": 0,
            "total_frames": total_frames,
            "dirty_scene_id": None,
            "dirty_frame_range": None,
            "splice_frame_range": None,
            "av_sync_delta_ms": round(av_delta_ms, 2),
        }
        meta_path = write_render_metadata(output_path, meta)
        return DraftRenderResult(
            output_path=output_path,
            metadata_path=meta_path,
            contact_sheet_path=contact_sheet_path,
            strategy=strategy,
            fallback_reason=fallback_reason,
            version_id=version_id,
            timeline_hash=timeline_hash,
            source_map_hash=source_map_hash,
            width=probe.width,
            height=probe.height,
            fps=timeline.fps,
            frames_written=frames_written,
            frames_rendered=frames_written,
            frames_reused=0,
            elapsed_sec=time.monotonic() - t0,
            probe=probe,
            av_sync_delta_ms=av_delta_ms,
            ok=ok,
            issues=all_issues,
            font_manifest=font_manifest,
            locked_version=bool(locked_version),
        )
    finally:
        if tmp_video.exists():
            tmp_video.unlink(missing_ok=True)
        if tmp_final.exists():
            tmp_final.unlink(missing_ok=True)


def render_draft_timeline(
    timeline: UnifiedTimeline,
    source_video: str | Path,
    output_path: str | Path,
    *,
    short_side: int = DEFAULT_DRAFT_SHORT_SIDE,
    version_id: str = "v1",
    timeline_hash: Optional[str] = None,
    source_map: Optional[Mapping[str, Any]] = None,
    source_map_hash: Optional[str] = None,
    expected_version_id: Optional[str] = None,
    expected_timeline_hash: Optional[str] = None,
    allowed_source_roots: Optional[Sequence[str | Path]] = None,
    allowed_asset_roots: Optional[Sequence[str | Path]] = None,
    expected_source_sha256: Optional[str] = None,
    asset_base_dir: Optional[Path] = None,
    font_dirs: Sequence[Path] = (),
    contact_sheet_path: Optional[str | Path] = None,
    crf: int = DEFAULT_DRAFT_CRF,
    preset: str = DEFAULT_DRAFT_PRESET,
    threads: int = 4,
    gop_frames: Optional[int] = None,
    polish_audio: bool = False,
    enable_bed: bool = False,
    sfx_dir: Optional[str | Path] = None,
    locked_version: bool = False,
) -> DraftRenderResult:
    """Render a layout-exact low-res (480p default) draft MP4 using the actual unified renderer."""
    src_path = validate_trusted_source(
        source_video,
        allowed_roots=allowed_source_roots,
        expected_sha256=expected_source_sha256,
    )
    out_path = Path(output_path).resolve()
    base_dir = (asset_base_dir or src_path.parent).resolve()
    asset_fps = validate_timeline_assets(timeline, asset_base_dir=base_dir, allowed_asset_roots=allowed_asset_roots)
    sm_hash = source_map_hash if source_map_hash is not None else compute_source_map_hash(source_map)
    tl_hash = timeline_hash if timeline_hash is not None else canonical_timeline_hash(timeline)
    _check_expected_version(
        version_id=version_id,
        timeline_hash=tl_hash,
        expected_version_id=expected_version_id,
        expected_timeline_hash=expected_timeline_hash,
    )

    out_w, out_h = compute_draft_dimensions(timeline.width, timeline.height, short_side=short_side)
    gop = _default_gop_frames(timeline.fps) if gop_frames is None else max(1, int(gop_frames))
    sheet_path = Path(contact_sheet_path).resolve() if contact_sheet_path else None
    src_sha = expected_source_sha256.lower() if expected_source_sha256 else file_sha256(src_path)

    return _render_full_internal(
        timeline,
        src_path,
        out_path,
        version_id=version_id,
        timeline_hash=tl_hash,
        source_map_hash=sm_hash,
        source_sha256=src_sha,
        asset_fingerprints=asset_fps,
        asset_base_dir=base_dir,
        font_dirs=font_dirs,
        out_w=out_w,
        out_h=out_h,
        mode="draft",
        draft_short_side=short_side,
        crf=crf,
        preset=preset,
        threads=threads,
        gop_frames=gop,
        closed_gop=True,
        polish_audio=polish_audio,
        enable_bed=enable_bed,
        sfx_dir=sfx_dir,
        contact_sheet_path=sheet_path,
        locked_version=locked_version,
        strategy="full_draft",
    )


def record_external_render_metadata(
    video_path: str | Path,
    timeline: UnifiedTimeline,
    source_video: str | Path,
    *,
    version_id: str = "v1",
    timeline_hash: Optional[str] = None,
    source_map: Optional[Mapping[str, Any]] = None,
    source_map_hash: Optional[str] = None,
    asset_base_dir: Optional[Path] = None,
    font_manifest: Optional[Dict[str, Dict[str, str]]] = None,
    font_dirs: Sequence[Path] = (),
    mode: str = "export",
    draft_short_side: Optional[int] = None,
    crf: int = DEFAULT_EXPORT_CRF,
    preset: str = DEFAULT_EXPORT_PRESET,
    gop_frames: Optional[int] = None,
    closed_gop: bool = False,
    polish_audio: bool = False,
    enable_bed: bool = False,
    locked_version: bool = False,
) -> Path:
    """Attach a verified cache sidecar to an MP4 rendered directly by `render_unified_timeline`."""
    vp = Path(video_path).resolve()
    sp = validate_trusted_source(source_video)
    base_dir = (asset_base_dir or sp.parent).resolve()
    details = probe_stream_details(vp)
    asset_fps = validate_timeline_assets(timeline, asset_base_dir=base_dir)
    sm_hash = source_map_hash if source_map_hash is not None else compute_source_map_hash(source_map)
    tl_hash = timeline_hash if timeline_hash is not None else canonical_timeline_hash(timeline)
    total_frames = count_video_frames(vp)
    full_manifest = _current_font_manifest(timeline, font_dirs)
    f_manifest = {**full_manifest, **(font_manifest or {})}
    gop = _default_gop_frames(timeline.fps) if gop_frames is None else max(1, int(gop_frames))
    profile = _build_profile(
        mode=mode,
        width=details["width"],
        height=details["height"],
        fps=timeline.fps,
        crf=crf,
        preset=preset,
        gop_frames=gop,
        closed_gop=closed_gop,
        polish_audio=polish_audio,
        enable_bed=enable_bed,
        draft_short_side=draft_short_side,
    )
    meta = {
        "cache_format_version": CACHE_FORMAT_VERSION,
        "renderer_id": RENDERER_ID,
        "version_id": version_id,
        "timeline_hash": tl_hash,
        "source_map_hash": sm_hash,
        "source_sha256": file_sha256(sp),
        "output_sha256": file_sha256(vp),
        "output_size": int(vp.stat().st_size),
        "profile": profile,
        "font_manifest": f_manifest,
        "asset_fingerprints": asset_fps,
        "timeline_dict": timeline_to_dict(timeline),
        "strategy": "full_export" if mode == "export" else "full_draft",
        "fallback_reason": None,
        "locked_version": bool(locked_version),
        "frames_written": total_frames,
        "frames_rendered": total_frames,
        "frames_reused": 0,
        "total_frames": total_frames,
        "dirty_scene_id": None,
        "dirty_frame_range": None,
        "splice_frame_range": None,
    }
    return write_render_metadata(vp, meta)


# ---------------------------------------------------------------------------
# Section C (Layer 2 — Separable): Single-Beat Pickup & Safe FFmpeg Splicing
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PickupEligibility:
    eligible: bool
    cache_hit: bool
    reason: str
    dirty_scene_id: Optional[str] = None
    dirty_start_frame: Optional[int] = None
    dirty_end_frame: Optional[int] = None
    total_frames: int = 0
    dirty_ratio: float = 1.0
    changed_scenes: Tuple[str, ...] = ()
    changed_captions: int = 0
    changed_assets: Tuple[str, ...] = ()


def _scene_bleed_sec(timeline: UnifiedTimeline) -> float:
    trans_sec = float(timeline.art_direction.pacing.transition_sec)
    return max(0.16, trans_sec * 1.6)


def compute_dirty_frame_window(
    timeline: UnifiedTimeline,
    scene: Scene,
) -> Tuple[int, int, int]:
    """Compute conservative integer half-open [start_frame, end_frame) covering scene + transition bleed."""
    fps = int(timeline.fps)
    total_frames = max(1, int(round(timeline.duration * fps)))
    bleed_sec = _scene_bleed_sec(timeline)
    # 1 frame guard before scene start protects against float rounding on t = i / fps.
    start_frame = max(0, int(math.floor((scene.start - 1e-6) * fps)) - 1)
    end_frame = min(total_frames, int(math.ceil((scene.end + bleed_sec + 1e-6) * fps)) + 1)
    if start_frame >= end_frame:
        end_frame = min(total_frames, start_frame + 1)
    return start_frame, end_frame, total_frames


def _scenes_referencing_asset(timeline: UnifiedTimeline, asset_id: str) -> Set[str]:
    out: Set[str] = set()
    for sc in timeline.scenes:
        p = sc.params or {}
        if asset_id in _scene_assets(p):
            out.add(sc.id)
    return out


def _scenes_overlapping_interval(
    timeline: UnifiedTimeline,
    start: float,
    end: float,
) -> Set[str]:
    bleed = _scene_bleed_sec(timeline)
    out: Set[str] = set()
    for sc in timeline.scenes:
        if sc.end + bleed > start + 1e-4 and sc.start < end - 1e-4:
            out.add(sc.id)
    return out


def _caption_key(cap: Any) -> Tuple[Any, ...]:
    return (
        round(float(cap.start), 4),
        round(float(cap.end), 4),
        str(cap.lead),
        str(cap.hero),
        cap.hero_size,
        None if cap.underline_start is None else round(float(cap.underline_start), 4),
        None if cap.underline_end is None else round(float(cap.underline_end), 4),
        str(cap.underline_color),
    )


def assess_pickup_eligibility(
    base_video_path: Optional[str | Path],
    target_timeline: UnifiedTimeline,
    *,
    source_sha256: str,
    target_source_map_hash: str,
    target_profile: Mapping[str, Any],
    target_asset_fingerprints: Mapping[str, Mapping[str, Any]],
    target_font_manifest: Mapping[str, Mapping[str, str]],
    locked_scene_ids: Sequence[str] = (),
    max_dirty_ratio: float = DEFAULT_MAX_DIRTY_RATIO,
    expected_base_version_id: Optional[str] = None,
    expected_base_timeline_hash: Optional[str] = None,
    polish_audio: bool = False,
    source_has_audio: bool = False,
) -> PickupEligibility:
    """Strictly determine whether a cached base render can serve a cache hit or single-beat pickup."""
    if not base_video_path:
        return PickupEligibility(False, False, "missing_base_render")
    bp = Path(base_video_path).resolve()
    if not bp.is_file():
        return PickupEligibility(False, False, "missing_base_render")
    meta = load_render_metadata(bp)
    if meta is None:
        return PickupEligibility(False, False, "missing_base_metadata")

    integrity_err = _verify_cached_artifact_integrity(bp, meta)
    if integrity_err:
        return PickupEligibility(False, False, integrity_err)

    if expected_base_version_id and meta.get("version_id") != expected_base_version_id:
        return PickupEligibility(False, False, "base_version_mismatch")
    if expected_base_timeline_hash and meta.get("timeline_hash") != expected_base_timeline_hash:
        return PickupEligibility(False, False, "base_timeline_hash_mismatch")

    if str(meta.get("source_map_hash") or "") != str(target_source_map_hash):
        return PickupEligibility(False, False, "source_map_mismatch")
    if not hmac.compare_digest(str(meta.get("source_sha256") or "").lower(), source_sha256.lower()):
        return PickupEligibility(False, False, "source_file_changed")

    base_profile = meta.get("profile")
    if not isinstance(base_profile, Mapping) or dict(base_profile) != dict(target_profile):
        return PickupEligibility(False, False, "profile_mismatch")

    if dict(meta.get("font_manifest") or {}) != dict(target_font_manifest):
        return PickupEligibility(False, False, "font_manifest_mismatch")

    base_asset_fps = meta.get("asset_fingerprints")
    if not isinstance(base_asset_fps, Mapping):
        return PickupEligibility(False, False, "missing_asset_fingerprints")

    raw_base_tl = meta.get("timeline_dict")
    if not isinstance(raw_base_tl, Mapping):
        return PickupEligibility(False, False, "missing_base_timeline")
    try:
        base_tl = timeline_from_dict(raw_base_tl)
    except Exception:
        return PickupEligibility(False, False, "invalid_base_timeline")

    # Verify base video stream properties match target profile & audio expectations
    try:
        base_details = probe_stream_details(bp)
    except Exception:
        return PickupEligibility(False, False, "corrupt_base_render")
    if (
        base_details["width"] != int(target_profile["width"])
        or base_details["height"] != int(target_profile["height"])
    ):
        return PickupEligibility(False, False, "base_resolution_mismatch")
    if not polish_audio and bool(base_details["has_audio"]) != bool(source_has_audio):
        return PickupEligibility(False, False, "audio_stream_mismatch")

    # Global timeline invariants (never rely solely on caller-claimed changed_scene_ids!)
    if (
        base_tl.version != target_timeline.version
        or base_tl.width != target_timeline.width
        or base_tl.height != target_timeline.height
        or base_tl.fps != target_timeline.fps
        or abs(base_tl.duration - target_timeline.duration) > 1e-4
    ):
        return PickupEligibility(False, False, "global_property_changed")
    if base_tl.art_direction != target_timeline.art_direction:
        return PickupEligibility(False, False, "art_direction_changed")
    if base_tl.camera_tracks != target_timeline.camera_tracks:
        return PickupEligibility(False, False, "camera_tracks_changed")

    # Scene topology & exact timing check
    base_scenes = sorted(base_tl.scenes, key=lambda s: (s.start, s.end))
    target_scenes = sorted(target_timeline.scenes, key=lambda s: (s.start, s.end))
    if [s.id for s in base_scenes] != [s.id for s in target_scenes]:
        return PickupEligibility(False, False, "scene_topology_changed")

    changed_scenes: Set[str] = set()
    for bs, ts in zip(base_scenes, target_scenes):
        if abs(bs.start - ts.start) > 1e-4 or abs(bs.end - ts.end) > 1e-4:
            return PickupEligibility(False, False, "scene_timing_changed")
        if bs.primitive != ts.primitive or bs.params != ts.params:
            changed_scenes.add(ts.id)

    # Asset diff (both declaration AND on-disk SHA-256 fingerprint!)
    all_asset_ids = set(base_tl.assets.keys()) | set(target_timeline.assets.keys()) | set(base_asset_fps.keys()) | set(target_asset_fingerprints.keys())
    changed_assets: List[str] = []
    affected_by_assets: Set[str] = set()
    for aid in sorted(all_asset_ids):
        decl_changed = base_tl.assets.get(aid) != target_timeline.assets.get(aid)
        fp_changed = dict(base_asset_fps.get(aid) or {}) != dict(target_asset_fingerprints.get(aid) or {})
        if decl_changed or fp_changed:
            refs = _scenes_referencing_asset(base_tl, aid) | _scenes_referencing_asset(target_timeline, aid)
            if refs:
                changed_assets.append(aid)
                affected_by_assets.update(refs)

    # Caption diff localized strictly to scenes they overlap
    base_cap_counts = Counter(_caption_key(c) for c in base_tl.captions)
    target_cap_counts = Counter(_caption_key(c) for c in target_timeline.captions)
    diff_caps: List[Tuple[float, float]] = []
    for k, cnt in (base_cap_counts - target_cap_counts).items():
        diff_caps.extend([(float(k[0]), float(k[1]))] * cnt)
    for k, cnt in (target_cap_counts - base_cap_counts).items():
        diff_caps.extend([(float(k[0]), float(k[1]))] * cnt)
    affected_by_captions: Set[str] = set()
    for c0, c1 in diff_caps:
        affected_by_captions.update(_scenes_overlapping_interval(target_timeline, c0, c1))

    all_dirty_scenes = changed_scenes | affected_by_assets | affected_by_captions
    total_frames = max(1, int(round(target_timeline.duration * target_timeline.fps)))

    # Guard creator-locked scenes: fail closed if ANY locked scene was mutated!
    locked_hit = sorted(all_dirty_scenes & set(locked_scene_ids))
    if locked_hit:
        raise SceneLockedError(f"Refusing pickup render over modified locked scene(s): {', '.join(locked_hit)}")

    if not all_dirty_scenes:
        return PickupEligibility(
            eligible=True,
            cache_hit=True,
            reason="exact_cache_hit",
            total_frames=total_frames,
            dirty_ratio=0.0,
        )

    if len(all_dirty_scenes) > 1:
        if len(affected_by_assets) > 1 and len(changed_scenes) <= 1:
            reason = "shared_asset_changed"
        elif len(affected_by_captions) > 1 and len(changed_scenes) <= 1:
            reason = "captions_changed_multi_scene"
        else:
            reason = "multiple_scenes_changed"
        return PickupEligibility(
            eligible=False,
            cache_hit=False,
            reason=reason,
            total_frames=total_frames,
            changed_scenes=tuple(sorted(all_dirty_scenes)),
            changed_captions=len(diff_caps),
            changed_assets=tuple(changed_assets),
        )

    dirty_scene_id = next(iter(all_dirty_scenes))
    dirty_scene = next(s for s in target_scenes if s.id == dirty_scene_id)
    s_f, e_f, total_frames = compute_dirty_frame_window(target_timeline, dirty_scene)
    ratio = (e_f - s_f) / float(total_frames)
    if ratio > max_dirty_ratio:
        return PickupEligibility(
            eligible=False,
            cache_hit=False,
            reason="dirty_span_too_large",
            dirty_scene_id=dirty_scene_id,
            dirty_start_frame=s_f,
            dirty_end_frame=e_f,
            total_frames=total_frames,
            dirty_ratio=round(ratio, 4),
            changed_scenes=(dirty_scene_id,),
            changed_captions=len(diff_caps),
            changed_assets=tuple(changed_assets),
        )

    return PickupEligibility(
        eligible=True,
        cache_hit=False,
        reason="single_beat_pickup",
        dirty_scene_id=dirty_scene_id,
        dirty_start_frame=s_f,
        dirty_end_frame=e_f,
        total_frames=total_frames,
        dirty_ratio=round(ratio, 4),
        changed_scenes=(dirty_scene_id,),
        changed_captions=len(diff_caps),
        changed_assets=tuple(changed_assets),
    )


def _escape_concat_path(path: Path) -> str:
    return str(path).replace("'", "'\\''")


def _try_gop_copy_splice(
    base_video: Path,
    base_meta: Mapping[str, Any],
    timeline: UnifiedTimeline,
    source_video: Path,
    spliced_video_out: Path,
    *,
    dirty_start_frame: int,
    dirty_end_frame: int,
    total_frames: int,
    out_w: int,
    out_h: int,
    asset_base_dir: Path,
    font_dirs: Sequence[Path],
    crf: int,
    preset: str,
    threads: int,
    gop_frames: int,
    max_dirty_ratio: float,
) -> Optional[Tuple[Tuple[int, int], int, int, Dict[str, Dict[str, str]]]]:
    """Attempt zero-loss closed-GOP keyframe-aligned stream-copy splice.

    Returns (splice_range, frames_rendered, frames_reused, font_manifest) on success,
    or None if keyframes/stream params/frame-counts don't verify cleanly.
    """
    base_profile = base_meta.get("profile") or {}
    if not base_profile.get("closed_gop"):
        return None
    base_details = probe_stream_details(base_video)
    if base_details["codec_name"] != "h264" or base_details["pix_fmt"] != "yuv420p":
        return None
    tb_num, _, tb_den = str(base_details["time_base"]).partition("/")
    if tb_num != "1" or not tb_den.isdigit():
        return None
    base_timescale = int(tb_den)
    if base_timescale <= 0 or base_timescale % int(timeline.fps) != 0:
        return None

    keyframes = list_keyframe_indices(base_video, timeline.fps)
    if not keyframes or keyframes[0] != 0:
        return None

    k_before = [k for k in keyframes if k <= dirty_start_frame]
    splice_start = k_before[-1] if k_before else 0
    k_after = [k for k in keyframes if k >= dirty_end_frame and k <= total_frames]
    splice_end = k_after[0] if k_after else total_frames

    # Must actually reuse at least one segment (prefix or suffix) and stay below ratio cap
    if splice_start == 0 and splice_end == total_frames:
        return None
    if (splice_end - splice_start) / float(total_frames) > max_dirty_ratio:
        return None

    ffmpeg = _resolve_binary("ffmpeg", "FFMPEG_PATH")
    with tempfile.TemporaryDirectory(prefix="relativ_gop_splice_", dir=str(spliced_video_out.parent)) as td:
        work = Path(td)
        parts: List[Tuple[Path, int]] = []

        if splice_start > 0:
            prefix_mp4 = work / "prefix.mp4"
            subprocess.run(
                [
                    ffmpeg, "-nostdin", "-v", "error", "-y",
                    "-i", str(base_video), "-an",
                    "-c:v", "copy", "-frames:v", str(splice_start),
                    str(prefix_mp4),
                ],
                check=True,
                timeout=60,
            )
            if count_video_frames(prefix_mp4) != splice_start:
                log.info("GOP copy prefix frame count mismatch; falling back to filter splice")
                return None
            parts.append((prefix_mp4, splice_start))

        pickup_mp4 = work / "pickup.mp4"
        rendered_count, font_manifest = _render_frame_range_to_video(
            timeline,
            source_video,
            pickup_mp4,
            start_frame=splice_start,
            end_frame=splice_end,
            out_w=out_w,
            out_h=out_h,
            asset_base_dir=asset_base_dir,
            font_dirs=font_dirs,
            crf=crf,
            preset=preset,
            threads=threads,
            gop_frames=gop_frames,
            closed_gop=True,
        )
        expected_pickup = splice_end - splice_start
        if rendered_count != expected_pickup or count_video_frames(pickup_mp4) != expected_pickup:
            log.info("GOP copy pickup frame count mismatch; falling back to filter splice")
            return None
        pickup_details = probe_stream_details(pickup_mp4)
        for field_name in ("codec_name", "profile", "pix_fmt", "time_base", "width", "height", "r_frame_rate"):
            if pickup_details.get(field_name) != base_details.get(field_name):
                log.info("GOP copy pickup %s mismatch (%r vs %r); falling back to filter splice", field_name, pickup_details.get(field_name), base_details.get(field_name))
                return None
        parts.append((pickup_mp4, expected_pickup))

        if splice_end < total_frames:
            suffix_mp4 = work / "suffix.mp4"
            seek_ts = splice_end / float(timeline.fps)
            expected_suffix = total_frames - splice_end
            subprocess.run(
                [
                    ffmpeg, "-nostdin", "-v", "error", "-y",
                    "-noaccurate_seek", "-ss", f"{seek_ts:.6f}",
                    "-i", str(base_video), "-an",
                    "-c:v", "copy",
                    str(suffix_mp4),
                ],
                check=True,
                timeout=60,
            )
            if count_video_frames(suffix_mp4) != expected_suffix:
                log.info("GOP copy suffix frame count mismatch; falling back to filter splice")
                return None
            parts.append((suffix_mp4, expected_suffix))

        concat_lines = ["ffconcat version 1.0"]
        for part_path, part_frames in parts:
            concat_lines.append(f"file '{_escape_concat_path(part_path)}'")
            concat_lines.append(f"duration {part_frames / float(timeline.fps):.6f}")
        concat_txt = work / "concat.txt"
        concat_txt.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
        subprocess.run(
            [
                ffmpeg, "-nostdin", "-v", "error", "-y",
                "-f", "concat", "-safe", "0", "-i", str(concat_txt),
                "-an", "-c:v", "copy",
                "-video_track_timescale", str(base_timescale),
                "-movflags", "+faststart",
                str(spliced_video_out),
            ],
            check=True,
            timeout=60,
        )

    if count_video_frames(spliced_video_out) != total_frames:
        return None
    spliced_details = probe_stream_details(spliced_video_out)
    exact_dur = total_frames / float(timeline.fps)
    if abs(float(spliced_details["duration"]) - exact_dur) > (0.5 / float(timeline.fps)):
        log.info("GOP copy spliced duration drift (%.6fs vs %.6fs); falling back to filter splice", spliced_details["duration"], exact_dur)
        return None
    reused = total_frames - expected_pickup
    return (splice_start, splice_end), expected_pickup, reused, font_manifest


def _filter_complex_exact_splice(
    base_video: Path,
    timeline: UnifiedTimeline,
    source_video: Path,
    spliced_video_out: Path,
    *,
    dirty_start_frame: int,
    dirty_end_frame: int,
    total_frames: int,
    out_w: int,
    out_h: int,
    asset_base_dir: Path,
    font_dirs: Sequence[Path],
    crf: int,
    preset: str,
    threads: int,
    gop_frames: int,
    closed_gop: bool,
) -> Tuple[Tuple[int, int], int, int, Dict[str, Dict[str, str]]]:
    """Frame-exact fallback splice using trim=start_frame:end_frame + concat (works on ANY base MP4)."""
    ffmpeg = _resolve_binary("ffmpeg", "FFMPEG_PATH")
    with tempfile.TemporaryDirectory(prefix="relativ_flt_splice_", dir=str(spliced_video_out.parent)) as td:
        pickup_mp4 = Path(td) / "pickup.mp4"
        rendered_count, font_manifest = _render_frame_range_to_video(
            timeline,
            source_video,
            pickup_mp4,
            start_frame=dirty_start_frame,
            end_frame=dirty_end_frame,
            out_w=out_w,
            out_h=out_h,
            asset_base_dir=asset_base_dir,
            font_dirs=font_dirs,
            crf=crf,
            preset=preset,
            threads=threads,
            gop_frames=gop_frames,
            closed_gop=closed_gop,
        )
        expected_pickup = dirty_end_frame - dirty_start_frame
        if rendered_count != expected_pickup or count_video_frames(pickup_mp4) != expected_pickup:
            raise RuntimeError(f"Pickup render count mismatch: got {rendered_count}, expected {expected_pickup}")

        chains: List[str] = []
        concat_labels: List[str] = []
        if dirty_start_frame > 0:
            chains.append(
                f"[0:v]trim=start_frame=0:end_frame={dirty_start_frame},setpts=PTS-STARTPTS[vpre]"
            )
            concat_labels.append("[vpre]")
        chains.append("[1:v]setpts=PTS-STARTPTS[vmid]")
        concat_labels.append("[vmid]")
        if dirty_end_frame < total_frames:
            chains.append(
                f"[0:v]trim=start_frame={dirty_end_frame}:end_frame={total_frames},setpts=PTS-STARTPTS[vsuf]"
            )
            concat_labels.append("[vsuf]")
        chains.append(f"{''.join(concat_labels)}concat=n={len(concat_labels)}:v=1:a=0[vout]")

        subprocess.run(
            [
                ffmpeg, "-nostdin", "-v", "error", "-y",
                "-i", str(base_video),
                "-i", str(pickup_mp4),
                "-filter_complex", ";".join(chains),
                "-map", "[vout]", "-an",
                *_video_encode_args(
                    width=out_w,
                    height=out_h,
                    fps=timeline.fps,
                    crf=crf,
                    preset=preset,
                    threads=threads,
                    gop_frames=gop_frames,
                    closed_gop=closed_gop,
                ),
                "-movflags", "+faststart",
                str(spliced_video_out),
            ],
            check=True,
            timeout=max(90, int(timeline.duration * 6)),
        )

    if count_video_frames(spliced_video_out) != total_frames:
        raise RuntimeError("Filter splice produced incorrect frame count")
    reused = total_frames - expected_pickup
    return (dirty_start_frame, dirty_end_frame), expected_pickup, reused, font_manifest


def splice_single_beat_pickup(
    base_video: Path,
    base_meta: Mapping[str, Any],
    timeline: UnifiedTimeline,
    source_video: Path,
    spliced_video_out: Path,
    *,
    dirty_start_frame: int,
    dirty_end_frame: int,
    total_frames: int,
    out_w: int,
    out_h: int,
    asset_base_dir: Path,
    font_dirs: Sequence[Path],
    crf: int,
    preset: str,
    threads: int,
    gop_frames: int,
    closed_gop: bool,
    max_dirty_ratio: float,
) -> Tuple[str, Tuple[int, int], int, int, Dict[str, Dict[str, str]]]:
    """Splice one dirty beat into base_video: closed-GOP stream copy first, exact filter splice second."""
    if closed_gop:
        try:
            gop_res = _try_gop_copy_splice(
                base_video,
                base_meta,
                timeline,
                source_video,
                spliced_video_out,
                dirty_start_frame=dirty_start_frame,
                dirty_end_frame=dirty_end_frame,
                total_frames=total_frames,
                out_w=out_w,
                out_h=out_h,
                asset_base_dir=asset_base_dir,
                font_dirs=font_dirs,
                crf=crf,
                preset=preset,
                threads=threads,
                gop_frames=gop_frames,
                max_dirty_ratio=max_dirty_ratio,
            )
            if gop_res is not None:
                s_range, rendered, reused, f_manifest = gop_res
                return "pickup_gop_copy", s_range, rendered, reused, f_manifest
        except Exception as exc:
            log.warning("Closed-GOP stream-copy pickup failed (%s); falling back to filter splice", exc)

    s_range, rendered, reused, f_manifest = _filter_complex_exact_splice(
        base_video,
        timeline,
        source_video,
        spliced_video_out,
        dirty_start_frame=dirty_start_frame,
        dirty_end_frame=dirty_end_frame,
        total_frames=total_frames,
        out_w=out_w,
        out_h=out_h,
        asset_base_dir=asset_base_dir,
        font_dirs=font_dirs,
        crf=crf,
        preset=preset,
        threads=threads,
        gop_frames=gop_frames,
        closed_gop=closed_gop,
    )
    return "pickup_filter_splice", s_range, rendered, reused, f_manifest


def render_with_segment_reuse(
    timeline: UnifiedTimeline,
    source_video: str | Path,
    output_path: str | Path,
    *,
    base_video_path: Optional[str | Path] = None,
    mode: str = "draft",  # "draft" | "export"
    short_side: int = DEFAULT_DRAFT_SHORT_SIDE,
    version_id: str = "v1",
    timeline_hash: Optional[str] = None,
    source_map: Optional[Mapping[str, Any]] = None,
    source_map_hash: Optional[str] = None,
    expected_version_id: Optional[str] = None,
    expected_timeline_hash: Optional[str] = None,
    expected_base_version_id: Optional[str] = None,
    expected_base_timeline_hash: Optional[str] = None,
    allowed_source_roots: Optional[Sequence[str | Path]] = None,
    allowed_asset_roots: Optional[Sequence[str | Path]] = None,
    expected_source_sha256: Optional[str] = None,
    locked_scene_ids: Sequence[str] = (),
    locked_version: bool = False,
    asset_base_dir: Optional[Path] = None,
    font_dirs: Sequence[Path] = (),
    contact_sheet_path: Optional[str | Path] = None,
    crf: Optional[int] = None,
    preset: Optional[str] = None,
    threads: int = 4,
    gop_frames: Optional[int] = None,
    closed_gop: bool = True,
    polish_audio: bool = False,
    enable_bed: bool = False,
    sfx_dir: Optional[str | Path] = None,
    max_dirty_ratio: float = DEFAULT_MAX_DIRTY_RATIO,
) -> DraftRenderResult:
    """Render target timeline using exact cache hit, single-beat pickup splice, or full fallback."""
    if mode not in ("draft", "export"):
        raise ValueError(f"Invalid mode {mode!r}; expected 'draft' or 'export'")

    t0 = time.monotonic()
    src_path = validate_trusted_source(
        source_video,
        allowed_roots=allowed_source_roots,
        expected_sha256=expected_source_sha256,
    )
    out_path = Path(output_path).resolve()
    base_path = Path(base_video_path).resolve() if base_video_path else None
    if base_path is not None and out_path == base_path:
        raise LockedArtifactError(f"Refusing to overwrite base/locked render output in place: {out_path}")

    base_dir = (asset_base_dir or src_path.parent).resolve()
    asset_fps = validate_timeline_assets(timeline, asset_base_dir=base_dir, allowed_asset_roots=allowed_asset_roots)
    sm_hash = source_map_hash if source_map_hash is not None else compute_source_map_hash(source_map)
    tl_hash = timeline_hash if timeline_hash is not None else canonical_timeline_hash(timeline)
    _check_expected_version(
        version_id=version_id,
        timeline_hash=tl_hash,
        expected_version_id=expected_version_id,
        expected_timeline_hash=expected_timeline_hash,
    )

    if mode == "draft":
        out_w, out_h = compute_draft_dimensions(timeline.width, timeline.height, short_side=short_side)
        eff_short: Optional[int] = short_side
        eff_crf = DEFAULT_DRAFT_CRF if crf is None else int(crf)
        eff_preset = DEFAULT_DRAFT_PRESET if preset is None else str(preset)
    else:
        out_w, out_h = int(timeline.width), int(timeline.height)
        eff_short = None
        eff_crf = DEFAULT_EXPORT_CRF if crf is None else int(crf)
        eff_preset = DEFAULT_EXPORT_PRESET if preset is None else str(preset)

    eff_gop = _default_gop_frames(timeline.fps) if gop_frames is None else max(1, int(gop_frames))
    target_profile = _build_profile(
        mode=mode,
        width=out_w,
        height=out_h,
        fps=timeline.fps,
        crf=eff_crf,
        preset=eff_preset,
        gop_frames=eff_gop,
        closed_gop=closed_gop,
        polish_audio=polish_audio,
        enable_bed=enable_bed,
        draft_short_side=eff_short,
    )
    _check_output_not_locked(
        out_path,
        target_timeline_hash=tl_hash,
        target_source_map_hash=sm_hash,
        target_profile=target_profile,
    )

    src_sha = expected_source_sha256.lower() if expected_source_sha256 else file_sha256(src_path)
    src_probe = probe_video(src_path)
    target_fonts = _current_font_manifest(timeline, font_dirs)
    sheet_path = Path(contact_sheet_path).resolve() if contact_sheet_path else None
    total_frames = max(1, int(round(timeline.duration * timeline.fps)))
    exact_dur = total_frames / float(timeline.fps)

    # Strict eligibility check (raises SceneLockedError if caller attempts to mutate a locked scene!)
    eligibility = assess_pickup_eligibility(
        base_path,
        timeline,
        source_sha256=src_sha,
        target_source_map_hash=sm_hash,
        target_profile=target_profile,
        target_asset_fingerprints=asset_fps,
        target_font_manifest=target_fonts,
        locked_scene_ids=locked_scene_ids,
        max_dirty_ratio=max_dirty_ratio,
        expected_base_version_id=expected_base_version_id,
        expected_base_timeline_hash=expected_base_timeline_hash,
        polish_audio=polish_audio,
        source_has_audio=src_probe.has_audio,
    )

    # Case 1: Exact verified cache hit (zero FFmpeg re-encode!)
    if eligibility.cache_hit and base_path is not None:
        base_meta = load_render_metadata(base_path) or {}
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(base_path, out_path)
        expect_audio = bool(probe_stream_details(out_path)["has_audio"])
        probe, av_delta_ms, issues = _verify_rendered_output(
            out_path,
            expected_width=out_w,
            expected_height=out_h,
            expected_duration=exact_dur,
            expected_frames=total_frames,
            expect_audio=expect_audio,
        )
        if not issues:
            meta = {
                **dict(base_meta),
                "version_id": version_id,
                "timeline_hash": tl_hash,
                "source_map_hash": sm_hash,
                "strategy": "cache_hit",
                "fallback_reason": None,
                "locked_version": bool(locked_version),
                "frames_rendered": 0,
                "frames_reused": total_frames,
                "base_version_id": base_meta.get("version_id"),
                "base_timeline_hash": base_meta.get("timeline_hash"),
                "av_sync_delta_ms": round(av_delta_ms, 2),
            }
            meta_path = write_render_metadata(out_path, meta)
            return DraftRenderResult(
                output_path=out_path,
                metadata_path=meta_path,
                contact_sheet_path=sheet_path,
                strategy="cache_hit",
                fallback_reason=None,
                version_id=version_id,
                timeline_hash=tl_hash,
                source_map_hash=sm_hash,
                width=probe.width,
                height=probe.height,
                fps=timeline.fps,
                frames_written=total_frames,
                frames_rendered=0,
                frames_reused=total_frames,
                elapsed_sec=time.monotonic() - t0,
                probe=probe,
                av_sync_delta_ms=av_delta_ms,
                ok=True,
                issues=(),
                font_manifest=dict(base_meta.get("font_manifest") or target_fonts),
                locked_version=bool(locked_version),
            )
        fallback_reason = f"cache_hit_verify_failed:{issues[0]}"
    elif eligibility.eligible and base_path is not None:
        # Case 2: Targeted single-beat pickup splice!
        assert eligibility.dirty_start_frame is not None and eligibility.dirty_end_frame is not None
        base_meta = load_render_metadata(base_path) or {}
        tmp_spliced = _safe_temp_mp4(out_path, "spliced")
        tmp_final = _safe_temp_mp4(out_path, "final")
        try:
            strategy, s_range, rendered, reused, f_manifest = splice_single_beat_pickup(
                base_path,
                base_meta,
                timeline,
                src_path,
                tmp_spliced,
                dirty_start_frame=eligibility.dirty_start_frame,
                dirty_end_frame=eligibility.dirty_end_frame,
                total_frames=total_frames,
                out_w=out_w,
                out_h=out_h,
                asset_base_dir=base_dir,
                font_dirs=font_dirs,
                crf=eff_crf,
                preset=eff_preset,
                threads=threads,
                gop_frames=eff_gop,
                closed_gop=closed_gop,
                max_dirty_ratio=max_dirty_ratio,
            )
            expect_audio, extra_issues = _mux_video_with_source_audio(
                tmp_spliced,
                src_path,
                tmp_final,
                timeline,
                polish_audio=polish_audio,
                enable_bed=enable_bed,
                sfx_dir=sfx_dir,
            )
            probe, av_delta_ms, verify_issues = _verify_rendered_output(
                tmp_final,
                expected_width=out_w,
                expected_height=out_h,
                expected_duration=exact_dur,
                expected_frames=total_frames,
                expect_audio=expect_audio,
            )
            all_issues = tuple(dict.fromkeys([*verify_issues, *extra_issues]))
            if all_issues:
                raise RuntimeError(f"Pickup verification failed: {all_issues}")

            os.replace(tmp_final, out_path)
            if sheet_path is not None:
                # Generate fresh contact sheet from verified output quickly without re-compositing
                _generate_contact_sheet_from_video(out_path, timeline, sheet_path, total_frames)

            meta = {
                "cache_format_version": CACHE_FORMAT_VERSION,
                "renderer_id": RENDERER_ID,
                "version_id": version_id,
                "timeline_hash": tl_hash,
                "source_map_hash": sm_hash,
                "source_sha256": src_sha,
                "output_sha256": file_sha256(out_path),
                "output_size": int(out_path.stat().st_size),
                "profile": target_profile,
                "font_manifest": f_manifest,
                "asset_fingerprints": asset_fps,
                "timeline_dict": timeline_to_dict(timeline),
                "strategy": strategy,
                "fallback_reason": None,
                "locked_version": bool(locked_version),
                "base_version_id": base_meta.get("version_id"),
                "base_timeline_hash": base_meta.get("timeline_hash"),
                "dirty_scene_id": eligibility.dirty_scene_id,
                "dirty_frame_range": [eligibility.dirty_start_frame, eligibility.dirty_end_frame],
                "splice_frame_range": list(s_range),
                "frames_written": total_frames,
                "frames_rendered": rendered,
                "frames_reused": reused,
                "total_frames": total_frames,
                "av_sync_delta_ms": round(av_delta_ms, 2),
            }
            meta_path = write_render_metadata(out_path, meta)
            return DraftRenderResult(
                output_path=out_path,
                metadata_path=meta_path,
                contact_sheet_path=sheet_path,
                strategy=strategy,
                fallback_reason=None,
                version_id=version_id,
                timeline_hash=tl_hash,
                source_map_hash=sm_hash,
                width=probe.width,
                height=probe.height,
                fps=timeline.fps,
                frames_written=total_frames,
                frames_rendered=rendered,
                frames_reused=reused,
                elapsed_sec=time.monotonic() - t0,
                probe=probe,
                av_sync_delta_ms=av_delta_ms,
                ok=True,
                issues=(),
                font_manifest=f_manifest,
                locked_version=bool(locked_version),
                dirty_scene_id=eligibility.dirty_scene_id,
                dirty_frame_range=(eligibility.dirty_start_frame, eligibility.dirty_end_frame),
                splice_frame_range=s_range,
            )
        except Exception as exc:
            log.warning("Localized pickup splice failed (%s); falling back to full render", exc)
            fallback_reason = f"pickup_splice_failed:{type(exc).__name__}"
        finally:
            if tmp_spliced.exists():
                tmp_spliced.unlink(missing_ok=True)
            if tmp_final.exists():
                tmp_final.unlink(missing_ok=True)
    else:
        fallback_reason = eligibility.reason

    # Case 3: Seamless full fallback render (draft 480p or full export via actual unified renderer)
    return _render_full_internal(
        timeline,
        src_path,
        out_path,
        version_id=version_id,
        timeline_hash=tl_hash,
        source_map_hash=sm_hash,
        source_sha256=src_sha,
        asset_fingerprints=asset_fps,
        asset_base_dir=base_dir,
        font_dirs=font_dirs,
        out_w=out_w,
        out_h=out_h,
        mode=mode,
        draft_short_side=eff_short,
        crf=eff_crf,
        preset=eff_preset,
        threads=threads,
        gop_frames=eff_gop,
        closed_gop=closed_gop,
        polish_audio=polish_audio,
        enable_bed=enable_bed,
        sfx_dir=sfx_dir,
        contact_sheet_path=sheet_path,
        locked_version=locked_version,
        strategy="full_fallback",
        fallback_reason=fallback_reason,
        use_unmodified_compositor=(mode == "export" and not closed_gop),
    )


def _generate_contact_sheet_from_video(
    video_path: Path,
    timeline: UnifiedTimeline,
    sheet_path: Path,
    total_frames: int,
) -> None:
    """Extract a 10-frame contact sheet directly from a verified MP4."""
    ffmpeg = _resolve_binary("ffmpeg", "FFMPEG_PATH")
    indices = _select_contact_frames(timeline, total_frames, count=10)
    thumb_w, thumb_h = 216, 384
    sheet = Image.new("RGB", (thumb_w * 5, thumb_h * 2), (10, 12, 18))
    for slot, idx in enumerate(indices):
        ts = idx / float(timeline.fps)
        try:
            raw = subprocess.check_output(
                [
                    ffmpeg, "-nostdin", "-v", "error",
                    "-ss", f"{ts:.4f}", "-i", str(video_path),
                    "-frames:v", "1", "-vf", f"scale={thumb_w}:{thumb_h}",
                    "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
                ],
                timeout=15,
            )
            if len(raw) == thumb_w * thumb_h * 3:
                col, row = slot % 5, slot // 5
                sheet.paste(Image.frombytes("RGB", (thumb_w, thumb_h), raw), (col * thumb_w, row * thumb_h))
        except Exception:
            continue
    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(sheet_path, quality=94)


__all__ = [
    "CACHE_FORMAT_VERSION",
    "DEFAULT_DRAFT_CRF",
    "DEFAULT_DRAFT_PRESET",
    "DEFAULT_DRAFT_SHORT_SIDE",
    "DEFAULT_EXPORT_CRF",
    "DEFAULT_EXPORT_PRESET",
    "DEFAULT_MAX_DIRTY_RATIO",
    "DraftRenderResult",
    "LockedArtifactError",
    "META_SUFFIX",
    "PickupEligibility",
    "RENDERER_ID",
    "UntrustedSourceError",
    "VersionMismatchError",
    "assess_pickup_eligibility",
    "canonical_timeline_hash",
    "compute_dirty_frame_window",
    "compute_draft_dimensions",
    "compute_source_map_hash",
    "count_video_frames",
    "file_sha256",
    "list_keyframe_indices",
    "load_render_metadata",
    "metadata_path_for",
    "probe_stream_details",
    "record_external_render_metadata",
    "render_draft_timeline",
    "render_with_segment_reuse",
    "splice_single_beat_pickup",
    "validate_timeline_assets",
    "validate_trusted_source",
    "write_render_metadata",
]
