"""Pixel-exact panel boundaries shared by crop planning and both renderers."""


def panel_rects(count, width, height, scene_height=0, position="top", *, balanced=False, host_rows=False):
    if count < 1:
        return []
    single_column = host_rows or (not scene_height and (count <= 2 or (balanced and count == 3)))
    columns = 1 if single_column else (2 if count <= 6 else 3)
    rows = (count + columns - 1) // columns
    offset = scene_height if position == "top" else 0
    rects = []
    for row in range(rows):
        cols = min(columns, count - (rows - row - 1) * columns)
        y = offset + (height - scene_height) * row // rows
        bottom = offset + (height - scene_height) * (row + 1) // rows
        for col in range(cols):
            x = width * col // cols
            rects.append((x, y, width * (col + 1) // cols - x, bottom - y))
    return rects


def reaction_rects(width, height, position, windows, scene_height):
    """Fit each host next to its peers, leaving the middle clear for captions."""
    top = position == "top"
    band = round(height * .41)
    rects = []
    for i, (cw, ch) in enumerate(windows):
        x = width * i // len(windows)
        tile = width * (i + 1) // len(windows) - x
        h = min(band, round(tile * ch / cw))
        w = min(tile, round(h * cw / ch))
        y = (band-h)//2 + (height-band if top else 0)
        rects.append((x + (tile-w)//2, y, w, h))
    scene_y = (band-scene_height)//2 + (0 if top else height-band)
    rects.append((0, scene_y, width, scene_height))
    return rects


def reaction_plan_rects(plan, width, height):
    return reaction_rects(width, height, plan.get("context_position", "top"),
                          [(p["crop"]["w"], p["crop"]["h"]) for p in plan["panels"]],
                          plan["scene_height"])
