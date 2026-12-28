# Sound Sync

- Master target -14 LUFS integrated, -1.5 dBTP true peak.
- Sfx palette closed: hit, whoosh, pop. Opening hook_flash gets one hit at t=0 (-16 LUFS).
- Each motion cue gets one whoosh at cue start (-18 LUFS); scene_transition uses it as the paper-sweep sound.
- Item reveals get one pop each (-18 LUFS); never duplicate pops at the same time.
- Annotation shapes and brand_sting get one pop at their reveal anchor, not a second whoosh.
- progress_rail and identity_plate stay quiet: cue-entry whoosh only, no ticks/loops.
- Behind-head cues use the standard whoosh only; never alter the voice.
- Sentence punch zooms add one whoosh at -22 LUFS; skip if a whoosh already sits within 0.02s.
- Keep sfx sorted, deterministic and additive; no invented music or voice processing.
- Respect mute_decorative_sfx when the creator disables decorative sound.
