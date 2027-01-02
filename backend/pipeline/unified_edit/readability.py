"""Contrast pairs and normalized overlay bounds in the final vertical frame."""
from __future__ import annotations

from .metric_cards import contrast_ratio, pick_readable_text

SWATCHES = {
    "ink": ("#FAF8F3", "#141519"),
    "paper": ("#141519", "#FAF8F3"),
    "cobalt": ("#FFFFFF", "#2546D8"),
    "lemon": ("#141519", "#FFDA68"),
    "mint": ("#141519", "#9CE9CF"),
}


def readable(foreground, background):
    if contrast_ratio(foreground, background) >= 4.5:
        return foreground
    return pick_readable_text(background, "#000000", "#FFFFFF")


def check_regions(params):
    """Boxes use [left, top, right, bottom] after crop. Missing observations stay unknown."""
    boxes = {}
    for name in ("face", "product", "screen", "card", "chapter", "title", "caption"):
        raw = params.get(f"{name}_bounds")
        if raw is None:
            continue
        try:
            left, top, right, bottom = map(float, raw)
            if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
                raise ValueError
        except (TypeError, ValueError):
            yield f"Invalid {name} bounds"
            continue
        if name in ("chapter", "title", "caption"):
            if top < .06 or bottom > .91 or left < .04 or right > .95:
                yield f"{name} outside safe margins"
            for other, (x, y, r, b) in boxes.items():
                if left < r and right > x and top < b and bottom > y:
                    yield f"{name} overlaps {other}"
        boxes[name] = left, top, right, bottom
