"""Soft defaults for an automatic edit, applied after asset resolution."""


def pace_cutaways(plan, brief):
    if brief.content_type == "product_showcase" or brief.prompt.strip().lower().strip(".!") not in ("", "just edit it"):
        return []
    seen = set()
    run = 0
    changes = []
    for scene in plan["scenes"]:
        p = scene.get("params") or {}
        if scene["primitive"] not in ("full_bleed_broll", "editorial_cutout"):
            run = 0
            continue
        asset_id = p.get("asset_id")
        asset = plan.get("assets", {}).get(asset_id, {})
        key = asset.get("source_url") or asset.get("path") or asset_id
        if (key in seen or run >= 2) and not p.get("callback_of"):
            reason = "duplicate" if key in seen else "speaker_return"
            changes.append({"scene_id": scene["id"], "reason": reason})
            keep = {k: p[k] for k in ("intensity", "transition_in") if k in p}
            scene.update(primitive="speaker_camera", params=dict(motion="none", **keep))
            run = 0
        else:
            if key:
                seen.add(key)
            run += 1
    return changes
