"""Place ASS captions in script coordinates against the final frame plan."""

from __future__ import annotations

import bisect
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

_TAGS = re.compile(r"\{[^}]*\}")
_POSITION = re.compile(r"\\(?:pos\([^)]*\)|an[1-9]|a\d+)")
# These tags use time relative to the event. Restarting the event would
# restart the animation or highlight. Score one position over the entire cue.
_TIMED = re.compile(r"\\(?:[kK][fot]?\s*\d|(?:t|fad|fade)\()")
_FONTS = Path(__file__).resolve().parents[1] / "backend/assets/fonts"


def _cs(value):
    match = re.fullmatch(r"(\d+):(\d{2}):(\d{2})\.(\d{1,2})", value.strip())
    if not match:
        return None
    h, m, s, frac = match.groups()
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 100 + int(frac.ljust(2, "0"))


def _timestamp(cs):
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


@lru_cache(maxsize=128)
def _font(name, size):
    try:
        from PIL import ImageFont

        key = re.sub("[^a-z]", "", name.lower())
        for path in sorted(_FONTS.glob("*.ttf")):
            if re.sub("[^a-z]", "", path.stem.lower()) == key:
                return ImageFont.truetype(str(path), size)
    except (ImportError, OSError):
        pass
    return None


def _extent(text, family, size):
    # Font fallback varies by worker. Leave room for vowel marks and Urdu
    # ascenders/descenders even on workers without the shaping backend.
    indic = bool(re.search(r"[\u0900-\u0dff]", text))
    arabic = bool(re.search(r"[\u0600-\u08ff]", text))
    deva = bool(re.search(r"[\u0900-\u097f]", text))
    if deva:
        family = "Noto Sans Devanagari Bold"
    use_fallback = (
        arabic or (indic and not deva) or any(unicodedata.east_asian_width(c) in "WF" for c in text)
    )
    font = None if use_fallback else _font(family, max(1, round(size)))
    if font:
        width = font.getlength(text)
    else:
        width = size * sum(
            1.05
            if unicodedata.east_asian_width(c) in "WF" or c in "MW"
            else 0.36
            if c.isspace()
            else 0.78
            if arabic or indic or c.isupper()
            else 0.66
            for c in text
            if unicodedata.category(c) not in {"Mn", "Cf"}
        )
    return width, size * (1.75 if arabic else 1.55 if indic else 1.25)


def _bounds(body, style):
    family, size = style[1], float(style[2])

    def peak(tag, default):
        return max([float(default), *map(float, re.findall(r"\\" + tag + r"(\d+(?:\.\d+)?)", body))])

    sx, sy = peak("fscx", style[11]), peak("fscy", style[12])
    padding = 2 * (peak("bord", style[16]) + peak("shad", style[17]) + peak("blur", 0) + 4)
    spacing = peak("fsp", style[13])
    widths, heights = [0], [0]
    for part in re.split(r"(\{[^}]*\}|\\N)", body):
        if part == r"\N":
            widths.append(0)
            heights.append(0)
        elif part.startswith("{"):
            for tag, value in re.findall(r"\\(fn|fs|r)([^\\}]*)", part):
                if tag == "fn":
                    family = value or style[1]
                elif tag == "r":
                    family, size = style[1], float(style[2])
                elif re.fullmatch(r"\d+(?:\.\d+)?", value):
                    size = float(value)
        elif part:
            width, height = _extent(part.replace(r"\h", " "), family, size)
            widths[-1] += width + len(part) * spacing
            heights[-1] = max(heights[-1], height)
    return max(1, max(widths) * sx / 100), max(1, sum(heights) * sy / 100), padding


def _place(width, height, padding, canvas, faces, seam, previous):
    w, h = canvas
    # Reserve 8% left, 15% right (action rail), 10% top and 22% bottom.
    # ASS outlines and shadows remain fixed when glyphs scale.
    scale = max(0.001, min(1.0, (w * 0.70 - padding - 2) / width, (h * 0.68 - padding - 2) / height))
    width, height = width * scale + padding, height * scale + padding
    left, right = math.ceil(0.08 * w + width / 2), math.floor(0.85 * w - width / 2)
    top, bottom = math.ceil(0.10 * h + height / 2), math.floor(0.78 * h - height / 2)
    x = min(right, max(left, round(w / 2)))
    preferred = min(bottom, max(top, round(seam if seam is not None else 0.62 * h)))
    candidates = [(x, preferred)]
    if previous:
        candidates.append((min(right, max(left, previous[0])), min(bottom, max(top, previous[1]))))
    for y in range(top, bottom + 1, max(1, round(0.015 * h))):
        candidates.extend([(x, y), (left, y), (right, y)])
    candidates.extend([(x, bottom), (left, bottom), (right, bottom)])

    def score(point):
        cx, cy = point
        overlap = 0.0
        for l, t, r, b in faces:
            dx = max(0, min(cx + width / 2, r) - max(cx - width / 2, l))
            dy = max(0, min(cy + height / 2, b) - max(cy - height / 2, t))
            overlap = max(overlap, dx * dy / min(width * height, (r - l) * (b - t)))
        distance = abs(cx - x) / w + abs(cy - preferred) / h
        if previous:
            distance += 1.1 * (abs(cx - previous[0]) / w + abs(cy - previous[1]) / h)
        return overlap, distance

    cx, cy = min(candidates, key=score)
    return {
        "x": cx,
        "y": cy,
        "scale": scale,
        "width": width,
        "height": height,
        "slot": "divider" if cy == seam else "safe",
        "face_overlap": round(score((cx, cy))[0], 4),
    }


def _rewrite(body, pos, style):
    scale = pos["scale"]
    base_scale = rf"\fscx{float(style[11]) * scale:.3f}\fscy{float(style[12]) * scale:.3f}"

    def adjust(match):
        tags = _POSITION.sub("", match.group()[1:-1])
        if scale < 1:
            tags = re.sub(
                r"\\fsc([xy])(\d+(?:\.\d+)?)", lambda m: rf"\fsc{m[1]}{float(m[2]) * scale:.3f}", tags
            )
            tags = re.sub(r"\\r[^\\]*", lambda m: m[0] + base_scale, tags)
        return "{" + tags + "}" if tags else ""

    prefix = rf"\an5\pos({pos['x']},{pos['y']})"
    if scale < 1:
        prefix += base_scale
    return "{" + prefix + "}" + _TAGS.sub(adjust, body)


def place_ass(source, destination, transitions, track, output_size, *, seams_only=False):
    """Map centisecond cuts to (layout key, optional output-pixel seam)."""
    text = Path(source).read_text(encoding="utf-8", errors="replace")

    def resolution(axis, default):
        match = re.search(rf"(?m)^PlayRes{axis}:\s*(\d+)", text)
        return int(match[1]) or default if match else default

    w, h = resolution("X", 1080), resolution("Y", 1920)
    sx, sy = w / output_size[0], h / output_size[1]
    times = sorted(transitions)
    samples = sorted((round(float(s["t"]) * 100, 5), s["face_box"]) for s in track if s.get("face_box"))
    sample_times = [s[0] for s in samples]
    styles = {}
    default = [
        "Default",
        "",
        "64",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "100",
        "100",
        "0",
        "0",
        "1",
        "4",
        "2",
    ]
    lines, groups = [], []
    for line in text.splitlines():
        if line.startswith("Style:"):
            style = line[6:].strip().split(",")
            if len(style) >= 18:
                styles[style[0]] = style
        fields = line.split(",", 9)
        if not line.startswith("Dialogue:") or len(fields) != 10:
            lines.append(line)
            continue
        # The title card owns its fixed top-center placement and timing.
        if fields[3].strip() == "Title":
            lines.append(line)
            continue
        start, end = _cs(fields[1]), _cs(fields[2])
        body = fields[9]
        visible = _TAGS.sub("", body).strip()
        if (
            start is None
            or end is None
            or end <= start
            or not visible
            or re.search(r"\\(?:move\(|p[1-9])", body)
        ):
            lines.append(line)
            continue
        style = styles.get(fields[3].strip(), default)
        try:
            bounds = _bounds(body, style)
        except (ValueError, OverflowError):
            lines.append(line)
            continue
        cuts = [] if _TIMED.search(body) else [t for t in times if start < t < end]
        for a, b in zip([start, *cuts], [*cuts, end]):
            i = bisect.bisect_right(times, a) - 1
            seam = transitions[times[i]][1] if i >= 0 else None
            if i + 1 < len(times) and times[i + 1] < b:
                seam = None
            piece = fields.copy()
            if cuts:
                piece[1:3] = [_timestamp(a), _timestamp(b)]
            if seams_only and seam is None:
                lines.append(",".join(piece))
                continue
            key = (i, visible, fields[0], fields[3])
            if not groups or groups[-1]["key"] != key or groups[-1]["end"] != a:
                groups.append({"key": key, "start": a, "seam": seam, "events": []})
            groups[-1]["end"] = b
            groups[-1]["events"].append((len(lines), piece, bounds, style))
            lines.append(None)

    layout = []
    previous = None
    for index, group in enumerate(groups):
        a, b = group["start"], group["end"]
        events = group["events"]
        width, height, padding = map(max, zip(*(e[2] for e in events)))
        faces = [
            (l * sx, t * sy, r * sx, bottom * sy)
            for _, (l, t, r, bottom) in samples[
                bisect.bisect_left(sample_times, a) : bisect.bisect_left(sample_times, b)
            ]
            if r > l and bottom > t
        ]
        seam = group["seam"]
        if index and (
            groups[index - 1]["key"][0] != group["key"][0] or a - groups[index - 1]["end"] > 100
        ):
            previous = None
        pos = _place(
            width,
            height,
            padding,
            (w, h),
            faces,
            round(seam * sy) if seam is not None else None,
            previous,
        )
        previous = (pos["x"], pos["y"])
        # Report in rendered pixel coordinates, independent of ASS PlayRes.
        output_pos = dict(x=pos["x"]/sx, y=pos["y"]/sy,
                          width=pos["width"]/sx, height=pos["height"]/sy)
        layout.append(dict(group_id=index, start=a / 100, end=b / 100, output_box=output_pos, **pos))
        for line_index, fields, _, style in events:
            fields[9] = _rewrite(fields[9], pos, style)
            lines[line_index] = ",".join(fields)
    if not layout:
        return source, []
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return destination, layout
