# Text behind head

One strong transcript word sits between the final 9:16 crop and a temporally
smoothed alpha cutout of the single speaker. Hormozi captions remain in their
normal lower safe zone.

The edit contract uses optional `hero_text[]` and `matte_ranges[]`; legacy
documents without them render unchanged. Only `single_face` intervals are
eligible. The matte stage processes only those intervals and records IoU,
area, edge-contact, sample count, timing, and an accepted/reason gate. Any
failure disables the hero item without suppressing captions.

All look controls live under `text_behind` in `style.json`: local font, fill
palette, outline, glow, entrance/hold/exit, parallax, subject shadow, and
maximum occlusion. Editing these values changes the look without editing the
template compiler.
