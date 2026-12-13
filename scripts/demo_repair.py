#!/usr/bin/env python3
"""Post-batch repair for the landing demo library.

1. Replaces near-duplicate pipeline picks (same story, shifted a few seconds)
   with distinct source windows rendered by ``demo_fill.render_window``.
2. Rewrites weak transcript-fragment titles with clean 3-6 word titles using
   the same director LLM the pipeline already uses.

Only touches outputs/demo/manifest.json and demo assets.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import demo_batch as batch  # noqa: E402
import demo_fill as fill  # noqa: E402

sys.path.insert(0, str(batch.REPO))

REPLACE_PLAN = {
    "tjfaAsbaayc": [
        {"old": "tjfaAsbaayc_1_500s", "start": 598.0, "duration": 40.0, "title": "THE $11M RUN RATE"},
    ],
    "FUtgcOxRrqY": [
        {"old": "FUtgcOxRrqY_fill_10_474s", "start": 129.0, "duration": 40.0, "title": "IS THIS A REAL BLIZZARD?"},
    ],
    "E9P8rXGnzHc": [
        {"old": "E9P8rXGnzHc_1_1370s", "start": 1000.0, "duration": 40.0, "title": "IT WAS FOR CHARITY"},
        {"old": "E9P8rXGnzHc_3_1530s", "start": 1648.0, "duration": 40.0, "title": "GOOD VIBES WITH KIMCHI"},
        {"old": "E9P8rXGnzHc_1_1795s", "start": 2198.0, "duration": 40.0, "title": "I'M AMERICAN, YOU'RE CHINESE"},
    ],
    "AhP7zqoNbe8": [
        {"old": "AhP7zqoNbe8_2_154s", "start": 400.0, "duration": 40.0, "title": "WHERE YOU AT?"},
        {"old": "AhP7zqoNbe8_1_152s", "start": 700.0, "duration": 40.0, "title": "ONE MORE ROUND"},
    ],
    "NQ6gWHMvna8": [
        {"old": "NQ6gWHMvna8_2_1404s", "start": 1296.0, "duration": 40.0, "title": "KULFI FROM FLIPKART"},
    ],
}

TITLE_OVERRIDES = {
    "tjfaAsbaayc_fill_90_598s": "CABO OFF-SITE AND THE $11M RUN RATE",
    "tjfaAsbaayc_fill_9_720s": "REBUILDING PULSIA AFTER THE PRICE CUT",
    "tjfaAsbaayc_fill_10_879s": "PULSIA HITS A $20M RUN RATE",
    "FUtgcOxRrqY_1_500s": "SNOWBALL FIGHT ENDS THE BLIZZARD",
    "FUtgcOxRrqY_fill_90_129s": "IS THIS A REAL BLIZZARD?",
    "E9P8rXGnzHc_fill_90_1000s": "IT WAS FOR CHARITY",
    "E9P8rXGnzHc_2_1811s": "DELETE THAT FOOTAGE",
    "E9P8rXGnzHc_fill_91_1648s": "KIMCHI PAID FOR DINNER",
    "E9P8rXGnzHc_4_2644s": "WHAT AM I WORTH IN A FIGHT?",
    "E9P8rXGnzHc_3_1893s": "33 YEARS TO GROW THIS MUSTACHE",
    "AhP7zqoNbe8_fill_7_245s": "CHILL OUT, BRO",
    "AhP7zqoNbe8_fill_8_345s": "THE CLUTCH PLAY",
    "AhP7zqoNbe8_fill_9_495s": "HE CAN'T MISS",
    "AhP7zqoNbe8_fill_90_400s": "CLUTCH OR CHAOS",
    "AhP7zqoNbe8_fill_10_645s": "ONE MORE TIME",
    "AhP7zqoNbe8_fill_91_700s": "CHAT GOES WILD",
}


def replace_near_duplicates(manifest: dict) -> int:
    replaced = 0
    for video_id, specs in REPLACE_PLAN.items():
        entry = next((e for e in manifest["sources"] if e["id"] == video_id), None)
        if not entry:
            continue
        source = batch.REPO / "cache" / "ytagent_sources" / f"{video_id}.mp4"
        for n, spec in enumerate(specs):
            old = next((c for c in entry["clips"] if c.get("clip_id") == spec["old"]), None)
            if not old:
                batch.log(f"repair: {spec['old']} not in manifest; skipping")
                continue
            record = fill.render_window(
                source,
                video_id,
                {"start": spec["start"], "duration": spec["duration"], "title": spec["title"]},
                90 + n,
            )
            if not record:
                continue
            entry["clips"] = [c for c in entry["clips"] if c.get("clip_id") != spec["old"]]
            record["index"] = len(entry["clips"]) + 1
            record["video_path"] = str(batch.DEMO / video_id / f"{record['clip_id']}.mp4")
            record["thumb_path"] = str(batch.DEMO / video_id / f"{record['clip_id']}_thumb.jpg")
            record["public_thumb"] = f"/landing/demo/{video_id}-{record['index']:02d}.jpg"
            record["replaces"] = spec["old"]
            entry["clips"].append(record)
            batch.ensure_source_assets(video_id, entry)
            batch.save_manifest(manifest)
            replaced += 1
            batch.log(f"repair: replaced {spec['old']} with {record['clip_id']} @ {spec['start']:.0f}s")
    return replaced


def apply_title_overrides(manifest: dict) -> int:
    changed = 0
    for entry in manifest["sources"]:
        for clip in entry.get("clips", []):
            title = TITLE_OVERRIDES.get(str(clip.get("clip_id") or ""))
            if title and clip.get("title") != title:
                clip["title"] = title
                clip["hook_text"] = title
                changed += 1
    if changed:
        batch.save_manifest(manifest)
    batch.log(f"repair: applied {changed} curated title override(s)")
    return changed


def excerpt_for(segments: list[dict], start: float, end: float, limit: int = 700) -> str:
    parts = []
    length = 0
    for seg in segments:
        if float(seg.get("end") or 0) <= start or float(seg.get("start") or 0) >= end:
            continue
        text = fill.clean_text(seg.get("text", ""))
        if not text:
            continue
        parts.append(text)
        length += len(text)
        if length >= limit:
            break
    return " ".join(parts)[:limit]


def rewrite_titles(manifest: dict) -> int:
    from backend.taste.staged_selection import director_generate

    changed = 0
    for entry in manifest["sources"]:
        video_id = entry["id"]
        segments = fill.load_segments(video_id)
        if not segments or not entry.get("clips"):
            continue
        blocks = []
        for clip in entry["clips"]:
            excerpt = excerpt_for(segments, float(clip["start"]), float(clip["end"]))
            if excerpt:
                blocks.append(f'[{clip["index"]}] ({clip["start"]:.0f}-{clip["end"]:.0f}s) {excerpt}')
        if not blocks:
            continue
        prompt = (
            "You write titles for vertical short-form video clips. For every numbered transcript excerpt, "
            "return a 3-6 word ALL-CAPS title (no quotes, no hashtags, no trailing period) and a one-sentence "
            "hook under 110 characters. Be concrete: use names, numbers, or the turn of events from the excerpt. "
            "Never invent facts. Return strict JSON only, exactly this shape: "
            '{"clips":[{"index":1,"title":"...","hook":"..."}]}\n\n'
            "EXCERPTS:\n" + "\n".join(blocks)
        )
        try:
            text, provider = director_generate(prompt)
        except Exception as exc:
            batch.log(f"repair: title LLM failed for {video_id}: {exc}", "ERROR")
            continue
        text = str(text or "").strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
        try:
            payload = json.loads(text)
        except Exception:
            match = re.search(r"\{.*\}", text, re.DOTALL)
            if not match:
                batch.log(f"repair: unparseable title response for {video_id}", "ERROR")
                continue
            try:
                payload = json.loads(match.group(0))
            except Exception:
                batch.log(f"repair: unparseable title JSON for {video_id}", "ERROR")
                continue
        by_index = {
            int(item.get("index")): item
            for item in payload.get("clips", [])
            if str(item.get("index", "")).isdigit()
        }
        for clip in entry["clips"]:
            item = by_index.get(int(clip["index"]))
            if not item:
                continue
            title = str(item.get("title") or "").strip().strip('"').upper()
            hook = str(item.get("hook") or "").strip().strip('"')
            if 2 <= len(title.split()) <= 10 and title:
                clip["title"] = title[:120]
                clip["hook_text"] = hook[:500] or clip["title"]
                changed += 1
        batch.save_manifest(manifest)
        batch.log(f"repair: titles refreshed for {video_id} via {provider} ({len(by_index)} returned)")
    return changed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-replace", action="store_true")
    parser.add_argument("--skip-titles", action="store_true")
    parser.add_argument("--overrides-only", action="store_true")
    args = parser.parse_args()

    manifest = batch.load_manifest()
    if args.overrides_only:
        apply_title_overrides(manifest)
        batch.validate_manifest(manifest)
        return 0
    if not args.skip_replace:
        count = replace_near_duplicates(manifest)
        batch.log(f"repair: replaced {count} near-duplicate clip(s)")
    if not args.skip_titles:
        count = rewrite_titles(manifest)
        batch.log(f"repair: updated {count} title(s)")
    apply_title_overrides(manifest)
    batch.validate_manifest(manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
