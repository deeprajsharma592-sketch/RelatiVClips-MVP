"""Final-render adapter for an approved edit document.

The queue and cache own *when* a render happens; this module owns *how* the
final MP4 is produced. It delegates to the product renderer when it is
importable, and falls back to a deterministic ffmpeg 9:16 encode. The
Hyperframes body that consumes ``edit.json`` directly lives in
``backend/pipeline/renderer.py`` and is owned by the motion agent; this adapter
is the single call site the queue uses, so wiring that body in is one change.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping

log = logging.getLogger("relativ.edit_render")


def _ffmpeg() -> str:
    return os.environ.get("FFMPEG_PATH") or shutil.which("ffmpeg") or "ffmpeg"


def _fallback_ffmpeg(source: str, start: float, end: float, output: Path) -> Path:
    duration = max(0.1, end - start)
    command = [
        _ffmpeg(),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{start:.4f}",
        "-t",
        f"{duration:.4f}",
        "-i",
        source,
        "-vf",
        "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0 or not output.is_file():
        raise RuntimeError(f"ffmpeg final render failed: {(result.stderr or '')[-600:]}")
    return output


def render_final_mp4(
    document: Mapping[str, Any],
    *,
    source_path: str,
    start: float,
    end: float,
    output_path: str | Path,
    run_id: str = "edit",
) -> Path:
    """Render once to ``output_path``. Raises on failure (the queue never caches it)."""
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    clip_id = str(document.get("clip_id") or "clip")
    try:
        from .renderer import render_clip  # heavy import: only on an approved render

        clip = {
            "start": float(start),
            "end": float(end),
            "source_start": 0.0,
            "source_end": float(end),
            "video_source_start": 0.0,
            "video_source_end": float(end),
            "caption": "",
            "viral_title": "",
        }
        rendered = render_clip(
            video_path=str(source_path),
            clip=clip,
            clip_index=1,
            video_id=f"edit_{clip_id[:24]}",
            task_id=f"edit_{run_id[:24]}",
        )
        if not rendered or not rendered.get("file_path"):
            raise RuntimeError("renderer returned no output")
        rendered_path = Path(rendered["file_path"])
        if rendered_path.resolve() != output.resolve():
            shutil.copy2(rendered_path, output)
        return output
    except Exception as error:
        log.warning("product renderer unavailable/failed (%s); using ffmpeg fallback", error)
        return _fallback_ffmpeg(str(source_path), float(start), float(end), output)


__all__ = ["render_final_mp4"]
