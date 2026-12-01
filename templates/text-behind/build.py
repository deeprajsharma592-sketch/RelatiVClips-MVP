#!/usr/bin/env python3
"""Build (and optionally render) the text-behind template from edit.json + style.json."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from composer.edit_document import build_edit_project
from composer.render import render


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a text-behind-head HyperFrames project.")
    parser.add_argument("edit_json", help="Path to edit.json")
    parser.add_argument("--video", default=None, help="Optional source video override")
    parser.add_argument("--style", default="text-behind", help="Style name or style.json path")
    parser.add_argument("--out", default="data/renders/text-behind", help="Output HyperFrames project folder")
    parser.add_argument("--render", action="store_true", help="Render the composition to final.mp4")
    parser.add_argument("--workers", type=int, default=1, help="Render worker count (1 = deterministic)")
    args = parser.parse_args()

    document = json.loads(Path(args.edit_json).read_text(encoding="utf-8"))
    built = build_edit_project(document, args.style, args.video, out_dir=args.out)
    payload: dict = {"build": built.to_dict()}
    if built.ok and args.render:
        out_mp4 = Path(built.project_dir) / "final.mp4"
        rendered = render(built.project_dir, out_mp4, workers=max(1, args.workers))
        payload["render"] = rendered.to_dict()
        print(json.dumps(payload, indent=2))
        return 0 if rendered.ok else 1
    print(json.dumps(payload, indent=2))
    return 0 if built.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
