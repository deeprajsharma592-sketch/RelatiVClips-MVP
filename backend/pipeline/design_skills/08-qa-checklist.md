# QA Checklist

- Document validates with parse_edit_document; no unknown top-level fields.
- Captions: 2–4 words (unless single-word), no dropped words, start at first word, y_pct 78.0, anim swipe_up, emphasis on longest content word, style preserved; sorted, non-overlapping, ≥0.25s with 0.005s gap.
- Motion cues sort by t0, t0 < t1 within duration, never overlap; full-screen cues/transitions never collide.
- Every cue has template in TEMPLATE_IDS, variant, anchor, placement, slots, items, reveals, emphasis_word_ids, accent, motion, sfx, reason.
- Placement: fullscreen templates use placement fullscreen; overlay cards never use behind_head; behind_head needs accepted matte covering ≥60% else falls back to fullscreen.
- Overlay cards/tags/rails/plates clear the 78% caption lane and bottom safe zone; arrows/dots inside 64px margins.
- Shape QA: one hero, one accent hue, supported text, no generic icons/emoji, tilt ≤3°, consistent shadows.
- Mappings verified: callout_arrow/screen_magnifier→callout_annotation; lower_third/name_tag→identity_plate; progress_bar→progress_rail; transition_wipe→scene_transition; logo_sting→brand_sting; end_card→end_card_cta; bd_word_behind→behind_head.
- Opening hook_flash at t0=0 with kicker/headline + hit sfx.
- Punch zooms 3.5–4.5s apart on caption/beat starts, 0.24–0.32 intensity, 0.30s, seed 0; ≥2.2s clearance; shake inside first 2s with nonzero seed.
- motion_design snapshot carries version relativ-motion-v2, visual_addon relativ-visual-v3, template, variant, faceless flag, tokens, grade, opening, caption, audio.
- Faceless docs set faceless=true/canvas=paper and never emit un-matted behind_head placement; full-screen beats within 3–5s gaps.
- Output deterministic across runs and warm caches.
- Retention gate: fullscreen scenes are capped (opening ≤2.0s, others ≤2.8s) with ≥2.5s speaker gap between takeovers; never hide the speaker for long stretches.
