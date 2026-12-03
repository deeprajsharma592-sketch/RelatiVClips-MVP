"""Smoke tests for the isolated director playground.

The default suite stays offline and fast: the sample is statically validated, a
fake HyperFrames CLI proves the lint/snapshot/render/check/timeline command
contracts, and one real pinned ``npx`` lint pass checks the sample against the
actual CLI.  Real snapshot/render integration is opt-in with PLAYGROUND_LIVE=1.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
from pathlib import Path

import pytest

from director_playground import (
    PlaygroundError,
    Workspace,
    create_project,
    render,
    snapshot,
    stage_project,
    validate_project,
)
from director_playground import hyperframes
from director_playground.cli import main as cli_main
from director_playground.hyperframes import CLI_ENV

EXAMPLE = Path(__file__).resolve().parents[2] / "director_playground" / "examples" / "relativ_title"


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path / "playground").ensure()


@pytest.fixture
def fake_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    script = tmp_path / "fake_hyperframes.py"
    script.write_text(_FAKE_CLI, encoding="utf-8")
    log = tmp_path / "fake-hyperframes.log"
    monkeypatch.setenv("FAKE_HF_LOG", str(log))
    monkeypatch.setenv(CLI_ENV, shlex.join([sys.executable, str(script)]))
    return log


def test_sample_validates_statically() -> None:
    result = validate_project(EXAMPLE, probe_media=False)

    assert result.ok, result.errors
    assert result.composition is not None
    assert result.composition["id"] == "main"
    assert result.composition["duration"] == 6.0
    assert result.composition["width"] == 1080
    assert result.composition["height"] == 1920
    assert len(result.clips) == 3
    assert result.media == []
    assert result.timeline["gsap"] is True
    assert result.timeline["timeline"] is True
    assert result.timeline["paused"] is True
    assert result.timeline["registered_ids"] == ["main"]
    assert result.timeline["syntax_ok"] is True
    assert [item for item in result.findings if item.severity == "error"] == []


def test_scaffold_replaces_tokens_and_refuses_escapes(workspace: Workspace) -> None:
    ref = create_project(workspace, "demo_title")

    assert ref.directory == workspace.projects / "demo_title"
    assert ref.entry == ref.directory / "index.html"
    html = ref.entry.read_text(encoding="utf-8")
    assert "demo_title" not in html  # title token is humanised
    assert "Demo Title" in html
    assert "{{" not in html
    assert (ref.directory / "assets" / "vendor" / "gsap.min.js").is_file()
    assert json.loads((ref.directory / "meta.json").read_text())["id"] == "demo-title"

    with pytest.raises(PlaygroundError):
        create_project(workspace, "../escape")
    with pytest.raises(PlaygroundError):
        create_project(workspace, "demo_title")  # exists, no --force
    with pytest.raises(PlaygroundError):
        workspace.safe_path("../outside.mp4", label="--out")

    replaced = create_project(workspace, "demo_title", force=True)
    assert replaced.entry.is_file()


def test_broken_composition_reports_media_timeline_and_gsap(tmp_path: Path) -> None:
    project = tmp_path / "broken"
    project.mkdir()
    (project / "index.html").write_text(
        """<!doctype html>
<html><head><title>Broken</title></head>
<body>
  <div id="stage" data-composition-id="main" data-start="0"
       data-duration="4" data-width="1080" data-height="1920">
    <video id="bad" src="assets/missing.mp4" data-start="3" data-duration="2"></video>
  </div>
  <script>
    const tl = gsap.timeline();
    tl.to("#nope", { duration: NaN });
    const broken = ;
  </script>
</body></html>
""",
        encoding="utf-8",
    )

    result = validate_project(project, probe_media=False)
    codes = {item.code for item in result.findings}

    assert result.ok is False
    assert "asset_missing" in codes
    assert "javascript_syntax" in codes
    assert "gsap_not_loaded" in codes
    assert "gsap_nonfinite_duration" in codes
    assert "gsap_target_missing" in codes
    assert "timeline_not_paused" in codes
    assert "timeline_not_registered" in codes
    assert "clip_missing_class" in codes
    assert "clip_overruns_composition" in codes


def test_fake_cli_lint_preview_render_and_runtime(
    workspace: Workspace, fake_cli: Path
) -> None:
    ref = create_project(workspace, "fake_run")
    staged = stage_project(ref, workspace)

    linted = hyperframes.lint(staged.directory)
    assert linted.ok, linted.errors
    assert linted.warnings
    assert linted.command[0] == sys.executable
    assert "lint" in linted.command

    frames_dir = workspace.outputs / "fake_run" / "frames"
    preview = snapshot(staged.directory, frames_dir, at=[0.5, 2.0])
    assert preview.ok, preview.error
    assert len(preview.frames) == 2
    assert all(Path(frame["path"]).is_file() for frame in preview.frames)
    assert all(Path(frame["path"]).is_relative_to(workspace.root) for frame in preview.frames)

    output = workspace.outputs / "fake_run" / "preview.mp4"
    rendered = render(
        staged.directory,
        output,
        start=0,
        end=1.5,
        fps=30,
        quality="draft",
        run_lint=True,
        timeout=60,
    )
    assert rendered.ok, rendered.error
    assert rendered.bytes > 0
    assert output.is_file()
    assert output.is_relative_to(workspace.root)

    runtime = validate_project(ref.directory, workspace=workspace, runtime=True)
    assert runtime.ok, runtime.errors
    assert runtime.runtime is not None
    assert runtime.runtime["ok"] is True
    assert not [item for item in runtime.findings if item.severity == "error"]

    logged = [
        json.loads(line)
        for line in fake_cli.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    verbs = [entry[0] for entry in logged]
    assert verbs.count("lint") >= 2  # explicit lint + render preflight
    assert "snapshot" in verbs
    assert "render" in verbs
    assert "check" in verbs
    assert "timeline" in verbs


def test_real_pinned_lint_on_sample() -> None:
    if shutil.which("npx") is None:
        pytest.skip("npx is not installed")

    result = hyperframes.lint(EXAMPLE, timeout=180)
    if not result.ok:
        bootstrap_markers = (
            "npm error",
            "ENOTFOUND",
            "EAI_AGAIN",
            "ECONN",
            "ETIMEDOUT",
            "timed out",
            "produced no JSON",
            "HyperFrames CLI not found",
            "could not start HyperFrames CLI",
        )
        if any(marker.lower() in result.error.lower() for marker in bootstrap_markers):
            pytest.skip(f"HyperFrames CLI unavailable: {result.error[:200]}")

    assert result.ok, result.errors
    assert result.errors == []
    assert result.warnings == []
    assert result.command[:3] == ["npx", "-y", "hyperframes@0.9.104"]
    assert "lint" in result.command


def test_preview_requires_index_entry(tmp_path: Path) -> None:
    project = tmp_path / "sub"
    (project / "compositions").mkdir(parents=True)
    (project / "compositions" / "intro.html").write_text(
        "<!doctype html><html><body>intro</body></html>", encoding="utf-8"
    )

    code = cli_main(
        [
            "--workspace",
            str(tmp_path / "workspace"),
            "preview",
            str(project),
            "--entry",
            "compositions/intro.html",
        ]
    )
    assert code == 2


def test_package_does_not_import_product_code() -> None:
    package = Path(hyperframes.__file__).resolve().parent
    forbidden = ("backend", "engine_config", "schemas.db", "schemas.models")
    for path in sorted(package.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        for line in source.splitlines():
            stripped = line.strip()
            if not (stripped.startswith("import ") or stripped.startswith("from ")):
                continue
            assert not any(name in stripped for name in forbidden), f"{path}: {stripped}"


@pytest.mark.slow
def test_real_snapshot_and_short_render_opt_in(workspace: Workspace) -> None:
    if os.environ.get("PLAYGROUND_LIVE") != "1":
        pytest.skip("set PLAYGROUND_LIVE=1 to run real HyperFrames preview/render")

    ref = create_project(workspace, "live_preview", force=True)
    staged = stage_project(ref, workspace)
    frames = snapshot(
        staged.directory,
        workspace.outputs / "live_preview" / "frames",
        at=[0.5, 2.0],
        include_end=False,
    )
    assert frames.ok, frames.error
    assert len(frames.frames) == 2

    output = workspace.outputs / "live_preview" / "preview.mp4"
    rendered = render(
        staged.directory,
        output,
        start=0,
        end=1.0,
        fps=30,
        quality="draft",
        run_lint=False,
        timeout=600,
    )
    assert rendered.ok, rendered.error
    assert rendered.bytes > 0
    assert rendered.duration_s > 0


_FAKE_CLI = '''\
import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
log = Path(os.environ["FAKE_HF_LOG"])
with log.open("a", encoding="utf-8") as handle:
    handle.write(json.dumps(args) + "\\n")

verb = args[0] if args else ""
if verb == "lint":
    print(json.dumps({
        "ok": True,
        "errorCount": 0,
        "warningCount": 1,
        "infoCount": 0,
        "findings": [{
            "severity": "warning",
            "code": "fake_warning",
            "message": "fake warning for the smoke test",
            "file": "index.html",
            "line": 1,
        }],
    }))
elif verb == "snapshot":
    output = Path(args[args.index("--output") + 1])
    output.mkdir(parents=True, exist_ok=True)
    if "--at" in args:
        times = [float(value) for value in args[args.index("--at") + 1].split(",")]
    else:
        count = int(args[args.index("--frames") + 1]) if "--frames" in args else 3
        times = [round(6.0 * index / count, 3) for index in range(count)]
    frames = []
    for index, seconds in enumerate(times):
        path = output / f"frame-{index:02d}.png"
        path.write_bytes(b"\\x89PNG\\r\\n\\x1a\\nfake")
        frames.append({"path": str(path), "time": seconds})
    print(json.dumps({"ok": True, "outputDir": str(output), "frames": frames, "contactSheets": []}))
elif verb == "render":
    output = Path(args[args.index("--output") + 1])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"\\x00\\x00\\x00\\x18ftypmp42fake-video")
    print(json.dumps({"ok": True}))
elif verb == "check":
    print(json.dumps({
        "ok": True,
        "browserSkipped": False,
        "lint": {"ok": True, "errorCount": 0, "warningCount": 0, "findings": []},
        "runtime": {"ok": True, "errorCount": 0, "warningCount": 0, "findings": []},
        "layout": {"ok": True, "errorCount": 0, "warningCount": 0, "findings": []},
    }))
elif verb == "timeline":
    print(json.dumps({
        "timeline": {
            "duration": 6,
            "tracks": [{
                "kind": "graphics",
                "rows": [{"id": "orbit", "start": 0, "end": 6, "absStart": 0, "absEnd": 6}],
            }],
        }
    }))
else:
    print(json.dumps({"ok": True}))
'''
