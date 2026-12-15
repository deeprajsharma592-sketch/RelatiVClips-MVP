"""Pixel-exact panel boundaries shared by crop planning and both renderers."""


def panel_rects(count, width, height, scene_height=0, position="top"):
    if count < 1:
        return []
    columns = 1 if count <= 2 and not scene_height else (2 if count <= 6 else 3)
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
