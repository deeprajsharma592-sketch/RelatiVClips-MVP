"""Explicit Remotion skill selection for recorded Edit jobs."""
from typing import Mapping

SKILLS = ("th1", "th2", "th3", "faceless")


def selected_skill(brief):
    if not isinstance(brief, Mapping):
        return None
    name = str(brief.get("skill") or "").lower()
    if name in SKILLS:
        return name
    prompt = str(brief.get("prompt") or "").lstrip().lower()
    return next((key for key in SKILLS if prompt.startswith(f"[{key}]")), None)


def has_skill_plan(document):
    overrides = (document.get("meta") or {}).get("style_overrides") or {}
    return any(isinstance(overrides.get(k), Mapping) and overrides[k].get("runs")
               and overrides[k].get("style") == k.upper() for k in SKILLS)


def direct_skill(name, document, words, brief, caller=None):
    from . import faceless, th1, th2, th3
    from .edit_profiles import resolve_profile

    if caller is None:
        profile = resolve_profile(brief.get("tier"))
        if profile.available:
            caller = profile.request_fn(brief.get("effort", "medium"))
    if name == "th1" and caller is None:
        raise ValueError("TH1 requires an Edit model")
    options = {}
    if name == "th2":
        options["assets"] = [item["asset_id"] for item in brief.get("broll", [])
                             if item.get("asset_id")]
    planner = {"th1": th1, "th2": th2, "th3": th3, "faceless": faceless}[name]
    document = planner.direct(document, words, brief, caller, **options)
    if brief.get("creative"):
        from .edit_library import plan_library
        overrides = document["meta"]["style_overrides"]
        overrides["creative"] = brief["creative"]
        overrides["library_cues"] = plan_library(document, brief)
    return document
