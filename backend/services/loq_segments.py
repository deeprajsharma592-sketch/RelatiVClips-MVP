"""Short-lived hard links for verified LOQ slices returned to the same host."""
import hashlib
import os
import re
import subprocess
import threading
import time
from fractions import Fraction
from pathlib import Path

TTL_SECONDS = 600
MAX_BYTES = 2 * 1024**3
CACHE_MISS = 76
_admission = threading.Lock()


def fractional_seek_options(source, start):
    """Avoid rounding a partial first frame up to a full frame of blank time."""
    seek = ["-ss", f"{max(0.0, float(start)):.3f}"] if start is not None else []
    if not start or start < 0 or float(start).is_integer():
        return seek, []
    try:
        rates = subprocess.check_output([
            os.getenv("FFPROBE_CMD") or "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=r_frame_rate,avg_frame_rate,start_time", "-of", "csv=p=0", str(source),
        ], text=True, timeout=3)
        nominal, average, first_video = map(Fraction, rates.strip().split(","))
    except (OSError, subprocess.SubprocessError, ValueError, ZeroDivisionError):
        return seek, []
    # An input seek before the first video keyframe can discard leading audio.
    if start < first_video:
        return [], seek
    # Retain original timestamps for variable, unknown or unusual frame rates.
    if nominal != average or not 1 <= nominal <= 120:
        return seek, []
    return seek, ["-vf", "fps=source_fps:round=down"]


def digest(path):
    with open(path, "rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def _root():
    return Path.home() / ".cache" / "relativ-render-slices"


def _expire(path):
    try:
        if time.time() - path.stat().st_mtime >= TTL_SECONDS:
            path.unlink(missing_ok=True)
    except OSError:
        pass


def remember(path):
    """Best effort only. Never make delivery depend on cache capacity or filesystem."""
    try:
        root = _root()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.is_symlink() or root.stat().st_mode & 0o077:
            return
        size = path.stat().st_size
        if not 0 < size <= MAX_BYTES:
            return
        target = root / (digest(path) + ".mp4")
        with _admission:
            for item in root.glob("*.mp4"):
                _expire(item)
            if size + sum(f.stat().st_size for f in root.glob("*.mp4")) > MAX_BYTES:
                return
            os.link(path, target)
        timer = threading.Timer(TTL_SECONDS + 1, _expire, (target,))
        timer.daemon = True
        timer.start()
    except (OSError, RuntimeError):
        return


def reuse(key, destination):
    """Only use an exact byte match. Never accept a client-specified filesystem path."""
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
        return False
    source = _root() / (key + ".mp4")
    try:
        if source.is_symlink() or time.time() - source.stat().st_mtime >= TTL_SECONDS:
            return False
        os.link(source, destination, follow_symlinks=False)
        if not destination.is_symlink() and digest(destination) == key:
            return True
        destination.unlink(missing_ok=True)
    except OSError:
        pass
    return False
