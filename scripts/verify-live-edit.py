"""Decode and compare the private Playwright capture against its actual MP4."""
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys

import numpy as np
from PIL import Image

compare = runpy.run_path(str(Path(__file__).with_name("check-preview-export-parity.py")))["compare_frame_pair"]
root = Path(sys.argv[1])
preview = json.loads((root / "preview.json").read_text())
video = str(root / "export.mp4")
streams = json.loads(subprocess.check_output([
    "ffprobe", "-v", "error", "-show_streams", "-of", "json", video,
]))["streams"]
durations = {s["codec_type"]: float(s["duration"]) for s in streams}
assert abs(durations["audio"] - durations["video"]) <= .05
assert abs(durations["video"] - preview["duration"]) <= .05
audio = np.frombuffer(subprocess.check_output([
    "ffmpeg", "-v", "error", "-xerror", "-i", video, "-map", "0:a:0", "-ac", "1",
    "-ar", "16000", "-f", "f32le", "-", "-map", "0:v:0", "-f", "null", "-",
]), dtype="<f4")
samples = preview["samples"]
assert samples and samples[-1]["t"] >= preview["duration"] - .5
silent = 0
for sample in samples:
    i = int(sample["t"] * 16000)
    rms = np.sqrt(np.mean(audio[max(0, i-800):i+1] ** 2))
    silent = silent + 1 if sample["active"] < 0 or (rms > .015 and sample["rms"] < .0001) else 0
    assert silent < 4, f"Preview audio gap near {sample['t']}"
assert max(s["rms"] for s in samples) > .001
metrics = []
for t in preview["times"]:
    frame = subprocess.check_output([
        "ffmpeg", "-v", "error", "-ss", str(t), "-i", video, "-frames:v", "1",
        "-f", "image2pipe", "-vcodec", "png", "-",
    ])
    pair = compare(Image.open(root / f"{t}.png"), Image.open(io.BytesIO(frame)))
    assert pair["overall_mae"] <= 20 and pair["struct_corr"] >= .88, (t, pair)
    metrics.append(pair)
print(json.dumps(dict(durations=durations, frames=metrics, audio_samples=len(samples))))
