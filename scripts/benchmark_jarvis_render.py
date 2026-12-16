"""Benchmark the render protocol on this host only. Never starts a cloud VM."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--clips", type=int, choices=(1, 3), default=1)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        media = Path(tmp) / "minute.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-stream_loop", "-1", "-i",
                        str(ROOT / "data/fixtures/sample_5s.mp4"), "-t", "60", "-c", "copy", str(media)], check=True)
        started = time.monotonic()

        def render(index):
            request = dict(video_id="fixture", task_id="benchmark", clip_index=index, clip=dict(
                start=0, end=60, video_source_start=0,
                words=[dict(word="Demo", start=i + .1, end=i + .8) for i in range(60)]))
            with tempfile.TemporaryFile() as result:
                subprocess.run([sys.executable, "-m", "backend.services.jarvis_render"], cwd=ROOT,
                               input=json.dumps(request).encode() + b"\n" + media.read_bytes(),
                               env=dict(os.environ, CTA_OUTRO_ENABLED="0", JL_YUNET_CUDA="1"),
                               stdout=result, check=True, timeout=600)
                result.seek(0)
                header = json.loads(result.readline())
                if os.fstat(result.fileno()).st_size - result.tell() != header["video"] + header["thumb"]:
                    raise RuntimeError("Truncated render response")
                return dict(index=index, elapsed=round(time.monotonic() - started, 2),
                            path=header["result"]["render_path"], bytes=header["video"])

        with ThreadPoolExecutor(max_workers=args.clips) as pool:
            for future in as_completed([pool.submit(render, i + 1) for i in range(args.clips)]):
                print(json.dumps(future.result()), flush=True)


if __name__ == "__main__":
    main()
