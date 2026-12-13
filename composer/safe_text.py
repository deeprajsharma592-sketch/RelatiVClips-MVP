"""Conservative transparent-text placement in final 1080x1920 coordinates."""
import math


def safe_text_top(track, start, end, text, subtext, font_size, sub_size):
    samples = [s for s in track if start - .25 <= float(s.get("t", -1)) <= end + .25]
    times = sorted(float(s["t"]) for s in samples)
    if not times or times[0] > start + .25 or times[-1] < end - .25:
        return None
    if any(b-a > .5 for a, b in zip(times, times[1:])):
        return None
    boxes = [box for s in samples for box in (s.get("face_boxes") or [s.get("face_box")]) if box]
    if not boxes:
        return None
    # Use a deliberately generous glyph width, allow wraps and animation travel.
    height = math.ceil(len(text) * font_size / 880) * font_size * 1.1
    if subtext:
        height += 8 + math.ceil(len(subtext) * sub_size / 880) * sub_size * 1.2
    for top in (280, 350, 530, 760, 950):
        if top + height > 1120:
            continue
        # Expand faces for zoom-out's 1.25 scale and 48px animation travel.
        if all(top + height + 48 < min(y1, 960+(y1-960)*1.25)-40 or
               top - 48 > max(y2, 960+(y2-960)*1.25)+40
               for x1, y1, x2, y2 in boxes):
            return top
    return None
