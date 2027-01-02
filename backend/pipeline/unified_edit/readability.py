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
