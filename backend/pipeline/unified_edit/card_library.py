"""Use library intent as optional guidance, never as executable motion or evidence."""
import json
import re
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def library():
    path = Path(__file__).resolve().parents[3] / "shared/edit-library.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


def tokens(text):
    return re.findall(r"[\w\u0900-\u097f]+", str(text).casefold())


def shortlist(words):
    positions = {}
    for word in words:
        for token in tokens(word["word"]):
            positions.setdefault(token, word["start"])
    ranked = {}
    for card in library():
        family = card["family"]
        hits = {k.casefold() for k in card["keywords"] if k.casefold() in positions}
        if not hits:
            continue
        time = min(positions[k] for k in hits)
        score = (len(hits), -time)
        if family not in ranked or score > ranked[family][0]:
            ranked[family] = (score, dict(id=card["id"], at=time, intent=card["intent"],
                layout="comparison" if family in {"bars", "split", "trend"} else "step_cards"))
    return [item for _, item in sorted(ranked.values(), key=lambda pair: pair[0], reverse=True)[:3]]


def sync_cards(plan, words, vision=None):
    for scene in plan["scenes"]:
        p = scene.get("params", {})
        if scene["primitive"] != "concept_diagram" or p.get("diagram_kind") not in ("step_cards", "comparison"):
            continue
        p.pop("reveal_sec", None)
        start, end = float(scene["start"]), float(scene["end"])
        if vision and any(start <= o.t_cut < end and (o.demonstration_active or o.protected_moment_candidate)
                          for o in vision.observations):
            scene.update(primitive="speaker_camera", params=dict(motion="none", fit_mode="fit_width", transition_in="cut"))
            continue
        labels = p.get("nodes") or []
        if p["diagram_kind"] == "comparison":
            labels = [(p.get(side) or {}).get("title") for side in ("left", "right")]
        if not labels or not all(labels):
            continue
        speech = [(t, w["start"]) for w in words if start <= w["start"] < end for t in tokens(w["word"])]
        text = [t for t, _ in speech]
        cursor = 0
        times = []
        for label in labels:
            target = tokens(label)
            match = next((j for j in range(cursor, len(text)) if target and text[j:j+len(target)] == target), None)
            if match is None:
                break
            times.append(round(speech[match][1] - start, 4))
            cursor = match + len(target)
        if len(times) == len(labels):
            p["reveal_sec"] = times
