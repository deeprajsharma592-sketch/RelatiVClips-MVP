#!/usr/bin/env python3
"""Build the RelatiV logo SVG family from the bundled Inter ExtraBold font.

Run with fontTools on PYTHONPATH:
    PYTHONPATH=/tmp/fonttools python3 brand/build_logos.py
"""
from __future__ import annotations

from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "backend" / "assets" / "fonts" / "Inter-ExtraBold.ttf"
OUT = Path(__file__).resolve().parent

MINT = "#4CE0B3"
MINT_DARK = "#0F9F7F"
INK = "#141519"
INK_BG = "#0E1110"
CHALK = "#F6F3EC"

# Concept A: R whose counter is a play triangle. 96x96.
MARK_PATHS = [
    # Stem: rounded on the left, square where it meets the bowl. A plain
    # rounded rect leaves a notch at the top junction.
    ("path", {"d": "M20 12H28V76C28 80.4183 24.4183 84 20 84C15.5817 84 12 80.4183 12 76V20C12 15.5817 15.5817 12 20 12Z"}),
    ("path", {"fill-rule": "evenodd", "clip-rule": "evenodd",
              # Start at 26 (not 28) so the bowl overlaps the stem by 2 units;
              # this removes the anti-aliased seam between the two shapes.
              "d": "M26 12H54C68.8 12 80 23.2 80 38C80 52.8 68.8 64 54 64H26V12ZM44 27V49L63 38L44 27Z"}),
    ("path", {"d": "M52 62L78 88", "stroke-width": "16", "stroke-linecap": "round"}),
]


def _wordmark_paths(text: str, tracking_em: float = -0.055):
    font = TTFont(str(FONT))
    cmap = font.getBestCmap()
    glyph_set = font.getGlyphSet()
    units = font["head"].unitsPerEm
    ascent = font["hhea"].ascent
    descent = font["hhea"].descent
    tracking = tracking_em * units
    x = 0.0
    glyphs = []
    for ch in text:
        name = cmap[ord(ch)]
        glyph = glyph_set[name]
        pen = SVGPathPen(glyph_set)
        glyph.draw(pen)
        glyphs.append((ch, x, pen.getCommands(), glyph.width))
        x += glyph.width + tracking
    width = x - tracking
    return glyphs, width, ascent, descent, units


def _mark(fill: str, x: float = 0, y: float = 0, size: float = 96) -> str:
    parts = []
    for tag, attrs in MARK_PATHS:
        attrs = dict(attrs)
        if tag == "rect":
            attrs["fill"] = fill
        elif "stroke-width" in attrs:
            attrs["stroke"] = fill
            attrs.pop("fill", None)
        else:
            attrs["fill"] = fill
        attr_text = " ".join(f'{k}="{v}"' for k, v in attrs.items())
        parts.append(f"<{tag} {attr_text}/>")
    inner = "".join(parts)
    return f'<g transform="translate({x} {y}) scale({size / 96:.6f})">{inner}</g>'


def _wordmark_svg(text: str = "RelatiV", font_size: float = 58, v_color: str = MINT,
                  main_color: str = CHALK) -> tuple[str, float]:
    glyphs, width_units, ascent, descent, units = _wordmark_paths(text)
    scale = font_size / units
    width_px = width_units * scale
    height_px = (ascent - descent) * scale
    paths = []
    for ch, x, d, _adv in glyphs:
        if not d:
            continue
        fill = v_color if ch == "V" else main_color
        paths.append(
            f'<path transform="translate({x:.3f} 0)" d="{d}" fill="{fill}"/>'
        )
    inner = "".join(paths)
    # Scale first, then translate the baseline to `ascent * scale` px.
    svg = (
        f'<g transform="translate(0 {ascent * scale:.6f}) scale({scale:.6f} -{scale:.6f})">'
        f"{inner}</g>"
    )
    return svg, width_px


def _write(path: Path, width: int, height: int, body: str) -> None:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" fill="none">{body}</svg>\n'
    )
    path.write_text(svg, encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)}")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    # Mark only
    _write(OUT / "relativ-mark.svg", 96, 96, _mark(MINT))
    _write(OUT / "relativ-mark-ink.svg", 96, 96, _mark(INK))
    _write(OUT / "relativ-mark-chalk.svg", 96, 96, _mark(CHALK))

    # Horizontal lockups: 96 mark + 22 gap + wordmark
    word_svg_dark, word_w = _wordmark_svg(v_color=MINT, main_color=CHALK)
    word_svg_light, _ = _wordmark_svg(v_color=MINT_DARK, main_color=INK)
    word_svg_mono, _ = _wordmark_svg(v_color=INK, main_color=INK)
    word_svg_mono_inv, _ = _wordmark_svg(v_color=CHALK, main_color=CHALK)
    mark_w = 96
    gap = 22
    total_w = int(round(mark_w + gap + word_w))
    total_h = 112
    mark_y = (total_h - 96) / 2
    word_y = (total_h - 58) / 2 - 2

    dark_body = _mark(MINT, 0, mark_y) + (
        f'<g transform="translate({mark_w + gap} {word_y})">{word_svg_dark}</g>'
    )
    light_body = _mark(INK, 0, mark_y) + (
        f'<g transform="translate({mark_w + gap} {word_y})">{word_svg_light}</g>'
    )
    mono_body = _mark(INK, 0, mark_y) + (
        f'<g transform="translate({mark_w + gap} {word_y})">{word_svg_mono}</g>'
    )
    mono_inv_body = _mark(CHALK, 0, mark_y) + (
        f'<g transform="translate({mark_w + gap} {word_y})">{word_svg_mono_inv}</g>'
    )
    _write(OUT / "relativ-logo-dark.svg", total_w, total_h, dark_body)
    _write(OUT / "relativ-logo-light.svg", total_w, total_h, light_body)
    _write(OUT / "relativ-logo-mono.svg", total_w, total_h, mono_body)
    _write(OUT / "relativ-logo-mono-inverse.svg", total_w, total_h, mono_inv_body)

    # App icon: rounded square + mark, optically centred.
    icon = (
        f'<rect width="96" height="96" rx="22" fill="{INK_BG}"/>'
        + _mark(MINT, 4, 4, 88)
    )
    _write(OUT / "relativ-app-icon.svg", 96, 96, icon)
    icon_light = (
        f'<rect width="96" height="96" rx="22" fill="{CHALK}"/>'
        + _mark(INK, 4, 4, 88)
    )
    _write(OUT / "relativ-app-icon-light.svg", 96, 96, icon_light)

    # Favicon: same geometry at 32 px.
    favicon = (
        f'<rect width="32" height="32" rx="7.2" fill="{INK_BG}"/>'
        + _mark(MINT, 1.333, 1.333, 29.333)
    )
    _write(OUT / "relativ-favicon.svg", 32, 32, favicon)
    favicon_light = (
        f'<rect width="32" height="32" rx="7.2" fill="{CHALK}"/>'
        + _mark(INK, 1.333, 1.333, 29.333)
    )
    _write(OUT / "relativ-favicon-light.svg", 32, 32, favicon_light)

    # Wordmark-only file (for places that already have the mark).
    _write(OUT / "relativ-wordmark-dark.svg", int(round(word_w)), 72,
           f'<g transform="translate(0 4)">{word_svg_dark}</g>')
    _write(OUT / "relativ-wordmark-light.svg", int(round(word_w)), 72,
           f'<g transform="translate(0 4)">{word_svg_light}</g>')


if __name__ == "__main__":
    main()
