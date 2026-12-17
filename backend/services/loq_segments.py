"""Short-lived hard links for verified LOQ slices returned to the same host."""
import hashlib
import os
from pathlib import Path
import re
import threading
import time

TTL_SECONDS = 600
MAX_BYTES = 2 * 1024**3
CACHE_MISS = 76
_admission = threading.Lock()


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
