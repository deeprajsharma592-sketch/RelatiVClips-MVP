"""Sandboxed workspace, project discovery and scaffolding.

Everything the playground writes lives under one workspace root (by default
``temp/director_playground``).  Commands that render stage a throwaway copy of a
project under ``runs/`` so HyperFrames' own ``.hyperframes/`` state never lands
in a source directory and never reaches the product's database or routers.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from .errors import PlaygroundError

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent
EXAMPLES_DIR = PACKAGE_DIR / "examples"
TEMPLATES_DIR = PACKAGE_DIR / "templates"

DEFAULT_WORKSPACE = REPO_ROOT / "temp" / "director_playground"
WORKSPACE_ENV = "DIRECTOR_PLAYGROUND_HOME"

DEFAULT_TEMPLATE = "relativ_title"
_TEMPLATES = {
    "sample": "relativ_title",
    "title": "relativ_title",
    "relativ": "relativ_title",
    "relativ_title": "relativ_title",
    "blank": "blank",
}
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_TOKEN_RE = re.compile(r"\{\{(NAME|TITLE|SLUG)\}\}")
_TEXT_SUFFIXES = {".html", ".htm", ".json", ".md", ".css", ".js", ".mjs", ".txt"}
_IGNORE = shutil.ignore_patterns(
    ".git",
    "node_modules",
    ".hyperframes",
    ".playground",
    "__pycache__",
    "*.pyc",
    "renders",
    "outputs",
)


def slugify(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").lower()
    return slug or "untitled"


def human_title(value: str) -> str:
    return re.sub(r"[_-]+", " ", value).strip().title() or "Untitled"


@dataclass(frozen=True)
class Workspace:
    """A single directory that owns every playground write."""

    root: Path

    @classmethod
    def resolve(cls, root: str | Path | None = None) -> "Workspace":
        raw = str(root) if root else (os.environ.get(WORKSPACE_ENV) or DEFAULT_WORKSPACE)
        return cls(Path(raw).expanduser().resolve())

    def ensure(self) -> "Workspace":
        for name in ("projects", "runs", "outputs"):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        return self

    @property
    def projects(self) -> Path:
        return self.root / "projects"

    @property
    def runs(self) -> Path:
        return self.root / "runs"

    @property
    def outputs(self) -> Path:
        return self.root / "outputs"

    def project(self, name: str, *, must_exist: bool = True) -> Path:
        """Resolve a bare project name under ``projects/``.

        Names are deliberately narrow: no separators, no ``..``, no absolute
        paths.  Use :meth:`resolve_project` for an explicit path.
        """
        if not _NAME_RE.match(name):
            raise PlaygroundError(
                f"invalid project name {name!r}: use letters, digits, '.', '_' or '-'"
            )
        path = (self.projects / name).resolve()
        if not path.is_relative_to(self.projects.resolve()):
            raise PlaygroundError(f"project name escapes the workspace: {name!r}")
        if must_exist and not path.is_dir():
            raise PlaygroundError(f"project not found: {path}")
        return path

    def safe_path(self, value: str | Path, *, label: str = "path", base: Path | None = None) -> Path:
        """Resolve *value* and refuse anything outside the workspace base.

        Relative values are interpreted from *base* (the workspace root by
        default).  Symlinks are resolved first, so a link pointing outside is
        rejected too.
        """
        base = (base or self.root).resolve()
        candidate = Path(value).expanduser()
        if not candidate.is_absolute():
            candidate = base / candidate
        resolved = candidate.resolve()
        if resolved != base and not resolved.is_relative_to(base):
            raise PlaygroundError(f"{label} must stay inside {base}: {resolved}")
        return resolved


@dataclass(frozen=True)
class ProjectRef:
    """A composition project: a directory plus the entry HTML to render."""

    directory: Path
    entry: Path

    @property
    def name(self) -> str:
        return self.directory.name

    @property
    def entry_relative(self) -> Path:
        try:
            return self.entry.relative_to(self.directory)
        except ValueError:
            return Path(self.entry.name)

    def to_dict(self) -> dict[str, str]:
        return {
            "project": str(self.directory),
            "entry": str(self.entry),
            "name": self.name,
        }


def resolve_entry(project: str | Path, entry: str | None = None) -> ProjectRef:
    """Find the composition HTML for a project directory (or an HTML file)."""
    raw = Path(project).expanduser()
    if raw.is_file():
        if raw.suffix.lower() not in {".html", ".htm"}:
            raise PlaygroundError(f"entry must be an .html file: {raw}")
        return ProjectRef(raw.resolve().parent, raw.resolve())

    directory = raw.resolve()
    if not directory.is_dir():
        raise PlaygroundError(f"project directory not found: {directory}")

    if entry:
        candidate = directory / entry
        if not candidate.is_file():
            raise PlaygroundError(f"entry HTML not found: {candidate}")
        resolved = candidate.resolve()
        if not resolved.is_relative_to(directory):
            raise PlaygroundError(f"entry escapes the project: {candidate}")
        return ProjectRef(directory, resolved)

    index = directory / "index.html"
    if index.is_file():
        return ProjectRef(directory, index.resolve())

    compositions = sorted((directory / "compositions").glob("*.html"))
    if len(compositions) == 1:
        return ProjectRef(directory, compositions[0].resolve())
    if len(compositions) > 1:
        names = ", ".join(path.name for path in compositions)
        raise PlaygroundError(
            f"{directory} has several compositions ({names}); pass --entry"
        )
    raise PlaygroundError(
        f"no index.html or single compositions/*.html found in {directory}"
    )


def resolve_project(
    value: str | Path,
    *,
    workspace: Workspace | None = None,
    entry: str | None = None,
) -> ProjectRef:
    """Resolve a path or a bare project name inside the workspace."""
    raw = Path(value).expanduser()
    if raw.exists():
        return resolve_entry(raw, entry)

    ws = (workspace or Workspace.resolve()).ensure()
    named = ws.projects / str(value)
    if _NAME_RE.match(str(value)) and named.is_dir():
        return resolve_entry(named, entry)

    raise PlaygroundError(
        f"project not found: {value} (looked at {raw} and {named}; "
        "create one with `python -m director_playground new <name>`)"
    )


def create_project(
    workspace: Workspace,
    name: str,
    *,
    template: str = DEFAULT_TEMPLATE,
    force: bool = False,
) -> ProjectRef:
    """Scaffold a project inside ``workspace/projects/<name>``."""
    ws = workspace.ensure()
    if not _NAME_RE.match(name):
        raise PlaygroundError(
            f"invalid project name {name!r}: use letters, digits, '.', '_' or '-'"
        )
    template_name = _TEMPLATES.get(template)
    if template_name is None:
        raise PlaygroundError(
            f"unknown template {template!r}; choose one of {', '.join(sorted(_TEMPLATES))}"
        )

    source = (
        EXAMPLES_DIR / template_name
        if template_name != "blank"
        else TEMPLATES_DIR / template_name
    )
    if not (source / "index.html").is_file():
        raise PlaygroundError(f"template is incomplete (no index.html): {source}")

    destination = ws.project(name, must_exist=False)
    if destination.exists():
        if not force:
            raise PlaygroundError(
                f"project already exists: {destination} (pass --force to replace it)"
            )
        shutil.rmtree(destination)

    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination, ignore=_IGNORE)
    _replace_tokens(destination, name)

    (destination / ".playground.json").write_text(
        _json({"name": name, "template": template_name, "tool": "director_playground"}),
        encoding="utf-8",
    )
    return resolve_entry(destination)


def stage_project(ref: ProjectRef, workspace: Workspace) -> ProjectRef:
    """Copy a project into ``workspace/runs`` for a write-mode command.

    Staging is intentionally unconditional for preview, render and runtime
    validation: the source tree is never mutated, and HyperFrames' artifacts
    stay inside the workspace.
    """
    ws = workspace.ensure()
    digest = hashlib.sha1(str(ref.directory).encode("utf-8")).hexdigest()[:8]
    destination = ws.runs / f"{slugify(ref.name)}-{digest}"
    if destination.exists():
        shutil.rmtree(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ref.directory, destination, ignore=_IGNORE)
    entry = destination / ref.entry_relative
    if not entry.is_file():
        raise PlaygroundError(f"staged project is missing its entry HTML: {entry}")
    return ProjectRef(destination.resolve(), entry.resolve())


def _replace_tokens(directory: Path, name: str) -> None:
    values = {"NAME": slugify(name), "SLUG": slugify(name), "TITLE": human_title(name)}
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in _TEXT_SUFFIXES:
            continue
        # Never rewrite a vendored library; only authored template text.
        if path.name.endswith(".min.js"):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        replaced = _TOKEN_RE.sub(lambda match: values[match.group(1)], text)
        if replaced != text:
            path.write_text(replaced, encoding="utf-8")


def _json(value: object) -> str:
    import json

    return json.dumps(value, indent=2, sort_keys=True) + "\n"
