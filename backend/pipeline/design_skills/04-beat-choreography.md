# Beat Choreography

- Anchor every cue to spoken word IDs; deterministic code owns timestamps, never the model.
- Opening hook_flash runs from t=0 to at most 3.0s, ending 0.12s before the first content cue.
- Hook headline comes from explicit hook text, legacy hook_title overlay, or the first six caption words.
- A cue starts on its first reveal word and ends after the reading hold, never inside another cue.
- Hook/reaction/confession beats stay on the speaker; do not cover them with takeovers.
- Sequences become list_reveal with 2–3 items in spoken order, each anchored to its item word.
- Literal figures become big_number with the exact spoken value and a grounded label only.
- Two-state shifts become comparison_fullscreen: left state on its word, right state on its word, right emphasised.
- Chapter/process/data beats become fullscreen_scene using supplied slots; quote beats become quote_tagline.
- Sparse beats beat dense beats: when in doubt hold on the speaker and let captions carry.
