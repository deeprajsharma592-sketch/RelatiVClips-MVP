"""Bounded creative settings and timed corrections for an owned skill edit."""
import math
import re
from copy import deepcopy

from .edit_library import catalog


def clean_profile(value):
    if not isinstance(value, dict):
        return {}
    choices = {
        "motion": {"auto", "off", *(row["id"] for row in catalog())},
        "texture": {"none", "paper", "grain", "grid"},
        "font": {"modern", "editorial", "display"},
        "pace": {"slow", "balanced", "fast"},
        "sound": {"off", "soft", "full"},
    }
    result = {k: value[k] for k, allowed in choices.items()
              if isinstance(value.get(k), str) and value[k] in allowed}
    if re.fullmatch("#[0-9a-fA-F]{6}", str(value.get("color", ""))):
        result["color"] = value["color"]
    if value.get("revisions") is True:
        result["revisions"] = True
    return result


def revise_motion(original, proposed):
    """Retain source, speech, timing plan and all assets from server storage."""
    doc = deepcopy(original)
    settings = doc["meta"]["style_overrides"]
    existing = settings["library_cues"]
    requested = proposed.get("meta", {}).get("style_overrides", {}).get("library_cues")
    if not isinstance(requested, list) or len(requested) != len(existing):
        raise ValueError("Reload this edit before revising its animation.")
    refs = {row["id"]: row for row in catalog()}
    previous_end = 0
    for old, change in zip(existing, requested):
        ref = refs.get(change["id"])
        start, end = float(change["start"]), float(change["end"])
        if not ref or not (previous_end <= start < end <= float(doc["duration"])) or not math.isclose(
            end-start, old["end"]-old["start"], abs_tol=.001
        ):
            raise ValueError("Keep animations inside the recording and separate from adjacent cues.")
        previous_end = end
        if old["id"] != ref["id"]:
            old.update(id=ref["id"], sound="none" if old["sound"] == "none" else ref["sound"])
        old.update(start=start, end=end)
        if change.get("color") != old.get("color"):
            old["color"] = clean_profile(change)["color"]
    return doc
