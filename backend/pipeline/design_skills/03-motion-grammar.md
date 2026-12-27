# Motion Grammar

- Easing vocabulary is closed: outExpo [0.16,1,0.3,1], outQuint [0.22,1,0.36,1], inOutCubic [0.65,0,0.35,1], inCubic [0.32,0,0.67,0].
- Durations: fast 160ms, base 280ms, slow 420ms, stagger 85ms, settle 0.55s, exit 160ms.
- Entrances use outExpo or outQuint; exits use inCubic and finish in 160ms.
- Masked word/line reveals slide upward with a clip mask; do not fade text from zero opacity alone.
- Numbers count up or pop once on their spoken anchor, then hold static with an accent underline sweep.
- Lists reveal sequentially on word anchors; earlier items remain visible and the current item takes accent.
- Comparisons reveal left and then right on word anchors; divider/arrow animates between them.
- Punch zooms are sentence accents: every 3.5–4.5s, snapped to caption/beat starts, intensity 0.24–0.32, 0.30s.
- Keep shake in the first 2s only; never overlap two camera transforms.
- No spring overshoot beyond 1.03 scale and no repeating loops while reading.
