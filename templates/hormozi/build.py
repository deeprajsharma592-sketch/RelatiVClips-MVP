#!/usr/bin/env python3
"""Build (and optionally render) a clip from edit.json + style.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from composer.edit_document import build_edit_project  # noqa: E402
from composer.render import render  # noqa: E402
from composer.style import load_style  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edit", required=True, help="edit.json (section 0.1 contract)")
    parser.add_argument("--source", default=None, help="framed source MP4 (optional for a style test)")
    parser.add_argument("--style", default="hormozi", help="templates/<name> or a style.json path")
    parser.add_argument("--out", required=True, help="project directory")
    parser.add_argument("--render", action="store_true", help="also render an MP4 next to the project")
    parser.add_argument("--fps", type=int, default=None)
    args = parser.parse_args()

    edit = json.loads(Path(args.edit).read_text(encoding="utf-8"))
    result = build_edit_project(
        edit,
        load_style(args.style),
        args.source,
        out_dir=args.out,
        fps=args.fps,
    )
    print(json.dumps(result.to_dict(), indent=2))
    if not result.ok:
        return 1
    if args.render:
        target = Path(args.out).with_suffix(".mp4")
        rendered = render(result.project_dir, target, quality="looks", workers=1)
        print(json.dumps(
            {
                "ok": rendered.ok,
                "mp4": rendered.mp4_path,
                "render_seconds": round(rendered.render_seconds, 2),
                "error": rendered.error,
            },
            indent=2,
        ))
        if not rendered.ok:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
