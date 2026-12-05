"""Reusable GSAP motion presets: ``spring_pop``, ``slide_reveal``, ``camera_push``."""

from __future__ import annotations

from motion_library.base import (
    MotionSnippet,
    esc_js,
    fmt_num,
    sanitize_id,
    timeline_preamble,
    validate_timing,
)


def spring_pop(
    target_selector: str,
    *,
    element_id: str = "ml-spring-pop",
    start_s: float = 0.0,
    duration_s: float = 0.42,
    from_scale: float = 0.72,
    to_scale: float = 1.0,
    ease: str = "back.out(1.7)",
) -> MotionSnippet:
    """Return a spring-pop entrance GSAP preset targeting ``target_selector``."""
    sel = str(target_selector or "").strip()
    if not sel:
        raise ValueError("spring_pop requires a non-empty target_selector")
    start, dur = validate_timing(start_s, duration_s)
    eid = sanitize_id(element_id, "ml-spring-pop")

    css = f"""{sel} {{
  will-change: transform, opacity;
}}"""

    gsap = (
        f"{timeline_preamble('tl')}\n"
        f"tl.fromTo({esc_js(sel)}, "
        f"{{ opacity: 0, scale: {fmt_num(from_scale)} }}, "
        f"{{ opacity: 1, scale: {fmt_num(to_scale)}, duration: {fmt_num(dur)}, "
        f"ease: {esc_js(ease)} }}, {fmt_num(start)});"
    )

    return MotionSnippet(
        name="spring_pop",
        category="motion_presets",
        element_id=eid,
        html="",
        css=css,
        gsap=gsap,
        start_s=start,
        duration_s=dur,
        metadata={"target_selector": sel},
    )


_SLIDE_OFFSETS: dict[str, tuple[str, float]] = {
    "up": ("y", 1.0),
    "down": ("y", -1.0),
    "left": ("x", 1.0),
    "right": ("x", -1.0),
}


def slide_reveal(
    target_selector: str,
    *,
    element_id: str = "ml-slide-reveal",
    direction: str = "up",
    distance_px: float = 48.0,
    start_s: float = 0.0,
    duration_s: float = 0.36,
    ease: str = "power3.out",
    use_clip: bool = False,
) -> MotionSnippet:
    """Return a directional slide-reveal GSAP preset targeting ``target_selector``."""
    sel = str(target_selector or "").strip()
    if not sel:
        raise ValueError("slide_reveal requires a non-empty target_selector")
    if direction not in _SLIDE_OFFSETS:
        raise ValueError(f"direction must be one of {tuple(_SLIDE_OFFSETS)}, got {direction!r}")
    start, dur = validate_timing(start_s, duration_s)
    eid = sanitize_id(element_id, "ml-slide-reveal")

    axis, sign = _SLIDE_OFFSETS[direction]
    offset = sign * float(distance_px)

    if use_clip:
        clip_from = {
            "up": "inset(100% 0% 0% 0%)",
            "down": "inset(0% 0% 100% 0%)",
            "left": "inset(0% 0% 0% 100%)",
            "right": "inset(0% 100% 0% 0%)",
        }[direction]
        from_vars = f"{{ opacity: 0, {axis}: {fmt_num(offset)}, clipPath: {esc_js(clip_from)} }}"
        to_vars = (
            f"{{ opacity: 1, {axis}: 0, clipPath: \"inset(0% 0% 0% 0%)\", "
            f"duration: {fmt_num(dur)}, ease: {esc_js(ease)} }}"
        )
    else:
        from_vars = f"{{ opacity: 0, {axis}: {fmt_num(offset)} }}"
        to_vars = f"{{ opacity: 1, {axis}: 0, duration: {fmt_num(dur)}, ease: {esc_js(ease)} }}"

    css = f"""{sel} {{
  will-change: transform, opacity{", clip-path" if use_clip else ""};
}}"""

    gsap = (
        f"{timeline_preamble('tl')}\n"
        f"tl.fromTo({esc_js(sel)}, {from_vars}, {to_vars}, {fmt_num(start)});"
    )

    return MotionSnippet(
        name="slide_reveal",
        category="motion_presets",
        element_id=eid,
        html="",
        css=css,
        gsap=gsap,
        start_s=start,
        duration_s=dur,
        metadata={"target_selector": sel, "direction": direction, "use_clip": use_clip},
    )


def camera_push(
    target_selector: str,
    *,
    element_id: str = "ml-camera-push",
    start_scale: float = 1.0,
    end_scale: float = 1.12,
    pan_x_px: float = 0.0,
    pan_y_px: float = 0.0,
    start_s: float = 0.0,
    duration_s: float = 3.0,
    ease: str = "power1.inOut",
) -> MotionSnippet:
    """Return a smooth Ken Burns / camera push-in GSAP preset."""
    sel = str(target_selector or "").strip()
    if not sel:
        raise ValueError("camera_push requires a non-empty target_selector")
    start, dur = validate_timing(start_s, duration_s)
    eid = sanitize_id(element_id, "ml-camera-push")

    css = f"""{sel} {{
  transform-origin: center center;
  will-change: transform;
}}"""

    gsap = (
        f"{timeline_preamble('tl')}\n"
        f"tl.fromTo({esc_js(sel)}, "
        f"{{ scale: {fmt_num(start_scale)}, x: 0, y: 0 }}, "
        f"{{ scale: {fmt_num(end_scale)}, x: {fmt_num(pan_x_px)}, y: {fmt_num(pan_y_px)}, "
        f"duration: {fmt_num(dur)}, ease: {esc_js(ease)} }}, {fmt_num(start)});"
    )

    return MotionSnippet(
        name="camera_push",
        category="motion_presets",
        element_id=eid,
        html="",
        css=css,
        gsap=gsap,
        start_s=start,
        duration_s=dur,
        metadata={
            "target_selector": sel,
            "start_scale": start_scale,
            "end_scale": end_scale,
        },
    )
