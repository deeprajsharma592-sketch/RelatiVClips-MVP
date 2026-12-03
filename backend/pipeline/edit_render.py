"""Final-render adapter for an approved edit document.

The queue and cache own *when* a render happens; this module owns *how* the
final MP4 is produced. The primary path is the shared ``edit.json`` contract:
the same document the browser preview read is compiled by
:mod:`composer.edit_document` into one paused Hyperframes timeline and rendered
once. The legacy product renderer and a plain ffmpeg encode remain as fallbacks
so an approved clip is never lost, but a fallback is logged loudly because it
drops the motion layer.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

log = logging.getLogger("relativ.edit_render")


@dataclass(frozen=True)
class EditRenderResult:
    """Structured telemetry for a final MP4 render."""

    output_path: Path
    render_path: str
    fallback_reason: str | None = None
    cache_hit: bool = False


_LAST_RENDER_TELEMETRY: EditRenderResult | None = None


def get_last_render_telemetry() -> EditRenderResult | None:
    """Return telemetry from the most recent ``render_final_mp4`` call."""
    return _LAST_RENDER_TELEMETRY

# Bump when the composition/encode behaviour changes so old MP4s are ignored.
RENDER_CACHE_VERSION = "edit-render-v2"


def _render_cache_dir() -> Path:
    return Path(os.environ.get("EDIT_RENDER_CACHE_DIR") or "cache/edit_render")


def _render_cache_path(
    document: Mapping[str, Any],
    source_path: Path,
    start: float,
    end: float,
) -> Path:
    payload = {
        "version": RENDER_CACHE_VERSION,
        "document": document,
        "source": str(source_path.resolve()),
        "start": round(float(start), 4),
        "end": round(float(end), 4),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    return _render_cache_dir() / f"{digest}.mp4"


def _cache_lookup(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 1024


def _cache_store(source: Path, target: Path) -> None:
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp.mp4")
        shutil.copy2(source, tmp)
        tmp.replace(target)
    except Exception as error:  # a cache miss must never fail a render
        log.warning("render cache store failed: %s", error)


def _ffmpeg() -> str:
    return os.environ.get("FFMPEG_PATH") or shutil.which("ffmpeg") or "ffmpeg"


def _probe_duration(path: Path) -> float:
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=nw=1:nk=1",
                str(path),
            ],
            capture_output=True,
            text=True,
        )
        return float((result.stdout or "0").strip() or 0.0)
    except Exception:
        return 0.0


def _trim_window(source: Path, start: float, duration: float, workdir: Path) -> Path:
    """Cut the approved window out of the full source so clip-relative times hold.

    ``edit.json`` captions, crops and fx are all relative to the selected clip,
    while ``source_path`` is the full upload. Rendering the full file with
    ``data-duration`` would silently use the first N seconds instead of the
    approved window.
    """
    source_duration = _probe_duration(source)
    if start <= 0.001 and (source_duration <= 0 or duration >= source_duration - 0.05):
        return source
    target = workdir / "window.mp4"
    command = [
        _ffmpeg(),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, start):.4f}",
        "-i",
        str(source),
        "-t",
        f"{max(0.1, duration):.4f}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "18",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-avoid_negative_ts",
        "make_zero",
        "-movflags",
        "+faststart",
        str(target),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0 or not target.is_file() or target.stat().st_size < 1024:
        raise RuntimeError(f"source window trim failed: {(result.stderr or '')[-600:]}")
    return target


def _style_name(document: Mapping[str, Any]) -> str:
    explicit = document.get("style")
    if isinstance(explicit, str) and explicit:
        return explicit
    for caption in document.get("captions") or []:
        if isinstance(caption, Mapping) and isinstance(caption.get("style"), str):
            return str(caption["style"])
    return "hormozi"


def _render_with_edit_document(
    document: Mapping[str, Any],
    *,
    source_path: Path,
    start: float,
    end: float,
    output: Path,
    run_id: str,
    workers: int = 1,
) -> Path:
    from composer.edit_document import build_edit_project
    from composer.render import render
    from composer.style import load_style

    duration = max(0.1, float(document.get("duration") or (end - start)))
    workdir = Path(tempfile.mkdtemp(prefix=f"edit_render_{run_id[:12]}_"))
    try:
        window = _trim_window(source_path, start, duration, workdir)
        doc = dict(document)
        source = dict(doc.get("source") or {})
        source["path"] = str(window)
        doc["source"] = source
        doc["duration"] = duration

        project_dir = workdir / "project"
        built = build_edit_project(
            doc,
            load_style(_style_name(doc)),
            str(window),
            out_dir=project_dir,
            fps=int(doc.get("fps") or 30),
            duration_s=duration,
        )
        if not built.ok:
            raise RuntimeError("edit.json compose failed: " + "; ".join(built.errors))
        rendered = render(built.project_dir, output, workers=max(1, int(workers)))
        if not rendered.ok:
            raise RuntimeError(f"Hyperframes render failed: {rendered.error}")
        if not output.is_file() or output.stat().st_size <= 1024:
            raise RuntimeError("Hyperframes render produced no usable MP4")
        return output
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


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


def _render_with_legacy_renderer(
    document: Mapping[str, Any],
    *,
    source_path: str,
    start: float,
    end: float,
    output: Path,
    run_id: str,
) -> Path:
    from .renderer import render_clip  # heavy import: only on an approved render

    clip_id = str(document.get("clip_id") or "clip")
    clip = {
        "start": float(start),
        "end": float(end),
        "source_start": 0.0,
        "source_end": float(end),
        "video_source_start": 0.0,
        "video_source_end": float(end),
        "caption": "",
        "viral_title": "",
        # The legacy path must not double-apply captions: edit.json already
        # carries the caption groups, and Hyperframes owns them on the primary
        # path. This is only a safety net.
        "edl_override": None,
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


def _allow_fallback(allow_fallback: bool | None) -> bool:
    if allow_fallback is not None:
        return bool(allow_fallback)
    if os.environ.get("EDIT_STRICT_RENDER", "0").strip().lower() in {"1", "true", "yes", "on"}:
        return False
    return os.environ.get("EDIT_ALLOW_RENDER_FALLBACK", "1").strip().lower() not in {"0", "false", "no", "off"}


def render_final_mp4_with_result(
    document: Mapping[str, Any],
    *,
    source_path: str,
    start: float,
    end: float,
    output_path: str | Path,
    run_id: str = "edit",
    workers: int | None = None,
    use_cache: bool = True,
    allow_fallback: bool | None = None,
) -> EditRenderResult:
    """Render the approved ``edit.json`` once to ``output_path`` with telemetry.

    Primary: shared edit document -> Hyperframes (one paused timeline).
    Fallbacks (when ``allow_fallback`` is enabled): legacy product renderer,
    then a plain ffmpeg 9:16 encode. Any HyperFrames failure is logged at
    ERROR level and recorded in ``render_path`` / ``fallback_reason`` so
    degradation is never silent.
    """
    global _LAST_RENDER_TELEMETRY

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    source = Path(source_path)
    cache_path = _render_cache_path(document, source, start, end)
    cache_enabled = use_cache and os.environ.get("EDIT_RENDER_CACHE", "1").strip().lower() not in {"0", "false", "no", "off"}

    if cache_enabled and _cache_lookup(cache_path):
        shutil.copy2(cache_path, output)
        telemetry = EditRenderResult(
            output_path=output,
            render_path="cache",
            fallback_reason=None,
            cache_hit=True,
        )
        _LAST_RENDER_TELEMETRY = telemetry
        log.info("render cache hit: path=%s render_path=%s", cache_path, telemetry.render_path)
        return telemetry

    resolved_workers = max(1, int(workers if workers is not None else os.environ.get("EDIT_FINAL_RENDER_WORKERS", "1")))
    fallback_allowed = _allow_fallback(allow_fallback)
    hf_error_reason: str | None = None

    try:
        result = _render_with_edit_document(
            document,
            source_path=source,
            start=float(start),
            end=float(end),
            output=output,
            run_id=run_id,
            workers=resolved_workers,
        )
        if cache_enabled:
            _cache_store(result, cache_path)
        telemetry = EditRenderResult(
            output_path=result,
            render_path="hyperframes",
            fallback_reason=None,
            cache_hit=False,
        )
        _LAST_RENDER_TELEMETRY = telemetry
        log.info("render_final_mp4 succeeded: render_path=hyperframes output=%s", result)
        return telemetry
    except Exception as error:
        hf_error_reason = f"hyperframes_failed: {error}"
        log.error(
            "Hyperframes edit.json render failed (allow_fallback=%s): %s",
            fallback_allowed,
            error,
            exc_info=True,
        )
        if not fallback_allowed:
            raise RuntimeError(f"Hyperframes render failed (strict mode): {error}") from error

    legacy_error_reason: str | None = None
    try:
        result = _render_with_legacy_renderer(
            document,
            source_path=str(source),
            start=float(start),
            end=float(end),
            output=output,
            run_id=run_id,
        )
        if cache_enabled:
            _cache_store(result, cache_path)
        telemetry = EditRenderResult(
            output_path=result,
            render_path="legacy_renderer",
            fallback_reason=hf_error_reason,
            cache_hit=False,
        )
        _LAST_RENDER_TELEMETRY = telemetry
        log.warning(
            "render_final_mp4 degraded: render_path=%s fallback_reason=%s",
            telemetry.render_path,
            telemetry.fallback_reason,
        )
        return telemetry
    except Exception as error:
        legacy_error_reason = f"legacy_renderer_failed: {error}"
        log.error("legacy renderer failed (%s); falling back to plain ffmpeg", error, exc_info=True)

    result = _fallback_ffmpeg(str(source), float(start), float(end), output)
    if cache_enabled:
        _cache_store(result, cache_path)
    combined_reason = "; ".join(r for r in (hf_error_reason, legacy_error_reason) if r)
    telemetry = EditRenderResult(
        output_path=result,
        render_path="ffmpeg_fallback",
        fallback_reason=combined_reason,
        cache_hit=False,
    )
    _LAST_RENDER_TELEMETRY = telemetry
    log.warning(
        "render_final_mp4 degraded: render_path=%s fallback_reason=%s",
        telemetry.render_path,
        telemetry.fallback_reason,
    )
    return telemetry


def render_final_mp4(
    document: Mapping[str, Any],
    *,
    source_path: str,
    start: float,
    end: float,
    output_path: str | Path,
    run_id: str = "edit",
    workers: int | None = None,
    use_cache: bool = True,
    allow_fallback: bool | None = None,
) -> Path:
    """Render the approved ``edit.json`` once to ``output_path``.

    Delegates to :func:`render_final_mp4_with_result` so callers that expect a
    ``Path`` keep working while telemetry is recorded and logged.
    """
    return render_final_mp4_with_result(
        document,
        source_path=source_path,
        start=start,
        end=end,
        output_path=output_path,
        run_id=run_id,
        workers=workers,
        use_cache=use_cache,
        allow_fallback=allow_fallback,
    ).output_path


__all__ = [
    "EditRenderResult",
    "get_last_render_telemetry",
    "render_final_mp4",
    "render_final_mp4_with_result",
]
