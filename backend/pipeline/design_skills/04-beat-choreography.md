# Beat Choreography

- Anchor cues to spoken word IDs; deterministic code owns timestamps.
- Placement: overlay for big_number, list_reveal, callout_annotation, identity_plate, progress_rail, brand_sting; fullscreen for hook_flash, comparison, fullscreen_scene, quote_tagline, end_card_cta, scene_transition; behind_head only for matte-gated backdrop words.
- Behind-head gate: require accepted matte covering ≥60% of the cue window; else fall back to fullscreen.
- Faceless rule: flag faceless/audio-led edits; every 3–5s gets a designed beat on the paper canvas; chapters may open with scene_transition.
- Opening hook_flash runs t=0 to ≤3.0s, ending 0.12s before the first content cue; headline from hook text, legacy hook_title, or first six caption words.
- A cue starts on its first reveal word and ends after the reading hold; cues never overlap.
- Hook/reaction/confession beats stay on the speaker; no takeovers over them.
- Sequences → list_reveal (2–3 items, spoken order, word-anchored).
- Literal figures → big_number with exact spoken value and grounded label only.
- Two-state shifts → comparison_fullscreen (left on its word, right on its word, right emphasised).
- Chapter/process/data → fullscreen_scene; quote → quote_tagline; closing CTA → end_card_cta with one action.
- Callout, magnifier, lower-third, progress, transition and logo cues map to their designed shapes, never a generic chapter card.
- Sparse beats beat dense beats: at most one overlay card plus one small annotation; when in doubt hold on the speaker.
- Retention: fullscreen takeovers are brief pattern interrupts — opening hero ≤2.0s, other fullscreen scenes ≤2.8s, with a speaker-visible gap ≥2.5s between them; speaker stays visible for the majority of the runtime. If a beat needs longer, use inset speaker + compact card instead.
