"""Core types, escaping, and HyperFrames timeline helpers for ``motion_library``."""

from __future__ import annotations

import html as _html
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

CANVAS_WIDTH = 1080
CANVAS_HEIGHT = 1920
DEFAULT_FPS = 30
DEFAULT_GSAP_SRC = "https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js"

_ID_CLEAN_RE = re.compile(r"[^a-zA-Z0-9_-]+")

CATEGORIES: tuple[str, ...] = (
    "typography",
    "graphics",
    "image_compositions",
    "backgrounds",
    "motion_presets",
)


def sanitize_id(raw_id: str | None, fallback: str) -> str:
    """Return a deterministic, CSS-safe DOM id."""
    candidate = _ID_CLEAN_RE.sub("-", str(raw_id or "").strip()).strip("-")
    if not candidate:
        candidate = _ID_CLEAN_RE.sub("-", fallback.strip()).strip("-") or "ml-node"
    if not candidate[0].isalpha():
        candidate = f"ml-{candidate}"
    return candidate


def esc_html(value: Any) -> str:
    """Escape text for safe HTML/SVG interpolation."""
    return _html.escape(str(value), quote=True)


def esc_js(value: Any) -> str:
    """Serialize a Python value as a safe JavaScript literal."""
    return json.dumps(value)


def validate_timing(start_s: float, duration_s: float) -> tuple[float, float]:
    """Validate finite non-negative start and positive duration in seconds."""
    start = float(start_s)
    dur = float(duration_s)
    if not math.isfinite(start) or start < 0.0:
        raise ValueError(f"start_s must be a finite non-negative number, got {start_s!r}")
    if not math.isfinite(dur) or dur <= 0.0:
        raise ValueError(f"duration_s must be a finite positive number, got {duration_s!r}")
    return round(start, 4), round(dur, 4)


def fmt_num(value: float, digits: int = 3) -> str:
    """Format a finite float cleanly without trailing zeros."""
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"expected finite number, got {value!r}")
    rounded = round(num, digits)
    if rounded == 0.0:
        rounded = 0.0
    return f"{rounded:g}"


def timeline_preamble(var_name: str = "tl") -> str:
    """Return JS that attaches to or initializes ``window.__timelines["main"]``."""
    return (
        "window.__timelines = window.__timelines || {};\n"
        f'var {var_name} = window.__timelines["main"] '
        '|| (window.__timelines["main"] = gsap.timeline({ paused: true }));'
    )


@dataclass(frozen=True)
class MotionSnippet:
    """Reusable HTML/CSS/GSAP motion graphics snippet for HyperFrames."""

    name: str
    category: str
    element_id: str
    html: str
    css: str
    gsap: str
    start_s: float = 0.0
    duration_s: float = 1.0
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """Serialize the snippet to a plain dictionary."""
        return {
            "name": self.name,
            "category": self.category,
            "element_id": self.element_id,
            "html": self.html,
            "css": self.css,
            "gsap": self.gsap,
            "start_s": self.start_s,
            "duration_s": self.duration_s,
            "metadata": dict(self.metadata),
        }

    def render_bundle(self) -> str:
        """Render an inline ``<style>`` + HTML + ``<script>`` fragment."""
        parts: list[str] = []
        if self.css.strip():
            parts.append(f"<style>\n{self.css.strip()}\n</style>")
        if self.html.strip():
            parts.append(self.html.strip())
        if self.gsap.strip():
            parts.append(f"<script>\n(function() {{\n{self.gsap.strip()}\n}})();\n</script>")
        return "\n".join(parts)


def to_html_document(
    snippets: Sequence[MotionSnippet],
    *,
    width: int = CANVAS_WIDTH,
    height: int = CANVAS_HEIGHT,
    fps: int = DEFAULT_FPS,
    duration_s: float | None = None,
    title: str = "RelatiV Motion Composition",
    background: str = "#090D16",
    gsap_src: str = DEFAULT_GSAP_SRC,
) -> str:
    """Compose one or more ``MotionSnippet`` instances into a HyperFrames HTML document."""
    if width <= 0 or height <= 0 or fps <= 0:
        raise ValueError("width, height, and fps must be positive integers")

    if duration_s is None:
        max_end = max((s.start_s + s.duration_s for s in snippets), default=1.0)
        total_dur = max(0.1, round(max_end, 4))
    else:
        _, total_dur = validate_timing(0.0, duration_s)

    css_blocks = [
        "*, *::before, *::after { box-sizing: border-box; }",
        (
            "html, body { margin: 0; padding: 0; overflow: hidden; "
            f"width: {width}px; height: {height}px; background: {background}; }}"
        ),
        (
            f"#root {{ position: relative; width: {width}px; height: {height}px; "
            "overflow: hidden; }"
        ),
    ]
    for s in snippets:
        if s.css.strip():
            css_blocks.append(s.css.strip())

    html_blocks = [s.html.strip() for s in snippets if s.html.strip()]

    js_blocks = [
        "window.__timelines = window.__timelines || {};",
        'var tl = window.__timelines["main"] = gsap.timeline({ paused: true });',
    ]
    for s in snippets:
        if s.gsap.strip():
            js_blocks.append(f"(function() {{\n{s.gsap.strip()}\n}})();")

    css_joined = "\n".join(css_blocks)
    html_joined = "\n".join(f"    {line}" for block in html_blocks for line in block.splitlines())
    js_joined = "\n".join(js_blocks)

    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8" />\n'
        f'  <meta name="viewport" content="width={width}, height={height}" />\n'
        f"  <title>{esc_html(title)}</title>\n"
        "  <style>\n"
        f"{css_joined}\n"
        "  </style>\n"
        "</head>\n"
        "<body>\n"
        '  <div id="root"\n'
        '       data-composition-id="main"\n'
        '       data-start="0"\n'
        f'       data-duration="{fmt_num(total_dur)}"\n'
        f'       data-width="{width}"\n'
        f'       data-height="{height}"\n'
        f'       data-fps="{fps}">\n'
        f"{html_joined}\n"
        "  </div>\n"
        f'  <script src="{esc_html(gsap_src)}"></script>\n'
        "  <script>\n"
        f"{js_joined}\n"
        "  </script>\n"
        "</body>\n"
        "</html>\n"
    )
