---
name: th1
description: Plan RelatiV Edits educational talking-head explainers, including B-roll sourcing and matching for RelatiV Edits from timed speech. Use for TH1, Joseph’s Kallaway breakdown, or a speaker-led reel with evolving diagrams and tracked foreground masking. Excludes generic caption-only edits and faceless videos.
---

# TH1 · RelatiV Edits Final Educational Talking Head

Canonical educational style, revision 1.3. Use this one style for teaching through a visible presenter. Read references/broll.md before deciding which visuals to source. Prefer the actual demonstration for evidence and original procedural graphics for mechanisms. A verified shot can replace several decorative beats. Prefer the presenter alongside demonstrations. Allow a brief evidence-only insert when the action needs the whole canvas.

First read references/eight-shorts.md for direct examples. For demonstrable products, workflows and physical subjects use references/footage.md. For abstract concepts use the board in references/direction.md. Both routes share captions, grounded claims and the same TH1 identity.

Read references/planner.md for the API prompt and references/direction.md for layout, animation and review. Use references/study.md to calibrate pacing against the example. These are a single style with 17 scene choices.

1. Work from a rights-cleared source and word timestamps on the final speech cut. Preserve qualifications, causal order and natural breaths. Cut restarts only after listening across the join. If timing is missing, draft a sentence board and mark it untimed. Never manufacture alignment.
2. Write the viewer's open question, the mechanism they need to see, and the answer. Map every clause to a visible change or an intentional hold. If the claim doesn't support a diagram, stay with the person. Require a visible speaker and usable voice.
3. Produce the plan per planner.md. Check it with scripts/check.py against the input JSON. Repair only failed beats. If still invalid, return diagnostics. Never feed model-generated code into a renderer.
4. Before full export, review the hook in motion, one light scene if used, a portrait cut, the hardest matte frames and the payoff. Follow direction.md. Report which checks actually ran. A valid plan alone cannot certify an edit.
5. For repeat edits, retain the visual identity. Change one approved detail using the supplied variant. Keep the same plan reproducible on retries. Never import reference footage, faces, marks, speech or soundtrack into deliverables.

## Local contract check

From this folder run `python3 scripts/check.py references/input.json references/example.json`. For an API call, supply planner.md and example.json as trusted instructions and a separately serialized input like input.json as data. Validate the returned JSON against that exact input. Render labels as escaped plain text. Resolve authorized IDs server-side. The checker covers structure, timing and asset membership. Verify meaning, visual fit and matte quality separately. The server planner is opt-in through the [TH1] brief prefix. See docs/TH1-MEDIA.md for operator integration.


## Media preflight

Run `python3 scripts/select_media.py references/media-example.json` for a synthetic example. For a real job, supply word intervals [at, until) and seconds from the final cut. Use the next word start or final word end as the exclusive end. Follow references/broll.md. Run `python3 scripts/check.py input.json plan.json media-job.json` with that trusted shortlist whenever external media is used. No catalog is needed for a fully procedural plan. Report missing proof and any degraded layout. Never describe a shortlisted shot as downloaded or rendered.

For a matched screen recording use references/footage-example.json instead of the procedural example. Test with `python3 scripts/check.py references/footage-input.json references/footage-example.json references/media-example.json`. Reuse the source playback clock across layout changes. The checker verifies assignment continuity, not the rendered playback clock. The sample recording ID is a fixture only.
