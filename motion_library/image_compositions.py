"""Image composition components: ``collage_card`` and ``split_frame``."""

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

_CARD_OFFSETS: tuple[tuple[float, float, float], ...] = (
    (-26.0, 12.0, -6.0),
    (26.0, -8.0, 5.0),
    (0.0, 0.0, -1.5),
    (12.0, 18.0, 3.0),
)


def collage_card(
    images: Sequence[str],
    *,
    element_id: str = "ml-collage-card",
    caption: str = "",
    start_s: float = 0.0,
    duration_s: float = 3.0,
    card_width_px: int = 440,
    card_height_px: int = 540,
    bg_color: str = "#0F172A",
    border_color: str = "rgba(255, 255, 255, 0.20)",
    accent_color: str = "#FACC15",
    font_family: str = "Inter, system-ui, -apple-system, sans-serif",
    x_pct: float = 50.0,
    y_pct: float = 48.0,
) -> MotionSnippet:
    """Build a fanned multi-photo collage card with staggered entrance."""
    clean_imgs = [str(u).strip() for u in images if str(u or "").strip()]
    if not clean_imgs:
        raise ValueError("collage_card requires at least one image source")
    clean_imgs = clean_imgs[:4]
    start, dur = validate_timing(start_s, duration_s)
    eid = sanitize_id(element_id, "ml-collage-card")

    cards_html: list[str] = []
    for idx, src in enumerate(clean_imgs):
        dx, dy, rot = _CARD_OFFSETS[idx % len(_CARD_OFFSETS)]
        cards_html.append(
            f'  <div class="ml-cc-item" data-idx="{idx}" '
            f'style="--cc-dx:{fmt_num(dx)}px; --cc-dy:{fmt_num(dy)}px; '
            f'--cc-rot:{fmt_num(rot)}deg;">\n'
            f'    <img src="{esc_html(src)}" alt="Collage item {idx + 1}" />\n'
            "  </div>"
        )

    cap_html = (
        f'\n  <div class="ml-cc-caption">{esc_html(caption.strip())}</div>'
        if str(caption or "").strip()
        else ""
    )

    html = (
        f'<div id="{eid}" class="ml-collage-card" data-component="collage_card">\n'
        f"{chr(10).join(cards_html)}"
        f"{cap_html}\n"
        "</div>"
    )

    css = f"""#{eid} {{
  position: absolute;
  left: {fmt_num(x_pct)}%;
  top: {fmt_num(y_pct)}%;
  width: {int(card_width_px)}px;
  height: {int(card_height_px)}px;
  transform: translate(-50%, -50%);
  pointer-events: none;
  z-index: 25;
}}
#{eid} .ml-cc-item {{
  position: absolute;
  inset: 0;
  border-radius: 24px;
  overflow: hidden;
  background: {bg_color};
  border: 3px solid {border_color};
  box-shadow: 0 24px 48px rgba(0, 0, 0, 0.45);
  transform: translate(var(--cc-dx), var(--cc-dy)) rotate(var(--cc-rot));
  will-change: transform, opacity;
}}
#{eid} .ml-cc-item img {{
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}}
#{eid} .ml-cc-caption {{
  position: absolute;
  left: 16px;
  right: 16px;
  bottom: -54px;
  text-align: center;
  font-family: {font_family};
  font-size: 26px;
  font-weight: 700;
  color: {accent_color};
  text-shadow: 0 6px 20px rgba(0, 0, 0, 0.6);
}}"""

    in_d = min(0.35, dur * 0.35)
    out_d = min(0.24, dur * 0.25)
    exit_t = max(start + in_d, start + dur - out_d)

    gsap = (
        f"{timeline_preamble('tl')}\n"
        f'tl.fromTo("#{eid} .ml-cc-item", '
        '{ opacity: 0, scale: 0.82, y: 40 }, '
        f'{{ opacity: 1, scale: 1, y: 0, duration: {fmt_num(in_d)}, '
        f'stagger: 0.08, ease: "back.out(1.4)" }}, {fmt_num(start)});\n'
        f'tl.to({esc_js("#" + eid)}, '
        f'{{ opacity: 0, scale: 0.94, duration: {fmt_num(out_d)}, ease: "power2.in" }}, '
        f"{fmt_num(exit_t)});"
    )

    return MotionSnippet(
        name="collage_card",
        category="image_compositions",
        element_id=eid,
        html=html,
        css=css,
        gsap=gsap,
        start_s=start,
        duration_s=dur,
        metadata={"image_count": len(clean_imgs)},
    )


def split_frame(
    left_src: str,
    right_src: str,
    *,
    element_id: str = "ml-split-frame",
    left_label: str = "",
    right_label: str = "",
    split_pct: float = 50.0,
    orientation: str = "vertical",
    divider_color: str = "#FFFFFF",
    divider_width_px: int = 4,
    start_s: float = 0.0,
    duration_s: float = 3.0,
    font_family: str = "Inter, system-ui, -apple-system, sans-serif",
) -> MotionSnippet:
    """Build a 2-pane split-frame comparison with animated clip-path wipe."""
    left_clean = str(left_src or "").strip()
    right_clean = str(right_src or "").strip()
    if not left_clean or not right_clean:
        raise ValueError("split_frame requires both left_src and right_src")
    if orientation not in {"vertical", "horizontal"}:
        raise ValueError("orientation must be 'vertical' or 'horizontal'")
    if split_pct <= 0.0 or split_pct >= 100.0:
        raise ValueError("split_pct must be strictly between 0 and 100")

    start, dur = validate_timing(start_s, duration_s)
    eid = sanitize_id(element_id, "ml-split-frame")

    l_lbl = (
        f'<span class="ml-sf-tag ml-sf-tag-a">{esc_html(left_label.strip())}</span>'
        if str(left_label or "").strip()
        else ""
    )
    r_lbl = (
        f'<span class="ml-sf-tag ml-sf-tag-b">{esc_html(right_label.strip())}</span>'
        if str(right_label or "").strip()
        else ""
    )

    html = (
        f'<div id="{eid}" class="ml-split-frame ml-sf-{orientation}" '
        'data-component="split_frame">\n'
        '  <div class="ml-sf-pane ml-sf-pane-a">\n'
        f'    <img src="{esc_html(left_clean)}" alt="Split pane A" />\n'
        f"    {l_lbl}\n"
        "  </div>\n"
        '  <div class="ml-sf-pane ml-sf-pane-b">\n'
        f'    <img src="{esc_html(right_clean)}" alt="Split pane B" />\n'
        f"    {r_lbl}\n"
        "  </div>\n"
        '  <div class="ml-sf-divider"></div>\n'
        "</div>"
    )

    if orientation == "vertical":
        pane_a_clip = f"inset(0 {fmt_num(100.0 - split_pct)}% 0 0)"
        pane_b_clip = f"inset(0 0 0 {fmt_num(split_pct)}%)"
        div_css = (
            f"left: {fmt_num(split_pct)}%; top: 0; bottom: 0; "
            f"width: {int(divider_width_px)}px; transform: translateX(-50%);"
        )
        tag_a_pos = "left: 24px; top: 24px;"
        tag_b_pos = "right: 24px; top: 24px;"
    else:
        pane_a_clip = f"inset(0 0 {fmt_num(100.0 - split_pct)}% 0)"
        pane_b_clip = f"inset({fmt_num(split_pct)}% 0 0 0)"
        div_css = (
            f"top: {fmt_num(split_pct)}%; left: 0; right: 0; "
            f"height: {int(divider_width_px)}px; transform: translateY(-50%);"
        )
        tag_a_pos = "left: 24px; top: 24px;"
        tag_b_pos = "left: 24px; bottom: 24px;"

    css = f"""#{eid} {{
  position: absolute;
  inset: 0;
  overflow: hidden;
  pointer-events: none;
  z-index: 20;
}}
#{eid} .ml-sf-pane {{
  position: absolute;
  inset: 0;
  will-change: clip-path, opacity;
}}
#{eid} .ml-sf-pane img {{
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}}
#{eid} .ml-sf-pane-a {{
  clip-path: {pane_a_clip};
}}
#{eid} .ml-sf-pane-b {{
  clip-path: {pane_b_clip};
}}
#{eid} .ml-sf-divider {{
  position: absolute;
  {div_css}
  background: {divider_color};
  box-shadow: 0 0 18px rgba(0, 0, 0, 0.45);
}}
#{eid} .ml-sf-tag {{
  position: absolute;
  padding: 8px 16px;
  border-radius: 10px;
  background: rgba(15, 23, 42, 0.78);
  color: #FFFFFF;
  font-family: {font_family};
  font-size: 24px;
  font-weight: 700;
}}
#{eid} .ml-sf-tag-a {{ {tag_a_pos} }}
#{eid} .ml-sf-tag-b {{ {tag_b_pos} }}"""

    in_d = min(0.32, dur * 0.3)
    out_d = min(0.24, dur * 0.25)
    exit_t = max(start + in_d, start + dur - out_d)

    gsap = (
        f"{timeline_preamble('tl')}\n"
        f'tl.fromTo({esc_js("#" + eid)}, '
        '{ opacity: 0 }, '
        f'{{ opacity: 1, duration: {fmt_num(in_d)}, ease: "power2.out" }}, '
        f"{fmt_num(start)});\n"
        f'tl.to({esc_js("#" + eid)}, '
        f'{{ opacity: 0, duration: {fmt_num(out_d)}, ease: "power2.in" }}, '
        f"{fmt_num(exit_t)});"
    )

    return MotionSnippet(
        name="split_frame",
        category="image_compositions",
        element_id=eid,
        html=html,
        css=css,
        gsap=gsap,
        start_s=start,
        duration_s=dur,
        metadata={"orientation": orientation, "split_pct": split_pct},
    )
