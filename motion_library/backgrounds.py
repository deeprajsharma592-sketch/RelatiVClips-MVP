"""Background motion components: ``gradient_mesh`` and ``subtle_grid``."""

from __future__ import annotations

from typing import Sequence

from motion_library.base import (
    MotionSnippet,
    esc_html,
    esc_js,
    fmt_num,
    sanitize_id,
    timeline_preamble,
    validate_timing,
)


def gradient_mesh(
    *,
    element_id: str = "ml-gradient-mesh",
    colors: Sequence[str] = ("#0F172A", "#1E1B4B", "#0EA5E9", "#EC4899"),
    start_s: float = 0.0,
    duration_s: float = 4.0,
    opacity: float = 0.9,
    blur_px: int = 96,
) -> MotionSnippet:
    """Build a deterministic animated multi-blob gradient mesh background."""
    if len(colors) < 2:
        raise ValueError("gradient_mesh requires at least 2 colors")
    start, dur = validate_timing(start_s, duration_s)
    eid = sanitize_id(element_id, "ml-gradient-mesh")

    base_bg = colors[0]
    blob_colors = list(colors[1:4])
    while len(blob_colors) < 3:
        blob_colors.append(colors[-1])

    html = (
        f'<div id="{eid}" class="ml-gradient-mesh" data-component="gradient_mesh">\n'
        '  <div class="ml-gm-blob ml-gm-b1"></div>\n'
        '  <div class="ml-gm-blob ml-gm-b2"></div>\n'
        '  <div class="ml-gm-blob ml-gm-b3"></div>\n'
        "</div>"
    )

    css = f"""#{eid} {{
  position: absolute;
  inset: 0;
  overflow: hidden;
  background: {base_bg};
  opacity: {fmt_num(opacity)};
  pointer-events: none;
  z-index: 1;
}}
#{eid} .ml-gm-blob {{
  position: absolute;
  border-radius: 9999px;
  filter: blur({int(blur_px)}px);
  will-change: transform;
}}
#{eid} .ml-gm-b1 {{
  width: 720px; height: 720px;
  left: -120px; top: -100px;
  background: radial-gradient(circle, {blob_colors[0]} 0%, transparent 72%);
}}
#{eid} .ml-gm-b2 {{
  width: 680px; height: 680px;
  right: -140px; top: 34%;
  background: radial-gradient(circle, {blob_colors[1]} 0%, transparent 72%);
}}
#{eid} .ml-gm-b3 {{
  width: 760px; height: 760px;
  left: 12%; bottom: -180px;
  background: radial-gradient(circle, {blob_colors[2]} 0%, transparent 72%);
}}"""

    gsap = (
        f"{timeline_preamble('tl')}\n"
        f'tl.to("#{eid} .ml-gm-b1", '
        f'{{ x: 90, y: 60, scale: 1.12, duration: {fmt_num(dur)}, ease: "sine.inOut" }}, '
        f"{fmt_num(start)});\n"
        f'tl.to("#{eid} .ml-gm-b2", '
        f'{{ x: -80, y: -50, scale: 0.92, duration: {fmt_num(dur)}, ease: "sine.inOut" }}, '
        f"{fmt_num(start)});\n"
        f'tl.to("#{eid} .ml-gm-b3", '
        f'{{ x: 50, y: -70, scale: 1.08, duration: {fmt_num(dur)}, ease: "sine.inOut" }}, '
        f"{fmt_num(start)});"
    )

    return MotionSnippet(
        name="gradient_mesh",
        category="backgrounds",
        element_id=eid,
        html=html,
        css=css,
        gsap=gsap,
        start_s=start,
        duration_s=dur,
        metadata={"colors": list(colors)},
    )


def subtle_grid(
    *,
    element_id: str = "ml-subtle-grid",
    line_color: str = "rgba(255, 255, 255, 0.08)",
    cell_size_px: int = 48,
    stroke_width: float = 1.0,
    start_s: float = 0.0,
    duration_s: float = 4.0,
    opacity: float = 0.75,
    drift_px: float = 24.0,
) -> MotionSnippet:
    """Build an inline SVG pattern grid background with subtle deterministic drift."""
    if cell_size_px <= 4:
        raise ValueError("cell_size_px must be > 4")
    start, dur = validate_timing(start_s, duration_s)
    eid = sanitize_id(element_id, "ml-subtle-grid")
    pat_id = f"{eid}-pat"
    size = int(cell_size_px)

    html = (
        f'<div id="{eid}" class="ml-subtle-grid" data-component="subtle_grid">\n'
        '  <svg class="ml-sg-svg" width="120%" height="120%" '
        'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">\n'
        "    <defs>\n"
        f'      <pattern id="{esc_html(pat_id)}" width="{size}" height="{size}" '
        'patternUnits="userSpaceOnUse">\n'
        f'        <path d="M {size} 0 L 0 0 0 {size}" fill="none" '
        f'stroke="{esc_html(line_color)}" stroke-width="{fmt_num(stroke_width)}" />\n'
        "      </pattern>\n"
        "    </defs>\n"
        f'    <rect width="100%" height="100%" fill="url(#{esc_html(pat_id)})" />\n'
        "  </svg>\n"
        "</div>"
    )

    css = f"""#{eid} {{
  position: absolute;
  inset: 0;
  overflow: hidden;
  opacity: {fmt_num(opacity)};
  mask-image: radial-gradient(circle at 50% 45%, rgba(0,0,0,1) 30%, rgba(0,0,0,0.15) 90%);
  -webkit-mask-image: radial-gradient(circle at 50% 45%, rgba(0,0,0,1) 30%, rgba(0,0,0,0.15) 90%);
  pointer-events: none;
  z-index: 2;
}}
#{eid} .ml-sg-svg {{
  position: absolute;
  left: -10%;
  top: -10%;
  will-change: transform;
}}"""

    gsap = (
        f"{timeline_preamble('tl')}\n"
        f'tl.fromTo({esc_js("#" + eid + " .ml-sg-svg")}, '
        '{ x: 0, y: 0 }, '
        f'{{ x: {fmt_num(drift_px)}, y: {fmt_num(drift_px)}, '
        f'duration: {fmt_num(dur)}, ease: "none" }}, {fmt_num(start)});'
    )

    return MotionSnippet(
        name="subtle_grid",
        category="backgrounds",
        element_id=eid,
        html=html,
        css=css,
        gsap=gsap,
        start_s=start,
        duration_s=dur,
        metadata={"cell_size_px": size},
    )
