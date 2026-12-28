"""Validate a TH1 plan against its trusted, pre-cut input. Python 3.10+."""
import json
import math
import sys
from pathlib import Path

KINDS = set("object video orbit chapters script graph profile prompt pipeline selector audience mind radial roadmap calendar metaphor cta speaker".split())
MEDIA = set("object video orbit profile mind metaphor".split())


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def keys(obj, fields):
    require(isinstance(obj, dict) and set(obj) == set(fields.split()), fields)


def check(source, plan, job=None):
    if __package__:
        from .select_media import select
    else:
        from select_media import select
    slots = select(job) if job is not None else []
    used = set()
    require(isinstance(source["assets"], list), "asset list")
    words = source["words"]
    require(isinstance(words, list) and words, "missing words")
    end = 0
    for word in words:
        a, b = word["start"], word["end"]
        require(all(type(x) in (int, float) and math.isfinite(x) for x in (a, b))
                and end <= a < b and word["text"].strip(), "invalid word timing or text")
        end = b
    last = 0
    for slot in slots:
        a, b = slot["at"], slot["until"]
        require(last <= a < b <= len(words), "overlapping or invalid slots")
        stop = words[b]["start"] if b < len(words) else end
        require(abs(stop - words[a]["start"] - slot["seconds"]) < .001, "slot duration")
        last = b
    keys(plan, "style variant runs sfx")
    require(plan["style"] == "TH1" and plan["variant"] == source["variant"]
            and plan["variant"] in ("A", "B") and plan["sfx"] == [], "style, variant or SFX")
    cursor, seen = 0, set()
    require(isinstance(plan["runs"], list), "runs")
    previous = None
    for run in plan["runs"]:
        keys(run, "first last layout title why beats")
        lo, hi, layout = run["first"], run["last"], run["layout"]
        require(type(lo) is type(hi) is int and cursor == lo <= hi < len(words), "coverage")
        require(layout in ("face", "dark", "light", "split", "bubble", "insert") and isinstance(run["title"], str)
                and run["why"].strip(), "layout or rationale")
        if layout == "insert":
            require(previous not in (None, "insert") and hi < len(words)-1, "insert needs host context")
        if layout in ("bubble", "insert"):
            require(not run["title"].strip(), "detail view needs clear space")
        if layout == "split" and lo == 0:
            require(run["title"].strip(), "split hook needs a title")
        previous = layout
        beats = run["beats"]
        require(isinstance(beats, list) and beats and beats[0]["at"] == lo, "first beat")
        prev = lo - 1
        for index, beat in enumerate(beats):
            keys(beat, "at kind key action labels asset")
            at, kind, key = beat["at"], beat["kind"], beat["key"]
            require(type(at) is int and prev < at <= hi, "beat order")
            require(kind in KINDS and (kind == "speaker") == (layout == "face"), "kind")
            require(key.strip() and beat["action"] in ("reveal", "add", "connect", "focus",
                    "transform", "hold", "clear") and (key in seen or beat["action"] == "reveal"), "action")
            asset = beat["asset"]
            require((asset is None and kind not in MEDIA) or
                    (isinstance(asset, str) and asset in source["assets"]), "asset")
            if layout in ("split", "bubble", "insert"):
                require(asset and kind in ("object", "profile", "video", "orbit", "metaphor"),
                        "footage layout needs selected media")
            until = beats[index+1]["at"] if index+1 < len(beats) else hi+1
            if asset is not None:
                require(kind != "speaker" and isinstance(asset, str) and asset.strip(), "invalid asset")
                require(any(x["asset"] == asset and x["at"] <= at < until <= x["until"]
                            for x in slots), "media outside trusted assignment")
                used.add(next(x["at"] for x in slots if x["at"] <= at < x["until"]))
            for slot in slots:
                if at < slot["until"] and until > slot["at"]:
                    require(asset == slot["asset"], "slot mismatch")
                    if asset and kind in ("profile", "object", "video", "orbit"):
                        require(slot["purpose"] == "proof", "evidence needs exact source")
                    if not asset:
                        require((layout == "face") == (slot["route"] == "face"), "wrong fallback")
            require(isinstance(beat["labels"], list) and all(isinstance(x, str) and x.strip()
                    for x in beat["labels"]), "labels")
            seen.add(key)
            prev = at
        cursor = hi + 1
    require(len(used) <= 6, "replan for six media slots")
    require(cursor == len(words), "unfinished timeline")


if __name__ == "__main__":
    try:
        check(*(json.loads(Path(p).read_text()) for p in sys.argv[1:]))
    except (ValueError, KeyError, TypeError, AttributeError, OSError, IndexError) as error:
        sys.exit(f"Invalid TH1 plan: {error}")
    print("TH1 structural checks passed")
