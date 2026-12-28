"""Prepare local, explicitly approved TH1 shot selections. See docs/TH1-MEDIA.md."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.services.th1_media import index, prepare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("index", "prepare"))
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    job = json.loads(args.job.read_text())
    if args.mode == "index":
        args.index.write_text(json.dumps(index(job, args.owner, args.root), indent=2))
    else:
        if args.out is None:
            parser.error("prepare requires --out")
        results = prepare(job, args.owner, args.root, json.loads(args.index.read_text()), args.out)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "media-job.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
