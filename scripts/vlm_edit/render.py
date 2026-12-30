"""Render a constrained scene plan with a single, unchanged source audio track."""

import functools
import json
import math
import subprocess as sp
import sys
from pathlib import Path

import numpy as np
from director import EFFECTS, validate
from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H = 1080, 1920
PAPER, INK, GOLD, BLUE = "#fff9eb", "#101522", "#ffda71", "#153bba"


def ease(x):
    return 1 - (1 - max(0, min(1, x))) ** 3


@functools.lru_cache(None)
def font(size, serif):
    path = "serif.otf" if serif else "sans.ttf"
    return ImageFont.truetype(path, size)


def label(im, line, x, y, size, color, serif=False, max_width=840):
    if not line:
        return
    d = ImageDraw.Draw(im)
    f = font(size, serif)
    if f.getlength(line) > max_width:
        f = font(int(size * max_width / f.getlength(line)), serif)
    l, t, r, b = d.textbbox((0, 0), line, font=f)
    d.text((x - (r + l) / 2, y - (b + t) / 2), line, font=f, fill=color)


def backdrop():
    yy, xx = np.ogrid[:H, :W]
    radius = ((xx - 545) / 800) ** 2 + ((yy - 810) / 1300) ** 2
    noise = np.random.default_rng(24).normal(0, 4, (H, W))
    return Image.fromarray(
        np.stack(
            [
                np.clip(a - b * radius + noise, 0, 255)
                for a, b in [(22, 13), (81, 41), (224, 82)]
            ],
            axis=2,
        ).astype("uint8")
    )


def shade(im, top=False):
    mask = Image.fromarray(
        np.interp(np.arange(H), [0, 800, 1200, 1520, 1920], [0, 0, 100, 175, 190])
        .astype("uint8")
        .reshape(H, 1)
    ).resize((W, H))
    if top:
        mask = mask.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    im.paste((5, 8, 19), (0, 0, W, H), mask)


def caption(im, beat, elapsed, y=1290, size=112, color=PAPER):
    a, b = beat["lines"]
    rise = round(22 * (1 - ease(elapsed * 6)))
    label(im, a, 521, y + rise - (76 if b else 0), 56, color)
    label(im, b, 517, y + rise + 39, size, color, True)


def draw_route(im, words, p):
    d = ImageDraw.Draw(im)
    points = [
        (int(154 + 742 * i / 200), int(1020 - 95 * math.sin(i * math.pi / 100)))
        for i in range(201)
    ]
    end = min(200, int(295 * p))
    if end:
        d.line(points[: end + 1], fill=GOLD, width=7)
    for i, word in enumerate(words):
        x, y = points[100 * i]
        d.ellipse((x - 14, y - 14, x + 14, y + 14), fill=PAPER)
        label(im, word, x, 1250, 44, PAPER, max_width=234)
    x, y = points[end]
    d.ellipse((x - 28, y - 28, x + 28, y + 28), fill=GOLD)


def scene(src, beat, shot, assets, board, route, elapsed, p):
    look = shot["look"]
    if look == "type":
        im = Image.new("RGB", (W, H), PAPER)
        a, b = beat["lines"]
        label(im, a, 524, 755, 84, INK)
        label(im, b, 520, 940 + int((1 - ease(elapsed * 5)) * 45), 182, BLUE, True)
        pts = [
            (186 + i * 7, 1080 - 15 * math.sin(i * 0.032))
            for i in range(int(ease(elapsed * 2.2) * 95))
        ]
        if len(pts) > 1:
            ImageDraw.Draw(im).line(pts, fill=INK, width=5)
        return im
    if look == "route":
        im = board.copy()
        caption(im, beat, elapsed, 543, 157)
        draw_route(im, route, p)
        return im
    if look in assets:
        art, meta = assets[look]
        if meta.get("cutout"):
            im = board.copy()
            width = int(meta.get("width", 930) * (0.98 + 0.05 * p))
            h = int(width * art.height / art.width)
            y = int(1080 - h / 2 + 80 * (1 - ease(elapsed * 4)))
            layer = art.resize((width, h), Image.Resampling.BICUBIC)
            im.paste(layer, ((W - width) // 2, y), layer)
            caption(im, beat, elapsed, 480, 144)
        else:
            w = int(W * (1 + 0.06 * p))
            h = int(w * H / W)
            pic = ImageOps.fit(art, (w, h), centering=(meta.get("anchor", 0.5), 0.5))
            im = pic.crop(
                ((w - W) // 2, (h - H) // 2, (w - W) // 2 + W, (h - H) // 2 + H)
            )
            top = meta.get("top", False)
            shade(im, top)
            caption(im, beat, elapsed, 425 if top else 1300, 126)
        return im
    zoom = {"hold": 1, "push": 1 + 0.065 * p, "close": 1.105}[look]
    height = int(src.height / zoom)
    width = round(height * W / H)
    x = max(0, min(src.width - width, round(src.width * shot["focus"] - width / 2)))
    y = round((src.height - height) * 0.37)
    im = src.crop((x, y, x + width, y + height)).resize(
        (W, H), Image.Resampling.BICUBIC
    )
    shade(im)
    caption(im, beat, elapsed, 1320, 130 if look == "close" else 112)
    return im


def render(config, source, path):
    beats = config["beats"]
    plan = validate(
        json.loads(path.read_text()), [*EFFECTS, *config["assets"]], len(beats)
    )
    assets = {
        name: (Image.open(m["path"]).convert("RGBA" if m.get("cutout") else "RGB"), m)
        for name, m in config["assets"].items()
    }
    board = backdrop()
    info = json.loads(
        sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_streams",
                "-of",
                "json",
                source,
            ]
        )
    )["streams"][0]
    w, h = info["width"], info["height"]
    duration = float(info["duration"])
    if h > 1.8 * w or beats[-1]["start"] >= duration or len(config["route"]) != 3:
        raise ValueError("Check source geometry, timeline and three route labels")
    reader = [
        "ffmpeg",
        "-v",
        "error",
        "-noautorotate",
        "-i",
        source,
        "-vf",
        "fps=30",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "-",
    ]
    writer = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-s",
        "1080x1920",
        "-pix_fmt",
        "rgb24",
        "-r",
        "30",
        "-i",
        "-",
        "-i",
        source,
        "-map",
        "0:v",
        "-map",
        "1:a:0",
        "-c:a",
        "copy",
        "-c:v",
        "libx264",
        "-threads",
        "6",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "16",
        "-preset",
        "veryfast",
        "-movflags",
        "+faststart",
        path.with_suffix(".mp4"),
    ]
    with (
        sp.Popen(reader, stdout=sp.PIPE) as inp,
        sp.Popen(writer, stdin=sp.PIPE) as out,
    ):
        i = j = 0
        while raw := inp.stdout.read(w * h * 3):
            t = i / 30
            if j + 1 < len(beats) and t >= beats[j + 1]["start"]:
                j += 1
            beat = beats[j]
            stop = beats[j + 1]["start"] if j + 1 < len(beats) else duration
            delta = t - beat["start"]
            image = scene(
                Image.frombytes("RGB", (w, h), raw),
                beat,
                plan[str(j)],
                assets,
                board,
                config["route"],
                delta,
                delta / (stop - beat["start"]),
            )
            out.stdin.write(image.tobytes())
            i += 1
        out.stdin.close()
        if out.wait() or inp.wait() or abs(i - duration * 30) > 1:
            raise RuntimeError("Incomplete export")


if __name__ == "__main__":
    render(json.loads(Path(sys.argv[1]).read_text()), sys.argv[2], Path(sys.argv[3]))
