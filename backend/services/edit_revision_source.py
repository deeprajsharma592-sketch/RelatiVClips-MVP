"""Short-lived clean Edit frames on the API/worker shared temp volume."""
import logging
import os
import re
import shutil
import time
from pathlib import Path

from ..utils.config import BASE_DIR

ROOT = BASE_DIR / "temp" / "edit-revisions"
TTL = 6 * 3600
log = logging.getLogger(__name__)


def lookup(clip_id):
    if not re.fullmatch(r"[0-9a-f]{32}", clip_id):
        return None
    path = ROOT / (clip_id + ".mp4")
    try:
        if path.is_file() and not path.is_symlink() and path.stat().st_mtime > time.time() - TTL:
            return path
    except OSError:
        pass
    return None


def expire():
    cutoff = time.time() - TTL
    for path in ROOT.glob("*.mp4"):
        try:
            if path.stat().st_mtime <= cutoff:
                path.unlink(missing_ok=True)
        except OSError:
            log.warning("Edit revision cache cleanup deferred")


def retain(clip, row):
    if not re.fullmatch(r"[0-9a-f]{32}", row.get("clip_id") or ""):
        return
    settings = ((row.get("edit_document") or {}).get("meta") or {}).get("style_overrides") or {}
    if (settings.get("creative") or {}).get("revisions") is not True or not settings.get("library_cues"):
        return
    try:
        path = Path(clip.get("framed_video_path") or "")
        if not path.is_file() or path.is_symlink() or clip.get("framed_has_subtitles"):
            return
        ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        if shutil.disk_usage(ROOT).free < 2 * 1024**3 or not 0 < path.stat().st_size <= 256 * 1024**2:
            return
        # No additional media copy. A different filesystem disables revisions.
        os.link(path, ROOT / (row["clip_id"] + ".mp4"))
    except OSError:
        log.warning("No shared space for this edit revision")
