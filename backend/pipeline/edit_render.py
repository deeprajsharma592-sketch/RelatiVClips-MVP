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

from .render_policy import edit_render_engine, remotion_enabled

log = logging.getLogger("relativ.edit_render")

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class EditRenderResult:
    """Structured telemetry for a final MP4 render."""

    output_path: Path
    render_path: str
    fallback_reason: str | None = None
    cache_hit: bool = False
    sidecar: dict[str, Any] | None = None
    qc_report: dict[str, Any] | None = None


_LAST_RENDER_TELEMETRY: EditRenderResult | None = None


def get_last_render_telemetry() -> EditRenderResult | None:
    """Return telemetry from the most recent ``render_final_mp4`` call."""
    return _LAST_RENDER_TELEMETRY

# Bump when the composition/encode behaviour changes so old MP4s are ignored.
RENDER_CACHE_VERSION = "edit-render-v2"


def _cache_version(engine: str) -> str:
    # One cache namespace per engine: a HyperFrames MP4 must never satisfy a
    # Remotion request (and vice versa).
    return f"{RENDER_CACHE_VERSION}:{engine}"


def _render_cache_dir() -> Path:
    return Path(os.environ.get("EDIT_RENDER_CACHE_DIR") or "cache/edit_render")


def _render_cache_path(
    document: Mapping[str, Any],
    source_path: Path,
    start: float,
    end: float,
    *,
    engine: str | None = None,
    owner_id: str | None = None,
    asset_versions: Mapping[str, str] | None = None,
) -> Path:
    if engine is None:
        has_brief = bool(_brief_cutaways(document))
        engine = "remotion" if remotion_enabled(has_brief) else edit_render_engine()
    payload: dict[str, Any] = {
        "version": _cache_version(engine),
        "document": document,
        "source": str(source_path.resolve()),
        "start": round(float(start), 4),
        "end": round(float(end), 4),
    }
    if owner_id:
        payload["owner_id"] = owner_id
    if asset_versions:
        payload["asset_versions"] = dict(sorted((str(k), str(v)) for k, v in asset_versions.items()))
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
        window = _trim_window(source_path.resolve(), start, duration, workdir)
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


def _remotion_paths() -> tuple[Path, str] | tuple[None, str]:
    """Return (renderer_dir, node_binary) or (None, reason)."""
    renderer_dir = Path(
        os.environ.get("REMOTION_RENDERER_DIR") or (REPO_ROOT / "remotion-renderer")
    ).expanduser()
    script = renderer_dir / "scripts" / "render.mjs"
    if not script.is_file():
        return None, f"remotion_renderer_missing: {script}"
    node = os.environ.get("REMOTION_NODE_PATH") or shutil.which("node")
    if not node or not Path(node).exists():
        return None, "remotion_node_missing"
    bundle_dir = Path(os.environ.get("REMOTION_BUNDLE_DIR") or (renderer_dir / ".bundle"))
    node_modules = renderer_dir / "node_modules"
    if not bundle_dir.is_dir() and not node_modules.is_dir():
        return None, "remotion_dependencies_missing"
    return renderer_dir, node


def _resolve_sfx_paths(document: Mapping[str, Any]) -> dict[str, str]:
    """Map edit.json sfx ids to local files for the Remotion <Audio> layer."""
    cues = document.get("sfx")
    if not isinstance(cues, list):
        return {}
    wanted = []
    for cue in cues:
        if isinstance(cue, Mapping) and isinstance(cue.get("id"), str) and cue["id"]:
            if cue["id"] not in wanted:
                wanted.append(cue["id"])
    if not wanted:
        return {}

    registry: dict[str, Path] = {}
    try:
        data = json.loads((REPO_ROOT / "blocks" / "premium_registry.json").read_text("utf-8"))
        for group in data.values():
            if not isinstance(group, Mapping):
                continue
            for effect_id, entry in group.items():
                rel = entry.get("sfx") if isinstance(entry, Mapping) else None
                if not isinstance(rel, str) or not rel:
                    continue
                path = REPO_ROOT / "assets" / "sfx" / rel
                if path.is_file():
                    registry[effect_id] = path
                    registry[Path(rel).stem] = path
                    registry[rel] = path
    except Exception as error:  # registry is optional telemetry, never fatal
        log.debug("premium sfx registry unreadable: %s", error)

    library = None
    try:
        from composer.assets import AssetLibrary

        library = AssetLibrary.load()
    except Exception as error:
        log.debug("sfx asset library unavailable: %s", error)

    resolved: dict[str, str] = {}
    for cue_id in wanted:
        path: Path | None = None
        if library is not None:
            asset = library.get(cue_id, "sfx")
            if asset is not None:
                candidate = asset.path(library.root)
                if candidate.is_file():
                    path = candidate
            if path is None and cue_id in registry:
                path = registry[cue_id]
            if path is None:
                asset = library.fallback("sfx", cue_id)
                if asset is not None:
                    candidate = asset.path(library.root)
                    if candidate.is_file():
                        path = candidate
        elif cue_id in registry:
            path = registry[cue_id]
        if path is not None:
            resolved[cue_id] = str(path)
    return resolved


def _resolve_matte_paths(document: Mapping[str, Any]) -> dict[str, str]:
    """Map the matte keys Remotion reads (proxy/cutout raw value) to real files."""
    ranges = document.get("matte_ranges")
    if not isinstance(ranges, list):
        return {}
    from .edit_cache import edit_cache

    cache = edit_cache()
    resolved: dict[str, str] = {}
    for item in ranges:
        if not isinstance(item, Mapping) or item.get("enabled") is False:
            continue
        key = item.get("cutout_path") or item.get("proxy_path")
        if not isinstance(key, str) or not key:
            continue
        path: Path | None = None
        content_hash = str(item.get("content_hash") or "")
        if len(content_hash) == 64 and all(c in "0123456789abcdef" for c in content_hash):
            path = cache.get_file("matte", content_hash, Path(key).name)
            if path is None and item.get("proxy_path"):
                path = cache.get_file("matte", content_hash, Path(item["proxy_path"]).name)
        if path is None:
            for field in ("cutout_path", "proxy_path"):
                candidate = Path(str(item.get(field) or ""))
                if candidate.is_file():
                    path = candidate
                    break
        if path is not None:
            resolved[key] = str(path)
    return resolved


def _brief_cutaways(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    meta = document.get("meta") if isinstance(document.get("meta"), Mapping) else {}
    overrides = meta.get("style_overrides") if isinstance(meta.get("style_overrides"), Mapping) else {}
    raw = overrides.get("broll_cutaways") if isinstance(overrides, Mapping) else None
    return [dict(item) for item in raw if isinstance(item, Mapping)] if isinstance(raw, list) else []


def _remotion_props(
    document: Mapping[str, Any],
    *,
    window: Path,
    duration: float,
    asset_paths: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Build the exact props object ``remotion-renderer/scripts/render.mjs`` reads."""
    doc = dict(document)
    source = dict(doc.get("source") or {})
    source["path"] = str(window)
    doc["source"] = source
    doc["duration"] = duration

    cutaways = _brief_cutaways(doc)
    broll_urls: dict[str, str] = {}
    kept_cutaways: list[dict[str, Any]] = []
    provided = asset_paths if isinstance(asset_paths, Mapping) else {}
    for cutaway in cutaways:
        key = str(cutaway.get("src") or cutaway.get("id") or "")
        candidate = Path(str(provided.get(key) or ""))
        if key and candidate.is_file():
            broll_urls[key] = str(candidate)
            kept_cutaways.append(cutaway)
        else:
            log.warning("b-roll cutaway %s dropped: asset not resolved for this render", key or "?")
    if cutaways:
        meta = dict(doc.get("meta") or {})
        overrides = dict(meta.get("style_overrides") or {})
        if kept_cutaways:
            overrides["broll_cutaways"] = kept_cutaways
        else:
            overrides.pop("broll_cutaways", None)
        meta["style_overrides"] = overrides
        doc["meta"] = meta

    return {
        "doc": doc,
        "sourceSrc": str(window),
        "sfxUrls": _resolve_sfx_paths(doc),
        "matteUrls": _resolve_matte_paths(doc),
        "brollUrls": broll_urls,
        "muted": False,
    }


def _render_with_remotion(
    document: Mapping[str, Any],
    *,
    source_path: Path,
    start: float,
    end: float,
    output: Path,
    run_id: str,
    asset_paths: Mapping[str, Any] | None = None,
) -> Path:
    """Render the edit document with the Remotion CLI.

    The source window is trimmed exactly like the HyperFrames path so captions,
    crops and cutaway times stay clip-relative. Assets are passed as local paths
    in props.json; the renderer serves them from a scoped loopback server, so no
    path or URL from the client is ever trusted.
    """
    renderer_dir, node_or_reason = _remotion_paths()
    if renderer_dir is None:
        raise RuntimeError(node_or_reason)
    node = node_or_reason

    duration = max(0.1, float(document.get("duration") or (end - start)))
    workdir = Path(tempfile.mkdtemp(prefix=f"remotion_{run_id[:12]}_"))
    try:
        window = _trim_window(source_path.resolve(), start, duration, workdir)
        props = _remotion_props(
            document, window=window, duration=duration, asset_paths=asset_paths
        )
        props_path = workdir / "props.json"
        props_path.write_text(json.dumps(props, default=str), encoding="utf-8")

        command = [
            str(node),
            str(renderer_dir / "scripts" / "render.mjs"),
            "--props",
            str(props_path),
            "--out",
            str(output.resolve()),
        ]
        browser = (
            os.environ.get("REMOTION_BROWSER_PATH")
            or os.environ.get("HYPERFRAMES_BROWSER_PATH")
            or ""
        ).strip()
        if browser:
            command.extend(["--browser", browser])
        env = dict(os.environ)
        env.setdefault("REMOTION_CONCURRENCY", os.environ.get("EDIT_REMOTION_CONCURRENCY", "2"))
        timeout = float(os.environ.get("REMOTION_RENDER_TIMEOUT", "1800") or 1800)
        try:
            result = subprocess.run(
                command,
                cwd=str(renderer_dir),
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"Remotion render timed out after {timeout:.0f}s") from None
        if result.returncode != 0:
            tail = (result.stderr or result.stdout or "").strip()[-800:]
            raise RuntimeError(f"Remotion render failed (exit {result.returncode}): {tail}")
        if not output.is_file() or output.stat().st_size <= 1024:
            raise RuntimeError("Remotion render produced no usable MP4")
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
        "enable_hyperframes": False,
        "words": [
            {"word": word["w"], "start": start + word["t0"], "end": start + word["t1"]}
            for group in document.get("captions") or []
            for word in group.get("words") or []
            if word.get("w") and "t0" in word and "t1" in word
        ],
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


def _document_brief(document: Mapping[str, Any], has_brief: bool | None) -> bool:
    if has_brief is not None:
        return bool(has_brief)
    return bool(_brief_cutaways(document))


def _effective_engine(has_brief: bool) -> str:
    if remotion_enabled(has_brief):
        return "remotion"
    return edit_render_engine()


def _ingest_render_sidecar(
    document: Mapping[str, Any],
    output: Path,
    *,
    require_evidence: bool = False,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Read and verify a sibling ``<output>.sidecar.json`` if present."""
    from ..services.edit_sidecar import parse_sidecar_json, validate_sidecar_payload

    sidecar_file = output.with_suffix(output.suffix + ".sidecar.json")
    raw_sidecar = parse_sidecar_json(sidecar_file.read_text(encoding="utf-8")) if sidecar_file.is_file() else None
    if raw_sidecar is None:
        if require_evidence:
            raise RuntimeError("Missing render sidecar evidence")
        return None, None
    passed, errors, report = validate_sidecar_payload(raw_sidecar, document=document)
    if require_evidence and not passed:
        raise RuntimeError(f"Render sidecar QC failed: {', '.join(errors)}")
    return dict(raw_sidecar), report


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
    has_brief: bool | None = None,
    asset_paths: Mapping[str, Any] | None = None,
    force_remotion: bool = False,
    owner_id: str | None = None,
    asset_versions: Mapping[str, str] | None = None,
    require_evidence: bool = False,
) -> EditRenderResult:
    """Render the approved ``edit.json`` once to ``output_path`` with telemetry.

    Engine order follows ``EDIT_RENDER_ENGINE`` (see
    :mod:`backend.pipeline.render_policy`): Remotion for a briefed creative
    render, otherwise HyperFrames, otherwise plain ffmpeg. Fallbacks (when
    ``allow_fallback`` is enabled): the other motion engine when it is enabled,
    then the legacy product renderer, then a plain ffmpeg 9:16 encode. Any
    failure is logged at ERROR level and recorded in ``render_path`` /
    ``fallback_reason`` so degradation is never silent.
    """
    global _LAST_RENDER_TELEMETRY

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    source = Path(source_path)
    briefed = _document_brief(document, has_brief)
    engine = "remotion" if force_remotion else _effective_engine(briefed)
    cache_path = _render_cache_path(
        document,
        source,
        start,
        end,
        engine=engine,
        owner_id=owner_id,
        asset_versions=asset_versions,
    )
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

    fallback_allowed = False if force_remotion else _allow_fallback(allow_fallback)
    resolved_workers = max(1, int(workers if workers is not None else os.environ.get("EDIT_FINAL_RENDER_WORKERS", "1")))

    motion_engines: list[str] = []
    if force_remotion:
        motion_engines.append("remotion")
    else:
        if engine == "remotion":
            motion_engines.append("remotion")
        if edit_render_engine() == "hyperframes":
            motion_engines.append("hyperframes")
    motion_error_reason: str | None = None
    for motion_engine in motion_engines:
        try:
            if motion_engine == "remotion":
                result = _render_with_remotion(
                    document,
                    source_path=source,
                    start=float(start),
                    end=float(end),
                    output=output,
                    run_id=run_id,
                    asset_paths=asset_paths,
                )
            else:
                result = _render_with_edit_document(
                    document,
                    source_path=source,
                    start=float(start),
                    end=float(end),
                    output=output,
                    run_id=run_id,
                    workers=resolved_workers,
                )
            sidecar_data, qc_report = _ingest_render_sidecar(
                document, result, require_evidence=require_evidence
            )
            if cache_enabled and motion_engine == engine:
                _cache_store(result, cache_path)
            telemetry = EditRenderResult(
                output_path=result,
                render_path=motion_engine,
                fallback_reason=motion_error_reason,
                cache_hit=False,
                sidecar=sidecar_data,
                qc_report=qc_report,
            )
            _LAST_RENDER_TELEMETRY = telemetry
            log.info("render_final_mp4 succeeded: render_path=%s output=%s", motion_engine, result)
            return telemetry
        except Exception as error:
            motion_error_reason = f"{motion_engine}_failed: {error}"
            log.error(
                "%s edit.json render failed (allow_fallback=%s): %s",
                motion_engine,
                fallback_allowed,
                error,
                exc_info=True,
            )
            if not fallback_allowed:
                label = "Remotion" if motion_engine == "remotion" else "Hyperframes"
                raise RuntimeError(f"{label} render failed (strict mode): {error}") from error

    if not motion_error_reason:
        motion_error_reason = "hyperframes_disabled"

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
        if cache_enabled and engine == "ffmpeg":
            _cache_store(result, cache_path)
        telemetry = EditRenderResult(
            output_path=result,
            render_path="legacy_renderer",
            fallback_reason=motion_error_reason,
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
    if cache_enabled and engine == "ffmpeg":
        _cache_store(result, cache_path)
    combined_reason = "; ".join(r for r in (motion_error_reason, legacy_error_reason) if r)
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
    has_brief: bool | None = None,
    asset_paths: Mapping[str, Any] | None = None,
    force_remotion: bool = False,
    owner_id: str | None = None,
    asset_versions: Mapping[str, str] | None = None,
    require_evidence: bool = False,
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
        has_brief=has_brief,
        asset_paths=asset_paths,
        force_remotion=force_remotion,
        owner_id=owner_id,
        asset_versions=asset_versions,
        require_evidence=require_evidence,
    ).output_path


def render_window_with_remotion(
    document: Mapping[str, Any],
    *,
    source_path: str | Path,
    start: float = 0.0,
    end: float | None = None,
    output_path: str | Path,
    run_id: str = "edit",
    asset_paths: Mapping[str, Any] | None = None,
) -> Path:
    """Render one window directly with Remotion (used by ``renderer.render_clip``).

    ``source_path`` may already be the framed clip window; in that case pass
    ``start=0`` and the clip duration as ``end``.
    """
    source = Path(source_path)
    duration = float(document.get("duration") or 0.0)
    resolved_end = float(end if end is not None else start + duration)
    return _render_with_remotion(
        document,
        source_path=source,
        start=float(start),
        end=resolved_end,
        output=Path(output_path),
        run_id=run_id,
        asset_paths=asset_paths,
    )


__all__ = [
    "EditRenderResult",
    "get_last_render_telemetry",
    "render_final_mp4",
    "render_final_mp4_with_result",
    "render_window_with_remotion",
]
