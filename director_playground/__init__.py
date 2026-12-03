"""Sandboxed director playground for authoring HyperFrames compositions.

The package is deliberately independent of the product and the edit engine:
stdlib only, its own workspace, and no database or router imports.  Use it from
the command line::

    python -m director_playground new my_title
    python -m director_playground lint my_title
    python -m director_playground preview my_title --at 0.5,2,4
    python -m director_playground render my_title --end 3
    python -m director_playground validate my_title --runtime

Or call the functions directly:

    from director_playground import create_project, validate_project, Workspace
"""

from __future__ import annotations

from .errors import PlaygroundError
from .hyperframes import (
    DEFAULT_VERSION,
    CheckResult,
    LintResult,
    RenderResult,
    SnapshotResult,
    check,
    cli_command,
    cli_description,
    lint,
    render,
    snapshot,
    timeline,
)
from .validate import Finding, ValidationResult, validate_project
from .workspace import (
    DEFAULT_WORKSPACE,
    ProjectRef,
    Workspace,
    create_project,
    resolve_project,
    slugify,
    stage_project,
)

__version__ = "0.1.0"

__all__ = [
    "CheckResult",
    "DEFAULT_VERSION",
    "DEFAULT_WORKSPACE",
    "Finding",
    "LintResult",
    "PlaygroundError",
    "ProjectRef",
    "RenderResult",
    "SnapshotResult",
    "ValidationResult",
    "Workspace",
    "__version__",
    "check",
    "cli_command",
    "cli_description",
    "create_project",
    "lint",
    "render",
    "resolve_project",
    "slugify",
    "snapshot",
    "stage_project",
    "timeline",
    "validate_project",
]
