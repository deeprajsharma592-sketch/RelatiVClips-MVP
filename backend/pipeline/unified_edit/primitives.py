"""The 6 shared, configurable Scene Primitives for RelatiV's Unified Editing Engine.

Every primitive inherits the timeline's Global ArtDirectionLock so mixed-beat edits
stay visually cohesive while allowing radically different looks purely via JSON.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageOps

from .metric_cards import draw_metric_card, is_metric_card_kind
from .readability import SWATCHES, readable
from .mock_ui import draw_mock_ui, is_mock_ui_kind
from .schema import ArtDirectionLock, CameraSegment, CaptionBeat, Scene, UnifiedTimeline
from .surfaces import (
    AssetCache,
    FontBank,
    apply_shade,
    clamp01,
    cover_crop_with_motion,
    draw_centered_text,
    draw_organic_stroke,
    ease_out_cubic,
    fit_text_block,
    has_devanagari,
    hex_to_rgb,
    make_textured_surface,
    measure_text_width,
    surface_colors,
)


def _crop_speaker_frame(
    raw_frame: Image.Image,
    target_w: int,
    target_h: int,
    crop_x: float = 0.5,
    crop_y: float = 0.5,
    flip_x: bool = False,
    motion: str = "none",
    zoom_amount: float = 0.05,
    progress: float = 0.0,
    fit_mode: str = "cover",
    fit_y_norm: float = 0.06,
    bg_hex: str = "#0C101C",
) -> Image.Image:
    """Safely frame raw speaker footage to vertical target with optional flip, fit_width & camera motion."""
    from PIL import ImageEnhance, ImageFilter

    src = ImageOps.mirror(raw_frame) if flip_x else raw_frame
    p = clamp01(progress)
    amt = max(0.0, min(0.35, float(zoom_amount)))

    u, v = clamp01(crop_x), clamp01(crop_y)
    if motion == "push_in":
        zoom = 1.0 + amt * p
    elif motion == "pull_out":
        zoom = (1.0 + amt) - amt * p
    elif motion == "punch_in":
        zoom = 1.0 + amt
    elif motion == "drift_left":
        zoom = 1.0 + max(0.05, amt)
        u = clamp01(crop_x + 0.03 * (0.5 - p))
    elif motion == "drift_right":
        zoom = 1.0 + max(0.05, amt)
        u = clamp01(crop_x - 0.03 * (0.5 - p))
    else:
        zoom = 1.0

    src_w, src_h = src.size
    if fit_mode == "fit_width":
        # Preserve 100% of horizontal frame width (ideal for 3:4 product demos) over a dark blurred backdrop.
        bg = ImageOps.fit(src, (target_w, target_h), Image.Resampling.BILINEAR)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=28))
        bg = ImageEnhance.Brightness(bg).enhance(0.32)
        fg_w = target_w
        fg_h = min(target_h, int(round(target_w * src_h / max(1, src_w))))
        if zoom > 1.001:
            cw = src_w / zoom
            ch = src_h / zoom
            x0 = max(0.0, min(src_w - cw, u * src_w - cw / 2.0))
            y0 = max(0.0, min(src_h - ch, v * src_h - ch / 2.0))
            fg = src.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize(
                (fg_w, fg_h), Image.Resampling.BICUBIC
            )
        else:
            fg = src.resize((fg_w, fg_h), Image.Resampling.BICUBIC)
        y_top = max(0, min(target_h - fg_h, int(round(target_h * fit_y_norm))))
        bg.paste(fg, (0, y_top))
        return bg

    target_ar = target_w / target_h
    src_ar = src_w / src_h

    if src_ar > target_ar:
        base_h = float(src_h)
        base_w = base_h * target_ar
    else:
        base_w = float(src_w)
        base_h = base_w / target_ar

    crop_w = base_w / zoom
    crop_h = base_h / zoom
    cx = u * src_w
    cy = v * src_h
    x0 = max(0.0, min(src_w - crop_w, cx - crop_w / 2.0))
    y0 = max(0.0, min(src_h - crop_h, cy - crop_h / 2.0))

    cropped = src.crop((int(x0), int(y0), int(x0 + crop_w), int(y0 + crop_h)))
    return cropped.resize((target_w, target_h), Image.Resampling.BICUBIC)


def _active_caption(captions: List[CaptionBeat], t: float) -> Optional[CaptionBeat]:
    for cap in reversed(captions):
        if cap.start <= t < cap.end:
            return cap
    return None


def _active_camera(tracks: List[CameraSegment], t: float) -> Optional[CameraSegment]:
    for seg in tracks:
        if seg.start <= t < seg.end:
            return seg
    return None


def _draw_speaker_caption(
    im: Image.Image,
    cap: CaptionBeat,
    t: float,
    art: ArtDirectionLock,
    fonts: FontBank,
    y_norm: float = 0.695,
    swatch: str = "",
) -> None:
    w, h = im.size
    pal = art.palette
    typ = art.typography
    entry = ease_out_cubic((t - cap.start) * 6.5)
    delta_y = round(24 * (1.0 - entry))

    lead_size = int(round(56 * typ.caption_scale))
    base_hero_size = cap.hero_size if cap.hero_size is not None else 108
    hero_size = int(round(base_hero_size * typ.hero_scale))

    anchor_y = h * y_norm
    cap_max_w = w * 0.72
    lead_plan = (
        fit_text_block(fonts, cap.lead, lead_size, typ.sans_font, cap_max_w, max_lines=2)
        if cap.lead
        else None
    )
    hero_plan = (
        fit_text_block(fonts, cap.hero, hero_size, typ.serif_italic_font, cap_max_w, max_lines=2)
        if cap.hero
        else None
    )
    base_lead_y = anchor_y - (108 * typ.caption_scale) if cap.hero else anchor_y
    if lead_plan and hero_plan:
        has_deva = has_devanagari(cap.lead) or has_devanagari(cap.hero)
        if lead_plan.wrapped or hero_plan.wrapped or has_deva:
            min_gap = max(18.0, 22.0 * typ.caption_scale)
            lead_y = min(base_lead_y, anchor_y - hero_plan.total_height / 2.0 - min_gap - lead_plan.total_height / 2.0)
        else:
            lead_y = base_lead_y
    else:
        lead_y = base_lead_y
    hero_y = anchor_y

    foreground = pal.light_text
    if swatch in SWATCHES:
        foreground, background = SWATCHES[swatch]
        draw = ImageDraw.Draw(im)
        for plan, center in ((lead_plan, lead_y), (hero_plan, hero_y)):
            if plan:
                mid = center + delta_y
                extent = plan.total_height / 2 + w * .009
                draw.rectangle((w * .10, mid - extent, w * .86, mid + extent), fill=background)

    if cap.lead:
        draw_centered_text(
            im,
            fonts,
            cap.lead,
            y=lead_y + delta_y,
            size=lead_size,
            font_name=typ.sans_font,
            color=foreground,
            x=w * 0.48,
            max_width=cap_max_w,
            shadow_alpha=0 if swatch in SWATCHES else 175,
            max_lines=2,
        )

    hero_box: Optional[Tuple[int, int, int, int]] = None
    if cap.hero:
        hero_box = draw_centered_text(
            im,
            fonts,
            cap.hero,
            y=hero_y + delta_y,
            size=hero_size,
            font_name=typ.serif_italic_font,
            color=foreground,
            x=w * 0.48,
            max_width=cap_max_w,
            shadow_alpha=0 if swatch in SWATCHES else 190,
            max_lines=2,
        )

    if (
        hero_box is not None
        and cap.underline_start is not None
        and t >= cap.underline_start
        and (cap.underline_end is None or t <= cap.underline_end)
    ):
        dur = max(0.16, (cap.underline_end - cap.underline_start) if cap.underline_end else 0.24)
        prog = clamp01((t - cap.underline_start) / min(dur, 0.22))
        l, _, r, b = hero_box
        stroke_col = pal.resolve(cap.underline_color)
        draw_organic_stroke(
            im,
            x_start=l - 4,
            y=b + 24,
            width=max(40, (r - l) + 8),
            progress=prog,
            color=stroke_col,
            thickness=7,
        )


def _paste_centered_rgba(im: Image.Image, pic: Image.Image, center_y: float, target_width: float) -> None:
    tw = max(16, int(round(target_width)))
    th = max(16, int(round(tw * pic.height / max(1, pic.width))))
    resized = pic.resize((tw, th), Image.Resampling.BICUBIC)
    x0 = (im.width - tw) // 2
    y0 = int(round(center_y - th / 2.0))
    im.paste(resized, (x0, y0), resized)


# ---------------------------------------------------------------------------
# Primitive 1: speaker_camera
# ---------------------------------------------------------------------------
def render_speaker_camera(
    raw_frame: Image.Image,
    tl: UnifiedTimeline,
    t: float,
    scene: Optional[Scene],
    fonts: FontBank,
) -> Image.Image:
    art = tl.art_direction
    p = scene.params if scene is not None else {}
    cam = _active_camera(tl.camera_tracks, t)

    if scene is not None:
        prog = clamp01((t - scene.start) / max(0.001, scene.end - scene.start))
        crop_x = float(p.get("crop_x", cam.crop_x if cam else 0.5))
        crop_y = float(p.get("crop_y", cam.crop_y if cam else 0.5))
        flip_x = bool(p.get("flip_x", cam.flip_x if cam else False))
        motion = str(p.get("motion", cam.motion if cam else "none"))
        zoom_amount = float(p.get("zoom_amount", cam.zoom_amount if cam else 0.05))
    elif cam is not None:
        prog = clamp01((t - cam.start) / max(0.001, cam.end - cam.start))
        crop_x, crop_y, flip_x, motion, zoom_amount = (
            cam.crop_x,
            cam.crop_y,
            cam.flip_x,
            cam.motion,
            cam.zoom_amount,
        )
    else:
        prog, crop_x, crop_y, flip_x, motion, zoom_amount = 0.0, 0.5, 0.5, False, "none", 0.05

    fit_mode = str(p.get("fit_mode", cam.fit_mode if cam else "cover"))
    fit_y_norm = float(p.get("fit_y_norm", cam.fit_y_norm if cam else 0.05))
    im = _crop_speaker_frame(
        raw_frame,
        tl.width,
        tl.height,
        crop_x=crop_x,
        crop_y=crop_y,
        flip_x=flip_x,
        motion=motion,
        zoom_amount=zoom_amount,
        progress=prog,
        fit_mode=fit_mode,
        fit_y_norm=fit_y_norm,
        bg_hex=art.palette.dark,
    )

    shade_zone = str(p.get("shade", "bottom"))
    apply_shade(im, shade_zone, min(0.92, art.texture.shade_strength * 1.18), dark_hex=art.palette.dark)

    if not p.get("hide_captions", False):
        cap = _active_caption(tl.captions, t)
        if cap is not None:
            caption_y = float(p.get("caption_y", cam.caption_y if cam else 0.695))
            _draw_speaker_caption(im, cap, t, art, fonts, y_norm=caption_y, swatch=str(p.get("caption_swatch", "")))

    return im


# ---------------------------------------------------------------------------
# Primitive 2: editorial_cutout
# ---------------------------------------------------------------------------
def render_editorial_cutout(
    tl: UnifiedTimeline,
    t: float,
    scene: Scene,
    fonts: FontBank,
    assets: AssetCache,
) -> Image.Image:
    art = tl.art_direction
    pal = art.palette
    typ = art.typography
    p = scene.params
    rel = max(0.0, t - scene.start)
    dur = max(0.001, scene.end - scene.start)

    surface_key = str(p.get("surface", "primary"))
    bg_hex, text_hex, accent_hex = surface_colors(surface_key, pal)
    base_canvas = make_textured_surface(
        tl.width,
        tl.height,
        bg_hex,
        art.texture.grain_strength,
        art.texture.vignette_strength,
    )
    im = base_canvas.copy()

    asset_id = p.get("asset_id")
    if asset_id:
        tint_ink = pal.resolve(str(p.get("tint_ink", "ink")))
        tint_paper = pal.resolve(str(p.get("tint_paper", "paper")))
        pic = assets.get_cutout(str(asset_id), tint_ink=tint_ink, tint_paper=tint_paper)

        cutout_y = tl.height * float(p.get("cutout_y_norm", 0.555))
        base_w = tl.width * float(p.get("cutout_w_norm", 0.76))
        rise_px = 68.0 * (1.0 - ease_out_cubic(rel * 4.5))
        drift_w = base_w + (42.0 * (rel / dur))

        layer = base_canvas.copy()
        _paste_centered_rgba(layer, pic, center_y=cutout_y + rise_px, target_width=drift_w)

        exit_motion = str(p.get("exit_motion", "none"))
        exit_at = float(p.get("exit_at_rel", dur * 0.62))
        if exit_motion == "iris_dissolve" and rel > exit_at:
            exit_span = max(0.15, dur - exit_at)
            ep = clamp01((rel - exit_at) / exit_span)
            radius = int(max(tl.width, tl.height) * 0.38 * ((1.0 - ep) ** 2))
            mask = Image.new("L", (tl.width, tl.height), 0)
            cx = tl.width // 2
            cy = int(cutout_y)
            if radius > 2:
                ImageDraw.Draw(mask).ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=255)
            im = Image.composite(layer, base_canvas, mask)
        elif exit_motion == "fade" and rel > exit_at:
            exit_span = max(0.15, dur - exit_at)
            ep = clamp01((rel - exit_at) / exit_span)
            im = Image.blend(layer, base_canvas, ep)
        else:
            im = layer

    kicker = str(p.get("kicker", ""))
    hero = str(p.get("hero", ""))
    kicker_y = tl.height * float(p.get("kicker_y_norm", 0.195))
    hero_y = tl.height * float(p.get("hero_y_norm", 0.270))
    hero_size = int(round(int(p.get("hero_size", 148)) * typ.hero_scale))

    if kicker:
        draw_centered_text(
            im,
            fonts,
            kicker,
            y=kicker_y,
            size=int(round(52 * typ.caption_scale)),
            font_name=typ.sans_font,
            color=text_hex,
            x=tl.width * 0.49,
            max_width=tl.width * 0.80,
            max_lines=2,
        )

    hero_box = None
    if hero:
        hero_box = draw_centered_text(
            im,
            fonts,
            hero,
            y=hero_y,
            size=hero_size,
            font_name=typ.serif_italic_font,
            color=text_hex,
            x=tl.width * 0.49,
            max_width=tl.width * 0.82,
            max_lines=2,
            max_height=tl.height * 0.22,
        )

    underline_delay = p.get("underline_delay")
    if hero_box is not None and underline_delay is not None and rel >= float(underline_delay):
        prog = clamp01((rel - float(underline_delay)) / 0.22)
        stroke_col = pal.resolve(str(p.get("underline_color", accent_hex)))
        l, _, r, b = hero_box
        draw_organic_stroke(
            im,
            x_start=l + 4,
            y=b + 26,
            width=max(50, (r - l) - 8),
            progress=prog,
            color=stroke_col,
            thickness=7,
        )

    return im


# ---------------------------------------------------------------------------
# Primitive 3: kinetic_typo
# ---------------------------------------------------------------------------
def _safe_px(val: Any, default: int) -> int:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return max(20, min(320, int(round(val))))
    if isinstance(val, str):
        s = val.strip().lower()
        named = {"xs": 52, "small": 68, "sm": 68, "medium": 108, "md": 108, "large": 156, "lg": 156, "xl": 190, "hero": 180}
        if s in named:
            return named[s]
        try:
            return max(20, min(320, int(round(float(s.rstrip("px"))))))
        except ValueError:
            pass
    return default


def render_kinetic_typo(
    tl: UnifiedTimeline,
    t: float,
    scene: Scene,
    fonts: FontBank,
) -> Image.Image:
    art = tl.art_direction
    pal = art.palette
    typ = art.typography
    p = scene.params
    rel = max(0.0, t - scene.start)

    surface_key = str(p.get("surface", "paper"))
    bg_hex, text_hex, accent_hex = surface_colors(surface_key, pal)
    im = make_textured_surface(
        tl.width,
        tl.height,
        bg_hex,
        grain_strength=art.texture.grain_strength * 0.65,
        vignette_strength=art.texture.vignette_strength * 0.5,
    ).copy()

    kicker = str(p.get("kicker", ""))
    if kicker:
        k_col = readable(pal.resolve(str(p.get("kicker_color", accent_hex))), bg_hex)
        draw_centered_text(
            im,
            fonts,
            kicker,
            y=tl.height * float(p.get("kicker_y_norm", 0.325)),
            size=int(round(56 * typ.caption_scale)),
            font_name=typ.sans_font,
            color=k_col,
            x=tl.width * 0.49,
            max_width=tl.width * 0.80,
            max_lines=2,
        )

    raw_lines = list(p.get("lines") or [])
    lines: List[Dict[str, Any]] = []
    for l_idx, item in enumerate(raw_lines):
        if isinstance(item, dict):
            lines.append(item)
        elif isinstance(item, str) and item.strip():
            lines.append({
                "text": item.strip(),
                "style": "serif_italic" if l_idx == len(raw_lines) - 1 else "sans",
                "size": _safe_px(p.get("hero_size"), 148) if l_idx == len(raw_lines) - 1 else 78,
                "y_norm": 0.44 + l_idx * 0.11,
                "at_rel": round(l_idx * 0.16, 2),
            })
    if not lines and p.get("hero"):
        lines = [
            {
                "text": str(p["hero"]),
                "serif": True,
                "size": _safe_px(p.get("hero_size"), 190),
                "y_norm": 0.48,
                "at_rel": 0.0,
                "stroke_kind": "underline",
                "stroke_at_rel": 0.2,
            }
        ]

    for idx, line in enumerate(lines):
        at_rel = float(line.get("at_rel", 0.0))
        if rel < at_rel:
            continue
        entry = ease_out_cubic((rel - at_rel) * 6.5)
        dy = round(26 * (1.0 - entry))

        use_serif = bool(line.get("serif", True))
        font_name = typ.serif_italic_font if use_serif else typ.sans_font
        if line.get("display"):
            font_name = typ.display_font
        size = int(round(_safe_px(line.get("size"), 180) * typ.hero_scale))
        color = readable(pal.resolve(str(line.get("color", text_hex))), bg_hex)
        y_px = tl.height * float(line.get("y_norm", 0.435 + idx * 0.105))
        x_px = tl.width * float(line.get("x_norm", 0.49))

        prefix = str(line.get("inline_prefix", ""))
        line_text = str(line.get("text", ""))
        if prefix:
            # Measure script-aware widths (Devanagari fallback safe) so prefix + hero stay centered
            pref_sz = int(round(56 * typ.caption_scale))
            pw = min(tl.width * 0.25, measure_text_width(fonts, prefix, pref_sz, typ.sans_font))
            hero_max_w = tl.width * float(line.get("max_w_norm", 0.72))
            tw = min(hero_max_w, measure_text_width(fonts, line_text, size, font_name))
            gap_px = 32.0
            total_w = pw + gap_px + tw
            start_x = tl.width * 0.50 - total_w / 2.0
            draw_centered_text(
                im,
                fonts,
                prefix,
                y=y_px + dy + 8,
                size=pref_sz,
                font_name=typ.sans_font,
                color=color,
                x=start_x + pw / 2.0,
                max_width=tl.width * 0.25,
                max_lines=1,
            )
            box = draw_centered_text(
                im,
                fonts,
                line_text,
                y=y_px + dy,
                size=size,
                font_name=font_name,
                color=color,
                x=start_x + pw + gap_px + tw / 2.0,
                max_width=hero_max_w,
                max_lines=int(line.get("max_lines", 2)),
            )
        else:
            box = draw_centered_text(
                im,
                fonts,
                line_text,
                y=y_px + dy,
                size=size,
                font_name=font_name,
                color=color,
                x=x_px,
                max_width=tl.width * float(line.get("max_w_norm", 0.76)),
                max_lines=int(line.get("max_lines", 3)),
            )

        stroke_kind = str(line.get("stroke_kind", "none"))
        stroke_at = float(line.get("stroke_at_rel", at_rel + 0.16))
        if stroke_kind != "none" and rel >= stroke_at:
            prog = clamp01((rel - stroke_at) / 0.22)
            s_col = pal.resolve(str(line.get("stroke_color", accent_hex)))
            l, top, r, bot = box
            sy = (top + bot) / 2.0 if stroke_kind == "strike" else (bot + 28)
            draw_organic_stroke(
                im,
                x_start=l - 8,
                y=sy,
                width=max(50, (r - l) + 16),
                progress=prog,
                color=s_col,
                thickness=8,
                seed_phase=idx * 1.1,
            )

    return im


# ---------------------------------------------------------------------------
# Primitive 4: concept_diagram
# ---------------------------------------------------------------------------
def _draw_arc_flow(
    im: Image.Image,
    tl: UnifiedTimeline,
    rel: float,
    dur: float,
    p: Dict[str, Any],
    fonts: FontBank,
    text_hex: str,
    accent_hex: str,
    ink_hex: str,
) -> None:
    nodes: List[str] = [str(n) for n in (p.get("nodes") or ["Idea", "Product", "Customer"])]
    n_count = max(2, len(nodes))
    diagram_y = tl.height * float(p.get("diagram_y_norm", 0.535))
    x_left = tl.width * 0.13
    x_right = tl.width * 0.87
    arc_height = tl.height * float(p.get("arc_height_norm", 0.055))

    samples = 200
    pts = [
        (
            int(x_left + (x_right - x_left) * i / (samples - 1)),
            int(diagram_y - arc_height * math.sin(math.pi * i / (samples - 1))),
        )
        for i in range(samples)
    ]

    travel_delay = float(p.get("travel_delay", 0.18))
    travel_dur = float(p.get("travel_dur", max(0.8, dur * 0.78)))
    prog = clamp01((rel - travel_delay) / max(0.1, travel_dur))
    end_idx = int((samples - 1) * prog)

    draw = ImageDraw.Draw(im)
    accent_rgb = hex_to_rgb(accent_hex)
    text_rgb = hex_to_rgb(text_hex)
    ink_rgb = hex_to_rgb(ink_hex)

    # Subtle guide track behind animated line
    guide_rgb = tuple(int(c * 0.45 + t * 0.55) for c, t in zip(accent_rgb, hex_to_rgb(tl.art_direction.palette.dark)))
    draw.line(pts, fill=guide_rgb, width=3)
    if end_idx > 0:
        draw.line(pts[: end_idx + 1], fill=accent_rgb, width=7)

    # Render all node markers & labels upfront (muted before reached, bright once active)
    # so the full Idea -> Product -> Customer path is always readable at every frame.
    muted_hex = tl.art_direction.palette.muted_text
    muted_rgb = hex_to_rgb(muted_hex)
    for k, label in enumerate(nodes):
        node_idx = int(round((samples - 1) * k / (n_count - 1)))
        reached = node_idx <= end_idx
        nx, ny = pts[node_idx]
        dot_fill = text_rgb if reached else muted_rgb
        dot_r = 15 if reached else 11
        draw.ellipse((nx - dot_r, ny - dot_r, nx + dot_r, ny + dot_r), fill=dot_fill, outline=ink_rgb, width=3)
        label_x = max(tl.width * 0.16, min(tl.width * 0.84, float(nx)))
        draw_centered_text(
            im,
            fonts,
            label,
            y=ny - 84,
            size=int(round(44 * tl.art_direction.typography.caption_scale)),
            font_name=tl.art_direction.typography.sans_font,
            color=text_hex if reached else muted_hex,
            x=label_x,
            max_width=tl.width * 0.28,
            max_lines=2,
            max_height=130,
        )

    cx, cy = pts[end_idx]
    draw.ellipse((cx - 22, cy - 22, cx + 22, cy + 22), fill=accent_rgb, outline=ink_rgb, width=4)


def _draw_comparison(
    im: Image.Image,
    tl: UnifiedTimeline,
    rel: float,
    dur: float,
    p: Dict[str, Any],
    fonts: FontBank,
    text_hex: str,
    accent_hex: str,
) -> None:
    pal = tl.art_direction.palette
    typ = tl.art_direction.typography
    left_card = dict(p.get("left") or {"label": "WITHOUT", "title": "Just a hobby", "muted": True})
    right_card = dict(p.get("right") or {"label": "WITH DISTRIBUTION", "title": "Real business", "highlight": True})

    top_y = int(tl.height * 0.40)
    card_h = int(tl.height * 0.34)
    gap = 36
    margin = 72
    card_w = (tl.width - margin * 2 - gap) // 2

    draw = ImageDraw.Draw(im)
    for idx, (card, x0) in enumerate(((left_card, margin), (right_card, margin + card_w + gap))):
        appear_at = (p.get("reveal_sec") or [0.05, min(0.55, dur * 0.32)])[idx]
        if rel < appear_at:
            continue
        slide = int(34 * (1.0 - ease_out_cubic((rel - appear_at) * 5.0)))
        y0 = top_y + slide
        y1 = y0 + card_h

        is_hi = bool(card.get("highlight", idx == 1))
        fill_hex = pal.paper if is_hi else pal.primary
        border_hex = accent_hex if is_hi else "#4A556E"
        card_text = pal.ink if is_hi else pal.light_text
        sub_text = pal.primary if is_hi else "#D5DCEB"

        draw.rounded_rectangle(
            (x0, y0, x0 + card_w, y1),
            radius=28,
            fill=hex_to_rgb(fill_hex),
            outline=hex_to_rgb(border_hex),
            width=5 if is_hi else 3,
        )
        cx = x0 + card_w / 2.0
        draw_centered_text(
            im,
            fonts,
            str(card.get("label", "")),
            y=y0 + 78,
            size=int(round(34 * typ.caption_scale)),
            font_name=typ.sans_font,
            color=sub_text,
            x=cx,
            max_width=card_w - 44,
            max_lines=2,
            max_height=card_h * 0.20,
        )
        draw_centered_text(
            im,
            fonts,
            str(card.get("title", "")),
            y=y0 + card_h * 0.50,
            size=int(round(88 * typ.hero_scale)),
            font_name=typ.serif_italic_font,
            color=card_text,
            x=cx,
            max_width=card_w - 48,
            max_lines=3,
            max_height=card_h * 0.42,
        )
        if card.get("detail"):
            draw_centered_text(
                im,
                fonts,
                str(card["detail"]),
                y=y0 + card_h * 0.77,
                size=int(round(38 * typ.caption_scale)),
                font_name=typ.sans_font,
                color=sub_text,
                x=cx,
                max_width=card_w - 52,
                max_lines=2,
                max_height=card_h * 0.20,
            )


def _draw_step_cards(
    im: Image.Image,
    tl: UnifiedTimeline,
    rel: float,
    dur: float,
    p: Dict[str, Any],
    fonts: FontBank,
    text_hex: str,
    accent_hex: str,
) -> None:
    pal = tl.art_direction.palette
    typ = tl.art_direction.typography
    nodes = [str(n) for n in (p.get("nodes") or ["Step 1", "Step 2", "Step 3"])]
    draw = ImageDraw.Draw(im)

    margin = 100
    card_w = tl.width - margin * 2
    card_h = 152
    gap = 34
    start_y = int(tl.height * float(p.get("diagram_y_norm", 0.42)))
    step_interval = max(0.25, (dur * 0.65) / max(1, len(nodes)))

    reveals = p.get("reveal_sec") or [i * step_interval for i in range(len(nodes))]
    for idx, label in enumerate(nodes):
        appear_at = reveals[idx]
        if rel < appear_at:
            continue
        slide = int(28 * (1.0 - ease_out_cubic((rel - appear_at) * 5.5)))
        y0 = start_y + idx * (card_h + gap) + slide
        y1 = y0 + card_h
        is_latest = (idx == len(nodes) - 1) or (rel < reveals[idx + 1])
        bg = pal.paper if is_latest else pal.dark
        fg = pal.ink if is_latest else pal.light_text
        draw.rounded_rectangle(
            (margin, y0, margin + card_w, y1),
            radius=24,
            fill=hex_to_rgb(bg),
            outline=hex_to_rgb(accent_hex if is_latest else pal.muted_text),
            width=4 if is_latest else 2,
        )
        # Number badge
        bx, by = margin + 68, (y0 + y1) // 2
        draw.ellipse((bx - 30, by - 30, bx + 30, by + 30), fill=hex_to_rgb(accent_hex))
        draw_centered_text(
            im,
            fonts,
            f"0{idx + 1}",
            y=by,
            size=34,
            font_name=typ.sans_font,
            color=pal.ink,
            x=bx,
            max_width=56,
            max_lines=1,
            wrap=False,
        )
        draw_centered_text(
            im,
            fonts,
            label,
            y=by,
            size=int(round(52 * typ.caption_scale)),
            font_name=typ.sans_font,
            color=fg,
            x=margin + card_w * 0.56,
            max_width=card_w - 170,
            max_lines=2,
            max_height=card_h - 32,
        )


def _draw_counter(
    im: Image.Image,
    tl: UnifiedTimeline,
    rel: float,
    dur: float,
    p: Dict[str, Any],
    fonts: FontBank,
    text_hex: str,
    accent_hex: str,
) -> None:
    typ = tl.art_direction.typography
    start_val = float(p.get("start_value", 0))
    end_val = float(p.get("end_value", 100))
    prefix = str(p.get("prefix", ""))
    suffix = str(p.get("suffix", "%"))
    prog = ease_out_cubic(rel / max(0.25, dur * 0.72))
    val = int(round(start_val + (end_val - start_val) * prog))
    box = draw_centered_text(
        im,
        fonts,
        f"{prefix}{val:,}{suffix}",
        y=tl.height * 0.50,
        size=int(round(230 * typ.hero_scale)),
        font_name=typ.display_font,
        color=accent_hex,
        x=tl.width * 0.50,
        max_width=tl.width * 0.84,
        max_lines=1,
        wrap=False,
    )
    if p.get("label"):
        draw_centered_text(
            im,
            fonts,
            str(p["label"]),
            y=box[3] + 74,
            size=int(round(54 * typ.caption_scale)),
            font_name=typ.sans_font,
            color=text_hex,
            x=tl.width * 0.50,
            max_width=tl.width * 0.80,
            max_lines=2,
        )


def render_concept_diagram(
    tl: UnifiedTimeline,
    t: float,
    scene: Scene,
    fonts: FontBank,
    assets: AssetCache,
) -> Image.Image:
    art = tl.art_direction
    pal = art.palette
    typ = art.typography
    p = scene.params
    rel = max(0.0, t - scene.start)
    dur = max(0.001, scene.end - scene.start)

    surface_key = str(p.get("surface", "primary"))
    bg_hex, text_hex, accent_hex = surface_colors(surface_key, pal)
    im = make_textured_surface(
        tl.width,
        tl.height,
        bg_hex,
        art.texture.grain_strength,
        art.texture.vignette_strength,
    ).copy()

    # Dynamic header phases (allows headline to shift seamlessly mid-diagram with speech!)
    phases = list(p.get("header_phases") or [])
    kicker = str(p.get("kicker", ""))
    hero = str(p.get("hero", ""))
    hero_size = _safe_px(p.get("hero_size"), 168)
    for ph in phases:
        if rel >= float(ph.get("at_rel", 0.0)):
            kicker = str(ph.get("kicker", kicker))
            hero = str(ph.get("hero", hero))
            hero_size = _safe_px(ph.get("hero_size"), hero_size)

    if kicker:
        draw_centered_text(
            im,
            fonts,
            kicker,
            y=tl.height * float(p.get("kicker_y_norm", 0.205)),
            size=int(round(50 * typ.caption_scale)),
            font_name=typ.sans_font,
            color=text_hex,
            x=tl.width * 0.49,
            max_width=tl.width * 0.80,
            max_lines=2,
        )
    if hero:
        draw_centered_text(
            im,
            fonts,
            hero,
            y=tl.height * float(p.get("hero_y_norm", 0.290)),
            size=int(round(hero_size * typ.hero_scale)),
            font_name=typ.serif_italic_font,
            color=text_hex,
            x=tl.width * 0.49,
            max_width=tl.width * 0.82,
            max_lines=2,
            max_height=tl.height * 0.16,
        )

    dkind = str(p.get("diagram_kind", "arc_flow"))
    accent_override = pal.resolve(str(p.get("accent_color", accent_hex)))
    if dkind == "arc_flow":
        _draw_arc_flow(im, tl, rel, dur, p, fonts, text_hex, accent_override, pal.ink)
    elif dkind == "comparison":
        _draw_comparison(im, tl, rel, dur, p, fonts, text_hex, accent_override)
    elif dkind == "step_cards":
        _draw_step_cards(im, tl, rel, dur, p, fonts, text_hex, accent_override)
    elif dkind == "counter":
        _draw_counter(im, tl, rel, dur, p, fonts, text_hex, accent_override)
    elif is_metric_card_kind(dkind):
        draw_metric_card(im, tl, rel, dur, p, fonts, text_hex, accent_override)
    elif is_mock_ui_kind(dkind):
        draw_mock_ui(im, tl, rel, dur, p, fonts, text_hex, accent_override)

    # Optional composable cutout illustration below/alongside the diagram
    cutout_id = p.get("cutout_asset_id")
    if cutout_id:
        tint_ink = pal.resolve(str(p.get("tint_ink", "ink")))
        tint_paper = pal.resolve(str(p.get("tint_paper", "paper")))
        pic = assets.get_cutout(str(cutout_id), tint_ink=tint_ink, tint_paper=tint_paper)
        cy = tl.height * float(p.get("cutout_y_norm", 0.70))
        cw = tl.width * float(p.get("cutout_w_norm", 1.04))
        rise = 90.0 * (1.0 - ease_out_cubic(rel * 2.2))
        _paste_centered_rgba(im, pic, center_y=cy + rise, target_width=cw + 38.0 * (rel / dur))

    return im


# ---------------------------------------------------------------------------
# Primitive 5: full_bleed_broll
# ---------------------------------------------------------------------------
def render_full_bleed_broll(
    tl: UnifiedTimeline,
    t: float,
    scene: Scene,
    fonts: FontBank,
    assets: AssetCache,
) -> Image.Image:
    art = tl.art_direction
    pal = art.palette
    typ = art.typography
    p = scene.params
    rel = max(0.0, t - scene.start)
    dur = max(0.001, scene.end - scene.start)
    prog = clamp01(rel / dur)

    grade = str(p.get("grade", "moody"))
    photo = assets.get_photo(str(p["asset_id"]), grade=grade)
    im = cover_crop_with_motion(
        photo,
        tl.width,
        tl.height,
        focal_x=float(p.get("focal_x", 0.5)),
        focal_y=float(p.get("focal_y", 0.5)),
        motion=str(p.get("motion", "ken_burns_in")),
        progress=prog,
    )

    text_zone = str(p.get("text_zone", "bottom"))
    shade_zone = "top" if text_zone == "top" else ("both" if text_zone == "center" else "bottom")
    apply_shade(im, shade_zone, min(0.95, art.texture.shade_strength * 1.25), dark_hex=pal.dark)

    if text_zone == "top":
        ky, hy = tl.height * float(p.get("kicker_y_norm", 0.115)), tl.height * float(p.get("hero_y_norm", 0.175))
    elif text_zone == "center":
        ky, hy = tl.height * 0.455, tl.height * 0.525
    else:
        ky, hy = tl.height * float(p.get("kicker_y_norm", 0.760)), tl.height * float(p.get("hero_y_norm", 0.825))

    entry = ease_out_cubic(rel * 6.0)
    dy = round(20 * (1.0 - entry))

    kicker = str(p.get("kicker", ""))
    hero = str(p.get("hero", ""))
    hero_size = int(round(int(p.get("hero_size", 128)) * typ.hero_scale))

    if kicker:
        draw_centered_text(
            im,
            fonts,
            kicker,
            y=ky + dy,
            size=int(round(52 * typ.caption_scale)),
            font_name=typ.sans_font,
            color=pal.light_text,
            x=tl.width * 0.48,
            max_width=tl.width * 0.72,
            shadow_alpha=185,
            max_lines=2,
        )

    hero_box = None
    if hero:
        hero_box = draw_centered_text(
            im,
            fonts,
            hero,
            y=hy + dy,
            size=hero_size,
            font_name=typ.serif_italic_font,
            color=pal.light_text,
            x=tl.width * 0.48,
            max_width=tl.width * 0.72,
            shadow_alpha=200,
            max_lines=2,
            max_height=tl.height * 0.18,
        )

    if hero_box is not None and p.get("underline_delay") is not None:
        udelay = float(p["underline_delay"])
        if rel >= udelay:
            l, _, r, b = hero_box
            draw_organic_stroke(
                im,
                x_start=l,
                y=b + 26,
                width=max(40, r - l),
                progress=clamp01((rel - udelay) / 0.22),
                color=pal.resolve(str(p.get("underline_color", "accent"))),
                thickness=7,
            )

    return im


# ---------------------------------------------------------------------------
# Primitive 6: split_overlay
# ---------------------------------------------------------------------------
def render_split_overlay(
    raw_frame: Image.Image,
    tl: UnifiedTimeline,
    t: float,
    scene: Scene,
    fonts: FontBank,
    assets: AssetCache,
) -> Image.Image:
    """Keep speaker cleanly framed while displaying a visual/cutout/mini-diagram alongside."""
    art = tl.art_direction
    pal = art.palette
    typ = art.typography
    p = scene.params
    rel = max(0.0, t - scene.start)
    dur = max(0.001, scene.end - scene.start)
    prog = clamp01(rel / dur)

    layout = str(p.get("layout", "top_visual_bottom_speaker"))
    surface_key = str(p.get("surface", "primary"))
    bg_hex, text_hex, accent_hex = surface_colors(surface_key, pal)

    crop_x = float(p.get("speaker_crop_x", 0.5))
    crop_y = float(p.get("speaker_crop_y", 0.42))
    flip_x = bool(p.get("flip_x", False))

    if layout == "card_over_speaker":
        im = _crop_speaker_frame(
            raw_frame,
            tl.width,
            tl.height,
            crop_x=crop_x,
            crop_y=crop_y,
            flip_x=flip_x,
            motion=str(p.get("motion", "push_in")),
            zoom_amount=float(p.get("zoom_amount", 0.04)),
            progress=prog,
        )
        apply_shade(im, "bottom", art.texture.shade_strength, dark_hex=pal.dark)

        # Sleek floating editorial callout card (defaults to lower-third chest zone so it
        # never collides with speaker's head/face; supports custom card_y_norm if requested).
        card_w = int(tl.width * 0.74)
        card_h = int(tl.height * float(p.get("card_h_norm", 0.145)))
        x0 = int(tl.width * 0.48 - card_w / 2.0)
        slide = int(24 * (1.0 - ease_out_cubic(rel * 5.5)))
        y0 = int(tl.height * float(p.get("card_y_norm", 0.72))) + slide
        draw = ImageDraw.Draw(im)
        draw.rounded_rectangle(
            (x0, y0, x0 + card_w, y0 + card_h),
            radius=24,
            fill=hex_to_rgb(bg_hex),
            outline=hex_to_rgb(accent_hex),
            width=4,
        )
        cx = x0 + card_w / 2.0
        if p.get("kicker"):
            draw_centered_text(
                im,
                fonts,
                str(p["kicker"]),
                y=y0 + card_h * 0.30,
                size=int(round(34 * typ.caption_scale)),
                font_name=typ.sans_font,
                color=accent_hex,
                x=cx,
                max_width=card_w - 56,
                max_lines=1,
                max_height=card_h * 0.28,
            )
        if p.get("hero"):
            draw_centered_text(
                im,
                fonts,
                str(p["hero"]),
                y=y0 + card_h * 0.66,
                size=int(round(78 * typ.hero_scale)),
                font_name=typ.serif_italic_font,
                color=text_hex,
                x=cx,
                max_width=card_w - 56,
                max_lines=2,
                max_height=card_h * 0.54,
            )
        cap = _active_caption(tl.captions, t)
        if cap is not None and not p.get("hide_captions", True):
            _draw_speaker_caption(im, cap, t, art, fonts, y_norm=float(p.get("caption_y", 0.76)))
        return im

    # Split 50/50 vertical bands
    split_ratio = float(p.get("split_ratio", 0.50))
    top_h = int(round(tl.height * split_ratio))
    bot_h = tl.height - top_h
    visual_on_top = layout == "top_visual_bottom_speaker"
    vis_h = top_h if visual_on_top else bot_h
    spk_h = bot_h if visual_on_top else top_h

    # Build visual panel
    asset_id = p.get("asset_id")
    if asset_id and tl.assets[str(asset_id)].cutout_mode == "none":
        photo = assets.get_photo(str(asset_id), grade=str(p.get("grade", "moody")))
        vis_panel = cover_crop_with_motion(
            photo,
            tl.width,
            vis_h,
            focal_x=float(p.get("focal_x", 0.5)),
            focal_y=float(p.get("focal_y", 0.5)),
            motion=str(p.get("broll_motion", "ken_burns_in")),
            progress=prog,
        )
        apply_shade(vis_panel, "top" if visual_on_top else "bottom", 0.55, dark_hex=pal.dark)
    else:
        vis_panel = make_textured_surface(
            tl.width,
            vis_h,
            bg_hex,
            art.texture.grain_strength,
            art.texture.vignette_strength,
        ).copy()
        if asset_id:
            pic = assets.get_cutout(
                str(asset_id),
                tint_ink=pal.resolve(str(p.get("tint_ink", "ink"))),
                tint_paper=pal.resolve(str(p.get("tint_paper", "paper"))),
            )
            rise = 40.0 * (1.0 - ease_out_cubic(rel * 5.0))
            _paste_centered_rgba(
                vis_panel,
                pic,
                center_y=vis_h * 0.60 + rise,
                target_width=tl.width * float(p.get("cutout_w_norm", 0.66)),
            )

    if p.get("kicker"):
        draw_centered_text(
            vis_panel,
            fonts,
            str(p["kicker"]),
            y=vis_h * 0.19,
            size=int(round(44 * typ.caption_scale)),
            font_name=typ.sans_font,
            color=accent_hex,
            x=tl.width / 2.0,
            max_width=tl.width * 0.80,
            shadow_alpha=90,
            max_lines=2,
        )
    if p.get("hero"):
        draw_centered_text(
            vis_panel,
            fonts,
            str(p["hero"]),
            y=vis_h * 0.32,
            size=int(round(92 * typ.hero_scale)),
            font_name=typ.serif_italic_font,
            color=text_hex,
            x=tl.width / 2.0,
            max_width=tl.width * 0.82,
            shadow_alpha=110,
            max_lines=2,
            max_height=vis_h * 0.26,
        )

    # Mini diagram nodes inside split panel if provided
    if p.get("diagram_nodes"):
        nodes = [str(n) for n in p["diagram_nodes"]]
        d = ImageDraw.Draw(vis_panel)
        y_mid = int(vis_h * 0.64)
        xs = [int(tl.width * (0.18 + 0.64 * i / max(1, len(nodes) - 1))) for i in range(len(nodes))]
        d.line([(xs[0], y_mid), (xs[-1], y_mid)], fill=hex_to_rgb(accent_hex), width=6)
        for i, (nx, label) in enumerate(zip(xs, nodes)):
            if rel >= i * 0.22:
                d.ellipse((nx - 18, y_mid - 18, nx + 18, y_mid + 18), fill=hex_to_rgb(accent_hex))
                draw_centered_text(
                    vis_panel,
                    fonts,
                    label,
                    y=y_mid + 64,
                    size=36,
                    font_name=typ.sans_font,
                    color=text_hex,
                    x=nx,
                    max_width=tl.width * 0.28,
                    max_lines=2,
                    max_height=110,
                )

    # Build speaker panel (face-safe crop matching panel aspect ratio!)
    spk_panel = _crop_speaker_frame(
        raw_frame,
        tl.width,
        spk_h,
        crop_x=crop_x,
        crop_y=crop_y,
        flip_x=flip_x,
        motion=str(p.get("motion", "push_in")),
        zoom_amount=float(p.get("zoom_amount", 0.04)),
        progress=prog,
    )
    apply_shade(spk_panel, "bottom", art.texture.shade_strength * 0.85, dark_hex=pal.dark)

    # Assemble combined frame with crisp accent hairline divider
    im = Image.new("RGB", (tl.width, tl.height))
    if visual_on_top:
        im.paste(vis_panel, (0, 0))
        im.paste(spk_panel, (0, top_h))
        divider_y = top_h
    else:
        im.paste(spk_panel, (0, 0))
        im.paste(vis_panel, (0, top_h))
        divider_y = top_h

    ImageDraw.Draw(im).rectangle(
        (0, divider_y - 3, tl.width, divider_y + 3),
        fill=hex_to_rgb(accent_hex),
    )

    cap = _active_caption(tl.captions, t)
    if cap is not None and not p.get("hide_captions", False):
        cap_y = float(p.get("caption_y", 0.84 if visual_on_top else 0.41))
        _draw_speaker_caption(im, cap, t, art, fonts, y_norm=cap_y)

    return im


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------
def render_scene_frame(
    raw_frame: Image.Image,
    tl: UnifiedTimeline,
    t: float,
    scene: Optional[Scene],
    fonts: FontBank,
    assets: AssetCache,
) -> Image.Image:
    if scene and scene.primitive == "speaker_camera" and scene.params.get("speaker_layout"):
        from .speaker_layouts import render_speaker_layout
        return render_speaker_layout(raw_frame, tl, t, scene, fonts, assets)[0]
    if scene is None or scene.primitive == "speaker_camera":
        return render_speaker_camera(raw_frame, tl, t, scene, fonts)
    if scene.primitive == "editorial_cutout":
        return render_editorial_cutout(tl, t, scene, fonts, assets)
    if scene.primitive == "kinetic_typo":
        return render_kinetic_typo(tl, t, scene, fonts)
    if scene.primitive == "concept_diagram":
        return render_concept_diagram(tl, t, scene, fonts, assets)
    if scene.primitive == "full_bleed_broll":
        return render_full_bleed_broll(tl, t, scene, fonts, assets)
    if scene.primitive == "split_overlay":
        return render_split_overlay(raw_frame, tl, t, scene, fonts, assets)
    raise ValueError(f"Unsupported primitive: {scene.primitive!r}")
