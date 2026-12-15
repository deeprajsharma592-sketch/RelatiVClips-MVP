"""Build the Split Frame SVGs from the approved paths and outlined lettering."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
PUBLIC = ROOT / "frontend-next/public"
EDITOR = ROOT / "editor-studio/apps/web/public"
INK, CREAM = "#141519", "#FAF8F3"
LEFT = "M42 29H73L48 99H42Q27 99 27 84V44Q27 29 42 29Z"
RIGHT = "M82 29H86Q101 29 101 44V84Q101 99 86 99H57Z"
PLAY = "M51 47Q51 41 57 44L86 61Q91 64 86 67L57 84Q51 87 51 81Z"


def mark(mono=None):
    # Fit the approved 128-unit icon into the lockup's 120-unit slot.
    if mono:
        body = (
            f'<mask id="cut"><path fill="white" d="{LEFT} {RIGHT}"/>'
            f'<path d="{PLAY}" fill="black" stroke="black" stroke-width="9"/></mask>'
            f'<g fill="{mono}"><rect width="128" height="128" mask="url(#cut)"/>'
            f'<path d="{PLAY}"/></g>'
        )
    else:
        body = (
            f'<rect width="128" height="128" rx="29" fill="{INK}"/>'
            f'<path fill="#90B4FF" d="{LEFT}"/>'
            f'<path d="{RIGHT}" fill="#1B2A52" stroke="#446EFF" stroke-width="4"/>'
            f'<path fill="#49BE96" stroke="{INK}" stroke-width="5" d="{PLAY}"/>'
        )
    return f'<g transform="scale(.9375)" stroke-linejoin="round">{body}</g>'


def write(paths, body, width=120):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 120" '
           f'width="{width}" height="120">\n{body}\n</svg>\n')
    for path in paths:
        path.write_text(svg)


def main():
    # Keep the independently animated loader paths identical to the static icon.
    paths = {"left": LEFT, "right": RIGHT, "play": PLAY}
    (PUBLIC.parent / "src/components/brand-paths.json").write_text(
        json.dumps(paths, indent=2) + "\n"
    )
    lettering = (OUT / "lettering.svg").read_text().split(">", 1)[1].split("</svg>")[0]
    write([OUT / "relativ-mark.svg", PUBLIC / "brand/relativ-mark.svg",
           PUBLIC / "relativ-mark.svg"], mark())
    write([PUBLIC / "icon.svg", PUBLIC / "relativ-favicon.svg"], mark())
    for editor in (EDITOR, PUBLIC / "studio-editor"):
        write([editor / "icons/editor-reel.svg"], mark())
        write([editor / "favicon.svg"], mark())
    for theme, color, alias, mono in [
        ("dark", CREAM, "chalk", "mono-inverse"), ("light", INK, "ink", "mono")
    ]:
        dark = theme == "dark"
        symbol = mark()
        single = mark(mono=color)
        word = f'<g fill="{color}">{lettering}</g>'
        write([OUT / f"relativ-mark-{theme}.svg"], symbol)
        write([OUT / f"relativ-mark-{alias}.svg"], single)
        write([OUT / f"relativ-wordmark-{theme}.svg"], word, 278)
        for name, artwork in [(theme, symbol), (mono, single)]:
            paths = [OUT / f"relativ-logo-{name}.svg"]
            if name == theme:
                paths.append(PUBLIC / f"brand/relativ-logo-{name}.svg")
            write(paths, artwork + f'\n<g transform="translate(160 0)">{word}</g>', 438)
        suffix = "" if dark else "-light"
        write([OUT / f"relativ-favicon{suffix}.svg"], mark())
        write([OUT / f"relativ-app-icon{suffix}.svg"], symbol)


if __name__ == "__main__":
    main()
