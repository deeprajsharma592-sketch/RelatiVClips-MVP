# QA Checklist

- Document validates with parse_edit_document; no unknown top-level fields.
- Captions contain 2–4 words except single-word clips, never drop words, and start at the first word.
- Every caption has y_pct 78.0, anim swipe_up, emphasis on the longest content word, and preserved style or p3.
- Captions sort by time, never overlap, and each stays on screen at least 0.25s with a 0.005s gap.
- Motion cues sort by t0, have valid t0 < t1 within duration, and never overlap.
- Every motion cue has template in TEMPLATE_IDS, variant, anchor, slots, items, reveals, emphasis_word_ids, accent, motion, sfx, reason.
- Opening hook_flash exists at t0=0 with kicker/headline slots and a hit sfx.
- Punch zooms are 3.5–4.5s apart, snapped to caption/beat starts, 0.24–0.32 intensity, 0.30s dur, seed 0.
- Existing punch_zoom cues keep at least 2.2s clearance; shake remains inside the first 2s with nonzero seed.
- motion_design snapshot carries version relativ-motion-v2, design template, variant, tokens, grade, opening, caption, audio.
- Output is deterministic across repeated runs and warm caches.
