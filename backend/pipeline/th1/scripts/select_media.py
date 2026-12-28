"""Match editor-approved, pretrimmed media. No network, licensing or owner lookup."""
import json
import math
import sys
from pathlib import Path

ORDER = ("source", "vault", "kit", "licensed")


def select(job):
    result = []
    for request in job["requests"]:
        purpose = request["purpose"]
        if purpose not in ("proof", "illustration", "mechanism", "portrait"):
            raise ValueError("unknown purpose")
        start, stop = request["at"], request["until"]
        if type(start) is not int or type(stop) is not int or not 0 <= start < stop:
            raise ValueError("invalid word interval")
        seconds = request["seconds"]
        if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("invalid duration")
        tags = request["tags"]
        if not isinstance(tags, list) or any(not isinstance(t, str) or not t.strip() for t in tags):
            raise ValueError("invalid tags")
        candidates = []
        if purpose in ("proof", "illustration") and tags:
            for item in job["catalog"]:
                origin = item["origin"]
                if origin not in ORDER or not job["owner"] or item["owner"] != job["owner"]:
                    continue
                if item["approved"] is not True or not item["provenance"] or not item["id"]:
                    continue
                if not set(tags).issubset(item["tags"]) or purpose not in item["uses"]:
                    continue
                if purpose == "proof" and (origin not in ("source", "vault")
                        or not request.get("evidence") or request["evidence"] != item.get("evidence")):
                    continue
                if item["type"] == "video":
                    if not math.isfinite(item["seconds"]) or item["seconds"] < seconds:
                        continue
                elif item["type"] != "image" or request.get("motion", False):
                    continue
                candidates.append((ORDER.index(origin), item["id"]))
        asset = min(candidates)[1] if candidates else None
        result.append(dict(at=start, until=stop, seconds=seconds, purpose=purpose, asset=asset,
                           route="media" if asset else "diagram" if purpose == "mechanism" else "face",
                           review=purpose == "proof" and not asset))
    return result


if __name__ == "__main__":
    print(json.dumps(select(json.loads(Path(sys.argv[1]).read_text())), indent=2))
