"""Offline TH1 render of a validated plan. Inputs must be operator-owned."""
import argparse
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.pipeline import th1
from backend.pipeline.edit_render import render_final_mp4_with_result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "input", "plan", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--duration", type=float, required=True)
    parser.add_argument("--matte", type=float, nargs=2, metavar=("CENTER_X", "CROWN_Y"))
    parser.add_argument("--media-job", type=Path)
    parser.add_argument("--media-root", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    data = json.loads(args.input.read_text())
    plan = json.loads(args.plan.read_text())
    job = json.loads(args.media_job.read_text()) if args.media_job else None
    timeline = th1.compile_plan(data, plan, args.duration, job)
    overrides = {"th1": timeline}
    media = {}
    if job:
        from backend.pipeline.th1.scripts.select_media import select
        if not args.media_root:
            parser.error("provide the trusted staging directory")
        root = args.media_root.resolve(strict=True)
        for slot in select(job):
            token = slot["asset"]
            if not token:
                continue
            if not re.fullmatch(r"[0-9a-f]{32}\.video", token):
                parser.error("expected pretrimmed video token")
            path = (root / token).resolve(strict=True)
            if path.parent != root or not path.is_file():
                parser.error("invalid staged path")
            media[token] = str(path)
            start = data["words"][slot["at"]]["start"]
            overrides.setdefault("broll_cutaways", []).append(
                dict(id=token, src=token, mode="pip", muted=True, t0=start, t1=start+slot["seconds"]))
    with TemporaryDirectory(prefix="th1_") as work:
        source = args.source.resolve(strict=True)
        if args.matte:
            from backend.pipeline.th1.matte import compose
            target = Path(work) / "host.mp4"
            print(compose(source, target, timeline, center_x=args.matte[0], crown_y=args.matte[1]))
            timeline["matted"] = True
            source = target
        doc = dict(duration=args.duration, size=[1080,1920], fps=30, style="p1",
                   clip_id="th1", source=dict(path=str(source)), layout_segments=[],
                   captions=[], fx=[], sfx=[], meta=dict(style_overrides=overrides))
        result = render_final_mp4_with_result(
            doc, source_path=str(source), start=0, end=args.duration,
            output_path=args.output.resolve(), asset_paths=media, use_cache=False,
            force_remotion=True, run_id="th1")
        print(result)


if __name__ == "__main__":
    main()
