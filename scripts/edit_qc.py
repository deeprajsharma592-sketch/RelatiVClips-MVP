"""Local Edit render gate. Usage: python3 scripts/edit_qc.py --doc edit.json --video out.mp4"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.pipeline.render_qc import (
    check,
    decision,
    document_checks,
    expected_media_properties,
    ffmpeg_checks,
    probe_checks,
)


def media_checks(video: Path, expected: dict) -> list[dict]:
    path = str(video.resolve())
    checks = []
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_entries",
             "stream=codec_type,width,height,avg_frame_rate,duration,duration_ts,time_base:format=duration",
             "-of", "json", path],
            capture_output=True, text=True, errors="replace", check=True,
        )
        checks.extend(probe_checks(expected, json.loads(result.stdout)))
    except FileNotFoundError:
        checks.extend(probe_checks(expected, None))
    except (OSError, subprocess.CalledProcessError, ValueError):
        checks.append(check("ffprobe", "ffprobe_failed", ["video"]))

    # A white sentinel closes a trailing black run at the end of the final frame.
    try:
        result = subprocess.run(
            ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-xerror",
             "-protocol_whitelist", "file", "-i", path, "-map", "0:v:0", "-map", "0:a:0?",
             "-vf", "tpad=stop=1:color=white,blackdetect=d=0.5",
             "-af", "ebur128=peak=true:framelog=verbose", "-f", "null", "-"],
            capture_output=True, text=True, errors="replace", check=True,
        )
        checks.extend(ffmpeg_checks(result.stderr))
    except FileNotFoundError:
        checks.extend(ffmpeg_checks(None))
    except (OSError, subprocess.CalledProcessError, ValueError):
        checks.append(check("ffmpeg", "ffmpeg_failed", ["video"]))
    return checks


def evaluate(doc, video: Path, evidence=None) -> dict:
    checks = document_checks(doc, evidence)
    if checks[0]["passed"]:
        checks.extend(media_checks(video, expected_media_properties(doc)))
    return decision(checks)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--doc", type=Path, required=True)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, help="Measured overlay and face boxes (JSON)")
    args = parser.parse_args()
    try:
        doc = json.loads(args.doc.read_text(encoding="utf-8"))
        evidence = json.loads(args.evidence.read_text(encoding="utf-8")) if args.evidence else None
        report = evaluate(doc, args.video, evidence)
        output = json.dumps(report, allow_nan=False, sort_keys=True)
    except (OSError, ValueError, OverflowError, TypeError):
        report = decision([check("input", "invalid_input", ["doc_or_evidence"])])
        output = json.dumps(report)
    print(output)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
