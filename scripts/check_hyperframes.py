#!/usr/bin/env python3
"""Diagnose the Hyperframes render path on a local/server checkout.

Usage:

    cd ~/relativ\\ server
    ./venv/bin/python scripts/check_hyperframes.py
    ./venv/bin/python scripts/check_hyperframes.py --render-smoke

Checks the env flag, the pinned CLI, Node, the browser, local modules/assets,
and (with ``--render-smoke``) renders a 2 s synthetic composition end to end.
Exit 0 means the product Hyperframes path should work.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def load_env(path: Path = ROOT / ".env") -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


def run(command: list[str], timeout: float = 60.0) -> dict:
    started = time.perf_counter()
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        return {
            "command": command,
            "ok": proc.returncode == 0,
            "code": proc.returncode,
            "seconds": round(time.perf_counter() - started, 2),
            "stdout": (proc.stdout or "").strip()[-800:],
            "stderr": (proc.stderr or "").strip()[-800:],
        }
    except FileNotFoundError as exc:
        return {"command": command, "ok": False, "code": None, "seconds": 0, "stdout": "", "stderr": str(exc)}
    except subprocess.TimeoutExpired:
        return {"command": command, "ok": False, "code": None, "seconds": timeout, "stdout": "", "stderr": f"timed out after {timeout}s"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--render-smoke", action="store_true", help="render a 2 s synthetic composition")
    args = parser.parse_args()
    load_env()

    import engine_config

    settings = engine_config.settings()
    cli = list(settings.hyperframes_cli)
    version = os.environ.get("EDIT_HYPERFRAMES_VERSION", "0.9.104")
    enabled = os.environ.get("HYPERFRAMES_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}

    report: dict = {
        "repo": str(ROOT),
        "hyperframes_enabled": enabled,
        "pinned_version": version,
        "cli": cli,
        "node": shutil.which("node"),
        "npx": shutil.which("npx"),
        "checks": [],
    }

    report["checks"].append({"name": "node_version", **run(["node", "-v"], 15)})
    report["checks"].append({"name": "npx_version", **run(["npx", "--version"], 30)})
    report["checks"].append({"name": "hyperframes_version", **run([*cli, "--version"], 90)})
    report["checks"].append({"name": "hyperframes_browser", **run([*cli, "browser", "path"], 90)})

    modules = {}
    for name in ("composer", "blocks", "editor", "schemas"):
        try:
            __import__(name)
            modules[name] = "ok"
        except Exception as exc:  # noqa: BLE001
            modules[name] = f"{type(exc).__name__}: {exc}"
    report["modules"] = modules

    assets = {
        "templates/hormozi/style.json": (ROOT / "templates" / "hormozi" / "style.json").is_file(),
        "backend/assets/fonts": (ROOT / "backend" / "assets" / "fonts").is_dir(),
        "hyperframes/node_modules/hyperframes": (ROOT / "hyperframes" / "node_modules" / "hyperframes").is_dir(),
        "local gsap": (ROOT / "hyperframes" / "node_modules" / "gsap" / "dist" / "gsap.min.js").is_file(),
    }
    report["assets"] = assets

    failures = []
    for check in report["checks"]:
        if not check["ok"]:
            failures.append(check["name"])
    failures += [f"module:{name}" for name, state in modules.items() if state != "ok"]
    failures += [f"asset:{name}" for name, present in assets.items() if not present]
    if not enabled:
        failures.append("HYPERFRAMES_ENABLED is off")

    if args.render_smoke:
        try:
            from composer.edit_document import build_edit_project
            from composer.render import render
            from composer.style import load_style

            doc = {
                "clip_id": "hf_smoke",
                "fps": 30,
                "size": [1080, 1920],
                "duration": 2.0,
                "source": {"path": "", "sha256": "0" * 64},
                "layout_segments": [{"t0": 0.0, "t1": 2.0, "type": "blur_fit", "crops": []}],
                "captions": [{
                    "t0": 0.1, "t1": 1.8,
                    "words": [{"w": "hyperframes", "t0": 0.1, "t1": 0.8}, {"w": "works", "t0": 0.8, "t1": 1.4}],
                    "emphasis": [1], "anim": "pop",
                }],
                "fx": [{"t": 0.1, "type": "shake", "intensity": 0.5, "dur": 0.4, "seed": 3}],
                "sfx": [],
                "meta": {"schema_version": "1.0.0"},
            }
            work = Path(tempfile.mkdtemp(prefix="hf_smoke_"))
            built = build_edit_project(doc, load_style("hormozi"), None, out_dir=work / "project", fps=30, duration_s=2.0)
            if not built.ok:
                raise RuntimeError("; ".join(built.errors))
            out = work / "smoke.mp4"
            rendered = render(built.project_dir, out, workers=1)
            report["render_smoke"] = {
                "ok": rendered.ok and out.is_file() and out.stat().st_size > 1024,
                "seconds": round(rendered.render_seconds, 2),
                "error": rendered.error,
                "mp4": str(out),
                "size": out.stat().st_size if out.is_file() else 0,
            }
            if not report["render_smoke"]["ok"]:
                failures.append("render_smoke")
        except Exception as exc:  # noqa: BLE001
            report["render_smoke"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            failures.append("render_smoke")

    report["failures"] = failures
    print(json.dumps(report, indent=2, default=str))
    print("\nRESULT:", "OK" if not failures else "FAIL: " + ", ".join(failures))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
