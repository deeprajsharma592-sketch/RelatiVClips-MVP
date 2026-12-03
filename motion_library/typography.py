"""Typography motion graphics components: ``kinetic_title`` and ``callout_pill``."""

from __future__ import annotations

from motion_library.base import (
    MotionSnippet,
    esc_html,
    esc_js,
    fmt_num,
    sanitize_id,
    timeline_preamble,
    validate_timing,
)


def kinetic_title(
    text: str,
    *,
    element_id: str = "ml-kinetic-title",
    subtitle: str = "",
    accent_word: str | None = None,
    start_s: float = 0.0,
    duration_s: float = 2.4,
    in_dur_s: float = 0.32,
    out_dur_s: float = 0.22,
    stagger_s: float = 0.06,
    font_size_px: int = 84,
    color: str = "#FFFFFF",
    accent_color: str = "#FACC15",
    font_family: str = "Inter, system-ui, -apple-system, sans-serif",
    align: str = "center",
    y_pct: float = 34.0,
) -> MotionSnippet:
    """Build a staggered word-by-word kinetic title with optional accent & subtitle."""
    words = [w for w in str(text or "").strip().split() if w]
    if not words:
        raise ValueError("kinetic_title requires non-empty text")
    start, dur = validate_timing(start_s, duration_s)
    if align not in {"left", "center", "right"}:
        raise ValueError(f"align must be left, center, or right; got {align!r}")

    eid = sanitize_id(element_id, "ml-kinetic-title")
    accent_target = (accent_word or "").strip(" .,!?:;\"'").lower()

    word_spans: list[str] = []
    for word in words:
        is_accent = bool(accent_target) and word.strip(".,!?:;\"'").lower() == accent_target
        cls = "ml-kt-word ml-kt-accent" if is_accent else "ml-kt-word"
        word_spans.append(f'<span class="{cls}">{esc_html(word)}</span>')

    sub_html = (
        f'\n  <div class="ml-kt-sub">{esc_html(subtitle.strip())}</div>'
        if str(subtitle or "").strip()
        else ""
    )

    html = (
        f'<div id="{eid}" class="ml-kinetic-title" data-component="kinetic_title">\n'
        f'  <div class="ml-kt-line">{" ".join(word_spans)}</div>'
        f"{sub_html}\n"
        "</div>"
    )

    css = f"""#{eid} {{
  position: absolute;
  left: 6%;
  right: 6%;
  top: {fmt_num(y_pct)}%;
  transform: translateY(-50%);
  text-align: {align};
  font-family: {font_family};
  pointer-events: none;
  z-index: 30;
}}
#{eid} .ml-kt-line {{
  display: flex;
  flex-wrap: wrap;
  justify-content: { "flex-start" if align == "left" else ("flex-end" if align == "right" else "center") };
  gap: 0.24em;
  font-size: {int(font_size_px)}px;
  font-weight: 800;
  line-height: 1.05;
  letter-spacing: -0.025em;
  color: {color};
  text-shadow: 0 8px 28px rgba(0, 0, 0, 0.48);
}}
#{eid} .ml-kt-word {{
  display: inline-block;
  will-change: transform, opacity;
}}
#{eid} .ml-kt-accent {{
  color: {accent_color};
}}
#{eid} .ml-kt-sub {{
  margin-top: 16px;
  font-size: {max(20, int(round(font_size_px * 0.36)))}px;
  font-weight: 600;
  letter-spacing: 0.01em;
  color: rgba(255, 255, 255, 0.84);
  will-change: transform, opacity;
}}"""

    in_d = min(max(0.12, float(in_dur_s)), dur * 0.6)
    out_d = min(max(0.10, float(out_dur_s)), dur * 0.4)
    exit_t = max(start + in_d, start + dur - out_d)
    stagger = max(0.01, float(stagger_s))

    sub_gsap = ""
    if str(subtitle or "").strip():
        sub_gsap = (
            f'\ntl.fromTo("#{eid} .ml-kt-sub", '
            '{ opacity: 0, y: 18 }, '
            f'{{ opacity: 1, y: 0, duration: {fmt_num(in_d)}, ease: "power2.out" }}, '
            f"{fmt_num(start + stagger)});"
        )

    gsap = (
        f"{timeline_preamble('tl')}\n"
        f'tl.set("#{eid}", {{ opacity: 1 }}, {fmt_num(start)});\n'
        f'tl.fromTo("#{eid} .ml-kt-word", '
        '{ opacity: 0, y: 36, scale: 0.86 }, '
        f'{{ opacity: 1, y: 0, scale: 1, duration: {fmt_num(in_d)}, '
        f'stagger: {fmt_num(stagger)}, ease: "back.out(1.6)" }}, {fmt_num(start)});'
        f"{sub_gsap}\n"
        f'tl.to("#{eid}", {{ opacity: 0, y: -20, duration: {fmt_num(out_d)}, '
        f'ease: "power2.in" }}, {fmt_num(exit_t)});'
    )

    return MotionSnippet(
        name="kinetic_title",
        category="typography",
        element_id=eid,
        html=html,
        css=css,
        gsap=gsap,
        start_s=start,
        duration_s=dur,
        metadata={"word_count": len(words), "accent_word": accent_word or ""},
    )


def callout_pill(
    text: str,
    *,
    element_id: str = "ml-callout-pill",
    icon_svg: str | None = None,
    start_s: float = 0.0,
    duration_s: float = 2.2,
    in_dur_s: float = 0.26,
    out_dur_s: float = 0.2,
    bg_color: str = "rgba(15, 23, 42, 0.88)",
    text_color: str = "#FFFFFF",
    accent_color: str = "#38BDF8",
    border_color: str = "rgba(56, 189, 248, 0.45)",
    font_size_px: int = 34,
    font_family: str = "Inter, system-ui, -apple-system, sans-serif",
    x_pct: float = 50.0,
    y_pct: float = 70.0,
) -> MotionSnippet:
    """Build a compact floating callout pill with an inline SVG indicator."""
    clean_text = str(text or "").strip()
    if not clean_text:
        raise ValueError("callout_pill requires non-empty text")
    start, dur = validate_timing(start_s, duration_s)
    eid = sanitize_id(element_id, "ml-callout-pill")

    default_icon = (
        '<svg class="ml-cp-icon" viewBox="0 0 24 24" width="22" height="22" '
        'aria-hidden="true">'
        f'<circle cx="12" cy="12" r="6" fill="{esc_html(accent_color)}" />'
        "</svg>"
    )
    icon_markup = icon_svg.strip() if icon_svg else default_icon

    html = (
        f'<div id="{eid}" class="ml-callout-pill" data-component="callout_pill">\n'
        f'  <span class="ml-cp-dot">{icon_markup}</span>\n'
        f'  <span class="ml-cp-text">{esc_html(clean_text)}</span>\n'
        "</div>"
    )

    css = f"""#{eid} {{
  position: absolute;
  left: {fmt_num(x_pct)}%;
  top: {fmt_num(y_pct)}%;
  transform: translate(-50%, -50%);
  display: inline-flex;
  align-items: center;
  gap: 12px;
  padding: 14px 26px;
  border-radius: 9999px;
  background: {bg_color};
  border: 2px solid {border_color};
  box-shadow: 0 14px 36px rgba(0, 0, 0, 0.38);
  backdrop-filter: blur(10px);
  font-family: {font_family};
  font-size: {int(font_size_px)}px;
  font-weight: 700;
  color: {text_color};
  white-space: nowrap;
  pointer-events: none;
  will-change: transform, opacity;
  z-index: 32;
}}
#{eid} .ml-cp-dot {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
}}"""

    in_d = min(max(0.12, float(in_dur_s)), dur * 0.5)
    out_d = min(max(0.10, float(out_dur_s)), dur * 0.4)
    exit_t = max(start + in_d, start + dur - out_d)

    gsap = (
        f"{timeline_preamble('tl')}\n"
        f'tl.fromTo({esc_js("#" + eid)}, '
        '{ opacity: 0, scale: 0.82, y: 20 }, '
        f'{{ opacity: 1, scale: 1, y: 0, duration: {fmt_num(in_d)}, '
        f'ease: "back.out(1.7)" }}, {fmt_num(start)});\n'
        f'tl.to({esc_js("#" + eid)}, '
        f'{{ opacity: 0, scale: 0.92, y: -12, duration: {fmt_num(out_d)}, '
        f'ease: "power2.in" }}, {fmt_num(exit_t)});'
    )

    return MotionSnippet(
        name="callout_pill",
        category="typography",
        element_id=eid,
        html=html,
        css=css,
        gsap=gsap,
        start_s=start,
        duration_s=dur,
        metadata={"text": clean_text},
    )
