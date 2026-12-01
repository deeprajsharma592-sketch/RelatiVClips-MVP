# Text behind head template

Layer order is fixed: final 9:16 source crop, hero word, QC-approved alpha
cutout, then ordinary captions. `style.json` owns every visual value; the
template compiler contains no look-specific colours or font sizes.

Accepted entrances are `slam_scale`, four directional swipes,
`bounce_scale`, and `blur_scale`. All use one paused, seekable GSAP timeline.
The compiler uses local fonts/media, finite tweens, and no wall clock or random
state. Slam cues map to the shared impact asset; swipes map to the shared
whoosh asset and still pass through the global SFX density cap.

The effect is fail-closed. A hero item renders only when its matching
`matte_ranges[]` entry is enabled and QC accepted. Missing alpha support may
degrade browser preview, never final Chromium/HyperFrames rendering.
