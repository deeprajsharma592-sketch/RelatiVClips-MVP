"""Local, opt-in audio analysis and small authorised reference sets.

Signatures are hints only. Do not export customer fingerprints or use a missing
match as proof that a creator owns the material.
"""
from functools import lru_cache
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
from threading import Lock

import numpy as np

from ..utils.config import FFMPEG_PATH, FFPROBE_PATH

MODEL = Path(os.getenv("YAMNET_PATH", "~/.cache/relativ/yamnet.onnx")).expanduser()
MODEL_SHA256 = "1510041dce24a2e9e84ec546807ac408ae496da6d1ed41bc3ccba649623f8e19"
_model_lock = Lock()


@lru_cache(maxsize=1)
def _model():
    import onnxruntime as ort

    weights = MODEL.read_bytes()
    if hashlib.sha256(weights).hexdigest() != MODEL_SHA256:
        raise ValueError("YAMNet model checksum mismatch")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    return ort.InferenceSession(weights, options, providers=["CPUExecutionProvider"])


def music_detected(audio):
    # Google AudioSet class 132, overlapping 0.96s windows. Require a
    # sustained signal rather than treating one transient as a music bed.
    if len(audio) < 16000:
        raise ValueError("Insufficient audio")
    # Bound ONNX's activation buffers on shared workers. Align chunk starts
    # to the model's 480ms hop and overlap by two full windows.
    hop = 7680
    with _model_lock:
        model = _model()
        for start in range(0, len(audio), 24 * hop):
            chunk = audio[start:start + 28 * hop]
            if len(chunk) < 16000:
                break
            scores = model.run(["output_0"], {"waveform": chunk})[0][:, 132]
            if not len(scores) or not np.isfinite(scores).all():
                raise ValueError("Invalid music classifier result")
            if np.any((scores[:-1] >= .45) & (scores[1:] >= .45)):
                return True
    return False


def duration(path):
    result = subprocess.check_output([
        FFPROBE_PATH, "-v", "error", "-show_entries", "format=duration:stream=codec_type,duration",
        "-of", "json", str(path),
    ], timeout=10)
    data = json.loads(result)
    if not any(s.get("codec_type") == "video" for s in data["streams"]):
        raise ValueError("Missing video stream")
    lengths = [float(item["duration"]) for item in [data["format"], *data["streams"]]
               if item.get("duration") not in (None, "N/A")]
    if not lengths or not all(np.isfinite(lengths)):
        raise ValueError("Missing or invalid media timing")
    value = max(lengths)
    if not 0 < value < 36000:
        raise ValueError("Invalid export duration")
    return value


def decode(path, offset, length, *, audio):
    if not 0 < length <= 185 or offset < 0:
        raise ValueError("Invalid scan window")
    args = ["-vn", "-ac", "1", "-ar", "16000", "-f", "f32le"] if audio else [
        "-an", "-vf", "fps=2,scale=9:8:flags=area,format=gray", "-f", "rawvideo"]
    raw = subprocess.check_output([
        FFMPEG_PATH, "-nostdin", "-v", "error", "-threads", "2",
        "-ss", str(offset), "-i", str(path), "-t", str(length), *args, "pipe:1",
    ], timeout=45, stderr=subprocess.PIPE)
    if not raw:
        raise ValueError("Missing media stream")
    return np.frombuffer(raw, dtype="<f4" if audio else np.uint8)


def fingerprints(audio, pixels):
    # One 64-bit difference hash per half second, independently for video
    # luminance and log-spaced audio spectral energy. Ignore flat/silent input.
    def hashes(delta, active):
        packed = np.packbits(delta > 0, axis=1)
        return [row.tobytes().hex() if valid else None for row, valid in zip(packed, active)]

    frames = pixels.reshape(-1, 8, 9).astype(np.int16)
    visual = hashes(np.diff(frames, axis=2).reshape(-1, 64), frames.std(axis=(1, 2)) > 8)
    chunks = audio[:len(audio) // 8000 * 8000].reshape(-1, 8000)
    spectra = np.abs(np.fft.rfft(chunks * np.hanning(8000)))
    bands = np.unique(np.geomspace(36, 3600, 66).astype(int))
    energy = np.add.reduceat(spectra[:, :bands[-1]], bands[:-1], axis=1)
    sound = hashes(np.diff(energy, axis=1), chunks.std(axis=1) > .003)
    return {"video": visual, "audio": sound}


def matches(query, reference):
    """At least four consecutive similar frames at a consistent time offset."""
    for key, tolerance in (("video", 6), ("audio", 10)):
        sample = [int(h, 16) if h else None for h in query[key]]
        known = [int(h, 16) if h else None for h in reference[key]]
        for i, value in enumerate(sample[:-3]):
            if value is None:
                continue
            for j, other in enumerate(known[:-3]):
                if other is None or (value ^ other).bit_count() > tolerance:
                    continue
                if all(sample[i+k] is not None and known[j+k] is not None
                       and (sample[i+k] ^ known[j+k]).bit_count() <= tolerance for k in (1, 2, 3)):
                    return key
    return None


def scan(path, offset, length):
    audio = decode(path, offset, length, audio=True)
    if len(audio) / 16000 < length - 1:
        raise ValueError("Incomplete audio")
    catalog = os.getenv("RIGHTS_REFERENCE_FILE")
    references = json.loads(Path(catalog).read_text()) if catalog else []
    if not isinstance(references, list) or len(references) > 100 or (catalog and not references):
        raise ValueError("Invalid reference library")
    match = None
    if references:
        pixels = decode(path, offset, length, audio=False)
        if len(pixels) / 144 < length - 1:
            raise ValueError("Incomplete video")
        sample = fingerprints(audio, pixels)
        for ref in references:
            for key in ("audio", "video"):
                hashes = ref[key]
                if not isinstance(hashes, list) or not 4 <= len(hashes) <= 362:
                    raise ValueError("Invalid reference length")
                if any(h is not None and (not isinstance(h, str) or len(h) != 16) for h in hashes):
                    raise ValueError("Invalid reference hash")
            match = matches(sample, ref)
            if match:
                break
    try:
        music = music_detected(audio)
    except Exception as exc:
        # A missing model must never discard a positive fingerprint match.
        logging.getLogger(__name__).warning("Music check unavailable (%s)", type(exc).__name__)
        music = None
    return match, len(references), music
