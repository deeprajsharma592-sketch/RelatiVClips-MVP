"""Compare vertical H.264 encoders on identical local frames. No remote jobs."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time


def run(*args):
    return subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info",
                           "-y", *map(str, args)], capture_output=True, text=True,
                          check=True, timeout=180).stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--start", type=float, default=0)
    parser.add_argument("--seconds", type=int, choices=range(2, 31), default=10)
    parser.add_argument("--gpu", action="store_true")
    parser.add_argument("--runs", type=int, default=2)
    args = parser.parse_args()
    profiles = {
        "x264-medium-2": ["-c:v", "libx264", "-threads", "2", "-preset", "medium", "-crf", "18"],
        "x264-veryfast-2": ["-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "18"],
        "x264-veryfast-6": ["-c:v", "libx264", "-threads", "6", "-preset", "veryfast", "-crf", "18"],
    }
    if args.gpu:
        for preset in ("p4", "p6"):
            profiles["nvenc-" + preset] = ["-c:v", "h264_nvenc", "-preset", preset,
                                            "-rc", "vbr", "-b:v", "0", "-cq", "18"]
    with tempfile.TemporaryDirectory() as folder:
        ref = Path(folder) / "reference.mkv"
        out = Path(folder) / "out.mp4"
        run("-threads", 3, "-ss", args.start, "-i", args.source, "-frames:v", args.seconds * 30,
            "-an", "-filter_threads", 2, "-vf",
            "fps=30,scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
            "setsar=1,drawtext=text='Quality test':fontsize=60:fontcolor=white:borderw=4:"
            "x=(w-tw)/2:y=h*0.72,format=yuv420p", "-c:v", "ffv1", "-threads", 3, ref)
        for trial in range(args.runs):
            for name in (reversed(profiles) if trial % 2 else profiles):
                start = time.monotonic()
                run("-threads", 3, "-i", ref, *profiles[name], "-pix_fmt", "yuv420p", out)
                elapsed = time.monotonic() - start
                log = run("-threads", 3, "-i", ref, "-threads", 3, "-i", out,
                          "-filter_complex_threads", 2, "-lavfi",
                          "[0:v]settb=1/30,setpts=N[a];[1:v]settb=1/30,setpts=N[b];[a][b]ssim=shortest=1", "-f", "null", "-")
                frames = int(re.findall(r"frame=\s*(\d+)", log)[-1])
                if frames != args.seconds * 30:
                    raise ValueError(f"Expected {args.seconds * 30} frames, got {frames}")
                print(json.dumps(dict(profile=name, trial=trial+1, seconds=round(elapsed, 3),
                                      frames=frames, bytes=out.stat().st_size,
                                      ssim=float(re.findall(r"All:([0-9.]+)", log)[-1]))), flush=True)


if __name__ == "__main__":
    main()
