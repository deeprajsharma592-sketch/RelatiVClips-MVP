#!/usr/bin/env python3
"""Fill gaps in the landing demo library with rendered source moments.

The YouTube job path is capped at six jobs per source. When those jobs cannot
produce ten distinct moments (the selector repeats its top picks), this script
renders the remaining moments directly from the cached source video with the
same vertical framing and burned-in captions, then updates the manifest.

Only used for the landing demo library; it does not touch the production API.

Usage:
    ./venv/bin/python scripts/demo_fill.py --dry-run
    ./venv/bin/python scripts/demo_fill.py
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import demo_batch as batch  # noqa: E402

TARGET = batch.TARGET_PER_SOURCE
DEMO = batch.DEMO
OUTPUTS = batch.OUTPUTS
PUBLIC_DEMO = batch.PUBLIC_DEMO
TRANSCRIPTS = DEMO / "transcripts"
ASS_DIR = Path("/tmp/demo_fill")

# Editable fill plan: start, duration, title. Windows avoid existing clip ranges.
FILL_PLAN = {
    "tjfaAsbaayc": [
        {"start": 720.9, "duration": 40.0, "title": "THE PRICE CUT THAT WORKED"},
        {"start": 879.6, "duration": 40.0, "title": "FROM $1M TO $20M RUN RATE"},
    ],
    "FUtgcOxRrqY": [
        {"start": 203.3, "duration": 40.0, "title": "NEED MY CAR FOR THIS ONE"},
        {"start": 251.3, "duration": 40.0, "title": "SLEDDING IN THE STORM"},
        {"start": 294.0, "duration": 40.0, "title": "NOT A STATE OF EMERGENCY"},
        {"start": 334.0, "duration": 40.0, "title": "BROOKLYN BRIDGE AT 6AM"},
        {"start": 434.2, "duration": 40.0, "title": "18 INCHES AND COUNTING"},
        {"start": 474.2, "duration": 40.0, "title": "ONE LAST SNOWBALL FIGHT"},
    ],
    "AhP7zqoNbe8": [
        {"start": 245.0, "duration": 40.0, "title": "HE CAN'T MISS"},
        {"start": 345.0, "duration": 40.0, "title": "CLUTCH OR CHAOS"},
        {"start": 495.0, "duration": 40.0, "title": "ONE MORE TIME"},
        {"start": 645.0, "duration": 40.0, "title": "CHAT GOES WILD"},
    ],
    "NQ6gWHMvna8": [
        {"start": 1197.4, "duration": 40.0, "title": "BABY DON'T SING"},
    ],
}

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,DejaVu Sans,58,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,1,2,50,50,500,1
Style: Hook,DejaVu Sans,66,&H0000FFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,60,60,500,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60
    return f"{hours}:{minutes:02d}:{secs:05.2f}"


def clean_text(text: str) -> str:
    text = re.sub(r"\[[^\]]*\]", " ", str(text or ""))
    text = text.replace(">>", " ").replace("&", "and")
    text = re.sub(r"\{[^}]*\}", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def load_segments(video_id: str) -> list[dict]:
    path = TRANSCRIPTS / f"{video_id}.json"
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("segments") or []
    except Exception:
        return []


def build_ass(video_id: str, start: float, duration: float, title: str, destination: Path) -> int:
    """Write an ASS file for the window; returns the number of spoken caption lines."""
    segments = load_segments(video_id)
    events: list[str] = []
    lines = 0

    for seg in segments:
        seg_start = float(seg.get("start") or 0.0)
        seg_end = float(seg.get("end") or 0.0)
        if seg_end <= start or seg_start >= start + duration:
            continue
        text = clean_text(seg.get("text", ""))
        if not text:
            continue
        words = text.split()
        if len(words) < 2:
            continue
        t0 = max(0.0, seg_start - start)
        t1 = min(duration, seg_end - start)
        if t1 - t0 < 0.4:
            continue
        # Split long subtitle segments into short, readable chunks.
        chunk_size = 4
        chunks = [words[i : i + chunk_size] for i in range(0, len(words), chunk_size)]
        weight_total = sum(len(c) for c in chunks) or 1
        cursor = t0
        span = t1 - t0
        for chunk in chunks:
            share = span * (len(chunk) / weight_total)
            end = min(t1, cursor + share)
            if end - cursor < 0.25:
                cursor = end
                continue
            longest = max(range(len(chunk)), key=lambda idx: len(chunk[idx]))
            styled = []
            for idx, word in enumerate(chunk):
                token = word.upper()
                if idx == longest and len(token) >= 4 and idx < 3:
                    styled.append(r"{\c&H0000FFFF&}" + token + r"{\c&HFFFFFF&}")
                else:
                    styled.append(token)
            events.append(
                f"Dialogue: 0,{ass_time(cursor)},{ass_time(end)},Caption,,0,0,0,,{' '.join(styled)}"
            )
            lines += 1
            cursor = end

    if lines == 0 and title:
        events.insert(
            0,
            f"Dialogue: 0,{ass_time(0.0)},{ass_time(min(4.0, duration))},Hook,,0,0,0,,{title.upper()}",
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(ASS_HEADER + "\n".join(events) + "\n", encoding="utf-8")
    return lines


def render_window(source: Path, video_id: str, spec: dict, index: int) -> dict | None:
    start = float(spec["start"])
    duration = float(spec["duration"])
    title = str(spec["title"])
    clip_id = f"{video_id}_fill_{index}_{int(start)}s"
    output = OUTPUTS / f"{clip_id}.mp4"
    thumb = OUTPUTS / f"{clip_id}_thumb.jpg"
    ass_path = ASS_DIR / f"{clip_id}.ass"
    caption_lines = build_ass(video_id, start, duration, title, ass_path)

    filt = (
        "[0:v]split=2[bg][fg];"
        "[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,boxblur=24:2,eq=brightness=-0.06:saturation=0.9[bgv];"
        "[fg]scale=1080:-2:flags=lanczos[fga];"
        "[bgv][fga]overlay=(W-w)/2:(H-h)/2[base];"
        f"[base]ass={ass_path}[v]"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-ss",
        f"{start:.3f}",
        "-i",
        str(source),
        "-t",
        f"{duration:.3f}",
        "-filter_complex",
        filt,
        "-map",
        "[v]",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        str(output),
    ]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0 or not output.exists() or output.stat().st_size < 1024:
        batch.log(f"fill render failed for {clip_id}: {result.stderr.strip()[:400]}", "ERROR")
        return None

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-ss",
            "1.5",
            "-i",
            str(output),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(thumb),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    hook = ""
    segments = load_segments(video_id)
    window_words = []
    for seg in segments:
        seg_start = float(seg.get("start") or 0.0)
        seg_end = float(seg.get("end") or 0.0)
        if seg_end > start and seg_start < start + duration:
            text = clean_text(seg.get("text", ""))
            if text:
                window_words.extend(text.split())
            if len(window_words) >= 8:
                break
    if window_words:
        hook = " ".join(window_words[:9]).upper()

    return {
        "clip_id": clip_id,
        "start": round(start, 2),
        "end": round(start + duration, 2),
        "duration_s": round(duration, 2),
        "title": title,
        "hook_text": hook or title,
        "source_start": round(start, 2),
        "source_end": round(start + duration, 2),
        "storage_key": None,
        "method": "source_window_render",
        "caption_lines": caption_lines,
    }


def process_source(video_id: str, entry: dict, manifest: dict, dry_run: bool) -> int:
    plan = FILL_PLAN.get(video_id, [])
    missing = TARGET - len(entry["clips"])
    if missing <= 0:
        batch.log(f"fill: {video_id} already has {len(entry['clips'])} clips")
        return 0
    source = batch.REPO / "cache" / "ytagent_sources" / f"{video_id}.mp4"
    if not source.exists():
        batch.log(f"fill: source video missing for {video_id}: {source}", "ERROR")
        return 0

    added = 0
    for spec in plan:
        if added >= missing:
            break
        start = float(spec["start"])
        if any(
            abs(start - float(clip.get("source_start") or clip.get("start") or 0)) < batch.DEDUPE_WINDOW_S
            for clip in entry["clips"]
        ):
            batch.log(f"fill: window {start:.1f}s already covered; skipping")
            continue
        if dry_run:
            batch.log(f"fill dry-run: {video_id} @ {start:.1f}s {spec['title']}")
            added += 1
            continue
        index = len(entry["clips"]) + 1
        record = render_window(source, video_id, spec, index)
        if not record:
            continue
        record["index"] = index
        record["video_path"] = str(DEMO / video_id / f"{record['clip_id']}.mp4")
        record["thumb_path"] = str(DEMO / video_id / f"{record['clip_id']}_thumb.jpg")
        record["public_thumb"] = f"/landing/demo/{video_id}-{index:02d}.jpg"
        entry["clips"].append(record)
        batch.ensure_source_assets(video_id, entry)
        batch.save_manifest(manifest)
        added += 1
        batch.log(
            f"fill: added {record['clip_id']} ({start:.1f}s, {record['caption_lines']} caption lines) "
            f"-> {len(entry['clips'])}/{TARGET}"
        )
    return added


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    manifest = batch.load_manifest()
    total_added = 0
    for source in batch.SOURCES:
        entry = next((e for e in manifest["sources"] if e.get("id") == source["id"]), None)
        if not entry:
            entry = batch.source_entry(manifest, source)
        try:
            total_added += process_source(source["id"], entry, manifest, args.dry_run)
        finally:
            batch.save_manifest(manifest)

    if not args.dry_run:
        batch.validate_manifest(manifest)
    batch.log(f"fill complete: added {total_added} clip(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
