"""Build the Split Frame SVGs from the approved paths and outlined lettering."""
from pathlib import Path

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
PUBLIC = ROOT / "frontend-next/public"
EDITOR = ROOT / "editor-studio/apps/web/public"
INK, CREAM = "#141519", "#FAF8F3"
LEFT = "M26 38C26 32.477 30.477 28 36 28H69L44 92H36C30.477 92 26 87.523 26 82V38Z"
RIGHT = "M77.5 28H84C89.523 28 94 32.477 94 38V82C94 87.523 89.523 92 84 92H52.5L77.5 28Z"


def mark(dark=False, small=False):
    background = "#1D2230" if dark else INK
    right = 'fill="#2F6BFF"' if small else (
        f'fill="#2546D8" fill-opacity="{0.35 if dark else 0.32}" '
        f'stroke="#2F6BFF" stroke-width="{5.5 if dark else 4.5}" stroke-linejoin="round"'
    )
    return (
        f'<rect width="120" height="120" rx="28" fill="{background}"/>\n'
        f'<path d="{LEFT}" fill="#8FB4FF"/>\n'
        f'<path d="{RIGHT}" {right}/>'
    )


def write(paths, body, width=120):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 120" '
           f'width="{width}" height="120">\n{body}\n</svg>\n')
    for path in paths:
        path.write_text(svg)


def main():
    lettering = (OUT / "lettering.svg").read_text().split(">", 1)[1].split("</svg>")[0]
    write([OUT / "relativ-mark.svg", PUBLIC / "brand/relativ-mark.svg",
           PUBLIC / "relativ-mark.svg"], mark())
    write([PUBLIC / "icon.svg", PUBLIC / "relativ-favicon.svg"], mark(small=True))
    for editor in (EDITOR, PUBLIC / "studio-editor"):
        write([editor / "icons/editor-reel.svg"], mark(dark=True))
        write([editor / "favicon.svg"], mark(small=True))
    for theme, color, alias, mono in [
        ("dark", CREAM, "chalk", "mono-inverse"), ("light", INK, "ink", "mono")
    ]:
        dark = theme == "dark"
        symbol = mark(dark)
        single = f'<path fill="{color}" d="{LEFT} {RIGHT}"/>'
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
        write([OUT / f"relativ-favicon{suffix}.svg"], mark(dark, small=True))
        write([OUT / f"relativ-app-icon{suffix}.svg"], symbol)


if __name__ == "__main__":
    main()
