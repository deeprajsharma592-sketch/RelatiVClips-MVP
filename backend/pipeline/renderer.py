from __future__ import annotations

import os
import logging
import subprocess
import json
import urllib.request
import hashlib
from pathlib import Path
from datetime import datetime
from typing import Any, Callable, Dict, List, Mapping, Optional
from ..services.pipeline_metrics import timed


def _h264_encoder_args(
    crf: int = 18,
    preset: str = "veryfast",
    *,
    force_software: bool = False,
) -> list[str]:
    """Use NVIDIA NVENC (or explicitly forced hw encoder) when usable, else libx264."""
    valid = ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow")
    safe_preset = preset if preset in valid else "veryfast"
    if not force_software:
        try:
            from framing import s9_render
            forced = (os.getenv("FFMPEG_ENCODER") or "").strip().lower()
            args = list(s9_render._get_h264_encoder_args(FFMPEG_PATH, crf=crf, preset=safe_preset))
            if len(args) > 1 and (args[1] == "h264_nvenc" or forced in {"videotoolbox", "h264_videotoolbox"}):
                return args
        except Exception:
            pass
    return ["-c:v", "libx264", "-crf", str(crf), "-preset", safe_preset, "-pix_fmt", "yuv420p"]


def _legacy_render_fps_max() -> float:
    """Output FPS ceiling for the emergency FFmpeg fallback (default 30)."""
    raw = (os.getenv("LEGACY_RENDER_FPS_MAX") or "30").strip()
    try:
        cap = float(raw)
    except ValueError:
        cap = 30.0
    return cap if 1.0 <= cap <= 60.0 else 30.0


def _legacy_encode_settings() -> tuple[int, str]:
    """Encode settings for the emergency path; fast enough for CPU workers."""
    try:
        crf = int((os.getenv("LEGACY_RENDER_CRF") or "18").strip())
    except ValueError:
        crf = 18
    if not 12 <= crf <= 30:
        crf = 18
    preset = (
        os.getenv("LEGACY_RENDER_PRESET")
        or os.getenv("FFMPEG_PRESET")
        or "veryfast"
    ).strip() or "veryfast"
    return crf, preset


def _pretrim_probe(path: Path) -> Optional[float]:
    """Measure a pretrim before it is reused; ``None`` keeps reuse disabled."""
    return render_reuse.probe_media_duration(path, ffprobe=FFPROBE_PATH)


def _run_encoded_ffmpeg(
    build_cmd: Callable[[list[str]], list[str]],
    *,
    crf: int = 18,
    preset: str = "veryfast",
    timeout: int = 240,
) -> subprocess.CompletedProcess:
    cmd = build_cmd(_h264_encoder_args(crf=crf, preset=preset))
    res = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if res.returncode != 0 and "h264_nvenc" in cmd:
        try:
            from framing import s9_render
            s9_render._BEST_H264_ENCODER = "libx264"
        except Exception:
            pass
        res = subprocess.run(
            build_cmd(_h264_encoder_args(crf=crf, preset=preset, force_software=True)),
            capture_output=True,
            timeout=timeout,
        )
    return res
from ..utils.config import (
    OUTPUTS_DIR,
    TEMP_DIR,
    CROP_WIDTH,
    CROP_HEIGHT,
    FFMPEG_PRESET,
    FFMPEG_CQ,
    FFMPEG_AUDIO_BITRATE,
    FILE_RETENTION_HOURS,
    RENDER_VERSION,
    FFMPEG_PATH,
    FFPROBE_PATH,
    CTA_OUTRO_ENABLED,
    CTA_OUTRO_SECONDS,
)
from .output_size import OUTPUT_SIZES, fit_output
from .clip_selector import generate_ass_subtitle, generate_simple_ass
from .captions import CAPTION_FONT_DIR, generate_viral_ass_subtitles, normalize_caption_preset
from ..utils.vram_manager import clear_gpu
from framing.layout_policy import batch_context_position
from . import render_reuse

_THUMB_CACHE: Dict[str, str] = {}
log = logging.getLogger("relativ.renderer")

_CURATED_CAPTION_FONTS = (
    ("Montserrat ExtraBold", "Montserrat-ExtraBold.ttf"),
    ("Montserrat Black", "Montserrat-Black.ttf"),
    ("Inter ExtraBold", "Inter-ExtraBold.ttf"),
    ("Poppins ExtraBold", "Poppins-ExtraBold.ttf"),
    ("Anton", "Anton-Regular.ttf"),
)


def _caption_font_for_clip(task_id: str, clip_index: int) -> tuple[str, str]:
    """Choose one of five licensed fonts, stable across retries of a clip."""
    seed = hashlib.sha256(f"{task_id}:{clip_index}".encode("utf-8")).digest()
    return _CURATED_CAPTION_FONTS[int.from_bytes(seed[:2], "big") % len(_CURATED_CAPTION_FONTS)]


def _thumbnail_cta_visual_filter(
    duration_s: float,
    escaped_font: str,
    width: int = CROP_WIDTH,
    height: int = CROP_HEIGHT,
) -> str:
    """Build the 9:16 outro composition without artwork/text collisions.

    The source thumbnail is *contained* inside a fixed landscape frame. This
    handles 16:9, 4:3 and YouTube fallback artwork without ever allowing the
    image to grow beyond the vertical canvas safe area. ``width``/``height``
    come from the rendered clip so the CTA always matches it exactly; the
    layout below is expressed as fractions of that canvas.
    """
    width = max(2, int(width)) // 2 * 2
    height = max(2, int(height)) // 2 * 2
    # Final layout on a 1080x1920 canvas (all values scale with the configured
    # render size, so the same composition also works at 720x1280):
    #   360..550  headline and supporting text
    #   720..1216 fixed thumbnail card
    # The 170px breathing room makes overlap impossible even with font
    # substitution, while keeping the visual group near the optical centre.
    card_width = max(280, int(width * 0.778) // 2 * 2)
    card_height = max(158, int(card_width * 9 / 16) // 2 * 2)
    matte = max(8, round(width * 0.011))
    outer_width = card_width + (matte * 2)
    outer_height = card_height + (matte * 2)
    card_y = round(height * 0.375)
    title_y = round(height * 0.1875)
    subtitle_y = round(height * 0.255)
    title_size = max(41, round(width * 0.0574))
    subtitle_size = max(21, round(width * 0.0287))
    entry_s = min(1.15, max(0.45, duration_s * 0.32))
    slide_y = (
        f"if(lt(t,{entry_s:.3f}),"
        f"H+56-(H+56-{card_y})*(0.5-0.5*cos(PI*t/{entry_s:.3f})),"
        f"{card_y})"
    )
    title_alpha = (
        "if(lt(t,0.18),0,if(lt(t,0.78),(t-0.18)/0.60,1))"
    )
    subtitle_alpha = (
        "if(lt(t,0.34),0,if(lt(t,0.94),(t-0.34)/0.60,0.88))"
    )
    fade_out_start = max(0.0, duration_s - 0.32)

    return (
        f"[0:v]split=2[bgsrc][cardsrc];"
        f"[bgsrc]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},gblur=sigma=42,"
        f"eq=brightness=-0.38:saturation=0.70[bg];"
        # Fixed thumbnail viewport. `decrease` + pad means the full artwork is
        # always visible; the outer 12px matte reads as a deliberate card.
        f"[cardsrc]scale={card_width}:{card_height}:force_original_aspect_ratio=decrease:flags=lanczos,"
        f"pad={card_width}:{card_height}:(ow-iw)/2:(oh-ih)/2:color=0x09090B,"
        f"pad={outer_width}:{outer_height}:{matte}:{matte}:color=0x18181B[card];"
        f"[bg][card]overlay=x=(W-w)/2:y='{slide_y}':eval=frame,"
        f"drawtext=fontfile='{escaped_font}':text='WATCH THE FULL STORY':"
        f"fontcolor=white:fontsize={title_size}:x=(w-text_w)/2:y={title_y}:"
        f"borderw=3:bordercolor=black@0.48:alpha='{title_alpha}',"
        f"drawtext=fontfile='{escaped_font}':text='The rest is on YouTube  →':"
        f"fontcolor=0xE4E4E7:fontsize={subtitle_size}:x=(w-text_w)/2:y={subtitle_y}:"
        f"alpha='{subtitle_alpha}',"
        f"fade=t=in:st=0:d=0.34,"
        f"fade=t=out:st={fade_out_start:.2f}:d=0.32,"
        f"setsar=1,format=yuv420p[v]"
    )


def _media_profile(path: str | Path) -> Dict[str, Any]:
    """Read geometry, cadence, audio and stream durations for a safe CTA join.

    Every field needed to build a concat/filtergraph against this exact file is
    returned: pixel geometry, pixel format, sample aspect ratio, cadence,
    whether an audio stream exists, and its rate/channel count. ``probe_ok`` is
    False when ffprobe could not be read, so callers can stay optimistic instead
    of treating an unreadable file as video-only.
    """
    profile: Dict[str, Any] = {
        "fps": 30.0,
        "audio_rate": 48000.0,
        "duration": 0.0,
        "video_duration": 0.0,
        "audio_duration": 0.0,
        "width": 0,
        "height": 0,
        "has_audio": False,
        "channels": 2,
        "sar": "1:1",
        "pix_fmt": "",
        "probe_ok": False,
    }
    try:
        result = subprocess.run(
            [
                FFPROBE_PATH,
                "-v", "error",
                "-show_entries",
                (
                    "format=duration:stream=codec_type,avg_frame_rate,r_frame_rate,"
                    "sample_rate,duration,width,height,channels,sample_aspect_ratio,pix_fmt"
                ),
                "-of", "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode != 0:
            return profile
        data = json.loads(result.stdout or "{}")
        streams = data.get("streams", [])
        video = next((s for s in streams if s.get("codec_type") == "video"), {})
        audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
        rate = str(video.get("r_frame_rate") or video.get("avg_frame_rate") or "30/1")
        numerator, denominator = rate.split("/", 1)
        fps = float(numerator) / max(float(denominator), 1.0)
        if not (1 <= fps <= 120):
            # Fall back to the measured cadence when the nominal rate is odd.
            rate = str(video.get("avg_frame_rate") or "30/1")
            numerator, denominator = rate.split("/", 1)
            fps = float(numerator) / max(float(denominator), 1.0)
        if 1 <= fps <= 120:
            profile["fps"] = fps
        sample_rate = float(audio.get("sample_rate") or 48000)
        if sample_rate > 0:
            profile["audio_rate"] = sample_rate
        profile["duration"] = float(data.get("format", {}).get("duration") or 0.0)
        profile["video_duration"] = float(video.get("duration") or 0.0)
        profile["audio_duration"] = float(audio.get("duration") or 0.0)
        profile["width"] = int(video.get("width") or 0)
        profile["height"] = int(video.get("height") or 0)
        profile["has_audio"] = bool(audio)
        channels = int(audio.get("channels") or 2)
        profile["channels"] = channels if channels > 0 else 2
        sar = str(video.get("sample_aspect_ratio") or "1:1")
        if not sar or sar in {"0:1", "N/A", "none"}:
            sar = "1:1"
        profile["sar"] = sar
        profile["pix_fmt"] = str(video.get("pix_fmt") or "")
        profile["probe_ok"] = True
    except Exception:
        pass
    return profile


def _replace_file(src: Path, dst: Path) -> None:
    """Move ``src`` over ``dst`` atomically, surviving cross-device joins.

    ``os.replace`` raises ``OSError(EXDEV)`` when the temp render dir and the
    outputs dir live on different mounts (docker volume / tmpfs). Copying to a
    sibling of ``dst`` first keeps the final rename atomic and on-device.
    """
    import errno as _errno
    import shutil as _shutil

    src_path, dst_path = Path(src), Path(dst)
    try:
        os.replace(src_path, dst_path)
        return
    except OSError as exc:
        if getattr(exc, "errno", None) != _errno.EXDEV:
            raise
    staged = dst_path.with_name(f".{dst_path.name}.{os.getpid()}.tmp")
    try:
        _shutil.copy2(src_path, staged)
        os.replace(staged, dst_path)
    finally:
        try:
            staged.unlink()
        except OSError:
            pass
    try:
        src_path.unlink()
    except OSError:
        pass


# Both CTA join segments are normalised to this audio contract so a stream copy
# can never leak the source's 44.1 kHz mono cadence into the published clip.
CTA_JOIN_AUDIO_RATE = 48000
CTA_JOIN_AUDIO_LAYOUT = "stereo"


def _cta_video_join_filter(index: int, width: int, height: int, fps: float) -> str:
    """Normalise one concat segment to the exact output raster."""
    return (
        f"[{index}:v]scale={int(width)}:{int(height)},setsar=1,format=yuv420p,"
        f"fps={fps:g},setpts=PTS-STARTPTS[v{index}]"
    )


def _cta_audio_join_filter(
    index: int,
    segment_s: float,
    *,
    silent: bool,
) -> str:
    """Normalise one concat segment's audio, synthesising silence if missing."""
    normalise = (
        f"aresample={CTA_JOIN_AUDIO_RATE},"
        f"aformat=sample_fmts=fltp:channel_layouts={CTA_JOIN_AUDIO_LAYOUT},"
        f"asetpts=PTS-STARTPTS"
    )
    if not silent:
        return f"[{index}:a]{normalise}[a{index}]"
    # A lavfi source inside the graph is infinite: trim it to the segment so
    # concat() cannot wait on it forever.
    padding = max(0.05, float(segment_s) if segment_s else 0.05)
    return (
        f"anullsrc=r={CTA_JOIN_AUDIO_RATE}:cl={CTA_JOIN_AUDIO_LAYOUT},"
        f"{normalise},atrim=0:{padding:.3f}[a{index}]"
    )


def _cta_join_matches(path: str | Path, expected_s: float, tolerance_s: float = 0.35) -> bool:
    """Reject a join whose video or audio stream is not the expected length.

    A concat-copy can keep the source's longer stream duration even when the
    filtergraph trimmed the frames. That leaves the player frozen on the last
    frame until the CTA's shifted timestamp. Durations must match the clip plus
    the CTA; otherwise the caller re-encodes the join.
    """
    if expected_s <= 0:
        return False
    profile = _media_profile(path)
    video_s = profile.get("video_duration") or profile.get("duration") or 0.0
    audio_s = profile.get("audio_duration") or profile.get("duration") or 0.0
    return (
        abs(video_s - expected_s) <= tolerance_s
        and abs(audio_s - expected_s) <= tolerance_s
    )


def _append_thumbnail_cta(
    output_path: Path,
    source_path: str | Path,
    source_audio_start_s: float,
    video_id: str,
    task_id: str,
    clip_index: int,
    duration_s: float = 4.0,
    font_file: str = "Poppins-ExtraBold.ttf",
) -> bool:
    """Append a thumbnail CTA while continuing the next source-audio seconds."""
    if duration_s <= 0 or not output_path.exists() or not Path(source_path).exists():
        return False
    thumbnail = _fetch_youtube_thumbnail(video_id, task_id)
    if not thumbnail:
        print(f"[Renderer] CTA skipped for clip {clip_index}: YouTube thumbnail unavailable")
        return False

    # Probe the rendered clip, never the source: the CTA must match the file it
    # is concatenated onto (raster, SAR, pixel format, cadence, audio layout).
    profile = _media_profile(output_path)
    fps = float(profile["fps"])
    width = int(profile.get("width") or 0) or CROP_WIDTH
    height = int(profile.get("height") or 0) or CROP_HEIGHT
    audio_rate = int(profile["audio_rate"])
    main_has_audio = bool(profile.get("has_audio")) if profile.get("probe_ok") else True
    main_channels = int(profile.get("channels") or 2) if main_has_audio else 2
    main_duration_s = float(profile.get("video_duration") or profile.get("duration") or 0.0)
    expected_duration_s = main_duration_s + float(duration_s) if main_duration_s > 0 else 0.0
    cta_path = TEMP_DIR / f"cta_{task_id}_{clip_index}.mp4"
    joined_path = TEMP_DIR / f"joined_{task_id}_{clip_index}.mp4"
    concat_list = TEMP_DIR / f"concat_{task_id}_{clip_index}.txt"
    font_path = CAPTION_FONT_DIR / font_file
    escaped_font = str(font_path.as_posix()).replace(":", "\\:").replace("'", "\\'")

    visual_filter = _thumbnail_cta_visual_filter(
        duration_s, escaped_font, width=width, height=height
    )
    # The CTA audio is sliced from the *source*, so only that stream matters.
    source_profile = _media_profile(source_path)
    source_has_audio = (
        bool(source_profile.get("has_audio")) if source_profile.get("probe_ok") else True
    )
    cta_layout = "stereo" if main_channels >= 2 else "mono"
    cta_rate = audio_rate if audio_rate > 0 else CTA_JOIN_AUDIO_RATE

    if source_has_audio:
        audio_input = ["-ss", str(max(0.0, source_audio_start_s)), "-t", str(duration_s), "-i", str(source_path)]
        audio_filter = (
            f"[1:a]aresample={cta_rate},"
            f"aformat=sample_fmts=fltp:channel_layouts={cta_layout},"
            f"apad=pad_dur={duration_s},atrim=0:{duration_s},asetpts=PTS-STARTPTS,"
            f"afade=t=out:st={max(0.0, duration_s - 0.3):.2f}:d=0.3[a]"
        )
    else:
        audio_input = ["-f", "lavfi", "-t", str(duration_s), "-i", f"anullsrc=r={cta_rate}:cl={cta_layout}"]
        audio_filter = f"[1:a]aformat=sample_fmts=fltp:channel_layouts={cta_layout},asetpts=PTS-STARTPTS[a]"

    cta_cmd = [
        FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error",
        "-loop", "1", "-framerate", str(fps), "-t", str(duration_s), "-i", thumbnail,
        *audio_input,
        "-filter_complex", f"{visual_filter};{audio_filter}",
        "-map", "[v]", "-map", "[a]",
        "-r", str(fps), *_h264_encoder_args(crf=18, preset="fast"),
        "-c:a", "aac", "-b:a", "160k", "-ar", str(cta_rate), "-ac", str(main_channels),
        "-t", str(duration_s), "-movflags", "+faststart", str(cta_path),
    ]
    try:
        made_cta = subprocess.run(cta_cmd, capture_output=True, text=True, timeout=90)
        if made_cta.returncode != 0 or not cta_path.exists() or cta_path.stat().st_size < 1024:
            print(f"[Renderer] CTA generation failed: {(made_cta.stderr or '').strip()[-500:]}")
            return False

        def _concat_line(path: Path) -> str:
            return "file '" + str(path.resolve()).replace("'", "'\\''") + "'"

        # A stream copy can only be trusted when both segments share the exact
        # same stream contract; anything else needs the normalising re-encode.
        forced_reencode = (
            not main_has_audio
            or str(profile.get("sar") or "1:1") != "1:1"
            or str(profile.get("pix_fmt") or "") != "yuv420p"
            or (
                main_has_audio
                and (
                    int(round(float(profile.get("audio_rate") or 0))) != CTA_JOIN_AUDIO_RATE
                    or int(profile.get("channels") or 0) < 2
                )
            )
        )
        joined: Optional[subprocess.CompletedProcess] = None
        if not forced_reencode:
            concat_list.write_text(
                _concat_line(output_path) + "\n" + _concat_line(cta_path) + "\n",
                encoding="utf-8",
            )
            copy_cmd = [
                FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error",
                "-fflags", "+genpts",
                "-f", "concat", "-safe", "0", "-i", str(concat_list),
                "-c", "copy", "-movflags", "+faststart", str(joined_path),
            ]
            joined = subprocess.run(copy_cmd, capture_output=True, text=True, timeout=45)
            needs_reencode = (
                joined.returncode != 0
                or not joined_path.exists()
                or joined_path.stat().st_size < 1024
                or (expected_duration_s > 0 and not _cta_join_matches(joined_path, expected_duration_s))
            )
        else:
            # A concat copy can preserve the pre-trim stream duration, which
            # shifts the CTA later and freezes the last frame in the gap.
            # Re-encode the two segments so PTS are continuous and exact.
            needs_reencode = True
        if needs_reencode:
            cta_profile = _media_profile(cta_path)
            cta_has_audio = (
                bool(cta_profile.get("has_audio")) if cta_profile.get("probe_ok") else True
            )
            cta_duration_s = float(cta_profile.get("duration") or 0.0) or float(duration_s)
            filters = [
                _cta_video_join_filter(0, width, height, fps),
                _cta_video_join_filter(1, width, height, fps),
            ]
            audio_args: List[str] = []
            if main_has_audio or cta_has_audio:
                # concat v=1:a=1 needs an audio stream on both sides; synthesise
                # silence for whichever segment has none instead of letting
                # [0:a] fail the whole graph.
                filters.append(_cta_audio_join_filter(0, main_duration_s, silent=not main_has_audio))
                filters.append(_cta_audio_join_filter(1, cta_duration_s, silent=not cta_has_audio))
                filters.append("[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]")
                audio_args = [
                    "-map", "[a]", "-c:a", "aac", "-b:a", "160k",
                    "-ar", str(CTA_JOIN_AUDIO_RATE), "-ac", "2",
                ]
            else:
                filters.append("[v0][v1]concat=n=2:v=1:a=0[v]")
            fallback_cmd = [
                FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(output_path), "-i", str(cta_path),
                "-filter_complex", ";".join(filters),
                "-map", "[v]", *audio_args,
                *_h264_encoder_args(crf=18, preset="veryfast"),
                *(["-t", f"{expected_duration_s:.3f}"] if expected_duration_s > 0 else []),
                "-movflags", "+faststart", str(joined_path),
            ]
            joined = subprocess.run(fallback_cmd, capture_output=True, text=True, timeout=180)
        if joined is None or joined.returncode != 0 or not joined_path.exists() or joined_path.stat().st_size < 1024:
            returncode = getattr(joined, "returncode", "n/a")
            stderr = (getattr(joined, "stderr", "") or "").strip()
            print(
                f"[Renderer] CTA concatenation failed for clip {clip_index} "
                f"(rc={returncode}): {stderr[-800:]}"
            )
            return False
        if expected_duration_s > 0 and not _cta_join_matches(joined_path, expected_duration_s):
            print(
                f"[Renderer] CTA join duration mismatch for clip {clip_index}; "
                "keeping the clip without the outro"
            )
            return False
        # TEMP_DIR and OUTPUTS_DIR can live on different mounts.
        _replace_file(joined_path, output_path)
        print(f"[Renderer] Added {duration_s:.1f}s thumbnail CTA to clip {clip_index}")
        return True
    except Exception as exc:
        print(f"[Renderer] CTA append failed for clip {clip_index}: {exc}")
        return False
    finally:
        cta_path.unlink(missing_ok=True)
        joined_path.unlink(missing_ok=True)
        concat_list.unlink(missing_ok=True)


def _fetch_youtube_thumbnail(video_id: str, task_id: str) -> Optional[str]:
    """Grab the highest-res YouTube thumbnail and save it as a still for video composition.

    Returns the path to the saved JPG, or None if it failed.
    Uses the standard public YouTube thumbnail CDN — no auth, no proxy needed.
    """
    if video_id in _THUMB_CACHE and Path(_THUMB_CACHE[video_id]).exists():
        return _THUMB_CACHE[video_id]
    for suffix in ("maxresdefault", "hqdefault", "mqdefault", "sddefault", "default"):
        url = f"https://img.youtube.com/vi/{video_id}/{suffix}.jpg"
        out_path = TEMP_DIR / f"thumb_{task_id}_{video_id}_{suffix}.jpg"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = r.read()
            if len(data) < 1000:  # YouTube returns a 1x1 placeholder for missing
                continue
            out_path.write_bytes(data)
            _THUMB_CACHE[video_id] = str(out_path)
            return str(out_path)
        except Exception:
            continue
    return None


def _generate_fallback_still(task_id: str, clip_index: int) -> str:
    """Generate a solid-color 9:16 still with the brand mark.

    Last-resort fallback if the YouTube thumbnail fetch fails for any reason.
    """
    out_path = TEMP_DIR / f"fallback_still_{task_id}_{clip_index}.jpg"
    cmd = [
        FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"color=c=0x0A0A0B:s={CROP_WIDTH}x{CROP_HEIGHT}:d=1",
        "-vf", (
            f"drawtext=text='RELATIV':fontcolor=0xFFD24D:fontsize=72:x=(w-tw)/2:y=(h-th)/2,"
            f"drawbox=x=0:y=h-200:w=iw:h=200:color=0x0A0A0B@0.7:t=fill"
        ),
        "-frames:v", "1",
        str(out_path)
    ]
    try:
        subprocess.run(cmd, capture_output=True, timeout=15)
    except Exception:
        pass
    return str(out_path) if out_path.exists() else None


_HYPERFRAMES_CLI_STATE: Dict[str, Optional[str]] = {"checked": None, "reason": None}


def _hyperframes_cli_problem(cli: Optional[List[str]] = None) -> Optional[str]:
    """Return a one-line reason the Hyperframes CLI cannot run, else ``None``.

    Cached for the process lifetime: the CLI is resolved once (``npx`` may need
    to fetch the pinned package), and a broken runtime (e.g. Node too old) is
    reported once per clip instead of paying for an EDL and a render attempt
    that is guaranteed to fail. A failed preflight degrades to the legacy
    renderer, exactly like a failed bridge call.
    """
    if _HYPERFRAMES_CLI_STATE["checked"]:
        return _HYPERFRAMES_CLI_STATE["reason"]
    reason: Optional[str] = None
    try:
        if cli is None:
            import engine_config
            cli = list(engine_config.settings().hyperframes_cli)
        proc = subprocess.run(
            [*cli, "--version"], capture_output=True, text=True, timeout=120
        )
        if proc.returncode != 0:
            detail = " ".join(((proc.stdout or "") + " " + (proc.stderr or "")).split())
            reason = (detail[:160] or f"exit {proc.returncode}")
    except Exception as exc:  # missing binary, timeout, bad config
        reason = " ".join(str(exc).split())[:160] or type(exc).__name__
    _HYPERFRAMES_CLI_STATE["checked"] = True
    _HYPERFRAMES_CLI_STATE["reason"] = reason
    if reason:
        print(f"[Renderer] Hyperframes CLI preflight failed: {reason}")
    return reason


def _is_audio_only(path: str) -> bool:
    """Check if the given file has only an audio stream (no video)."""
    try:
        cmd = [
            FFMPEG_PATH, "-hide_banner", "-i", path,
            "-map", "0:v", "-c", "copy", "-f", "null", "-"
        ]
        result = subprocess.run(cmd, capture_output=True, timeout=15)
        # If the command fails with no video, ffmpeg will complain about no streams to map
        return result.returncode != 0
    except Exception:
        return False


def _build_still_audio_command(
    still_path: str,
    audio_path: str,
    output_path: str,
    duration_s: float,
    target_w: int,
    target_h: int,
) -> List[str]:
    """Compose a 9:16 video from a still image + an audio file.

    Used when the source media is audio-only (e.g. a surgical m4a segment).
    The still loops for the audio duration; the result is a real MP4 with
    H.264 video + AAC audio.
    """
    from framing.impact import opening_filters
    cmd = [
        FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error",
        "-loop", "1", "-framerate", "30", "-t", str(duration_s),
        "-i", still_path,
        "-i", audio_path,
        "-vf", (
            f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{target_h},"
            + ",".join(["gblur=sigma=0.6", *opening_filters()])
        ),
        *_h264_encoder_args(crf=int(FFMPEG_CQ), preset=FFMPEG_PRESET),
        "-tune", "stillimage",
        "-c:a", "aac",
        "-b:a", FFMPEG_AUDIO_BITRATE,
        "-ar", "44100",
        "-shortest",
        "-movflags", "+faststart",
        output_path,
    ]
    return cmd


def build_ffmpeg_command(
    video_path: str,
    output_path: str,
    clip_start: float,
    clip_end: float,
    x_offset: int,
    subtitle_path: str = None,
    accurate_seek: bool = True,
    face_tracking_data: dict = None
) -> List[str]:
    """
    Build FFmpeg command with optimized encoding for vertical video.

    Handles:
    - Vertical videos (9:16): Keep as-is, just scale to 1080p
    - Landscape videos: Center-crop to 9:16 with face tracking
    - Dynamic face tracking: Smooth pan across clip based on face positions
    """
    cmd = [FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error"]

    coarse_seek = max(0.0, float(clip_start) - 5.0)
    fine_seek = max(0.0, float(clip_start) - coarse_seek)
    clip_dur = max(0.1, float(clip_end) - float(clip_start))
    # Never use output-side `-ss` alongside `-vf ass=...`: FFmpeg runs `-vf`
    # before output `-ss` discards frames, shifting burned captions early by
    # `fine_seek` (typically 5.0s on surgical segments). Trim inside the video
    # and audio filtergraphs before `ass=...` so PTS 0.000 == `clip_start`.
    cmd.extend([
        "-ss", f"{coarse_seek:.3f}",
        "-i", video_path,
        "-avoid_negative_ts", "make_zero",
    ])

    import cv2
    cap = cv2.VideoCapture(video_path)
    src_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    
    aspect_ratio = src_height / src_width if src_width > 0 else 0
    is_vertical = aspect_ratio > 1.0  # Height > Width means vertical
    
    filters = [
        f"trim=start={fine_seek:.3f}:duration={clip_dur:.3f}",
        "setpts=PTS-STARTPTS",
    ]
    # Force CFR. A source segment with a PTS gap can otherwise keep its longer
    # stream duration even after trim, so the container reports 51s for a 32s
    # clip and players freeze on the last frame until the CTA starts. Cap
    # high-FPS sources at 30 so the fallback does not render twice the frames.
    fps_cap = _legacy_render_fps_max()
    target_fps = min(fps, fps_cap) if 1 <= fps <= 120 else fps_cap
    filters.append(f"fps={target_fps:g}")
    
    if is_vertical:
        filters.append("scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2")
    else:
        # This is the emergency path after tracked framing failed. A stale
        # x_offset cannot safely represent a moving subject or multiple faces.
        filters.append(
            "split=2[fit_bg][fit_fg];"
            "[fit_bg]scale=270:480:force_original_aspect_ratio=increase,"
            "crop=270:480,boxblur=12:2,scale=1080:1920,setsar=1[blurred];"
            "[fit_fg]scale=1080:1920:force_original_aspect_ratio=decrease[foreground];"
            "[blurred][foreground]overlay=(W-w)/2:(H-h)/2,setsar=1"
        )

    from framing.impact import opening_filters
    filters.extend(opening_filters())
    # Add subtitle if available
    subtitle_to_use = None
    if subtitle_path and Path(subtitle_path).exists():
        sub_path = Path(subtitle_path)
        if sub_path.stat().st_size > 50:
            subtitle_to_use = sub_path.as_posix()
    
    if subtitle_to_use:
        # Escape path for FFmpeg filter parameter syntax (colons, backslashes, single quotes)
        escaped_sub = subtitle_to_use.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        escaped_fonts = str(CAPTION_FONT_DIR.as_posix()).replace(":", "\\:").replace("'", "\\'")
        filters.append(f"ass='{escaped_sub}':fontsdir='{escaped_fonts}'")

    cmd.extend(["-vf", ",".join(filters)])

    crf, preset = _legacy_encode_settings()
    enc_args = _h264_encoder_args(crf=crf, preset=preset)
    cmd.extend(["-movflags", "+faststart", *enc_args])
    if "-b:v" not in enc_args:
        cmd.extend(["-b:v", "8M", "-maxrate", "12M", "-bufsize", "16M"])
    if "-pix_fmt" not in enc_args:
        cmd.extend(["-pix_fmt", "yuv420p"])

    cmd.extend([
        "-c:a", "aac",
        "-b:a", FFMPEG_AUDIO_BITRATE,
        "-ar", "44100",
        "-af", (
            f"atrim=start={fine_seek:.3f}:duration={clip_dur:.3f},"
            "asetpts=PTS-STARTPTS,"
            "aresample=async=1:first_pts=0,"
            f"afade=t=out:st={max(0.1, clip_dur - 0.20):.2f}:d=0.20"
        ),
        # The filtergraph trims frames, but the muxer can retain the input's
        # longer stream duration when the source segment has a PTS gap. That
        # makes the later CTA concat start too late and freezes the last frame.
        # Pin both streams to the clip length.
        "-t", f"{clip_dur:.3f}",
    ])

    cmd.append(output_path)

    return cmd


def _resolve_curated_transcript(clip: Mapping[str, Any], duration: float) -> dict[str, Any] | None:
    """Resolve clip-relative transcript words/segments from bridge payload or clip fields."""
    # The renderer has already locked clip["words"] to the actual trimmed audio
    # (Whisper/energy sync). Those words are the caption source of truth and may
    # be Hinglish; prefer them over the original bridge transcript, which can be
    # an English auto-translation.
    clip_words = clip.get("words") or clip.get("caption_words") or []
    if isinstance(clip_words, (list, tuple)) and clip_words:
        offset = 0.0 if clip.get("caption_words_relative") else float(clip.get("start", 0.0) or 0.0)
        rel_words = []
        for item in clip_words:
            if not isinstance(item, Mapping):
                continue
            text = str(item.get("w") or item.get("word") or "").strip()
            if not text:
                continue
            t0 = max(0.0, float(item.get("t0", item.get("start", 0.0)) or 0.0) - offset)
            t1 = min(float(duration), float(item.get("t1", item.get("end", t0 + 0.25)) or (t0 + 0.25)) - offset)
            if t1 > t0:
                rel_words.append({"w": text, "t0": round(t0, 3), "t1": round(t1, 3)})
        if rel_words:
            return {"words": rel_words}

    payload = clip.get("edit_engine") if isinstance(clip.get("edit_engine"), Mapping) else {}
    transcript = payload.get("transcript") if isinstance(payload, Mapping) else None
    if isinstance(transcript, Mapping):
        raw_words = transcript.get("words") or []
        raw_segs = transcript.get("segments") or []
        if raw_words or any(isinstance(s, Mapping) and (s.get("words") or s.get("text")) for s in raw_segs):
            return dict(transcript)

    raw_tx = clip.get("transcript")
    if isinstance(raw_tx, Mapping) and (raw_tx.get("words") or raw_tx.get("segments")):
        return dict(raw_tx)
    return None


def _build_clip_context(clip: Mapping[str, Any]) -> dict[str, Any]:
    """Extract creative-director and style hints from clip selection metadata."""
    ctx: dict[str, Any] = {}
    for key in (
        "niche",
        "content_type",
        "archetype",
        "category",
        "arc_type",
        "story_plan",
        "edit_context",
        "hook_text",
        "payoff_text",
        "viral_title",
        "style_hint",
        "director_skills",
        "framing_qa",
        "enable_editing",
        "recipe", "recipe_options", "source_context", "source_transcript",
        "enable_motion_graphics", "enable_auto_sfx", "enable_auto_hook",
    ):
        val = clip.get(key)
        if val is not None:
            ctx[key] = val
    if not ctx.get("content_type") and clip.get("archetype"):
        ctx["content_type"] = clip["archetype"]
    brief = clip.get("brief")
    if not isinstance(brief, Mapping):
        creative_opts = clip.get("creative_options")
        if isinstance(creative_opts, Mapping):
            brief = creative_opts.get("brief")
    if isinstance(brief, Mapping) and brief:
        ctx["brief"] = dict(brief)
    payload = clip.get("edit_engine")
    if isinstance(payload, Mapping):
        if payload.get("niche") and not ctx.get("niche"):
            ctx["niche"] = payload["niche"]
        if payload.get("story_plan") and not ctx.get("story_plan"):
            ctx["story_plan"] = payload["story_plan"]
    return ctx


def _dedupe_ass_overlaps(ass_path: str | Path | None) -> None:
    """Prevent consecutive ASS Dialogue lines from overlapping on screen."""
    if not ass_path:
        return
    path = Path(ass_path)
    if not path.is_file():
        return

    def _parse_ts(ts: str) -> float | None:
        parts = ts.strip().split(":")
        if len(parts) != 3:
            return None
        try:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        except ValueError:
            return None

    def _fmt_ts(sec: float) -> str:
        sec = max(0.0, float(sec))
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = sec % 60.0
        return f"{h}:{m:02d}:{s:05.2f}"

    lines = path.read_text(encoding="utf-8").splitlines()
    dialogues: list[tuple[int, float, float, list[str]]] = []
    for idx, line in enumerate(lines):
        if line.startswith("Dialogue:"):
            fields = line.split(",", 9)
            if len(fields) == 10 and fields[3].strip() != "Title":
                st = _parse_ts(fields[1])
                en = _parse_ts(fields[2])
                if st is not None and en is not None:
                    dialogues.append((idx, st, en, fields))

    for i in range(len(dialogues) - 1):
        idx_a, st_a, en_a, fields_a = dialogues[i]
        _, st_b, _, _ = dialogues[i + 1]
        if en_a > st_b and st_b - st_a >= 0.05:
            new_end = round(max(st_a + 0.05, st_b - 0.01), 2)
            fields_a[2] = _fmt_ts(new_end)
            lines[idx_a] = ",".join(fields_a)
            dialogues[i] = (idx_a, st_a, new_end, fields_a)

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _maybe_build_curated_edit_document(clip, clip_id, duration, source_video_path):
    """Build timed media/layout, then let the creative director author the production edit."""
    if clip.get("enable_editing") is False:
        return
    if clip.get("edit_document") or clip.get("edit_json") or clip.get("use_mock"):
        return
    if os.getenv("RELATIV_CURATED_AUTO_EDIT", "true").strip().lower() in {"0", "false", "no", "off"}:
        return
    src = Path(str(source_video_path or ""))
    if not src.is_file():
        return
    transcript = _resolve_curated_transcript(clip, float(duration))
    if not isinstance(transcript, dict):
        return
    try:
        from backend.pipeline.edit_stages import ClipWindow, run_edit_stages

        style_arg = str(clip.get("style_name") or (clip.get("style") or {}).get("motion_style") or "auto").strip() or "auto"
        clip_context = _build_clip_context(clip)
        preframed = str(src) == str(clip.get("framed_video_path"))
        clip_context["preframed"] = preframed
        res = run_edit_stages(
            ClipWindow(
                clip_id=clip_id,
                source_path=str(src.resolve()),
                start=0.0,
                end=float(duration),
                transcript=transcript,
                clip_context=clip_context,
            ),
            style=style_arg,
            emit=False,
        )
        if res.ok and isinstance(res.document, dict):
            document = res.document
            from .edit_skills import has_skill_plan
            if not has_skill_plan(document) and os.getenv("CREATIVE_DIRECTOR_ENABLED", "true").lower() not in {"0", "false", "off"}:
                from .production_director import direct_production_edit

                print(f"[Renderer] LLM2_Creative_Director authoring {clip_id}")
                try:
                    document, receipt = direct_production_edit(
                        document, clip_context=clip_context, transcript=transcript,
                    )
                except Exception as error:
                    if not clip_context.get("brief"):
                        raise
                    # The timed captions and preset motion remain valid on a provider failure.
                    log.warning("Edit director unavailable (%s), using timed preset", type(error).__name__)
                    clip["director_skills"] = list(res.director_skills or [])
                else:
                    clip["creative_director"] = receipt
                    clip["director_skills"] = receipt["skills"]
            else:
                clip["director_skills"] = list(res.director_skills or [])
            if preframed:
                from .framing_layout import full_frame_layout
                document["layout_segments"] = full_frame_layout(duration)
            from .edit_stages import apply_brief_cutaways

            # The LLM director may rewrite meta; the creator's b-roll is not its
            # to drop, so it is re-applied after authoring.
            document = apply_brief_cutaways(document, clip_context, float(duration))
            clip["edit_document"] = document
            clip["style_name"] = document.get("style") or style_arg
            clip["_edit_document_video_src"] = str(src.resolve())
        elif res.errors:
            raise RuntimeError("Edit preparation failed: " + "; ".join(res.errors))
    except Exception as exc:
        log.warning("Creative edit failed for %s: %s", clip_id, exc)
        raise RuntimeError(f"Creative edit failed: {exc}") from exc


def _enrich_legacy_edl_pacing(
    edl: dict[str, Any], clip: Mapping[str, Any], duration: float
) -> dict[str, Any]:
    """Ensure long legacy EDLs include subtle, safety-checked beat zoom accents."""
    if not isinstance(edl, dict) or clip.get("use_mock") or clip.get("enable_editing") is False:
        return edl
    dur = float(duration or 0.0)
    if dur < 12.0:
        return edl

    import copy
    from composer.safety import check_edl
    from schemas.validate import validate_document

    candidate = copy.deepcopy(edl)
    effects = list(candidate.get("effects") or [])
    candidate["effects"] = effects

    def _safe_append(ev: dict[str, Any]) -> bool:
        trial = copy.deepcopy(candidate)
        trial_fx = list(trial.get("effects") or [])
        trial_fx.append(ev)
        trial_fx.sort(key=lambda item: float(item.get("start", 0.0)))
        trial["effects"] = trial_fx
        if validate_document(trial, "EDL") or check_edl(trial, duration_s=dur):
            return False
        candidate["effects"] = trial_fx
        return True

    zoom_events = [ev for ev in effects if str(ev.get("type") or "") == "zoom"]
    if len(zoom_events) <= 1:
        for idx, frac in enumerate((0.25, 0.52, 0.78), start=1):
            t0 = round(dur * frac, 3)
            t1 = round(t0 + 0.45, 3)
            if t1 >= dur:
                continue
            _safe_append(
                {
                    "id": f"director_beat_zoom_{idx}",
                    "type": "zoom",
                    "start": t0,
                    "end": t1,
                    "params": {"scale": 1.08, "mode": "punch_zoom"},
                    "rationale": f"Add narrative beat emphasis zoom at {t0}s.",
                }
            )

    return candidate


def _render_framed_remotion(clip, clip_id, duration, framed_path, output_path, project_dir=None):
    """Render the clip's edit document with Remotion on the framed window."""
    from .edit_render import render_window_with_remotion

    document = clip.get("edit_document") or clip.get("edit_json")
    if not isinstance(document, dict) or not document:
        raise RuntimeError("Remotion engine needs an edit document")
    creative_options = clip.get("creative_options") or {}
    asset_paths = creative_options.get("broll_assets") if isinstance(creative_options, dict) else None
    render_window_with_remotion(
        document,
        source_path=framed_path,
        start=0.0,
        end=float(duration),
        output_path=output_path,
        run_id=str(clip_id),
        asset_paths=asset_paths if isinstance(asset_paths, dict) else None,
    )
    clip["remotion_rendered"] = True
    clip["render_path"] = "remotion"
    clip["fallback_reason"] = None


def _render_framed_hyperframes(clip, clip_id, duration, framed_path, output_path, project_dir):
    """Apply an edit to already framed media; retain inputs for Critic retries.

    Two consumers live here, in order:

    1. ``clip["edit_document"]`` (the shared edit.json contract) is compiled
       directly by :func:`composer.edit_document.build_edit_project`. This is
       the path the preview and the final render must share.
    2. the legacy EDL path (editor LLM -> blocks) is kept for clips that have no
       edit document yet.

    Both render through the one paused timeline and the same pinned CLI.
    """
    from composer import compose
    from composer.render import render
    from editor import generate_edl
    from blocks.registry import normalize_words
    from schemas.validate import validate_document

    edit_document = clip.get("edit_document") or clip.get("edit_json")
    if isinstance(edit_document, dict) and edit_document:
        import engine_config
        from composer.edit_document import build_edit_project
        from composer.style import load_style

        style_name = clip.get("style_name") or edit_document.get("style") or "hormozi"
        style_payload = clip.get("style") if isinstance(clip.get("style"), dict) else {}
        # The product's caption preset ("impact", "studio", …) is not a motion
        # style. Only honour it when a matching templates/<name>/style.json
        # exists; otherwise the edit document renders in Hormozi.
        from composer.style import available_styles

        preset = style_payload.get("preset")
        if preset and preset in available_styles():
            style_name = preset
        built = build_edit_project(
            edit_document,
            load_style(style_name),
            clip.get("_edit_document_video_src") or framed_path,
            out_dir=project_dir,
            fps=int(edit_document.get("fps") or engine_config.settings().fps),
            duration_s=duration,
        )
        if not built.ok:
            raise RuntimeError("Edit document compose failed: " + "; ".join(built.errors))
        clip["hyperframes_project_dir"] = built.project_dir
        clip["edit_document_result"] = built.to_dict()
        rendered = render(built.project_dir, output_path)
        if not rendered.ok:
            raise RuntimeError(rendered.error)
        clip["hyperframes_rendered"] = True
        clip["render_path"] = "hyperframes_edit_document"
        clip["fallback_reason"] = None
        return

    payload = clip.get("edit_engine") or {}
    transcript = payload.get("transcript") or {}
    payload_words = normalize_words(
        transcript.get("words", []) if isinstance(transcript, dict) else transcript
    )
    clip_words = normalize_words(clip.get("words") or clip.get("caption_words") or [])
    if clip_words and clip.get("caption_words_relative"):
        # Audio-synced words are already clip-relative: the best timing source.
        words = [
            {**w, "start": max(0.0, w["start"]), "end": min(duration, w["end"])}
            for w in clip_words
            if w["end"] > w["start"]
        ]
    elif payload_words:
        # The bridge payload is built before render and survives the ASS caption
        # builder overwriting clip["caption_words"] with []. Prefer it over the
        # mutated clip fields so HyperFrames is not silently skipped.
        words = payload_words
    elif clip_words:
        offset = float(clip.get("start", 0))
        words = [
            {**w, "start": max(0.0, w["start"] - offset), "end": min(duration, w["end"] - offset)}
            for w in clip_words
            if w["end"] - offset > w["start"] - offset
        ]
    else:
        words = []
    transcript = {"words": words}
    raw_plan = clip.get("story_plan")
    schema_plan = (
        raw_plan
        if isinstance(raw_plan, dict) and {"clip_id", "duration_s", "segments"}.issubset(raw_plan)
        else None
    )
    story_notes = (
        raw_plan
        if isinstance(raw_plan, dict) and "segments" not in raw_plan
        else (clip.get("story_notes") or {})
    )
    if isinstance(story_notes, dict) and story_notes:
        clip["story_notes"] = story_notes
        if story_notes.get("hook") and not clip.get("hook_text"):
            clip["hook_text"] = story_notes["hook"]
        if story_notes.get("payoff") and not clip.get("payoff_text"):
            clip["payoff_text"] = story_notes["payoff"]
    plan = schema_plan or payload.get("story_plan")
    if not plan:
        hook_end = min(3.0, duration / 2)
        plan = {
            "clip_id": clip_id, "duration_s": duration, "schema_version": "1.0.0",
            "segments": [
                {"start": 0, "end": hook_end, "role": "hook",
                 "text": str(clip.get("hook_text") or clip.get("caption") or "Opening hook")},
                {"start": hook_end, "end": duration, "role": "info",
                 "text": str(clip.get("payoff_text") or " ".join(w["w"] for w in words) or "Main story and payoff")},
            ],
        }
    errors = validate_document(plan, "StoryPlan")
    if errors:
        raise ValueError("Invalid StoryPlan: " + "; ".join(errors))
    clip["story_plan"] = plan
    edl = clip.get("edl_override")
    if edl is None:
        if not words:
            raise RuntimeError("clip has no word timings for HyperFrames")
        cli_problem = _hyperframes_cli_problem()
        if cli_problem:
            raise RuntimeError(f"hyperframes CLI unavailable ({cli_problem})")
        context = clip.get("refine_context") or ""
        edited = generate_edl(
            plan, transcript, niche=payload.get("niche") or clip.get("niche") or "livestream_comedy",
            style_direction=payload.get("style_direction") or "punchy",
            use_mock=clip.get("use_mock"),
            refine_context=context if isinstance(context, str) else json.dumps(context),
            refine_edl=clip.get("edl") if context else None,
        )
        if not edited.ok:
            raise RuntimeError("EDL failed: " + "; ".join(edited.errors))
        edl = _enrich_legacy_edl_pacing(edited.edl, clip, duration)
    clip["edl"] = edl
    composed = compose(edl, framed_path, transcript, out_dir=project_dir, duration_s=duration)
    if not composed.ok:
        raise RuntimeError("Compose failed: " + "; ".join(composed.errors))
    clip["hyperframes_project_dir"] = composed.project_dir
    rendered = render(composed.project_dir, output_path, workers=1)
    if not rendered.ok:
        raise RuntimeError(rendered.error)
    clip["edl"] = composed.edl
    clip["hyperframes_rendered"] = True
    clip["render_path"] = "hyperframes_edl"
    clip["fallback_reason"] = None


def _frame_trimmed_clip(clip, clip_index, start, duration, **kwargs):
    """Try the main planner, then independent solo detection on the same trim."""
    if not clip.get("recover_solo"):
        try:
            import inspect
            from framing.run import run_pipeline

            parameters = inspect.signature(run_pipeline).parameters
            accepts_fail_fast = "preflight_fail_fast" in parameters or any(
                p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values()
            )
            if clip.get("repair_shots"):
                kwargs["repair_shots"] = clip["repair_shots"]
            if accepts_fail_fast:
                kwargs["preflight_fail_fast"] = bool(
                    kwargs.pop("preflight_fail_fast", False) or clip.get("preflight_fail_fast", False)
                )
            else:
                kwargs.pop("preflight_fail_fast", None)
            if "speaker_turns" in parameters:
                from framing.diarization import speaker_turns
                kwargs["speaker_turns"] = speaker_turns(clip.get("transcript"), start, duration)
            if "drop_secondary_track" in parameters:
                kwargs["drop_secondary_track"] = bool(clip.get("drop_secondary_track", False))
            result = run_pipeline(**kwargs) or {}
            if result.get("preflight_aborted"):
                return result
            framed = Path(kwargs["output_path"])
            if not framed.is_file() or framed.stat().st_size <= 1024:
                raise RuntimeError("Framing produced no usable video")
            return result
        except Exception as exc:
            log.warning("Primary framing failed for %s, trying shot recovery: %s", clip_index, exc)

    from framing.solo_recovery import recover
    result = recover(**kwargs)
    clip["fallback_reason"] = "solo_recovery"
    return result


def render_clip(
    video_path: str,
    clip: dict,
    clip_index: int,
    video_id: str,
    task_id: str,
    progress_callback=None,
    preflight_fail_fast: bool = False,
) -> dict:
    """
    Render a single vertical clip with subtitles.

    WHY THIS SEPARATION:
    - Face detection calculates x_offset (in 05_face_detection.py)
    - This function handles ONLY the FFmpeg encoding
    - Clean separation = easier debugging, modular

    Args:
        video_path: Source video path
        clip: Clip dict with start, end, x_offset, caption, etc.
        clip_index: Clip number (1, 2, 3)
        video_id: YouTube video ID
        task_id: Task identifier
        progress_callback: Optional callback

    Returns:
        dict: {clip_id, file_path, file_size_mb, duration_s}
    """
    start = clip["start"]
    end = clip["end"]
    window = (clip.get("creative_options") or {}).get("source_window")
    if window and not window[0] <= start < end <= window[1]:
        raise ValueError("Render would exceed the selected time range")
    # FIX 2026-06-16: segments are LOCAL FILES. FFmpeg's -ss/-t use
    # RELATIVE positions within the input file, not absolute video time.
    # Without this fix, -ss 130.4 on a 35s segment file → 0 frames → 0KB.
    #
    # Key insight: audio surgical segments have source_start = ORIGINAL clip start
    # (no padding), while video segments have source_start = PADDED download start.
    # The video_path is the source of truth for where the file actually starts.
    # audio_path segments start at their source_start; video files at their padded start.
    # video_source_start is the exact timestamp in the source video where the downloaded file begins.
    # Surgical downloads pad by SURGICAL_BUFFER_SECONDS (10s), so video_source_start = start - 10.0.
    if clip.get("video_source_start") is not None:
        source_start = float(clip["video_source_start"])
    elif clip.get("source_start") is not None:
        source_start = float(clip["source_start"])
    else:
        source_start = float(start)

    source_end = float(clip.get("video_source_end", clip.get("source_end", end)))
    # Relative positions within the local segment file
    rel_start = max(0.0, start - source_start)
    rel_end = max(rel_start, min(end, source_end) - source_start)
    duration = end - start  # target clip duration
    orig_duration = end - start  # original intended duration for metadata

    # Validate timestamps - prevent 0 KB files from invalid timestamps
    if start is None or end is None or start >= end or duration <= 0:
        if progress_callback:
            progress_callback(f"Skipping clip {clip_index}: invalid timestamps ({start} -> {end})")
        return None

    clip_id = f"{video_id}_{clip_index}_{int(start)}s"

    ratio = (clip.get("creative_options") or {}).get("aspect_ratio")
    if ratio:
        width, height = OUTPUT_SIZES[ratio]
        # A second export of the same moment must not overwrite the first size.
        clip_id += f"_{width}x{height}"
    # Different runs of the same moment must never overwrite an earlier export.
    library_media = (clip.get("creative_options") or {}).get("library_media")
    options = clip.get("creative_options") or {}
    if (window or ratio or library_media or options.get("folder_task_id")
            or options.get("copyright_check") or options.get("brief")):
        import uuid
        clip_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{task_id}/{clip_id}"))
    output_filename = f"{clip_id}.mp4"
    output_path = OUTPUTS_DIR / output_filename

    # Use a curated, deterministic font rotation for automatic captions. A
    # retry renders identically, while different output clips get visual range.
    requested_caption_font = str(clip.get("caption_font") or "studio").strip().lower()
    caption_font = normalize_caption_preset(requested_caption_font)
    selected_font_family, selected_font_file = _caption_font_for_clip(task_id, clip_index)
    style_payload = clip.get("style") if isinstance(clip.get("style"), dict) else {}
    style_overrides = dict(style_payload.get("overrides") or {})
    auto_typography = requested_caption_font in ("", "studio", "auto", "random")
    if auto_typography and not style_overrides.get("font"):
        style_overrides["font"] = {
            "family": selected_font_family,
            "file": selected_font_file,
            "weight": 900 if "Black" in selected_font_family else 800,
        }
    clip["style"] = {"preset": style_payload.get("preset") or caption_font, "overrides": style_overrides}
    if auto_typography:
        clip["caption_font_family"] = selected_font_family

    # Defer ASS generation until after pretrim/sync so word timestamps lock
    # directly to the exact trimmed clip audio (eliminating keyframe-snap and
    # YouTube-caption drift).
    subtitle_path = None
    sub_file = TEMP_DIR / f"{task_id}_{clip_index}_captions.ass"
    if video_path and not clip.get("video_path"):
        clip["video_path"] = str(video_path)

    def _build_synced_subtitles(media_for_sync: str | Path, sync_start_s: float = 0.0) -> Optional[str]:
        try:
            from ..captioning.sync import sync_clip_captions_to_audio
            # A critic retry re-renders the same media window. Whisper alignment
            # and proofreading are layout-independent, so reuse the verified
            # clip-relative words and only rebuild the ASS layout below.
            caption_key = render_reuse.caption_fingerprint(
                task_id=task_id,
                clip_index=clip_index,
                media_path=media_for_sync,
                sync_start_s=sync_start_s,
                duration=duration,
                subtitle_offset_s=0.0,
                clip=clip,
            )
            reused = render_reuse.load_reusable_captions(TEMP_DIR, caption_key)
            if reused is not None:
                render_reuse.restore_caption_state(clip, reused)
                sync_mode = str(reused.get("sync_mode") or "reused")
                proofread_fixes = int(reused.get("proofread_fixes") or 0)
                print(
                    f"[Renderer] Reusing verified synced captions ({sync_mode}, "
                    f"proofread_fixes={proofread_fixes}) for clip {clip_index}"
                )
            else:
                sync_mode = sync_clip_captions_to_audio(
                    clip,
                    media_for_sync,
                    task_id=task_id,
                    clip_index=clip_index,
                    start_s=sync_start_s,
                    duration_s=duration,
                    subtitle_offset_s=0.0,
                )
                from ..captioning.proofread import proofread_clip_captions
                proofread_fixes = proofread_clip_captions(
                    clip, force=(sync_mode == "whisper_audio")
                )
            generated = generate_viral_ass_subtitles(clip, sub_file)
            if generated and Path(generated).exists():
                _dedupe_ass_overlaps(generated)
                if reused is None:
                    # Cache only an actually aligned and completed proofread;
                    # a failed provider must be retried, not frozen forever.
                    from ..captioning.proofread import is_proofread_enabled
                    proofread_done = (
                        bool(clip.get("_captions_proofread")) or not is_proofread_enabled()
                    )
                    snapshot = render_reuse.caption_snapshot(
                        clip,
                        fingerprint=caption_key,
                        sync_mode=sync_mode,
                        proofread_fixes=proofread_fixes,
                        proofread_done=proofread_done,
                    )
                    if render_reuse.store_reusable_captions(TEMP_DIR, snapshot):
                        print(f"[Renderer] Cached verified captions for clip {clip_index} ({sync_mode})")
                print(
                    f"[Renderer] Audio-synced captions ({sync_mode}, proofread_fixes={proofread_fixes}): {generated}"
                )
                return generated
        except Exception as e:
            print(f"[Renderer] Captions generation skipped: {e}")
        return None

    if progress_callback:
        progress_callback(f"Rendering clip {clip_index} ({duration:.0f}s)...")

    x_offset = clip.get("x_offset", 0)
    face_tracking = clip.get("face_tracking", None)
    
    ffmpeg_cmd = None
    used_still_audio = False

    if _is_audio_only(video_path):
        # Source has no video stream. Compose a 9:16 still + the audio
        # so the user actually gets a watchable MP4 (not audio-only).
        # Falls back to a generated brand-color still if the YouTube
        # thumbnail can't be fetched.
        still_path = (
            _fetch_youtube_thumbnail(video_id, task_id)
            if video_id and video_id != "local"
            else None
        )
        if not still_path:
            still_path = _generate_fallback_still(task_id, clip_index)
        if still_path:
            used_still_audio = True
            ffmpeg_cmd = _build_still_audio_command(
                still_path=still_path,
                audio_path=video_path,
                output_path=str(output_path),
                duration_s=duration,
                target_w=CROP_WIDTH,
                target_h=CROP_HEIGHT,
            )
            print(f"[Renderer] Audio-only input — composing still+audio for clip {clip_index}")
        else:
            print(f"[Renderer] Audio-only input but no still available — falling back to original path")

    dynamic_rendered = False
    layout_mode = str(clip.get("layout_mode") or "auto").lower()
    clip["caption_font"] = caption_font
    resolved_layout_mode = layout_mode
    context_position = str(
        clip.get("context_position") or batch_context_position(clip_index, task_id)
    ).lower()
    content_hint = " ".join(str(clip[key]) for key in ("content_type", "archetype", "niche", "category")
                            if clip.get(key)) or None
    valid_video_file = (
        video_path
        and isinstance(video_path, (str, Path))
        and not str(video_path).startswith("http")
        and Path(str(video_path)).exists()
    )
    from .render_policy import (
        edit_render_engine,
        remotion_enabled as allow_remotion,
    )
    clip_brief = _build_clip_context(clip).get("brief")
    editing_enabled = clip.get("enable_editing", True) is not False
    from .edit_skills import selected_skill
    explicit_skill = selected_skill(clip_brief)
    remotion_route = editing_enabled and not used_still_audio and bool(clip_brief) and (bool(explicit_skill) or allow_remotion(True))
    env_hyperframes_enabled = (
        edit_render_engine() == "hyperframes"
        and bool(clip.get("enable_hyperframes", True))
        and not remotion_route
    )
    hyperframes_enabled = env_hyperframes_enabled and editing_enabled
    motion_render_enabled = editing_enabled and (remotion_route or hyperframes_enabled)
    strict_motion = motion_render_enabled and (
        bool(explicit_skill) or bool(clip.get("strict_hyperframes"))
        or os.getenv("EDIT_STRICT_RENDER", "0").strip().lower() in {"1", "true", "yes", "on"}
        or os.getenv("HYPERFRAMES_STRICT", "0").strip().lower() in {"1", "true", "yes", "on"}
    )
    clip["hyperframes_rendered"] = False
    clip["remotion_rendered"] = False
    clip["hyperframes_project_dir"] = None
    clip["render_engine"] = "remotion" if remotion_route else ("hyperframes" if hyperframes_enabled else "ffmpeg")
    clip["render_path"] = "ffmpeg_still_audio" if used_still_audio else "ffmpeg_legacy"
    clip["fallback_reason"] = None
    if not editing_enabled:
        clip["fallback_reason"] = "editing_disabled"
        log.info("Editing skipped for clip %s: %s", clip_index, clip["fallback_reason"])
        print(f"[Renderer] Editing skipped for clip {clip_index}: enable_editing=False")
    elif not motion_render_enabled:
        clip["fallback_reason"] = "hyperframes_disabled"
        log.warning("Hyperframes skipped for clip %s: %s", clip_index, clip["fallback_reason"])
        print(f"[Renderer] Hyperframes skipped for clip {clip_index}: HYPERFRAMES_ENABLED disabled")
    else:
        cli_problem = _hyperframes_cli_problem() if hyperframes_enabled else None
        if cli_problem:
            clip["fallback_reason"] = f"hyperframes_cli_unavailable: {cli_problem}"
            log.error("Hyperframes CLI unavailable for clip %s: %s", clip_index, cli_problem)
            print(f"[Renderer] Hyperframes skipped for clip {clip_index}: hyperframes CLI unavailable ({cli_problem})")
            if strict_motion:
                raise RuntimeError(clip["fallback_reason"])
            hyperframes_enabled = False
            motion_render_enabled = remotion_route
    framed_path = TEMP_DIR / f"framed_{task_id}_{clip_index}.mp4"
    cached_frame = clip.get("framed_video_path")
    reuse_frame = bool(cached_frame and Path(cached_frame).is_file() and not clip.get("force_reframe"))
    if reuse_frame:
        framed_path = Path(cached_frame)
    if not used_still_audio and (reuse_frame or valid_video_file):
        try:
            import shutil
            if reuse_frame:
                subtitle_path = _build_synced_subtitles(framed_path)
            else:
                pretrim_path = TEMP_DIR / f"pretrim_{task_id}_{clip_index}.mp4"
                pre_coarse = max(0.0, float(rel_start) - 5.0)
                pre_fine = max(0.0, float(rel_start) - pre_coarse)
                # The trim depends only on the source window, never on layout or
                # an edit correction, so a critic retry can reuse the encode.
                pretrim_key = render_reuse.pretrim_fingerprint(
                    task_id=task_id,
                    clip_index=clip_index,
                    source_path=video_path,
                    rel_start=rel_start,
                    duration=duration,
                    crf=14,
                    preset="veryfast",
                )
                used_pretrim = render_reuse.pretrim_reusable(
                    pretrim_path, pretrim_key, probe=_pretrim_probe
                )
                if used_pretrim:
                    print(f"[Renderer] Reusing verified pretrim for clip {clip_index}")
                else:
                    trim_cmd = [
                        FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error",
                        "-ss", f"{pre_coarse:.3f}",
                        "-i", str(video_path),
                        "-vf", f"trim=start={pre_fine:.3f}:duration={duration:.3f},setpts=PTS-STARTPTS",
                        "-af", f"atrim=start={pre_fine:.3f}:duration={duration:.3f},asetpts=PTS-STARTPTS,aresample=async=1:first_pts=0",
                        # Keep presentation time at zero. Shifting negative DTS
                        # for B frames moves video relative to the audio timeline.
                    ]
                    trimmed = _run_encoded_ffmpeg(
                        lambda enc: [*trim_cmd, *enc, "-c:a", "aac", str(pretrim_path)],
                        # The next stage may magnify this intermediate by 2x.
                        crf=14,
                        preset="veryfast",
                        timeout=120,
                    )
                    used_pretrim = trimmed.returncode == 0 and pretrim_path.exists() and pretrim_path.stat().st_size > 1024
                    if used_pretrim:
                        render_reuse.mark_pretrim_verified(
                            pretrim_path, pretrim_key, duration, probe=_pretrim_probe
                        )
                input_for_framing = str(pretrim_path) if used_pretrim else str(video_path)
                subtitle_path = _build_synced_subtitles(
                    input_for_framing,
                    sync_start_s=0.0 if used_pretrim else rel_start,
                )
                if not used_pretrim:
                    raise RuntimeError("Frame-accurate source trim failed")
                kwargs = dict(
                    clip_path=input_for_framing,
                    output_path=str(framed_path),
                    workdir=TEMP_DIR / f"framing_{task_id}_{clip_index}",
                    subtitles_path=None if motion_render_enabled else subtitle_path,
                    debug_overlay=False, layout_mode=layout_mode,
                    context_position=context_position, content_hint=content_hint,
                    preflight_fail_fast=bool(preflight_fail_fast or clip.get("preflight_fail_fast", False)),
                )
                with timed("framing"):
                    framing_result = _frame_trimmed_clip(clip, clip_index, start, duration, **kwargs)
                clip["framing_qa"] = framing_result
                if framing_result.get("preflight_aborted"):
                    return {
                        "clip_id": clip_id,
                        "preflight_aborted": True,
                        "preflight": framing_result.get("preflight") or {},
                        "framing_qa": framing_result,
                        "layout_decision": framing_result.get("layout_decision") or {},
                    }
                clip["framed_has_subtitles"] = bool(not motion_render_enabled and subtitle_path)
                for key in ("subject_track", "caption_layout"):
                    if framing_result.get(key):
                        clip[key] = framing_result[key]
            if not framed_path.is_file() or framed_path.stat().st_size <= 1024:
                raise RuntimeError("Framing produced no usable video")
            clip["framed_video_path"] = str(framed_path)
            decision = (clip.get("framing_qa") or {}).get("layout_decision", {})
            resolved_layout_mode = str(decision.get("mode") or layout_mode)
            context_position = str(decision.get("context_position") or context_position)
            if motion_render_enabled and not clip.get("framed_has_subtitles"):
                try:
                    _maybe_build_curated_edit_document(
                        clip,
                        clip_id,
                        duration,
                        framed_path,
                    )
                    if remotion_route:
                        try:
                            _render_framed_remotion(
                                clip, clip_id, duration, framed_path, output_path,
                                TEMP_DIR / f"remotion_{task_id}_{clip_index}",
                            )
                        except Exception as remotion_error:
                            if not (
                                clip.get("edit_document")
                                and not strict_motion
                                and edit_render_engine() == "hyperframes"
                                and bool(clip.get("enable_hyperframes", True))
                            ):
                                raise
                            clip["fallback_reason"] = f"remotion_failed: {remotion_error}"
                            log.error(
                                "Remotion render failed for clip %s; using HyperFrames: %s",
                                clip_index, remotion_error, exc_info=True,
                            )
                            _render_framed_hyperframes(
                                clip, clip_id, duration, framed_path, output_path,
                                TEMP_DIR / f"hyperframes_{task_id}_{clip_index}",
                            )
                            clip["render_path"] = "hyperframes_fallback"
                    else:
                        _render_framed_hyperframes(clip, clip_id, duration, framed_path, output_path,
                                                  TEMP_DIR / f"hyperframes_{task_id}_{clip_index}")
                except Exception as exc:
                    engine_label = "remotion" if remotion_route else "hyperframes"
                    clip["fallback_reason"] = f"{engine_label}_failed: {exc}"
                    log.error(
                        "%s render failed for clip %s (strict=%s): %s",
                        engine_label,
                        clip_index,
                        strict_motion,
                        exc,
                        exc_info=True,
                    )
                    print(f"[Renderer] {engine_label} fallback: {exc}")
                    if strict_motion:
                        raise
            if not (clip["hyperframes_rendered"] or clip.get("remotion_rendered")):
                clip["render_path"] = "framed_ass" if (subtitle_path and not clip.get("framed_has_subtitles")) else "framed_passthrough"
                if not clip.get("fallback_reason"):
                    clip["fallback_reason"] = "motion_render_not_rendered"
                log.warning(
                    "Clip %s degraded render_path=%s fallback_reason=%s",
                    clip_index,
                    clip["render_path"],
                    clip["fallback_reason"],
                )
                # Newly framed disabled-path footage already has its ASS captions.
                if subtitle_path and not clip.get("framed_has_subtitles"):
                    escaped = str(subtitle_path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
                    burned = _run_encoded_ffmpeg(
                        lambda enc: [
                            FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error",
                            "-i", str(framed_path), "-vf", f"ass='{escaped}'",
                            *enc, "-c:a", "copy", str(output_path),
                        ],
                        crf=int(FFMPEG_CQ),
                        preset="fast",
                        timeout=240,
                    )
                    if burned.returncode != 0:
                        shutil.copyfile(framed_path, output_path)
                else:
                    shutil.copyfile(framed_path, output_path)
            dynamic_rendered = True
        except Exception as exc:
            if strict_motion and clip.get("fallback_reason", "").startswith(("hyperframes_", "remotion_")):
                raise
            clip["render_path"] = "ffmpeg_legacy"
            if not clip.get("fallback_reason"):
                clip["fallback_reason"] = f"framing_failed: {exc}"
            log.warning(
                "Clip %s framing fallback to legacy FFmpeg (render_path=%s fallback_reason=%s): %s",
                clip_index,
                clip["render_path"],
                clip["fallback_reason"],
                exc,
            )
            print(f"[Renderer] Framing fallback to legacy FFmpeg: {exc}")

    if not dynamic_rendered:
        if subtitle_path is None:
            subtitle_path = _build_synced_subtitles(video_path, sync_start_s=rel_start)
        if ffmpeg_cmd is None:
            ffmpeg_cmd = build_ffmpeg_command(
                video_path,
                str(output_path),
                rel_start,
                rel_end,
                x_offset,
                str(subtitle_path),
                accurate_seek=True,
                face_tracking_data=face_tracking
            )

        try:
            print(f"[Renderer] Running FFmpeg command:")
            print(f"[Renderer]   Input: {video_path}")
            print(f"[Renderer]   Output: {output_path}")
            print(f"[Renderer]   rel_start: {rel_start:.1f}s, rel_end: {rel_end:.1f}s (orig {orig_duration:.0f}s)")
            print(f"[Renderer]   x_offset: {x_offset}")
            print(f"[Renderer]   CMD: {' '.join(ffmpeg_cmd)}")
            
            result = subprocess.run(
                ffmpeg_cmd,
                capture_output=True,
                text=True,
                timeout=360
            )

            # Always print stderr for debugging (ffmpeg can return 0 but write 0 bytes)
            if result.stderr:
                print(f"[Renderer] FFmpeg stderr: {result.stderr[:500]}")
            if result.stdout:
                print(f"[Renderer] FFmpeg stdout: {result.stdout[:200]}")

            if result.returncode != 0:
                print(f"FFmpeg error for clip {clip_index}: returncode={result.returncode}")
                print(f"FFmpeg stderr: {result.stderr[:1000]}")
                
                # Try simpler filter chain as fallback
                if progress_callback:
                    progress_callback("Retrying with simpler filter chain...")
                
                simpler_cmd = build_ffmpeg_command(
                    video_path,
                    str(output_path),
                    rel_start,
                    rel_end,
                    0,  # center crop
                    None,
                    accurate_seek=False,
                    face_tracking_data=None
                )
                
                print(f"[Renderer] Running simpler FFmpeg command...")
                print(f"[Renderer]   Simpler CMD: {' '.join(simpler_cmd)}")
                result = subprocess.run(
                    simpler_cmd,
                    capture_output=True,
                    text=True,
                    timeout=360
                )
                
                if result.stderr:
                    print(f"[Renderer] Simpler stderr: {result.stderr[:500]}")
                
                if result.returncode != 0:
                    print(f"Simpler FFmpeg also failed: {result.returncode}")
                    print(f"stderr: {result.stderr[:500]}")
                    if progress_callback:
                        progress_callback(f"FFmpeg error: {result.stderr[:200]}")
                else:
                    print(f"[Renderer] Simpler command succeeded!")
                    if progress_callback:
                        progress_callback("Render succeeded with simpler filter")
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"Render timeout for clip {clip_index}")

    if output_path.exists():
        if not dynamic_rendered and not used_still_audio:
            # Do not accidentally grade the previous attempt's plan.
            try:
                from framing.output_audit import audit_untracked
                clip["framing_qa"] = audit_untracked(output_path, video_path, layout_mode)
            except Exception:
                log.warning("Legacy output audit unavailable", exc_info=True)
                clip["framing_qa"] = {"status": "unavailable"}
        if library_media:
            from .library_media import apply_assets
            apply_assets(output_path, library_media, duration)
        cta_added = False
        resolved_video_id = video_id
        if (
            not resolved_video_id
            or resolved_video_id in ("local", "unknown")
            or str(resolved_video_id).startswith(("yt_", "surgical_"))
        ) and clip.get("url"):
            try:
                from ..pipeline.transcript_fetcher import _extract_video_id
                extracted_id = _extract_video_id(str(clip.get("url")))
                if extracted_id:
                    resolved_video_id = extracted_id
            except Exception:
                pass

        requested_outro_seconds = min(
            4.0,
            max(0.0, float(clip.get("thumbnail_outro_seconds", CTA_OUTRO_SECONDS))),
        )
        if window:
            requested_outro_seconds = min(requested_outro_seconds, max(0, window[1] - end))
        if (
            CTA_OUTRO_ENABLED
            and requested_outro_seconds > 0
            and resolved_video_id
            and resolved_video_id not in ("local", "unknown")
            and not str(resolved_video_id).startswith(("yt_", "surgical_"))
        ):
            if progress_callback:
                progress_callback(f"Adding {requested_outro_seconds:.0f}s full-video CTA...")
            cta_added = _append_thumbnail_cta(
                output_path=output_path,
                source_path=video_path,
                source_audio_start_s=rel_end,
                video_id=resolved_video_id,
                task_id=task_id,
                clip_index=clip_index,
                duration_s=requested_outro_seconds,
                font_file=selected_font_file,
            )

        if ratio:
            with timed("export_size"):
                fit_output(output_path, ratio, FFMPEG_PATH)

        file_size_mb = round(output_path.stat().st_size / (1024 * 1024), 2)

        # Check for 0 KB files - delete them
        if file_size_mb == 0:
            if progress_callback:
                progress_callback(f"Clip {clip_index} failed: 0 KB output, deleting...")
            output_path.unlink(missing_ok=True)
            return None

        if progress_callback:
            progress_callback(f"Clip {clip_index} rendered: {output_filename} ({file_size_mb}MB)")

        # Generate thumbnail frame screenshot for frontend card display
        thumb_filename = f"{clip_id}_thumb.jpg"
        thumb_path = OUTPUTS_DIR / thumb_filename
        try:
            import cv2
            cap = cv2.VideoCapture(str(output_path))
            cap.set(cv2.CAP_PROP_POS_MSEC, 1500)
            ret, frame = cap.read()
            if not ret:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ret, frame = cap.read()
            cap.release()
            if ret and frame is not None:
                cv2.imwrite(str(thumb_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
                print(f"[Renderer] Saved thumbnail screenshot: {thumb_filename}")
        except Exception as thumb_err:
            print(f"[Renderer] Thumbnail generation skipped: {thumb_err}")

        return {
            "clip_id": clip_id,
            "start": start,
            "end": end,
            "duration_s": round(duration + (requested_outro_seconds if cta_added else 0.0), 1),
            "source_duration_s": round(duration, 1),
            "cta_duration_s": round(requested_outro_seconds if cta_added else 0.0, 1),
            "cta_added": cta_added,
            "caption": clip.get("caption", ""),
            "viral_title": clip.get("viral_title", ""),
            "description": clip.get("description", ""),
            "hashtags": clip.get("hashtags", ""),
            "file_path": str(output_path),
            "file_size_mb": file_size_mb,
            **({"aspect_ratio": ratio, "width": width, "height": height} if ratio else {}),
            "thumbnail_url": f"/thumbnail/{clip_id}",
            "layout_mode": resolved_layout_mode,
            "context_position": context_position,
            "caption_font": caption_font,
            "caption_font_family": clip.get("caption_font_family"),
            **{key: clip.get(key) for key in (
                "framed_video_path", "framing_qa", "edl", "hyperframes_rendered",
                "remotion_rendered", "render_engine",
                "hyperframes_project_dir", "story_plan", "framed_has_subtitles",
                "render_path", "fallback_reason", "director_skills", "style_name",
                "creative_director",
            )},
            **({"edit_document": clip["edit_document"]}
               if (clip_brief or clip.get("remotion_rendered") or clip.get("hyperframes_rendered"))
               and clip.get("edit_document")
               and not clip.get("framed_has_subtitles") else {}),
            "render_version": RENDER_VERSION,
            "created_at": datetime.now().isoformat()
        }

    return None


def clip_parallelism() -> int:
    """Return bounded clip concurrency; CPU-constrained workers override via env."""
    try:
        return max(1, min(3, int(os.getenv("PIPELINE_CLIP_PARALLELISM", "1"))))
    except (TypeError, ValueError):
        return 1


def render_all_clips(
    video_path: str,
    clips: List[dict],
    video_id: str,
    task_id: str,
    progress_callback=None
) -> List[dict]:
    """Render all clips for a video, concurrently when PIPELINE_CLIP_PARALLELISM > 1."""
    if not clips:
        return []
    workers = min(clip_parallelism(), len(clips))
    if workers <= 1:
        rendered_clips = []
        for i, clip in enumerate(clips):
            if progress_callback:
                progress_callback(f"Starting render for clip {i+1}/{len(clips)}...")
            result = render_clip(
                video_path,
                clip,
                i + 1,
                video_id,
                task_id,
                progress_callback,
            )
            if result:
                rendered_clips.append(result)
        return rendered_clips

    from concurrent.futures import ThreadPoolExecutor

    def _run_one(item):
        idx, item_clip = item
        if progress_callback:
            progress_callback(f"Starting render for clip {idx + 1}/{len(clips)}...")
        return render_clip(
            video_path,
            item_clip,
            idx + 1,
            video_id,
            task_id,
            progress_callback,
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_run_one, enumerate(clips)))
    return [result for result in results if result]


def cleanup_old_files(directory: Path, max_age_hours: int = FILE_RETENTION_HOURS) -> List[str]:
    """
    Delete files older than max_age_hours.

    WHY THIS IS NEEDED:
    - 2 concurrent tasks × 3 clips × ~15MB = 90MB per video
    - Over months: gigabytes of storage
    - 24-hour TTL = privacy (no long-term retention of YouTube clips)
    - Auto-cleanup = no manual management needed

    Args:
        directory: Directory to scan
        max_age_hours: Maximum file age in hours

    Returns:
        List of deleted file paths
    """
    deleted = []
    now = datetime.now()

    for file_path in directory.glob("*"):
        if file_path.is_file():
            age_seconds = (now - datetime.fromtimestamp(file_path.stat().st_mtime)).total_seconds()
            age_hours = age_seconds / 3600

            if age_hours > max_age_hours:
                try:
                    file_path.unlink()
                    deleted.append(str(file_path))
                except Exception:
                    pass

    return deleted
