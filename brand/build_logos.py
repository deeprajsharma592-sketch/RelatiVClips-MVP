"""Assemble the pixel ghost, framed badge and outlined pixel lettering."""
from pathlib import Path
from xml.etree import ElementTree

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
PUBLIC = ROOT / "frontend-next/public"
EDITOR = ROOT / "editor-studio/apps/web/public"
INK, WHITE = "#080808", "#ffffff"


def artwork(name):
    return (OUT / name).read_text().split(">", 1)[1].split("</svg>")[0].strip()


def write(paths, body, width=120, height=120):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
           f'width="{width}" height="{height}">\n{body}\n</svg>\n')
    for path in paths:
        path.write_text(svg)


def group(transform, body):
    return f'<g transform="{transform}">{body}</g>'


def main():
    ghost = artwork("ghost.svg")
    # Coordinates in the supplied stacked artwork, centered on the ghost.
    icon = group("translate(60 60) scale(.17) translate(-625.5 -523.5)", ghost)
    mark = group("translate(60 60) scale(.146) translate(-625.5 -523.5)", ghost)
    frame = ('<path fill="white" stroke="black" stroke-width="23" '
             'd="M352 122H901V145H941V168H965V190H988V226H1009V261H1030V816H1009V852H987V886H964V906H941V929H897V949H352V929H312V906H288V886H266V852H245V816H224V261H245V226H266V190H289V168H312V145H352Z"/>')
    badge = group("scale(.14) translate(-198 -107)", frame + ghost)
    write([OUT / "relativ-mark.svg", PUBLIC / "brand/relativ-mark.svg",
           PUBLIC / "relativ-mark.svg"], mark)
    write([PUBLIC / "icon.svg", PUBLIC / "relativ-favicon.svg"], icon)
    for editor in (EDITOR, PUBLIC / "studio-editor"):
        write([editor / "icons/editor-reel.svg"], mark)
        write([editor / "favicon.svg"], icon)
    layers = ElementTree.parse(OUT / "ghost.svg")
    outline = layers.find(".//*[@id='outline']").attrib["d"]
    eyes = layers.find(".//*[@id='eyes']").attrib["d"]
    for theme, color, alias, mono in [
        ("dark", WHITE, "chalk", "mono-inverse"), ("light", INK, "ink", "mono")
    ]:
        letters = f'<g fill="{color}">{artwork("lettering.svg")}</g>'
        word = group("translate(0 31.86) scale(.375) translate(-258 -1014)", letters)
        if theme == "dark":
            write([PUBLIC / "brand/relativ-type-white.svg"], group("translate(-258 -1014)", letters), 741, 150)
        stacked = group("translate(-198 -107)", frame + ghost + letters)
        write([PUBLIC / f"brand/relativ-stacked-{theme}.svg"], stacked, 858, 1072)
        single = group("translate(60 60) scale(.146) translate(-625.5 -523.5)",
                       f'<path fill-rule="evenodd" fill="{color}" d="{outline} {eyes}"/>')
        write([OUT / f"relativ-mark-{theme}.svg"], mark)
        write([OUT / f"relativ-mark-{alias}.svg"], single)
        write([OUT / f"relativ-wordmark-{theme}.svg"], word, 278)
        for name, symbol in [(theme, badge), (mono, single)]:
            paths = [OUT / f"relativ-logo-{name}.svg"]
            if name == theme:
                paths.append(PUBLIC / f"brand/relativ-logo-{name}.svg")
            write(paths, symbol + group("translate(140 0)", word), 418)
        suffix = "" if theme == "dark" else "-light"
        write([OUT / f"relativ-favicon{suffix}.svg"], icon)
        write([OUT / f"relativ-app-icon{suffix}.svg"], mark)


if __name__ == "__main__":
    main()
