"""Offline comparison on short clips. Run from repo root with
python -m scripts.benchmark_light_asd --light-asd /trusted/Light-ASD clip.mp4

Use a separate environment with torch, python_speech_features, scipy, numpy,
opencv-python-headless, scenedetect, pyyaml and imageio-ffmpeg. Tested with
Junhua-Liao/Light-ASD ed38c23. No model downloads. Agreement is not accuracy.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

import cv2
import imageio_ffmpeg
import numpy as np
from scipy.io import wavfile

from framing import s4_speech
from framing.config import load_config
from framing.s2_shots import detect_shots
from framing.s3_faces import detect_and_track_faces
from framing.vision import track_box_at


def load_asd(root):
    import torch
    sys.path.insert(0, str(root.resolve()))
    from model.Model import ASD_Model
    from loss import lossAV

    net = torch.nn.Module()
    net.model = ASD_Model()
    net.lossAV = lossAV()
    weights = torch.load(root / "weight/pretrain_AVA_CVPR.model",
                         map_location="cpu", weights_only=True)
    net.load_state_dict({k: weights[k] for k in net.state_dict()})
    return net.eval()


def score_track(net, audio, crops):
    import torch
    from python_speech_features import mfcc

    features = mfcc(audio, 16000)
    n = min(len(crops), len(features) // 4)
    if n < 5:
        return []
    # One pass per track, without the upstream multi-duration ensemble.
    with torch.inference_mode():
        a = torch.tensor(features[:4*n], dtype=torch.float32)[None]
        v = torch.tensor(np.stack(crops[:n]), dtype=torch.float32)[None]
        out, _ = net.model(a, v)
        return np.convolve(net.lossAV(out), np.ones(5) / 5, mode="same")


def compare(path, directory, net):
    video, wav = directory / "video.mp4", directory / "audio.wav"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error",
                    "-i", str(path), "-an", "-vf", "fps=25", str(video),
                    "-vn", "-ac", "1", "-ar", "16000", str(wav)], check=True)
    cfg = load_config()
    shots = detect_shots(video, directory, cfg)
    tracks = detect_and_track_faces(video, shots, directory, cfg)
    cap = cv2.VideoCapture(str(video))
    count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    # Force offline RMS fallback even when torch.hub is available.
    start = perf_counter()
    with patch.object(s4_speech, "torch", None):
        result = s4_speech.attribute_speech_pipeline(wav, tracks, count, 25, directory, cfg)
    baseline_time = perf_counter() - start
    start = perf_counter()
    _, audio = wavfile.read(wav)
    candidates = [[] for _ in range(count)]
    for track in tracks:
        first, last = track["start_frame"], track["end_frame"]
        cap.set(cv2.CAP_PROP_POS_FRAMES, first)
        crops = []
        for i in range(first, last + 1):
            ok, frame = cap.read()
            if not ok:
                raise ValueError(f"Missing frame {i}")
            x, y, w, h = track_box_at(track, i / 25)
            # Central 112px of the upstream 224px crop at cropScale=0.4.
            size = max(w, h)
            center = (x + w / 2, y + h / 2 + 0.2 * size)
            side = max(1, round(0.7 * size))
            crop = cv2.getRectSubPix(frame, (side, side), center)
            crops.append(cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (112, 112)))
        scores = score_track(net, audio[first*640:(last+1)*640], crops)
        for i, score in enumerate(scores, first):
            candidates[i].append((score, track["panel_label"]))
    cap.release()
    pairs = []
    for frame, options in zip(result["frames"], candidates):
        if frame["speaker"] == "silence" or not options:
            continue
        score, label = max(options)
        pairs.append((frame["speaker"], label if score >= 0 else "offscreen", len(options)))
    print(json.dumps(dict(clip=path.name, tracks=len(tracks), speech_with_faces=len(pairs),
                          multi_face=sum(n > 1 for _, _, n in pairs),
                          baseline_visible=sum(a != "offscreen" for a, _, _ in pairs),
                          asd_visible=sum(b != "offscreen" for _, b, _ in pairs),
                          agreement=sum(a == b for a, b, _ in pairs),
                          s4_seconds=round(baseline_time, 3),
                          asd_with_crops_seconds=round(perf_counter() - start, 3))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--light-asd", required=True, type=Path)
    parser.add_argument("videos", nargs="+", type=Path)
    args = parser.parse_args()
    model = load_asd(args.light_asd)
    for clip in args.videos:
        with tempfile.TemporaryDirectory() as tmp:
            compare(clip, Path(tmp), model)
