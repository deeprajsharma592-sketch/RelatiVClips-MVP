"""Place owner-resolved photos only on a matching edited-timeline scene."""
import re
import unicodedata
from typing import Any, Mapping, Sequence

_IGNORE = frozenset(
    "a an and as at by for from he her his in is it of on or the to was with you your "
    "la le el los las les des de en et un une con y du der die das und "
    "है का के की में और jpg jpeg png webp image photo screenshot".split()
)


def _tokens(text: str) -> set[str]:
    # Keep combining marks attached to their words in Devanagari and other scripts.
    text = unicodedata.normalize("NFC", text.casefold())
    return set(re.split(r"[\s.,!?…:;()/’'–—·_।-]+", text)) - _IGNORE - {""}


def match_photos(timeline: dict, entries: Sequence[Mapping[str, Any]]) -> None:
    if not entries:
        return
    runs = timeline["runs"]
    words = timeline["words"]
    spoken = [_tokens(" ".join(w["text"] for w in words[r["first"]:r["last"] + 1])) for r in runs]
    choices = []
    for order, entry in enumerate(entries):
        token = entry.get("asset_id", "")
        if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}\.image", token):
            continue
        label = _tokens(str(entry.get("label") or ""))
        for i, run in enumerate(runs):
            if "t0" in entry:
                if run["t0"] <= entry["t0"] < run["t1"]:
                    choices.append((0, 0, order, i, token))
                continue
            matched = len(label & spoken[i])
            if matched:
                choices.append((1, -matched, order, i, token))

    used = set()
    for _, _, order, i, token in sorted(choices):
        if order not in used and "asset" not in runs[i]:
            runs[i]["asset"] = token
            used.add(order)
