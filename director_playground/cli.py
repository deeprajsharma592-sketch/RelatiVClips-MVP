"""CLI entry point: ``python -m director_playground``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from . import __version__, hyperframes
from .errors import PlaygroundError
from .validate import ValidationResult, validate_project
from .workspace import (
    DEFAULT_TEMPLATE,
    Workspace,
    create_project,
    resolve_project,
    slugify,
    stage_project,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m director_playground",
        description=(
            "Author arbitrary HyperFrames HTML/CSS/SVG/GSAP compositions in an "
            "isolated workspace, then lint, preview and render them."
        ),
    )
    parser.add_argument(
        "--workspace",
        default=None,
        help=(
            "workspace root (default: $DIRECTOR_PLAYGROUND_HOME or "
            "temp/director_playground)"
        ),
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    new = sub.add_parser("new", help="scaffold a project inside the workspace")
    new.add_argument("name", help="project name (letters, digits, '.', '_' or '-')")
    new.add_argument(
        "--template",
        default=DEFAULT_TEMPLATE,
        choices=["relativ_title", "sample", "title", "relativ", "blank"],
        help="starting composition (default: relativ_title)",
    )
    new.add_argument("--force", action="store_true", help="replace an existing project")
    new.add_argument("--json", action="store_true", dest="as_json")

    lint = sub.add_parser("lint", help="run the pinned `hyperframes lint --json`")
    lint.add_argument("project", help="project path or workspace project name")
    lint.add_argument("--entry", default=None, help="entry HTML relative to the project")
    lint.add_argument("--strict", action="store_true", help="treat warnings as failure")
    lint.add_argument("--timeout", type=float, default=180.0)
    lint.add_argument("--json", action="store_true", dest="as_json")

    preview = sub.add_parser(
        "preview", help="capture PNG preview frames with `hyperframes snapshot`"
    )
    preview.add_argument("project", help="project path or workspace project name")
    preview.add_argument("--entry", default=None, help="entry HTML relative to the project")
    preview.add_argument(
        "--at",
        default=None,
        help="comma-separated timestamps in seconds, e.g. 0.5,2,4 (overrides --frames)",
    )
    preview.add_argument("--frames", type=int, default=None, help="evenly spaced frames (default 5)")
    preview.add_argument("--composition", default=None, help="data-composition-id to sample")
    preview.add_argument(
        "--out", default=None, help="output directory inside the workspace"
    )
    preview.add_argument("--no-end", action="store_true", help="do not add an end-of-timeline frame")
    preview.add_argument("--timeout", type=float, default=240.0)
    preview.add_argument("--json", action="store_true", dest="as_json")

    render = sub.add_parser("render", help="render a preview MP4 with `hyperframes render`")
    render.add_argument("project", help="project path or workspace project name")
    render.add_argument("--entry", default=None, help="entry HTML relative to the project")
    render.add_argument("--out", default=None, help="output file inside the workspace")
    render.add_argument("--start", type=float, default=None, help="start second")
    render.add_argument("--end", type=float, default=None, help="end second (short preview)")
    render.add_argument("--fps", type=int, default=30)
    render.add_argument(
        "--quality",
        default="draft",
        choices=["draft", "looks", "delivery", "standard", "high"],
    )
    render.add_argument(
        "--format",
        default="mp4",
        choices=["mp4", "webm", "mov", "gif"],
    )
    render.add_argument("--workers", type=int, default=1)
    render.add_argument("--skip-lint", action="store_true", help="skip the lint preflight")
    render.add_argument("--timeout", type=float, default=1200.0)
    render.add_argument("--json", action="store_true", dest="as_json")

    validate = sub.add_parser(
        "validate",
        help="validate media, clips, timeline and GSAP (static, or --runtime)",
    )
    validate.add_argument("project", help="project path or workspace project name")
    validate.add_argument("--entry", default=None, help="entry HTML relative to the project")
    validate.add_argument(
        "--runtime",
        action="store_true",
        help="also run HyperFrames check + timeline in headless Chrome",
    )
    validate.add_argument(
        "--offline",
        action="store_true",
        help="treat external http(s) references as errors",
    )
    validate.add_argument(
        "--no-probe-media",
        action="store_true",
        help="skip ffprobe on local video/audio files",
    )
    validate.add_argument("--timeout", type=float, default=300.0)
    validate.add_argument("--json", action="store_true", dest="as_json")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    workspace = Workspace.resolve(args.workspace)
    try:
        return _dispatch(args, workspace)
    except (PlaygroundError, ValueError) as exc:
        if getattr(args, "as_json", False):
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 2


def _dispatch(args: argparse.Namespace, workspace: Workspace) -> int:
    if args.command == "new":
        return _new(args, workspace)
    if args.command == "lint":
        return _lint(args, workspace)
    if args.command == "preview":
        return _preview(args, workspace)
    if args.command == "render":
        return _render(args, workspace)
    if args.command == "validate":
        return _validate(args, workspace)
    raise PlaygroundError(f"unknown command: {args.command}")


def _new(args: argparse.Namespace, workspace: Workspace) -> int:
    ref = create_project(
        workspace, args.name, template=args.template, force=args.force
    )
    payload = {"ok": True, "template": args.template, **ref.to_dict()}
    if args.as_json:
        _print_json(payload)
    else:
        print(f"created {ref.directory}")
        print(f"  entry: {ref.entry}")
        print(
            f"  next:  python -m director_playground lint {args.name} && "
            f"python -m director_playground preview {args.name}"
        )
    return 0


def _lint(args: argparse.Namespace, workspace: Workspace) -> int:
    ref = resolve_project(args.project, workspace=workspace, entry=args.entry)
    result = hyperframes.lint(ref.directory, timeout=args.timeout)
    ok = result.ok and not (args.strict and result.warnings)
    payload = {
        "ok": ok,
        "project": str(ref.directory),
        "entry": str(ref.entry),
        "errors": result.errors,
        "warnings": result.warnings,
        "info": result.info,
        "findings": result.findings,
        "command": result.command,
        "error": result.error,
        "seconds": round(result.seconds, 3),
    }
    if args.as_json:
        _print_json(payload)
    else:
        state = "OK" if ok else "FAIL"
        print(f"{state}  lint {ref.entry}")
        _print_lines("error", result.errors)
        _print_lines("warning", result.warnings)
        if args.strict and result.warnings:
            print("  strict: warnings are failures")
        if result.error and not result.errors:
            print(f"  {result.error}")
    return 0 if ok else 1


def _preview(args: argparse.Namespace, workspace: Workspace) -> int:
    ref = resolve_project(args.project, workspace=workspace, entry=args.entry)
    if ref.entry.resolve() != (ref.directory / "index.html").resolve():
        raise PlaygroundError(
            "preview capture needs index.html as the project entry; "
            "use `render --entry` for a sub-composition, or validate/lint the "
            "entry directly"
        )
    staged = stage_project(ref, workspace)
    if args.at is not None and args.frames is not None:
        raise PlaygroundError("use either --at or --frames, not both")
    at: list[float] | None = None
    if args.at:
        try:
            at = [float(part.strip()) for part in args.at.split(",") if part.strip()]
        except ValueError as exc:
            raise PlaygroundError(f"--at must be comma-separated seconds: {exc}") from exc
        if not at:
            raise PlaygroundError("--at contained no timestamps")
    frames = None if at else (args.frames if args.frames is not None else 5)
    if frames is not None and frames <= 0:
        raise PlaygroundError("--frames must be positive")

    out_dir = _output_dir(workspace, args.out, ref.name, default_name="frames")
    result = hyperframes.snapshot(
        staged.directory,
        out_dir,
        at=at,
        frames=frames,
        timeout=args.timeout,
        include_end=not args.no_end,
        composition=args.composition,
    )
    payload = {
        "ok": result.ok,
        "project": str(ref.directory),
        "staged_project": str(staged.directory),
        **result.to_dict(),
    }
    if args.as_json:
        _print_json(payload)
    else:
        state = "OK" if result.ok else "FAIL"
        print(f"{state}  preview {len(result.frames)} frame(s) -> {result.output_dir}")
        for frame in result.frames:
            print(f"  {frame.get('path')}")
        if result.error and not result.ok:
            print(f"  {result.error}")
    return 0 if result.ok else 1


def _render(args: argparse.Namespace, workspace: Workspace) -> int:
    ref = resolve_project(args.project, workspace=workspace, entry=args.entry)
    staged = stage_project(ref, workspace)
    if args.end is not None and args.start is not None and args.end <= args.start:
        raise PlaygroundError("--end must be after --start")
    if args.start is not None and args.start < 0:
        raise PlaygroundError("--start cannot be negative")
    if args.fps <= 0 or args.fps > 240:
        raise PlaygroundError("--fps must be between 1 and 240")

    suffix = {
        "mp4": ".mp4",
        "webm": ".webm",
        "mov": ".mov",
        "gif": ".gif",
    }[args.format]
    if args.out:
        output = workspace.safe_path(args.out, label="--out")
        if args.format in {"mp4", "webm", "mov", "gif"} and output.suffix.lower() != suffix:
            raise PlaygroundError(f"--out for --format {args.format} must end in {suffix}")
    else:
        output = workspace.outputs / slugify(ref.name) / f"{slugify(ref.name)}{suffix}"
    if output.exists() and output.is_dir():
        raise PlaygroundError(f"--out is a directory: {output}")

    result = hyperframes.render(
        staged.directory,
        output,
        start=args.start,
        end=args.end,
        fps=args.fps,
        quality=args.quality,
        output_format=args.format,
        workers=args.workers,
        timeout=args.timeout,
        run_lint=not args.skip_lint,
        composition=_composition_file(ref),
    )
    payload = {
        "ok": result.ok,
        "project": str(ref.directory),
        "staged_project": str(staged.directory),
        **result.to_dict(),
    }
    if args.as_json:
        _print_json(payload)
    else:
        state = "OK" if result.ok else "FAIL"
        if result.ok:
            print(
                f"{state}  render {result.output_path} "
                f"({_size(result.bytes)}, {result.duration_s:g}s, {result.seconds:.1f}s wall)"
            )
        else:
            print(f"{state}  render {result.output_path}")
            _print_lines("lint error", result.lint_errors)
            print(f"  {result.error}")
        _print_lines("lint warning", result.lint_warnings)
    return 0 if result.ok else 1


def _validate(args: argparse.Namespace, workspace: Workspace) -> int:
    result = validate_project(
        args.project,
        entry=args.entry,
        workspace=workspace,
        runtime=args.runtime,
        offline=args.offline,
        probe_media=not args.no_probe_media,
        timeout=args.timeout,
    )
    if args.as_json:
        _print_json(result.to_dict())
    else:
        _print_validation(result)
    return 0 if result.ok else 1


def _composition_file(ref: Any) -> str | None:
    if ref.entry.resolve() == (ref.directory / "index.html").resolve():
        return None
    return ref.entry_relative.as_posix()


def _print_validation(result: ValidationResult) -> None:
    state = "OK" if result.ok else "FAIL"
    comp = result.composition or {}
    duration = comp.get("duration")
    size = ""
    if comp.get("width") and comp.get("height"):
        size = f" {comp['width']}x{comp['height']}"
    seconds = f" {duration:g}s" if duration else ""
    timeline = result.timeline or {}
    print(f"{state}  validate {result.entry}")
    print(
        f"  composition={comp.get('id')}{seconds}{size} "
        f"clips={len(result.clips)} media={len(result.media)} "
        f"gsap={'yes' if timeline.get('gsap') else 'no'} "
        f"timeline={','.join(timeline.get('registered_ids') or []) or 'none'}"
    )
    if result.runtime:
        if result.runtime.get("skipped"):
            print(f"  runtime: {result.runtime.get('reason')}")
        else:
            print(f"  runtime: {'ok' if result.runtime.get('ok') else 'failed'}")
    for finding in result.findings:
        if finding.severity == "info":
            continue
        where = f" line {finding.line}" if finding.line else ""
        print(f"  {finding.severity:7s} [{finding.code}]{where}: {finding.message}")


def _output_dir(
    workspace: Workspace, value: str | None, project_name: str, *, default_name: str
) -> Path:
    if value:
        path = workspace.safe_path(value, label="--out")
    else:
        path = workspace.outputs / slugify(project_name) / default_name
    if path.exists() and path.is_file():
        raise PlaygroundError(f"--out must be a directory: {path}")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, indent=2, sort_keys=False, default=str))


def _print_lines(label: str, lines: Sequence[str]) -> None:
    for line in lines:
        print(f"  {label}: {line}")


def _size(count: int) -> str:
    value = float(count)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{count} B"


if __name__ == "__main__":
    raise SystemExit(main())
