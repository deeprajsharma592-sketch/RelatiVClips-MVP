"""Offline framing and deterministic critic benchmark for local video segments."""
import argparse
import json
import time
from pathlib import Path

import cv2

from backend.pipeline.critic import run_critic_loop
from framing.run import run_pipeline


def benchmark(source, folder):
    cap = cv2.VideoCapture(str(source))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if not cap.isOpened() or fps <= 0 or count < 1:
            raise ValueError(f"Unreadable video: {source}")
    finally:
        cap.release()
    subtitles = source.with_suffix(".ass")
    attempts = []

    def render(video_path, clip, **kwargs):
        attempt = folder / f"attempt-{len(attempts) + 1}"
        attempt.mkdir(parents=True, exist_ok=False)
        output = attempt / "clip.mp4"
        qa = run_pipeline(
            video_path, output, attempt, layout_mode=clip.get("layout_mode", "auto"),
            context_position=clip.get("context_position", "top"),
            drop_secondary_track=clip.get("drop_secondary_track", False),
            subtitles_path=subtitles if subtitles.is_file() else None,
        )
        attempts.append({key: qa.get(key) for key in (
            "status", "face_clipped_pct", "forehead_clipped_pct", "fallback_pct",
            "layout_decision", "render_time_s", "output_audit", "metrics",
        )})
        return dict(file_path=str(output), framed_video_path=str(output),
                    framing_qa=qa, duration_s=count/fps)

    start = time.perf_counter()
    result = run_critic_loop(
        str(source), {"start": 0, "end": count/fps}, 1, "local", folder.name,
        render_fn=render, enabled=False, max_loops=2,
    )
    return dict(source=source.name, elapsed_s=round(time.perf_counter()-start, 3),
                attempts=attempts, accepted=result is not None,
                output=(result or {}).get("file_path"), warnings=(result or {}).get("qa_warnings", []))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="New directory outside the checkout")
    args = parser.parse_args()
    if not all(src.is_file() for src in args.sources):
        parser.error("All inputs must be existing local files")
    args.out.mkdir(parents=True, exist_ok=False)
    results = []
    for i, src in enumerate(args.sources, 1):
        result = benchmark(src.resolve(), args.out / f"case-{i}")
        results.append(result)
        (args.out / "summary.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(src.name, result["elapsed_s"], "seconds", len(result["attempts"]), "attempts",
              "accepted" if result["accepted"] else "dropped", flush=True)
    return int(any(not r["accepted"] for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
