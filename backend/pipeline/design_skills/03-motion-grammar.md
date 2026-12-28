# Motion Grammar

- Easing closed set: outExpo [0.16,1,0.3,1], outQuint [0.22,1,0.36,1], inOutCubic [0.65,0,0.35,1], inCubic [0.32,0,0.67,0].
- Durations: fast 160ms, base 280ms, slow 420ms, stagger 85ms, settle 0.55s, exit 160ms.
- Entrances outExpo/outQuint; exits inCubic finishing by cue t1.
- Animate transform, opacity and clip-path only; card growth/wipes use clip-path or translate, never animated width/height.
- Masked word/line reveals slide upward inside an overflow mask; never fade text in from zero alone.
- Shape library: marker slab sweep, marker ring clip-reveal, underline swipe, curved arrow draw, focus brackets, progress rail fill + ticks, paper/ink wipe band, play-mark tile pop.
- Numerals count up or pop once on their anchor, then hold with underline sweep; exact prefix/unit text stays intact.
- Lists reveal sequentially on word anchors; earlier items stay, current/emphasised item takes accent and badge pop.
- Comparisons reveal left then right; left recedes slightly as accent right arrives; divider/arrow pops between.
- Behind-head backdrops rise with masked reveal and drift/push slowly (≤3.5% scale); the cutout occludes 10–30% of letters.
- Scene transitions are in-between bumpers: panel wipes in from left ≤300ms, holds masked title, wipes out right by t1.
- No looping loaders, continuous floating, or spring overshoot beyond 1.03 scale while reading.
- Punch zooms: every 3.5–4.5s snapped to caption/beat starts, intensity 0.24–0.32, 0.30s; shake only in first 2s; never overlap camera FX.
- Full-screen scenes use 3–4 accent geometry moves (bar grow, shape settle, title mask, row stagger) and settle inward on exit.
