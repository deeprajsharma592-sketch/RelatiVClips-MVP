"""Graphics motion components: ``stat_counter``, ``progress_bar``, and ``badge``."""

from __future__ import annotations

import math

from motion_library.base import (
    MotionSnippet,
    esc_html,
    esc_js,
    fmt_num,
    sanitize_id,
    timeline_preamble,
    validate_timing,
)


def stat_counter(
    value: float,
    *,
    element_id: str = "ml-stat-counter",
    label: str = "",
    prefix: str = "",
    suffix: str = "",
    start_value: float = 0.0,
    decimals: int = 0,
    start_s: float = 0.0,
    duration_s: float = 2.5,
    count_duration_s: float = 1.2,
    font_size_px: int = 96,
    color: str = "#FFFFFF",
    label_color: str = "rgba(255, 255, 255, 0.78)",
    accent_color: str = "#22C55E",
    font_family: str = "Inter, system-ui, -apple-system, sans-serif",
    x_pct: float = 50.0,
    y_pct: float = 42.0,
) -> MotionSnippet:
    """Build an animated numeric stat counter with deterministic GSAP proxy tween."""
    target = float(value)
    init_val = float(start_value)
    if not math.isfinite(target) or not math.isfinite(init_val):
        raise ValueError("stat_counter value and start_value must be finite")
    if decimals < 0 or decimals > 4:
        raise ValueError("decimals must be between 0 and 4")
    start, dur = validate_timing(start_s, duration_s)
    eid = sanitize_id(element_id, "ml-stat-counter")

    label_html = (
        f'\n  <div class="ml-sc-label">{esc_html(label.strip())}</div>'
        if str(label or "").strip()
        else ""
    )

    html = (
        f'<div id="{eid}" class="ml-stat-counter" data-component="stat_counter">\n'
        '  <div class="ml-sc-number">\n'
        f'    <span class="ml-sc-prefix">{esc_html(prefix)}</span>'
        f'<span class="ml-sc-val">{fmt_num(init_val, decimals)}</span>'
        f'<span class="ml-sc-suffix">{esc_html(suffix)}</span>\n'
        "  </div>"
        f"{label_html}\n"
        "</div>"
    )

    css = f"""#{eid} {{
  position: absolute;
  left: {fmt_num(x_pct)}%;
  top: {fmt_num(y_pct)}%;
  transform: translate(-50%, -50%);
  text-align: center;
  font-family: {font_family};
  pointer-events: none;
  will-change: transform, opacity;
  z-index: 30;
}}
#{eid} .ml-sc-number {{
  font-size: {int(font_size_px)}px;
  font-weight: 900;
  line-height: 1.0;
  letter-spacing: -0.03em;
  font-variant-numeric: tabular-nums;
  color: {color};
  text-shadow: 0 10px 30px rgba(0, 0, 0, 0.45);
}}
#{eid} .ml-sc-prefix, #{eid} .ml-sc-suffix {{
  color: {accent_color};
}}
#{eid} .ml-sc-label {{
  margin-top: 12px;
  font-size: {max(20, int(round(font_size_px * 0.28)))}px;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: {label_color};
}}"""

    in_d = min(0.28, dur * 0.25)
    out_d = min(0.22, dur * 0.25)
    count_d = min(max(0.2, float(count_duration_s)), max(0.2, dur - out_d))
    exit_t = max(start + in_d, start + dur - out_d)

    gsap = (
        f"{timeline_preamble('tl')}\n"
        f'var valEl = document.querySelector("#{eid} .ml-sc-val");\n'
        f"var proxy = {{ val: {fmt_num(init_val, 4)} }};\n"
        f'tl.fromTo({esc_js("#" + eid)}, '
        '{ opacity: 0, scale: 0.85, y: 20 }, '
        f'{{ opacity: 1, scale: 1, y: 0, duration: {fmt_num(in_d)}, '
        f'ease: "back.out(1.5)" }}, {fmt_num(start)});\n'
        f"tl.to(proxy, {{ val: {fmt_num(target, 4)}, duration: {fmt_num(count_d)}, "
        'ease: "power2.out", onUpdate: function() {\n'
        f"  if (valEl) valEl.textContent = proxy.val.toFixed({int(decimals)});\n"
        f"}} }}, {fmt_num(start)});\n"
        f'tl.to({esc_js("#" + eid)}, '
        f'{{ opacity: 0, y: -16, duration: {fmt_num(out_d)}, ease: "power2.in" }}, '
        f"{fmt_num(exit_t)});"
    )

    return MotionSnippet(
        name="stat_counter",
        category="graphics",
        element_id=eid,
        html=html,
        css=css,
        gsap=gsap,
        start_s=start,
        duration_s=dur,
        metadata={"value": target, "decimals": decimals},
    )


def progress_bar(
    progress: float = 1.0,
    *,
    element_id: str = "ml-progress-bar",
    label: str = "",
    start_s: float = 0.0,
    duration_s: float = 2.5,
    fill_duration_s: float = 1.2,
    width_px: int = 680,
    height_px: int = 18,
    track_color: str = "rgba(255, 255, 255, 0.16)",
    fill_color: str = "#38BDF8",
    text_color: str = "#FFFFFF",
    show_pct: bool = True,
    font_family: str = "Inter, system-ui, -apple-system, sans-serif",
    x_pct: float = 50.0,
    y_pct: float = 74.0,
) -> MotionSnippet:
    """Build a GPU-accelerated ``scaleX`` progress bar with optional percentage."""
    pct_norm = float(progress)
    if not math.isfinite(pct_norm) or pct_norm < 0.0 or pct_norm > 1.0:
        raise ValueError(f"progress must be between 0.0 and 1.0, got {progress!r}")
    start, dur = validate_timing(start_s, duration_s)
    eid = sanitize_id(element_id, "ml-progress-bar")

    pct_int = int(round(pct_norm * 100))
    header_html = ""
    if str(label or "").strip() or show_pct:
        lbl = esc_html(label.strip()) if str(label or "").strip() else ""
        pct_span = f'<span class="ml-pb-pct">{pct_int}%</span>' if show_pct else ""
        header_html = (
            '  <div class="ml-pb-head">\n'
            f'    <span class="ml-pb-label">{lbl}</span>\n'
            f"    {pct_span}\n"
            "  </div>\n"
        )

    html = (
        f'<div id="{eid}" class="ml-progress-bar" data-component="progress_bar">\n'
        f"{header_html}"
        '  <div class="ml-pb-track">\n'
        '    <div class="ml-pb-fill"></div>\n'
        "  </div>\n"
        "</div>"
    )

    css = f"""#{eid} {{
  position: absolute;
  left: {fmt_num(x_pct)}%;
  top: {fmt_num(y_pct)}%;
  transform: translate(-50%, -50%);
  width: {int(width_px)}px;
  font-family: {font_family};
  pointer-events: none;
  will-change: transform, opacity;
  z-index: 30;
}}
#{eid} .ml-pb-head {{
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 10px;
  font-size: 24px;
  font-weight: 700;
  color: {text_color};
}}
#{eid} .ml-pb-track {{
  width: 100%;
  height: {int(height_px)}px;
  border-radius: 9999px;
  background: {track_color};
  overflow: hidden;
}}
#{eid} .ml-pb-fill {{
  width: 100%;
  height: 100%;
  border-radius: 9999px;
  background: {fill_color};
  transform-origin: left center;
  transform: scaleX(0);
  will-change: transform;
}}"""

    in_d = min(0.24, dur * 0.25)
    out_d = min(0.20, dur * 0.25)
    fill_d = min(max(0.2, float(fill_duration_s)), max(0.2, dur - out_d))
    exit_t = max(start + in_d, start + dur - out_d)

    gsap = (
        f"{timeline_preamble('tl')}\n"
        f'tl.fromTo({esc_js("#" + eid)}, '
        '{ opacity: 0, y: 16 }, '
        f'{{ opacity: 1, y: 0, duration: {fmt_num(in_d)}, ease: "power2.out" }}, '
        f"{fmt_num(start)});\n"
        f'tl.fromTo("#{eid} .ml-pb-fill", '
        '{ scaleX: 0 }, '
        f'{{ scaleX: {fmt_num(pct_norm, 4)}, duration: {fmt_num(fill_d)}, '
        f'ease: "power3.out" }}, {fmt_num(start + 0.05)});\n'
        f'tl.to({esc_js("#" + eid)}, '
        f'{{ opacity: 0, duration: {fmt_num(out_d)}, ease: "power2.in" }}, '
        f"{fmt_num(exit_t)});"
    )

    return MotionSnippet(
        name="progress_bar",
        category="graphics",
        element_id=eid,
        html=html,
        css=css,
        gsap=gsap,
        start_s=start,
        duration_s=dur,
        metadata={"progress": pct_norm},
    )


_BADGE_VARIANTS: dict[str, tuple[str, str, str]] = {
    "accent": ("rgba(56, 189, 248, 0.18)", "#7DD3FC", "rgba(56, 189, 248, 0.55)"),
    "success": ("rgba(34, 197, 94, 0.18)", "#86EFAC", "rgba(34, 197, 94, 0.55)"),
    "warning": ("rgba(250, 204, 21, 0.18)", "#FDE047", "rgba(250, 204, 21, 0.55)"),
    "danger": ("rgba(239, 68, 68, 0.20)", "#FCA5A5", "rgba(239, 68, 68, 0.60)"),
    "neutral": ("rgba(255, 255, 255, 0.12)", "#F8FAFC", "rgba(255, 255, 255, 0.30)"),
}


def badge(
    text: str,
    *,
    element_id: str = "ml-badge",
    variant: str = "accent",
    bg_color: str | None = None,
    text_color: str | None = None,
    border_color: str | None = None,
    icon_svg: str | None = None,
    start_s: float = 0.0,
    duration_s: float = 2.0,
    font_size_px: int = 24,
    font_family: str = "Inter, system-ui, -apple-system, sans-serif",
    x_pct: float = 50.0,
    y_pct: float = 14.0,
) -> MotionSnippet:
    """Build a crisp status/topic badge with SVG icon and spring entrance."""
    clean_text = str(text or "").strip()
    if not clean_text:
        raise ValueError("badge requires non-empty text")
    if variant not in _BADGE_VARIANTS:
        raise ValueError(f"unknown badge variant {variant!r}; expected one of {tuple(_BADGE_VARIANTS)}")
    start, dur = validate_timing(start_s, duration_s)
    eid = sanitize_id(element_id, "ml-badge")

    def_bg, def_fg, def_border = _BADGE_VARIANTS[variant]
    bg = bg_color or def_bg
    fg = text_color or def_fg
    bd = border_color or def_border

    default_svg = (
        '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">'
        f'<path d="M8 1l1.9 4.6L15 6.3l-3.7 3.4.9 5.3L8 12.4 3.8 15l.9-5.3L1 6.3l5.1-.7z" '
        f'fill="{esc_html(fg)}"/></svg>'
    )
    icon_markup = icon_svg.strip() if icon_svg else default_svg

    html = (
        f'<div id="{eid}" class="ml-badge" data-component="badge" data-variant="{variant}">\n'
        f'  <span class="ml-badge-icon">{icon_markup}</span>\n'
        f'  <span class="ml-badge-text">{esc_html(clean_text)}</span>\n'
        "</div>"
    )

    css = f"""#{eid} {{
  position: absolute;
  left: {fmt_num(x_pct)}%;
  top: {fmt_num(y_pct)}%;
  transform: translate(-50%, -50%);
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 10px 20px;
  border-radius: 9999px;
  background: {bg};
  border: 1.5px solid {bd};
  color: {fg};
  font-family: {font_family};
  font-size: {int(font_size_px)}px;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  white-space: nowrap;
  pointer-events: none;
  will-change: transform, opacity;
  z-index: 32;
}}
#{eid} .ml-badge-icon {{
  display: inline-flex;
  align-items: center;
}}"""

    in_d = min(0.24, dur * 0.35)
    out_d = min(0.18, dur * 0.3)
    exit_t = max(start + in_d, start + dur - out_d)

    gsap = (
        f"{timeline_preamble('tl')}\n"
        f'tl.fromTo({esc_js("#" + eid)}, '
        '{ opacity: 0, scale: 0.78, y: -12 }, '
        f'{{ opacity: 1, scale: 1, y: 0, duration: {fmt_num(in_d)}, '
        f'ease: "back.out(1.8)" }}, {fmt_num(start)});\n'
        f'tl.to({esc_js("#" + eid)}, '
        f'{{ opacity: 0, scale: 0.9, duration: {fmt_num(out_d)}, ease: "power2.in" }}, '
        f"{fmt_num(exit_t)});"
    )

    return MotionSnippet(
        name="badge",
        category="graphics",
        element_id=eid,
        html=html,
        css=css,
        gsap=gsap,
        start_s=start,
        duration_s=dur,
        metadata={"variant": variant, "text": clean_text},
    )
