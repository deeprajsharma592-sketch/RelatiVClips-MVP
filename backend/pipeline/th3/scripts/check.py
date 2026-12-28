"""Validate a TH3 plan against its trusted, pre-cut input. Python 3.10+."""
import json
import math
import re
import sys
from pathlib import Path

LAYOUTS = {"aroll", "bw", "blue", "flat_blue", "flat_white"}
ACTIONS = {"reveal", "add", "connect", "focus", "transform", "hold", "clear"}
KINDS = {
    "speaker", "captions", "headline", "ui_popup", "step_diamonds", "chapter_lockup",
    "before_after", "counter_ring", "list_card", "collage_cards", "inset_clip",
    "recap_chips", "notifications", "listicle_rail", "raw_to_edit", "quote_card",
    "profile_screen", "phone_screen", "audience_rings", "blueprint_chart", "kinetic_word",
}
LAYOUT_KINDS = {
    "aroll": {
        "speaker", "captions", "ui_popup", "step_diamonds", "chapter_lockup",
        "before_after", "counter_ring", "list_card", "collage_cards", "inset_clip",
        "recap_chips", "notifications",
    },
    "bw": {
        "speaker", "captions", "ui_popup", "step_diamonds", "chapter_lockup",
        "before_after", "counter_ring", "list_card", "collage_cards", "inset_clip",
        "recap_chips", "notifications",
    },
    "blue": {
        "headline", "listicle_rail", "raw_to_edit", "quote_card", "profile_screen",
        "phone_screen", "audience_rings", "blueprint_chart", "counter_ring",
        "list_card", "before_after",
    },
    "flat_blue": {"kinetic_word"},
    "flat_white": {"kinetic_word"},
}
MEDIA_KINDS = {
    "collage_cards", "inset_clip", "listicle_rail", "raw_to_edit",
    "quote_card", "profile_screen", "phone_screen",
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def keys(obj, fields):
    require(isinstance(obj, dict) and set(obj) == set(fields.split()), fields)


def _tokens(text):
    return [t for t in re.findall(r"[a-z0-9']+", str(text).lower()) if t]


def _subsequence(labels_tokens, run_tokens):
    it = iter(run_tokens)
    return all(any(x == tok for x in it) for tok in labels_tokens)


def check(source, plan):
    require(isinstance(source, dict), "source object")
    require(isinstance(source.get("assets"), list), "asset list")
    require(all(isinstance(a, str) and a.strip() for a in source["assets"]), "invalid asset id")
    assets = set(source["assets"])
    words = source.get("words")
    require(isinstance(words, list) and words, "missing words")
    end = 0
    for word in words:
        require(isinstance(word, dict) and set(word) == {"text", "start", "end"}, "word fields")
        a, b = word["start"], word["end"]
        require(
            all(type(x) in (int, float) and math.isfinite(x) for x in (a, b))
            and end <= a < b and isinstance(word["text"], str) and word["text"].strip(),
            "invalid word timing or text",
        )
        end = b

    keys(plan, "style title sfx runs")
    require(plan["style"] == "TH3", "style")
    require(isinstance(plan["title"], str) and plan["title"].strip(), "plan title")
    require(plan["sfx"] == [], "visual plan must leave sfx empty; sound is a separate pass")
    runs = plan["runs"]
    require(isinstance(runs, list) and runs, "runs")

    cursor = 0
    seen = set()
    for run in runs:
        keys(run, "first last layout title why beats")
        lo, hi, layout = run["first"], run["last"], run["layout"]
        require(
            type(lo) is int and type(hi) is int and cursor == lo <= hi < len(words),
            "coverage",
        )
        require(layout in LAYOUTS, "layout")
        require(isinstance(run["title"], str), "run title")
        require(isinstance(run["why"], str) and run["why"].strip(), "rationale")
        beats = run["beats"]
        require(isinstance(beats, list) and beats, "beats")
        require(isinstance(beats[0], dict) and beats[0].get("at") == lo, "first beat")

        prev = lo - 1
        kinds_in_run = set()
        for beat in beats:
            keys(beat, "at kind key action labels asset")
            at, kind, key = beat["at"], beat["kind"], beat["key"]
            require(type(at) is int and prev <= at <= hi, "beat order")
            require(kind in KINDS, "kind")
            require(kind in LAYOUT_KINDS[layout], f"kind {kind} not allowed in {layout}")
            require(isinstance(key, str) and key.strip(), "beat key")
            require(beat["action"] in ACTIONS, "action")
            require(key in seen or beat["action"] == "reveal", "new key must start with reveal")
            labels = beat["labels"]
            require(
                isinstance(labels, list)
                and all(isinstance(x, str) and x.strip() for x in labels),
                "labels",
            )
            if kind == "speaker":
                require(labels == [], "speaker labels must be empty")
            else:
                require(labels, "component needs at least one label")
            asset = beat["asset"]
            if kind in MEDIA_KINDS:
                require(isinstance(asset, str) and asset in assets, f"{kind} needs approved asset")
            else:
                require(asset is None, f"{kind} must use null asset")
            kinds_in_run.add(kind)
            seen.add(key)
            prev = at

        if layout in ("aroll", "bw"):
            require(beats[0]["kind"] == "speaker", f"{layout} must open on speaker")
            require(beats[0]["action"] == "reveal", "speaker reveal")
            require("captions" in kinds_in_run, f"{layout} run needs captions")
        if layout in ("flat_blue", "flat_white"):
            run_tokens = []
            for word in words[lo:hi + 1]:
                run_tokens.extend(_tokens(word["text"]))
            for beat in beats:
                label_tokens = []
                for label in beat["labels"]:
                    label_tokens.extend(_tokens(label))
                require(label_tokens, "kinetic_word needs spoken words")
                require(
                    _subsequence(label_tokens, run_tokens),
                    "kinetic_word labels must follow spoken words in the run",
                )
        cursor = hi + 1

    require(cursor == len(words), "unfinished timeline")


if __name__ == "__main__":
    try:
        check(*(json.loads(Path(p).read_text()) for p in sys.argv[1:]))
    except (ValueError, KeyError, TypeError, AttributeError, OSError, IndexError) as error:
        sys.exit(f"Invalid TH3 plan: {error}")
    print("TH3 structural checks passed")
