"""Build The Keep and exact, self-contained RelatiV raster wordmark lockups."""
from base64 import b64encode
from pathlib import Path

OUT = Path(__file__).resolve().parent
INK, IVORY, GREEN = '#07080B', '#F4F1E8', '#49be96'


def mark(color):
    return (
        f'<path stroke="{color}" stroke-width="5" stroke-linecap="round" fill="none" '
        'd="M14 4H4V14 M34 4H44V14 M4 34V44H14 M34 44H44V34"/>'
        f'<path fill="{color}" d="M18 14.5Q18 13 19.3 13.9L33 23Q34.5 24 33 25L19.3 34.1Q18 35 18 33.5Z"/>'
    )


def write(name, width, height, body):
    (OUT / f'relativ-{name}.svg').write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}">{body}</svg>\n'
    )


def main():
    write('mark', 48, 48, mark(GREEN))
    for theme, color, background, raster, alias, mono in [
        ('dark', IVORY, INK, 'ivory', 'chalk', 'mono-inverse'),
        ('light', INK, IVORY, 'black', 'ink', 'mono'),
    ]:
        for suffix in (theme, alias):
            write('mark-' + suffix, 48, 48, mark(color))
        source = OUT / 'video-assets' / f'relativ-wordmark-{raster}.png'
        data = b64encode(source.read_bytes()).decode('ascii')
        word = f'<image width="615" height="142" xlink:href="data:image/png;base64,{data}"/>'
        write('wordmark-' + theme, 615, 142, word)
        for name, tint in [('logo-' + theme, GREEN), ('logo-' + mono, color)]:
            write(name, 751, 142, f'<g transform="translate(0 23) scale(2)">{mark(tint)}</g>'
                  f'<g transform="translate(136 0)">{word}</g>')
        icon = f'<rect width="48" height="48" rx="10" fill="{background}"/>'
        icon += f'<g transform="translate(6 6) scale(.75)">{mark(GREEN if theme == "dark" else INK)}</g>'
        for name, size in [('favicon', 32), ('app-icon', 96)]:
            write(name + ('-light' if theme == 'light' else ''), size, size,
                  f'<g transform="scale({size / 48})">{icon}</g>')


if __name__ == '__main__':
    main()
