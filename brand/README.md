# RelatiV pixel ghost

The standalone ghost in `ghost.svg` has a red body, a dark red outline and two black play-button eyes. Use the tightly fitted favicon in browser tabs and the padded mark for circular search icons.

- Use `relativ-logo-light.svg` for light backgrounds and `relativ-logo-dark.svg` for dark backgrounds. Both use a white pixel frame with a black border.
- The horizontal logo uses a 418 × 120 viewBox. The stacked version in `frontend-next/public/brand/` uses 858 × 1072. Both use the paths in `lettering.svg`.
- Use the mono and mono-inverse variants for single-color printing.

From the repository root, run `python3 brand/build_logos.py` followed by `node brand/build_icons.cjs` with frontend dependencies installed. These generate the shared SVGs, Studio and browser icons, press exports, video assets and social cards. Earlier concept sheets are historical references.
