"""Local TH1 footage preparation. The caller supplies a trusted owner root and ledger."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

_ORIGINS = ("source", "vault", "kit", "licensed")
_INPUT = ["-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm"]
_FPS = 6


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("Expected nonnegative seconds")
    return float(value)


def _media(root: Path, name: str) -> Path:
    base = root.resolve(strict=True)
    if not name or "://" in name or Path(name).is_absolute():
        raise ValueError("Expected a relative local media path")
    path = (base / name).resolve(strict=True)
    if not path.is_relative_to(base) or not path.is_file():
        raise ValueError("Media outside owner root")
    return path


def _duration(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", *_INPUT, "-select_streams", "v:0",
         "-show_entries", "stream=duration:format=duration", "-of", "json", str(path)],
        capture_output=True, timeout=30, check=True,
    )
    info = json.loads(result.stdout)
    if not info["streams"]:
        raise ValueError("No video stream")
    return _number(float(info["streams"][0].get("duration") or info["format"]["duration"]))


def _scan(path, start, seconds):
    # Analyze decoded frames, not audio or transcript. Limit memory per approved span.
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", *_INPUT, "-ss", str(start),
         "-i", str(path), "-t", str(seconds), "-map", "0:v:0", "-an",
         "-vf", f"fps={_FPS},scale=96:54,format=gray", "-f", "rawvideo", "pipe:1"],
        capture_output=True, check=True, timeout=180,
    ).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 54, 96)
    if len(frames) < 2:
        return []
    change = np.abs(np.diff(frames.astype(np.int16), axis=0)).mean(axis=(1, 2))
    cuts = [0, *(int(i) + 1 for i in np.flatnonzero(change > 35)), len(frames)]
    shots = []
    for left, right in zip(cuts, cuts[1:]):
        if right - left < 2:
            continue
        lo, hi = np.percentile(frames[left:right], [5, 95], axis=(1, 2))
        contrast = float(np.median(hi - lo))
        if contrast < 12:
            continue
        motion = float(np.median(change[left:right-1]))
        # Leave one sample of clearance either side of approximate cuts.
        begin = start + (left + 1) / _FPS if left else start
        end = start + ((right - 1) / _FPS if right < len(frames) else seconds)
        if end > begin:
            shots.append({"start": begin, "end": end, "contrast": round(contrast, 2),
                          "motion": round(motion, 2)})
    return shots


def _sources(job, owner, root):
    if not isinstance(owner, str) or not owner.strip() or job["owner"] != owner:
        raise ValueError("Owner mismatch")
    sources = {}
    for item in job["catalog"]:
        if (item.get("owner") != owner or item.get("approved") is not True
                or item.get("type") != "video" or item.get("origin") not in _ORIGINS
                or not str(item.get("provenance") or "").strip() or not item.get("id")):
            continue
        path = _media(root, item["path"])
        # Bind measurements to exact bytes and approved metadata. Never reuse a stale trim.
        with path.open("rb") as fh:
            digest = hashlib.file_digest(fh, "sha256")
        digest.update(json.dumps(item, sort_keys=True, allow_nan=False).encode())
        sources[digest.hexdigest()] = (path, item)
    return sources


def index(job, owner, root):
    """Analyze only authorized intervals. No paths or imported media in the index."""
    shots = {}
    for key, (path, item) in _sources(job, owner, root).items():
        start = _number(item.get("start", 0))
        seconds = min(_number(item["seconds"]), _duration(path) - start)
        if not 0 < seconds <= 600:
            raise ValueError("Expected an approved video interval of at most 600 seconds")
        shots[key] = _scan(path, start, seconds)
    return {"owner": owner, "shots": shots}


def _best(request, sources, measurements):
    purpose, tags = request["purpose"], request["tags"]
    duration = _number(request["seconds"])
    if not duration or not isinstance(tags, list) or any(
            not isinstance(t, str) or not t.strip() for t in tags):
        raise ValueError("Invalid shot request")
    if purpose not in ("illustration", "proof") or not tags:
        return None
    candidates = []
    for key, (_, item) in sources.items():
        if purpose not in item["uses"] or not set(tags).issubset(item["tags"]):
            continue
        if purpose == "proof" and (item["origin"] not in ("source", "vault")
                or not request.get("evidence") or request["evidence"] != item.get("evidence")):
            continue
        start = _number(item.get("start", 0))
        for shot in measurements["shots"].get(key, []):
            begin, end = _number(shot["start"]), _number(shot["end"])
            if not start <= begin < end <= start + _number(item["seconds"]):
                raise ValueError("Measurement outside approved span")
            if end - begin < duration or (request.get("motion") and shot["motion"] < 0.5):
                continue
            if "action_at" in item:
                action = _number(item["action_at"])
                if not begin <= action < end:
                    continue
                begin = min(max(begin, action - duration * 0.35), end - duration)
            quality = min(shot["contrast"], 180) + min(shot["motion"], 15)
            candidates.append((_ORIGINS.index(item["origin"]), -quality, key, begin))
    return min(candidates) if candidates else None


def _trim(path, start, seconds, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / "clip.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-nostdin", *_INPUT, "-ss", str(start), "-i", str(path),
             "-t", str(seconds), "-map", "0:v:0", "-map_metadata", "-1", "-map_chapters", "-1",
             "-an", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-pix_fmt",
             "yuv420p", "-movflags", "+faststart", str(staged)],
            check=True, timeout=300,
        )
        if _duration(staged) + 0.05 < seconds:
            raise ValueError("Trim ended early")
        staged.replace(target)


def prepare(job, owner, root, measurements, output):
    """Return a TH1 media job and create muted files in a private staging directory."""
    sources = _sources(job, owner, root)
    if measurements["owner"] != owner:
        raise ValueError("Index owner mismatch")
    matches = [_best(request, sources, measurements) for request in job["requests"]]
    if sum(match is not None for match in matches) > 6:
        raise ValueError("More than six matches. Replan before staging.")
    catalog, requests = [], []
    for i, (request, match) in enumerate(zip(job["requests"], matches)):
        # Keep the selector from assigning a different request's pretrim to this slot.
        slot = f"th1:slot:{i}"
        requests.append({**request, "tags": [*request["tags"], slot]})
        if match is None:
            continue
        _, _, key, begin = match
        path, item = sources[key]
        seconds = request["seconds"]
        token = hashlib.sha256(f"{key}:{begin}:{seconds}:{i}".encode()).hexdigest()[:32] + ".video"
        _trim(path, begin, seconds, output / token)
        catalog.append({
            "id": token, "owner": owner, "origin": item["origin"], "approved": True,
            "provenance": item["provenance"], "uses": [request["purpose"]],
            "tags": [*request["tags"], slot], "evidence": item.get("evidence"),
            "type": "video", "seconds": seconds, "source_id": item["id"], "source_start": begin,
        })
    return {"owner": owner, "requests": requests, "catalog": catalog}
