"""Fit a completed portrait composition, including captions and outro, to its delivery canvas."""
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

OUTPUT_SIZES = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
}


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
        target = Path(tmp) / "sized.mp4"
        result = subprocess.run(
            [ffmpeg, "-nostdin", "-v", "error", "-xerror", "-i", str(path),
             "-filter_complex", graph, "-map", "[out]", "-map", "0:a?",
             "-c:v", "libx264", "-threads", "3", "-preset", "veryfast", "-crf", "17",
             "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(target)],
            capture_output=True, text=True, timeout=600,
        )
        if result.returncode or not target.exists() or not target.stat().st_size:
            raise RuntimeError(f"Could not export {ratio}: {result.stderr[-500:]}")
        target.replace(path)
