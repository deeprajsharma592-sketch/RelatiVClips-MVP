# Sound Sync

- Audio master target is -14 LUFS integrated with -1.5 dBTP true peak.
- Sfx palette is closed: hit, whoosh, pop.
- Opening hook_flash gets one hit at t=0 (-16 LUFS); never stack multiple hits.
- Each motion cue gets one whoosh at cue start (-18 LUFS).
- Item reveals get one pop at each reveal time (-18 LUFS); do not duplicate pops at the same time.
- Sentence punch zooms add one whoosh at -22 LUFS; skip if a whoosh already sits at that time.
- Avoid sfx within 0.02s of an existing cue with the same id; keep sfx sorted by time.
- Do not invent music beds or voice processing in the cue layer; keep it deterministic and additive.
- Respect blueprint mute_decorative_sfx when a creator explicitly disables decorative sound.
