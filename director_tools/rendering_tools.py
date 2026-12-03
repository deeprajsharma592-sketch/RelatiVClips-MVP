"""Rendering tools: build, lint, preview and render a composition.

Thin, monkeypatch-friendly wrappers:

* :func:`build_project` compiles an edit document into a HyperFrames project
  via :func:`composer.edit_document.build_edit_project`;
* :func:`lint_project` static-checks a project through
  :class:`composer.renderer_base.HyperFramesRenderer`;
* :func:`preview_frames` captures still PNGs through
  :func:`director_playground.hyperframes.snapshot`;
* :func:`render_project` renders an MP4 through :class:`HyperFramesRenderer`.

Rendering never raises for expected failures; every result carries ``ok``.
"""

from __future__ import annotations

from typing import Any, Mapping

from composer import edit_document as edit_document_module
from composer import renderer_base
from director_playground import hyperframes as playground_hyperframes


# --------------------------------------------------------------------------- #
# build_project
# --------------------------------------------------------------------------- #


def build_project(
    document: Mapping[str, Any],
    *,
    out_dir: str = "",
    style: str | None = None,
) -> dict[str, Any]:
    """Compile an edit document into a renderable HyperFrames project directory.

    The compiled surfaces are the shared edit contract (layout_segments,
    captions, fx, sfx); scene-graph-only documents must keep those surfaces.
    Returns ``project_dir`` / ``html_path`` on success plus any build warnings.
    """
    source = (document.get("source") or {}).get("path") if isinstance(document.get("source"), Mapping) else None
    result = edit_document_module.build_edit_project(
        document,
        style or document.get("style"),
        str(source) if source else None,
        out_dir=str(out_dir) if out_dir else None,
    )
    payload = result.to_dict()
    return {"ok": bool(result.ok), **payload}


# --------------------------------------------------------------------------- #
# lint_project
# --------------------------------------------------------------------------- #


def lint_project(project_dir: str, *, timeout: float = 180.0) -> dict[str, Any]:
    """Static-check a HyperFrames project directory (no browser, no render)."""
    result = renderer_base.HyperFramesRenderer().lint(str(project_dir), timeout=timeout)
    return {"ok": result.ok, "project_dir": str(project_dir), **result.to_dict()}


# --------------------------------------------------------------------------- #
# preview_frames
# --------------------------------------------------------------------------- #


def preview_frames(
    project_dir: str,
    *,
    at: list[float] | None = None,
    frames: int = 4,
    out_dir: str = "",
    timeout: float = 180.0,
) -> dict[str, Any]:
    """Capture still preview PNGs of a project (specific times or evenly spaced)."""
    if not at and not (1 <= int(frames) <= 32):
        return {"ok": False, "error": "frames must be between 1 and 32 when 'at' is not given"}
    output = str(out_dir) if out_dir else _preview_dir(project_dir)
    try:
        result = playground_hyperframes.snapshot(
            project_dir,
            output,
            at=[float(t) for t in at] if at else None,
            frames=None if at else int(frames),
            timeout=timeout,
        )
    except Exception as exc:  # PlaygroundError and friends
        return {"ok": False, "error": f"preview failed: {exc}"}
    return {
        "ok": result.ok,
        "project_dir": str(project_dir),
        "output_dir": result.output_dir,
        "frames": result.frames,
        "contact_sheets": result.contact_sheets,
        "errors": result.errors,
        "error": result.error,
        "seconds": round(result.seconds, 3),
    }


def _preview_dir(project_dir: str) -> str:
    from pathlib import Path

    import engine_config

    name = Path(project_dir).resolve().name or "preview"
    return str(engine_config.settings().renders_dir / "director_previews" / name)


# --------------------------------------------------------------------------- #
# render_project
# --------------------------------------------------------------------------- #


def render_project(
    project_dir: str,
    *,
    out_path: str = "",
    quality: str = "draft",
    fps: int | None = None,
    start: float | None = None,
    end: float | None = None,
    run_lint: bool = True,
    timeout: float = 1200.0,
) -> dict[str, Any]:
    """Render a project to MP4 (lint first unless ``run_lint`` is false)."""
    result = renderer_base.HyperFramesRenderer().render(
        str(project_dir),
        str(out_path) if out_path else None,
        fps=fps,
        quality=str(quality or "draft"),
        timeout=timeout,
        run_lint=run_lint,
    )
    payload = result.to_dict()
    payload["project_dir"] = str(project_dir)
    return payload
