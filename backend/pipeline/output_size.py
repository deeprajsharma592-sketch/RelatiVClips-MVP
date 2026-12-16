"""Fit a completed portrait composition, including captions and outro, to its delivery canvas."""
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from ..utils.config import FFPROBE_PATH

OUTPUT_SIZES = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
}


def _remux_portrait(path: Path, target: Path, ffmpeg: str) -> bool:
    """Keep already-sized video intact. Raw-frame renders may lack square-pixel metadata."""
    try:
        probe = subprocess.run(
            [FFPROBE_PATH, "-v", "error", "-select_streams", "v:0",
             "-show_streams",
             "-of", "json", str(path)],
            capture_output=True, text=True, check=True, timeout=10,
        )
        stream = json.loads(probe.stdout)["streams"][0]
        if ((stream.get("width"), stream.get("height")) != OUTPUT_SIZES["9:16"]
                or stream.get("codec_name") != "h264" or stream.get("pix_fmt") != "yuv420p"
                or stream.get("sample_aspect_ratio") not in (None, "N/A", "1:1")
                or stream.get("tags", {}).get("rotate")
                or any(s.get("rotation") for s in stream.get("side_data_list", []))):
            return False
        subprocess.run(
            [ffmpeg, "-nostdin", "-v", "error", "-xerror", "-i", str(path),
             "-map", "0:v:0", "-map", "0:a?", "-c", "copy",
             "-bsf:v", "h264_metadata=sample_aspect_ratio=1/1", "-aspect", "9:16",
             "-movflags", "+faststart", str(target)],
            capture_output=True, check=True, timeout=30,
        )
        return target.stat().st_size > 0
    except (OSError, subprocess.SubprocessError, ValueError, IndexError, KeyError, TypeError):
        return False


def _encoder_args(ffmpeg: str, *, force_software: bool = False) -> list[str]:
    if not force_software:
        try:
            from framing import s9_render
            args = list(s9_render._get_h264_encoder_args(ffmpeg, crf=17, preset="veryfast"))
            if args and len(args) > 1 and args[1] == "libx264":
                return [*args[:2], "-threads", "3", *args[2:]]
            return args
        except Exception:
            pass
    return ["-c:v", "libx264", "-threads", "3", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p"]


def _run_sized_encode(ffmpeg: str, path: Path, graph: str, target: Path) -> subprocess.CompletedProcess:
    cmd = [
        ffmpeg, "-nostdin", "-v", "error", "-xerror", "-i", str(path),
        "-filter_complex", graph, "-map", "[out]", "-map", "0:a?",
        *_encoder_args(ffmpeg),
        "-c:a", "copy", "-movflags", "+faststart", str(target),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if result.returncode and "h264_nvenc" in cmd:
        try:
            from framing import s9_render
            s9_render._BEST_H264_ENCODER = "libx264"
        except Exception:
            pass
        fallback = [
            ffmpeg, "-nostdin", "-v", "error", "-xerror", "-i", str(path),
            "-filter_complex", graph, "-map", "[out]", "-map", "0:a?",
            *_encoder_args(ffmpeg, force_software=True),
            "-c:a", "copy", "-movflags", "+faststart", str(target),
        ]
        result = subprocess.run(fallback, capture_output=True, text=True, timeout=600)
    return result


def fit_output(path: Path, ratio: str, ffmpeg: str) -> None:
    width, height = OUTPUT_SIZES[ratio]
    if ratio == "9:16":
        # Some render paths use 608x1080, a rounded portrait canvas.
        graph = f"[0:v]scale={width}:{height},setsar=1[out]"
    else:
        # Blur at low resolution so landscape backgrounds are cheap to compose.
        graph = (
            "[0:v]split=2[base][main];"
            f"[base]scale={width // 4}:{height // 4}:force_original_aspect_ratio=increase,"
            f"crop={width // 4}:{height // 4},boxblur=12:2,eq=brightness=-0.13,"
            f"scale={width}:{height},setsar=1[bg];"
            f"[main]scale=-2:{height},setsar=1[fg];"
            "[bg][fg]overlay=(W-w)/2:0,setsar=1[out]"
        )
    with TemporaryDirectory(dir=path.parent) as tmp:
        if ratio == "9:16":
            remux = Path(tmp) / "portrait.mp4"
            if _remux_portrait(path, remux, ffmpeg):
                remux.replace(path)
                return
        target = Path(tmp) / "sized.mp4"
        result = _run_sized_encode(ffmpeg, path, graph, target)
        if result.returncode or not target.exists() or not target.stat().st_size:
            raise RuntimeError(f"Could not export {ratio}: {result.stderr[-500:]}")
        target.replace(path)
