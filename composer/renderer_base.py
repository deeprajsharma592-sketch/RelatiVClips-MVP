"""Renderer abstraction for the edit pipeline (RelatiV_Piv phase 3).

The edit engine must not know which binary turns a composed project into an
MP4. :class:`Renderer` is the interface pipelines and tests program against;
:class:`HyperFramesRenderer` is the production implementation, wrapping
:mod:`composer.render` (``hyperframes lint`` + ``hyperframes render``), and
:class:`NullRenderer` is a dry-run backend for smoke modes and tests.

Rendering never raises for expected failures - that contract is inherited from
:mod:`composer.render`, whose :class:`~composer.render.RenderResult` is the
shared result type.
"""

from __future__ import annotations

import importlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Imported through sys.modules (not ``from composer import render``): the
# package's ``__init__`` re-exports the ``render`` *function*, shadowing the
# submodule attribute. Call-time attribute access keeps the delegation
# monkeypatchable in tests (``monkeypatch.setattr(composer.render, ...)``).
_RENDER_MODULE: Any = importlib.import_module("composer.render")

RenderResult = _RENDER_MODULE.RenderResult


@dataclass
class LintResult:
    """Structured lint output, renderer-agnostic."""

    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    info: list[str] = field(default_factory=list)
    command: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "info": self.info,
        }


class Renderer(ABC):
    """Abstract backend that lints and renders a composed project directory."""

    name: str = "renderer"

    @abstractmethod
    def lint(self, project_dir: str | Path, *, timeout: float = 180.0) -> LintResult:
        """Static-check ``project_dir`` without rendering."""

    @abstractmethod
    def render(
        self,
        project_dir: str | Path,
        out_path: str | Path | None = None,
        *,
        fps: int | None = None,
        quality: str = "looks",
        timeout: float = 1200.0,
        run_lint: bool = True,
        workers: int | None = None,
    ) -> RenderResult:
        """Lint (optional) then render ``project_dir``; never raises."""

    @abstractmethod
    def render_composed(
        self,
        compose_result: Any,
        *,
        out_path: str | Path | None = None,
        quality: str = "looks",
    ) -> RenderResult:
        """Render the output of :func:`composer.compose.compose`; never raises."""


class HyperFramesRenderer(Renderer):
    """Adapter around :mod:`composer.render` (the ``hyperframes`` CLI)."""

    name = "hyperframes"

    def lint(self, project_dir: str | Path, *, timeout: float = 180.0) -> LintResult:
        payload = _RENDER_MODULE.lint(project_dir, timeout=timeout)
        return LintResult(
            ok=bool(payload.get("ok")),
            errors=[str(item) for item in payload.get("errors") or []],
            warnings=[str(item) for item in payload.get("warnings") or []],
            info=[str(item) for item in payload.get("info") or []],
            command=[str(item) for item in payload.get("command") or []],
            raw=dict(payload.get("raw") or {}),
        )

    def render(
        self,
        project_dir: str | Path,
        out_path: str | Path | None = None,
        *,
        fps: int | None = None,
        quality: str = "looks",
        timeout: float = 1200.0,
        run_lint: bool = True,
        workers: int | None = None,
    ) -> RenderResult:
        return _RENDER_MODULE.render(
            project_dir,
            out_path,
            fps=fps,
            quality=quality,
            timeout=timeout,
            run_lint=run_lint,
            workers=workers,
        )

    def render_composed(
        self,
        compose_result: Any,
        *,
        out_path: str | Path | None = None,
        quality: str = "looks",
    ) -> RenderResult:
        return _RENDER_MODULE.render_and_persist(
            compose_result, out_path=out_path, quality=quality
        )


class NullRenderer(Renderer):
    """Dry-run backend for tests and smoke modes: lints trivially, renders nothing."""

    name = "null"

    def lint(self, project_dir: str | Path, *, timeout: float = 180.0) -> LintResult:
        return LintResult(ok=True, info=[f"null renderer: lint skipped for {project_dir}"])

    def render(
        self,
        project_dir: str | Path,
        out_path: str | Path | None = None,
        *,
        fps: int | None = None,
        quality: str = "looks",
        timeout: float = 1200.0,
        run_lint: bool = True,
        workers: int | None = None,
    ) -> RenderResult:
        return RenderResult(ok=False, error="null renderer produces no output")

    def render_composed(
        self,
        compose_result: Any,
        *,
        out_path: str | Path | None = None,
        quality: str = "looks",
    ) -> RenderResult:
        return RenderResult(ok=False, error="null renderer produces no output")


_REGISTRY: dict[str, type[Renderer]] = {
    "hyperframes": HyperFramesRenderer,
    "null": NullRenderer,
}


def register_renderer(name: str, renderer_cls: type[Renderer]) -> None:
    """Register a renderer implementation under ``name`` (lower-cased)."""
    _REGISTRY[name.strip().lower()] = renderer_cls


def get_renderer(name: str = "hyperframes") -> Renderer:
    """Build a renderer by name; unknown names raise ``KeyError``."""
    key = (name or "hyperframes").strip().lower()
    try:
        return _REGISTRY[key]()
    except KeyError:
        known = ", ".join(sorted(_REGISTRY))
        raise KeyError(f"unknown renderer '{name}'; known renderers: {known}") from None


__all__ = [
    "HyperFramesRenderer",
    "LintResult",
    "NullRenderer",
    "RenderResult",
    "Renderer",
    "get_renderer",
    "register_renderer",
]
